"""Unit and HTTP API integration tests for RingBack Ops."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.auditor import analyze_html, compute_revenue_leak, run_audit
from backend.db import get_prospect, init_db, list_prospects, save_audit, save_lead, upsert_prospect
from backend.lead_hunter import (
    _extract_valid_emails,
    _is_direct_business_url,
    _is_relevant_contractor_site,
    enrich_lead_360,
)
from backend.proposal_gen import generate_cold_email, render_proposal_html
from backend.server import create_server


class _MockTargetHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return

    def do_GET(self) -> None:  # noqa: N802
        html = (
            "<html><head><title>Ace HVAC</title>"
            "<meta name='description' content='24/7 Phoenix AC Repair'>"
            "<meta name='viewport' content='width=device-width, initial-scale=1'></head>"
            "<body><a href='tel:+15551234567'>Call</a>"
            "<h2>AC Repair</h2>"
            "<form><input type='text' name='phone'></form>"
            "<p>5-star licensed and insured HVAC team. Schedule service online! Email info@acehvac.com</p>"
            "</body></html>"
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(html)))
        self.end_headers()
        self.wfile.write(html)


class RingBackOpsTests(unittest.TestCase):
    def test_revenue_leak_math(self) -> None:
        res = compute_revenue_leak(missed_calls_per_week=10, avg_job_value=1000, recovery_rate=0.30)
        self.assertGreater(res["monthly_leak"], 10000)
        self.assertEqual(res["yearly_leak"], res["monthly_leak"] * 12)

    def test_html_analyzer_detects_missing_and_present_items(self) -> None:
        weak = analyze_html("http://example.com", "<html><body>Hi</body></html>", latency_ms=2500)
        self.assertLess(weak["score"], 50)
        self.assertFalse(weak["checks"]["https"])
        self.assertFalse(weak["checks"]["tap_to_call"])

        strong = analyze_html(
            "https://example.com",
            "<html><head><meta name='viewport' content='width=device-width'></head>"
            "<body><a href='tel:555'>Call</a><form><input type='text'></form>"
            "<p>Book now! 5-star reviews</p></body></html>",
            latency_ms=300,
        )
        self.assertEqual(strong["score"], 100)
        self.assertTrue(strong["checks"]["tap_to_call"])
        self.assertTrue(strong["checks"]["instant_booking_or_chat"])

    def test_cold_email_matches_4_line_cta_gate(self) -> None:
        draft = generate_cold_email(
            {
                "business_name": "Summit Air",
                "owner_name": "Mike Ross",
                "trade": "HVAC",
                "city": "Phoenix",
                "monthly_leak": 5200,
                "audit_summary": "no tap-to-call button on mobile",
            }
        )
        lines = [line.strip() for line in draft["body"].splitlines() if line.strip()]
        self.assertEqual(len(lines), 4)
        self.assertTrue(lines[3].endswith("?"))
        self.assertIn("Summit Air", draft["subject"])

    def test_proposal_escapes_html_injection(self) -> None:
        html = render_proposal_html({"business_name": "<script>alert(1)</script>HVAC"})
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;HVAC", html)

    def test_lead_hunter_filters_and_enrichment(self) -> None:
        self.assertFalse(_is_direct_business_url("https://www.yelp.com/biz/test"))
        self.assertTrue(_is_direct_business_url("https://summitairaz.com/"))

        emails = _extract_valid_emails("src=react@18.3.1 contact info@summitairaz.com")
        self.assertEqual(emails, ["info@summitairaz.com"])

        self.assertTrue(_is_relevant_contractor_site("Phoenix AC Repair & Heating (602) 555-1234", "HVAC", "Phoenix, AZ", ["602-555-1234"]))
        self.assertFalse(_is_relevant_contractor_site("Florida Beach Vacation Guide", "Plumbing", "Dallas, TX", []))

        target_srv = HTTPServer(("127.0.0.1", 0), _MockTargetHandler)
        t_port = target_srv.server_address[1]
        t_thread = threading.Thread(target=target_srv.serve_forever, daemon=True)
        t_thread.start()
        try:
            enriched = enrich_lead_360(
                {
                    "business_name": "Ace HVAC",
                    "website_url": f"http://127.0.0.1:{t_port}",
                    "trade": "HVAC",
                    "city": "Phoenix, AZ",
                    "phone": "(602) 234-5678",
                    "source": "Test",
                    "trusted_listing": True,
                }
            )
            self.assertIsNotNone(enriched)
            assert enriched is not None
            self.assertEqual(enriched["scrape_status"], "SUCCESS")
            self.assertGreaterEqual(enriched["ratchet_completeness"], 50.0)
        finally:
            target_srv.shutdown()
            target_srv.server_close()

    def test_db_and_live_http_api_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_file = tmp_path / "test.db"
            proposals_dir = tmp_path / "proposals"
            init_db(db_file)

            # Start mock contractor site to verify live HTTP audit
            target_srv = HTTPServer(("127.0.0.1", 0), _MockTargetHandler)
            target_port = target_srv.server_address[1]
            t_target = threading.Thread(target=target_srv.serve_forever, daemon=True)
            t_target.start()

            # Start RingBack Ops server
            app_srv = create_server(
                host="127.0.0.1",
                port=0,
                db_path=db_file,
                web_dir=ROOT_DIR / "web",
                proposals_dir=proposals_dir,
            )
            app_port = app_srv.server_address[1]
            t_app = threading.Thread(target=app_srv.serve_forever, daemon=True)
            t_app.start()

            try:
                base = f"http://127.0.0.1:{app_port}"

                # 1. Static HTML served cleanly
                with urllib.request.urlopen(f"{base}/") as r:
                    self.assertEqual(r.status, 200)
                    self.assertIn("RingBack Ops", r.read().decode("utf-8"))

                # 2. Live audit against mock contractor site
                req = urllib.request.Request(
                    f"{base}/api/audit",
                    data=json.dumps(
                        {
                            "business_name": "Ace HVAC",
                            "trade": "HVAC",
                            "website_url": f"http://127.0.0.1:{target_port}",
                            "missed_calls_per_week": 6,
                            "avg_job_value": 900,
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req) as r:
                    audit_resp = json.loads(r.read().decode("utf-8"))
                self.assertTrue(audit_resp["ok"])
                self.assertEqual(audit_resp["audit"]["scan_mode"], "live")
                self.assertGreater(audit_resp["audit"]["score"], 75)

                # 3. Lead capture + proposal file creation
                lead_req = urllib.request.Request(
                    f"{base}/api/lead",
                    data=json.dumps(
                        {
                            "audit_id": audit_resp["audit"]["audit_id"],
                            "business_name": "Ace HVAC",
                            "owner_name": "Tom",
                            "email": "tom@acehvac.example",
                            "trade": "HVAC",
                            "monthly_leak": audit_resp["audit"]["monthly_leak"],
                            "score": audit_resp["audit"]["score"],
                        }
                    ).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(lead_req) as r:
                    lead_resp = json.loads(r.read().decode("utf-8"))
                self.assertTrue(lead_resp["ok"])
                prop_url = lead_resp["proposal_url"]

                with urllib.request.urlopen(f"{base}{prop_url}") as r:
                    self.assertEqual(r.status, 200)
                    self.assertIn("Ace HVAC", r.read().decode("utf-8"))

                # 4. CRM listing & CSV export
                with urllib.request.urlopen(f"{base}/api/crm") as r:
                    crm_resp = json.loads(r.read().decode("utf-8"))
                self.assertEqual(len(crm_resp["prospects"]), 1)
                self.assertEqual(crm_resp["prospects"][0]["business_name"], "Ace HVAC")

                with urllib.request.urlopen(f"{base}/api/crm/export.csv") as r:
                    csv_text = r.read().decode("utf-8")
                self.assertIn("Ace HVAC", csv_text)
            finally:
                app_srv.shutdown()
                app_srv.server_close()
                target_srv.shutdown()
                target_srv.server_close()


if __name__ == "__main__":
    unittest.main()
