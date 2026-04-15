import os
import re
import sys
import json
import argparse
from pathlib import Path
from datetime import datetime
from typing import Optional

if sys.stdout.encoding != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

try:
    import pdfplumber
    PDF_SUPPORT = True
except ImportError:
    PDF_SUPPORT = False


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 1 – FIELD EXTRACTION
# ═════════════════════════════════════════════════════════════════════════════

# Regex patterns for every mandatory field.
# Each tuple: (field_key, regex_pattern, group_index)
FIELD_PATTERNS = [
    # Policy Information
    ("policy_number",          r"Policy Number[:\s]+([A-Z0-9\-]+)", 1),
    ("policyholder_name",      r"Policyholder Name[:\s]+(.+)", 1),
    ("policy_effective_date",  r"Policy Effective Date[:\s]+(.+)", 1),
    ("policy_expiration_date", r"Policy Expiration Date[:\s]+(.+)", 1),

    # Incident Information
    ("incident_date",          r"Date of Incident[:\s]+(.+)", 1),
    ("incident_time",          r"Time of Incident[:\s]+(.+)", 1),
    ("incident_location",      r"Location[:\s]+(.+)", 1),
    ("incident_description",   r"Description[:\s]+([\s\S]+?)(?=\n---|\Z)", 1),

    # Involved Parties
    ("claimant_name",          r"Claimant Name[:\s]+(.+)", 1),
    ("claimant_address",       r"Claimant Address[:\s]+(.+)", 1),
    ("claimant_phone",         r"Claimant Phone[:\s]+(.+)", 1),
    ("claimant_email",         r"Claimant Email[:\s]+(.+)", 1),
    ("third_party_name",       r"Third Party Name[:\s]+(.+)", 1),
    ("third_party_address",    r"Third Party Address[:\s]+(.+)", 1),
    ("third_party_phone",      r"Third Party Phone[:\s]+(.+)", 1),

    # Asset Details
    ("asset_type",             r"Asset Type[:\s]+(.+)", 1),
    ("asset_id",               r"Asset ID[^\n]*[:\s]+([A-Z0-9]{5,20})", 1),
    ("vehicle_details",        r"Year/Make/Model[:\s]+(.+)", 1),
    ("estimated_damage",       r"Estimated Damage[:\s]+(.+)", 1),

    # Other Mandatory Fields
    ("claim_type",             r"Claim Type[:\s]+(.+)", 1),
    ("attachments",            r"Attachments[:\s]+(.+)", 1),
    ("initial_estimate",       r"Initial Estimate[:\s]+(.+)", 1),
]

# Sentinel values that indicate a field is empty / not provided
EMPTY_SENTINELS = {
    "", "n/a", "none", "not provided", "[not provided]",
    "[none provided]", "unknown", "na", "nil", "-", "tbd"
}

MANDATORY_FIELDS = [
    "policy_number",
    "policyholder_name",
    "policy_effective_date",
    "policy_expiration_date",
    "incident_date",
    "incident_time",
    "incident_location",
    "incident_description",
    "claimant_name",
    "claimant_phone",
    "asset_type",
    "asset_id",
    "estimated_damage",
    "claim_type",
    "attachments",
    "initial_estimate",
]

FRAUD_KEYWORDS = [
    "fraud", "fraudulent", "staged", "inconsistent", "fabricated",
    "false", "misleading", "exaggerated", "suspicious", "fake"
]

FAST_TRACK_THRESHOLD = 25_000


def _clean(value: str) -> str:
    return " ".join(value.strip().split())


def _is_empty(value: str) -> bool:
    return _clean(value).lower() in EMPTY_SENTINELS


def extract_fields(text: str) -> dict:
    extracted = {}
    for key, pattern, group in FIELD_PATTERNS:
        match = re.search(pattern, text, re.IGNORECASE | re.MULTILINE)
        if match:
            raw = _clean(match.group(group))
            extracted[key] = None if _is_empty(raw) else raw
        else:
            extracted[key] = None
    return extracted


def find_missing_fields(extracted: dict) -> list:
    return [f for f in MANDATORY_FIELDS if not extracted.get(f)]


def _parse_damage_amount(value: Optional[str]) -> Optional[float]:
    if not value:
        return None
    match = re.search(r"[\d,]+", value.replace(",", ""))
    if match:
        try:
            return float(match.group().replace(",", ""))
        except ValueError:
            return None
    return None


