# Autonomous Insurance Claims Processing Agent

An intelligent, rule-based agent that processes **First Notice of Loss (FNOL)** documents — both `.txt` and `.pdf` — extracts all mandatory fields, detects missing or inconsistent information, and routes each claim to the appropriate workflow with a clear, human-readable explanation.

---

## Table of Contents

- [Problem Statement](#problem-statement)
- [Approach & Architecture](#approach--architecture)
- [Project Structure](#project-structure)
- [Routing Rules](#routing-rules)
- [Output Format](#output-format)
- [Setup & Installation](#setup--installation)
- [How to Run](#how-to-run)
- [Sample Results](#sample-results)

---

## Problem Statement

Insurance companies receive thousands of FNOL documents daily. Manual processing is slow and error-prone. This agent automates:

1. **Field Extraction** — Pulls every mandatory field from unstructured FNOL text.
2. **Missing Field Detection** — Flags any fields that are absent or clearly empty.
3. **Claim Classification & Routing** — Applies business rules to decide the correct workflow.
4. **Reasoning** — Produces a plain-English explanation for every routing decision.

---

## Approach & Architecture

The agent is implemented as a pure-Python pipeline with **no external AI API dependencies** (all logic is deterministic and regex-based), making it lightweight, auditable, and easy to extend.

```
FNOL Document (.txt / .pdf)
         │
         ▼
  ┌─────────────┐
  │ Document    │  pdfplumber (PDF) or built-in open() (TXT)
  │ Loader      │
  └──────┬──────┘
         │ raw text
         ▼
  ┌─────────────┐
  │ Field       │  Regex-based extraction for all 16 mandatory fields
  │ Extractor   │
  └──────┬──────┘
         │ extracted dict
         ▼
  ┌─────────────┐
  │ Missing     │  Compare extracted keys against mandatory field list
  │ Field Finder│
  └──────┬──────┘
         │ missing list
         ▼
  ┌─────────────┐
  │ Routing     │  Priority-ordered rule engine:
  │ Engine      │  1. Investigation Flag (fraud keywords)
  │             │  2. Specialist Queue (injury)
  │             │  3. Manual Review (missing fields)
  │             │  4. Fast-track (damage < $25k)
  │             │  5. Standard Review (fallback)
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │ JSON Output │  Per-file + combined all_results.json
  └─────────────┘
```

### Key Design Decisions

| Decision | Rationale |
|---|---|
| Regex-based extraction | No API keys needed; deterministic; easy to audit |
| Priority-ordered routing | Mirrors real-world insurance triage logic |
| Supports `.txt` and `.pdf` | ACORD forms are often PDFs; manual submissions are text |
| `pdfplumber` for PDF parsing | Handles scanned-text PDFs reliably without DLL issues |
| CLI with `--input` / `--output` | Easy to integrate into batch pipelines or CI |

---

## Project Structure

```
insurance_claims_agent/
│
├── agent.py                   # Main agent — all pipeline logic
├── requirements.txt           # Python dependencies
├── .gitignore
├── README.md
│
└── fnol_documents/            # Sample FNOL input documents
    ├── fnol_001.txt           # Property damage, fast-track ($18,500)
    ├── fnol_002.txt           # Fraud-flagged (suspicious/staged keywords)
    ├── fnol_003.txt           # Injury claim → Specialist Queue
    ├── fnol_004.txt           # Many missing fields → Manual Review
    └── fnol_005.txt           # Minor fender-bender, fast-track ($5,200)
```

After running, an `outputs/` folder is created:

```
outputs/
├── fnol_001_result.json
├── fnol_002_result.json
├── fnol_003_result.json
├── fnol_004_result.json
├── fnol_005_result.json
└── all_results.json           # Combined results for all files
```

---

## Routing Rules

| Priority | Rule | Route |
|---|---|---|
| 1 | Description contains: `fraud`, `inconsistent`, `staged`, `fabricated`, `suspicious`, etc. | **Investigation Flag** |
| 2 | `claim_type` = `Injury` OR description mentions injury | **Specialist Queue** |
| 3 | Any mandatory field is missing / empty | **Manual Review** |
| 4 | Estimated damage < $25,000 | **Fast-track** |
| 5 | Estimated damage ≥ $25,000 | **Standard Review** |

> Rules are evaluated top-to-bottom. A claim may satisfy multiple rules (e.g., Fraud + Missing Fields); all triggered rules are recorded in the `reasoning` field.

---

## Output Format

Each processed document produces a JSON object:

```json
{
  "file": "fnol_001.txt",
  "processedAt": "2024-03-15T10:30:00.000000",
  "extractedFields": {
    "policy_number": "POL-AUTO-789456",
    "policyholder_name": "James R. Mitchell",
    "policy_effective_date": "2023-06-01",
    "policy_expiration_date": "2024-05-31",
    "incident_date": "2024-03-14",
    "incident_time": "14:35",
    "incident_location": "Interstate 95, Exit 22, Hartford, CT",
    "incident_description": "The insured vehicle was rear-ended...",
    "claimant_name": "James R. Mitchell",
    "claimant_address": "142 Maple Street, Hartford, CT 06103",
    "claimant_phone": "(860) 555-0192",
    "claimant_email": "james.mitchell@email.com",
    "third_party_name": "Susan K. Fowler",
    "third_party_address": "88 Elm Drive, New Haven, CT 06510",
    "third_party_phone": "(203) 555-0341",
    "asset_type": "Automobile",
    "asset_id": "1HGBH41JXMN109186",
    "vehicle_details": "2021 Honda Accord EX",
    "estimated_damage": "$18,500",
    "claim_type": "Property Damage",
    "attachments": "Police Report #CR-2024-0314, Photos (12 images), ...",
    "initial_estimate": "$18,500"
  },
  "missingFields": [],
  "recommendedRoute": "Fast-track",
  "reasoning": "Estimated damage is $18,500, which is below the $25,000 fast-track threshold. Claim qualifies for expedited processing."
}
```

---

## Setup & Installation

### Prerequisites

- Python 3.8 or higher
- pip

### Install Dependencies

```bash
# 1. Clone the repository
git clone https://github.com/<your-username>/insurance-claims-agent.git
cd insurance-claims-agent

# 2. (Optional but recommended) Create a virtual environment
python -m venv venv
venv\Scripts\activate        # Windows
# source venv/bin/activate   # macOS / Linux

# 3. Install dependencies
pip install -r requirements.txt
```

> **Note:** `pdfplumber` is only needed if you plan to process `.pdf` files. For `.txt`-only use, no dependencies are required (Python standard library only).

---

## How to Run

### Process all sample FNOL documents

```bash
python agent.py --input fnol_documents/ --output outputs/
```

### Process a single file

```bash
python agent.py --input fnol_documents/fnol_001.txt --output outputs/
```

### Process a PDF

```bash
python agent.py --input fnol_documents/my_claim.pdf --output outputs/
```

### View help

```bash
python agent.py --help
```

---

## Sample Results

| File | Claimant | Damage | Route |
|---|---|---|---|
| fnol_001.txt | James R. Mitchell | $18,500 | ✅ Fast-track |
| fnol_002.txt | Angela T. Brooks | $32,000 | 🚩 Investigation Flag |
| fnol_003.txt | Kevin D. Patel | $45,000 | 🏥 Specialist Queue |
| fnol_004.txt | Linda M. Torres | N/A | 📋 Manual Review |
| fnol_005.txt | Marcus A. Johnson | $5,200 | ✅ Fast-track |

---

## Extending the Agent

- **Add new fields**: Add a new tuple to `FIELD_PATTERNS` in `agent.py`.
- **Add new routing rules**: Update `classify_and_route()` with additional `if` blocks.
- **Add new fraud keywords**: Extend the `FRAUD_KEYWORDS` list.
- **Change fast-track threshold**: Update `FAST_TRACK_THRESHOLD` constant.

---

## License

MIT License
