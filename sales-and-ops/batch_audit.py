"""Batch prospect importer: audits CSV leads, saves to CRM, and builds emails + proposals."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.auditor import run_audit
from backend.db import DEFAULT_DB_PATH, save_audit, upsert_prospect
from backend.proposal_gen import PROPOSALS_DIR, generate_cold_email, save_proposal_file


def process_csv(
    csv_path: Path | str,
    db_path: Path | str = DEFAULT_DB_PATH,
    proposals_dir: Path | str = PROPOSALS_DIR,
) -> list[dict]:
    """Read prospect CSV, run audits, save to SQLite, and generate proposals + emails."""
    results: list[dict] = []
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            biz = (row.get("business_name") or "").strip()
            if not biz:
                continue
            trade = (row.get("trade") or "HVAC").strip()
            website = (row.get("website_url") or "").strip()
            missed = float(row.get("missed_calls_per_week") or 6)
            avg_job = float(row.get("avg_job_value") or 850)

            audit = run_audit(biz, trade, website, missed, avg_job)
            save_audit(audit, db_path)

            first_leak = audit["leaks"][0] if audit["leaks"] else "after-hours lead capture is missing"
            prospect_data = {
                "business_name": biz,
                "owner_name": (row.get("owner_name") or "").strip(),
                "trade": trade,
                "city": (row.get("city") or "").strip(),
                "website_url": audit["website_url"],
                "email": (row.get("email") or "").strip(),
                "phone": (row.get("phone") or "").strip(),
                "stage": "new",
                "score": audit["score"],
                "monthly_leak": audit["monthly_leak"],
                "audit_summary": first_leak,
                "leaks": audit["leaks"],
                "yearly_leak": audit["yearly_leak"],
                "avg_job_value": avg_job,
            }
            pid = upsert_prospect(prospect_data, db_path)
            prospect_data["id"] = pid
            prop_path, _ = save_proposal_file(prospect_data, proposals_dir)
            upsert_prospect({"id": pid, "proposal_file": f"/proposals/{prop_path.name}"}, db_path)

            email = generate_cold_email(prospect_data)
            results.append(
                {
                    "prospect_id": pid,
                    "business_name": biz,
                    "score": audit["score"],
                    "monthly_leak": audit["monthly_leak"],
                    "proposal_path": str(prop_path),
                    "email_subject": email["subject"],
                    "email_body": email["body"],
                }
            )
    return results


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python sales-and-ops/batch_audit.py <prospects.csv>")
        sys.exit(1)
    processed = process_csv(sys.argv[1])
    print(f"Processed {len(processed)} prospects into CRM and proposals/.")