def classify_and_route(extracted: dict, missing: list, text: str) -> tuple[str, str]:
    reasons = []
    route = None

    description = (extracted.get("incident_description") or "").lower()
    claim_type  = (extracted.get("claim_type") or "").lower()
    damage_str  = extracted.get("estimated_damage") or extracted.get("initial_estimate")
    damage_amt  = _parse_damage_amount(damage_str)

    triggered_keywords = [kw for kw in FRAUD_KEYWORDS if kw in description]
    if triggered_keywords:
        route = "Investigation Flag"
        reasons.append(
            f"Incident description contains fraud-indicator keyword(s): "
            f"{', '.join(repr(k) for k in triggered_keywords)}. "
            "Claim flagged for detailed investigation."
        )

    if "injury" in claim_type or "injury" in description:
        if route is None:
            route = "Specialist Queue"
        reasons.append(
            "Claim type is 'Injury' or description references injury. "
            "Routed to specialist medical/injury handling queue."
        )

    if missing:
        if route is None:
            route = "Manual Review"
        reasons.append(
            f"{len(missing)} mandatory field(s) missing: "
            f"{', '.join(missing)}. Manual review required to obtain complete information."
        )

    if route is None:
        if damage_amt is not None and damage_amt < FAST_TRACK_THRESHOLD:
            route = "Fast-track"
            reasons.append(
                f"Estimated damage is ${damage_amt:,.0f}, which is below the "
                f"${FAST_TRACK_THRESHOLD:,} fast-track threshold. "
                "Claim qualifies for expedited processing."
            )
        elif damage_amt is not None:
            route = "Standard Review"
            reasons.append(
                f"Estimated damage is ${damage_amt:,.0f}, which exceeds the "
                f"${FAST_TRACK_THRESHOLD:,} fast-track threshold. "
                "Claim proceeds through standard review workflow."
            )
        else:
            route = "Manual Review"
            reasons.append(
                "Estimated damage amount could not be determined. "
                "Claim sent to manual review for damage assessment."
            )

    return route, " | ".join(reasons)


def load_text_file(path: Path) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        return f.read()


def load_pdf_file(path: Path) -> str:
    if not PDF_SUPPORT:
        raise RuntimeError("pdfplumber is not installed. Run: pip install pdfplumber")
    pages = []
    with pdfplumber.open(str(path)) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if text:
                pages.append(text)
    return "\n".join(pages)


def load_document(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return load_pdf_file(path)
    elif suffix in (".txt", ".text"):
        return load_text_file(path)
    else:
        raise ValueError(f"Unsupported file type: {suffix}. Only .txt and .pdf are supported.")


def process_fnol(file_path: Path) -> dict:
    print(f"\n{'='*60}")
    print(f"  Processing: {file_path.name}")
    print(f"{'='*60}")

    try:
        text = load_document(file_path)
    except Exception as e:
        return {
            "file": file_path.name,
            "extractedFields": {},
            "missingFields": [],
            "recommendedRoute": "Manual Review",
            "reasoning": f"Document could not be loaded: {e}"
        }

    extracted = extract_fields(text)
    missing   = find_missing_fields(extracted)
    route, reasoning = classify_and_route(extracted, missing, text)

    return {
        "extractedFields":  extracted,
        "missingFields":    missing,
        "recommendedRoute": route,
        "reasoning":        reasoning,
    }


def run_agent(input_path: str, output_dir: str) -> None:
    input_path  = Path(input_path)
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    if input_path.is_dir():
        files = sorted(
            [f for f in input_path.iterdir() if f.suffix.lower() in (".txt", ".pdf")]
        )
    elif input_path.is_file():
        files = [input_path]
    else:
        raise FileNotFoundError(f"Path not found: {input_path}")

    if not files:
        print("No .txt or .pdf files found.")
        return

    summary_rows = []

    for file in files:
        result = process_fnol(file)

        out_file = output_path / (file.stem + "_result.json")
        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2, ensure_ascii=False)

        print(f"  Route         : {result['recommendedRoute']}")
        print(f"  Missing fields: {result['missingFields'] or 'None'}")
        print(f"  Output saved  : {out_file}")

        summary_rows.append({
            "file":              file.name,
            "claimant":          result["extractedFields"].get("claimant_name", "N/A"),
            "recommended_route": result["recommendedRoute"],
            "missing_count":     len(result["missingFields"]),
        })

    print(f"\n{'='*60}")
    print("  PROCESSING SUMMARY")
    print(f"{'='*60}")
    header = f"{'File':<20} {'Claimant':<22} {'Route':<22} {'Missing':>7}"
    print(header)
    print("-" * len(header))
    for row in summary_rows:
        print(
            f"{row['file']:<20} {str(row['claimant']):<22} "
            f"{row['recommended_route']:<22} {row['missing_count']:>7}"
        )
    print(f"\n  Output folder: {output_path.resolve()}")


if __name__ == "__main__":
    # ── Path Configuration ──────────────────────────────────────────
    # _HERE always points to the folder where agent.py is saved.
    # Change _DEFAULT_INPUT or _DEFAULT_OUTPUT if you move your files.
    _HERE           = Path(__file__).resolve().parent
    _DEFAULT_INPUT  = str(_HERE / "fnol_documents")
    _DEFAULT_OUTPUT = str(_HERE / "outputs")
    # ────────────────────────────────────────────────────────────────

    parser = argparse.ArgumentParser(
        description="Autonomous Insurance Claims Processing Agent",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python agent.py
  python agent.py --input fnol_documents/fnol_001.txt
        """
    )
    parser.add_argument(
        "--input", "-i",
        default=_DEFAULT_INPUT,
        help="FNOL file or folder (default: <script_dir>/fnol_documents/)"
    )
    parser.add_argument(
        "--output", "-o",
        default=_DEFAULT_OUTPUT,
        help="Output folder for JSON results (default: <script_dir>/outputs/)"
    )

    args = parser.parse_args()

    print("\n" + "="*52)
    print("  Autonomous Insurance Claims Processing Agent")
    print("="*52)

    run_agent(args.input, args.output)
