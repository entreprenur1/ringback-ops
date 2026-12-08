# RingBack Ops — Full End-to-End Business

Missed-call text-back and speed-to-lead agency for HVAC, plumbing, and roofing companies ($0 out-of-pocket launch).

## Project Structure
- `business-plan/` — Business blueprint, unit economics, 90-day plan, legal/ops checklist
- `web/` — Public landing page + 60-Second Revenue Leak Scanner + Operator CRM Desk
- `backend/` — Pure Python 3.14 stdlib HTTP server, SQLite DB, live HTML website auditor, and 1-page proposal generator
- `sales-and-ops/` — 4-line cold email sequences, 5-min Loom audit script, 48-hr onboarding SOP, client SMS templates, and CSV batch auditor
- `tests/` — Automated unit + HTTP API integration test suite

## Run Locally (Full Live Mode with SQLite + Live Website Inspector)
```powershell
python backend/server.py 8742
```
Open:
- Public site + Leak Scanner: `http://127.0.0.1:8742/`
- Operator CRM & Proposal Desk: `http://127.0.0.1:8742/crm.html`

## Run Tests
```powershell
python -m unittest discover -s tests -v
```
