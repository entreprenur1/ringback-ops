"""RingBack Ops HTTP server serving the public site, live auditor API, and CRM."""

from __future__ import annotations

import csv
import io
import json
import mimetypes
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.auditor import run_audit
from backend.db import (
    DEFAULT_DB_PATH,
    get_prospect,
    init_db,
    list_audits,
    list_prospects,
    save_audit,
    save_lead,
    upsert_prospect,
)
from backend.lead_hunter import hunt_leads
from backend.proposal_gen import PROPOSALS_DIR, generate_cold_email, save_proposal_file

WEB_DIR = ROOT_DIR / "web"
MAX_REQUEST_BYTES = 131_072


class RingBackHandler(BaseHTTPRequestHandler):
    """HTTP handler for static site assets and JSON API routes."""

    db_path: Path = DEFAULT_DB_PATH
    web_dir: Path = WEB_DIR
    proposals_dir: Path = PROPOSALS_DIR

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A003
        """Keep server logs concise and clean."""
        return

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > MAX_REQUEST_BYTES:
            raise ValueError("Invalid or oversized request body.")
        body = self.rfile.read(length)
        data = json.loads(body.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object.")
        return data

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/health":
            self._send_json(HTTPStatus.OK, {"ok": True, "service": "RingBack Ops"})
            return

        if path == "/api/crm":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "prospects": list_prospects(self.db_path),
                    "audits": list_audits(limit=25, db_path=self.db_path),
                },
            )
            return

        if path == "/api/crm/export.csv":
            rows = list_prospects(self.db_path)
            buf = io.StringIO()
            fields = [
                "id",
                "business_name",
                "owner_name",
                "trade",
                "city",
                "website_url",
                "email",
                "phone",
                "stage",
                "score",
                "monthly_leak",
                "audit_summary",
                "proposal_file",
                "updated_at",
            ]
            writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
            writer.writeheader()
            for r in rows:
                writer.writerow(r)
            data = buf.getvalue().encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="ringback-crm.csv"')
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if path.startswith("/proposals/"):
            rel_name = Path(path.removeprefix("/proposals/")).name
            target = (self.proposals_dir / rel_name).resolve()
            if not target.is_file() or target.parent != self.proposals_dir.resolve():
                self.send_error(HTTPStatus.NOT_FOUND, "Proposal not found")
                return
            raw = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return

        self._serve_static(path)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            return

        if path == "/api/audit":
            try:
                result = run_audit(
                    business_name=str(payload.get("business_name", "Your Business")),
                    trade=str(payload.get("trade", "HVAC")),
                    website_url=str(payload.get("website_url", "")),
                    missed_calls_per_week=float(payload.get("missed_calls_per_week", 5)),
                    avg_job_value=float(payload.get("avg_job_value", 850)),
                )
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return
            audit_id = save_audit(result, self.db_path)
            result["audit_id"] = audit_id
            self._send_json(HTTPStatus.OK, {"ok": True, "audit": result})
            return

        if path == "/api/lead":
            business_name = str(payload.get("business_name", "")).strip()
            owner_name = str(payload.get("owner_name", "")).strip()
            email = str(payload.get("email", "")).strip()
            if not business_name or not owner_name or "@" not in email:
                self._send_json(
                    HTTPStatus.BAD_REQUEST,
                    {"ok": False, "error": "Business name, your name, and a valid email are required."},
                )
                return
            leaks = payload.get("leaks") or []
            if not payload.get("audit_summary") and isinstance(leaks, list) and leaks:
                first_leak = str(leaks[0]).strip().rstrip(".")
                payload["audit_summary"] = first_leak[:1].lower() + first_leak[1:]
            lead_id = save_lead(payload, self.db_path)
            proposal_path, _ = save_proposal_file(
                {**payload, "id": f"lead-{lead_id}"}, self.proposals_dir
            )
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "lead_id": lead_id,
                    "proposal_url": f"/proposals/{proposal_path.name}",
                },
            )
            return

        if path == "/api/crm":
            business_name = str(payload.get("business_name", "")).strip()
            if not business_name:
                self._send_json(
                    HTTPStatus.BAD_REQUEST, {"ok": False, "error": "business_name is required."}
                )
                return
            pid = upsert_prospect(payload, self.db_path)
            self._send_json(HTTPStatus.OK, {"ok": True, "prospect": get_prospect(pid, self.db_path)})
            return

        if path == "/api/email-draft":
            email_draft = generate_cold_email(payload)
            self._send_json(HTTPStatus.OK, {"ok": True, "draft": email_draft})
            return

        if path == "/api/proposal":
            pid = payload.get("prospect_id")
            data = dict(payload)
            if pid:
                existing = get_prospect(int(pid), self.db_path)
                if existing:
                    data = {**existing, **data, "id": existing["id"]}
            out_path, _ = save_proposal_file(data, self.proposals_dir)
            proposal_url = f"/proposals/{out_path.name}"
            if pid:
                upsert_prospect({"id": int(pid), "proposal_file": proposal_url}, self.db_path)
            self._send_json(HTTPStatus.OK, {"ok": True, "proposal_url": proposal_url})
            return

        if path == "/api/hunt":
            trade = str(payload.get("trade", "HVAC")).strip() or "HVAC"
            city = str(payload.get("city", "Phoenix, AZ")).strip() or "Phoenix, AZ"
            max_leads = max(1, min(25, int(payload.get("max_leads", 10))))
            hunt_res = hunt_leads(
                trade=trade,
                city=city,
                max_leads=max_leads,
                save_to_crm=True,
                db_path=self.db_path,
                proposals_dir=self.proposals_dir,
            )
            self._send_json(HTTPStatus.OK, {"ok": True, "hunt": hunt_res})
            return

        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Unknown endpoint."})

    def do_PATCH(self) -> None:  # noqa: N802
        if urlparse(self.path).path != "/api/crm":
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Unknown endpoint."})
            return
        try:
            payload = self._read_json()
        except ValueError as exc:
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
            return
        if not payload.get("id"):
            self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "id is required."})
            return
        pid = upsert_prospect(payload, self.db_path)
        self._send_json(HTTPStatus.OK, {"ok": True, "prospect": get_prospect(pid, self.db_path)})

    def _serve_static(self, req_path: str) -> None:
        clean_rel = "index.html" if req_path in ("", "/") else req_path.lstrip("/")
        target = (self.web_dir / clean_rel).resolve()
        web_root = self.web_dir.resolve()
        if web_root not in target.parents and target != web_root:
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        ctype, _ = mimetypes.guess_type(str(target))
        raw = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def create_server(
    host: str = "127.0.0.1",
    port: int = 8742,
    db_path: Path | str = DEFAULT_DB_PATH,
    web_dir: Path | str = WEB_DIR,
    proposals_dir: Path | str = PROPOSALS_DIR,
) -> ThreadingHTTPServer:
    """Instantiate configured RingBack Ops HTTP server."""
    init_db(db_path)

    class BoundHandler(RingBackHandler):
        pass

    BoundHandler.db_path = Path(db_path)
    BoundHandler.web_dir = Path(web_dir)
    BoundHandler.proposals_dir = Path(proposals_dir)
    return ThreadingHTTPServer((host, port), BoundHandler)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8742
    srv = create_server(port=port)
    print(f"RingBack Ops running on http://127.0.0.1:{port}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()
