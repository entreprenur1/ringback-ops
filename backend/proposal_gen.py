"""Personalized 1-page HTML client proposal & 4-line cold email generator."""

from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any

PROPOSALS_DIR = Path(__file__).resolve().parent.parent / "proposals"


def slugify(text: str) -> str:
    """Create a safe lowercase filename slug."""
    slug = re.sub(r"[^a-z0-9]+", "-", (text or "client").lower()).strip("-")
    return slug or "client"


def generate_cold_email(prospect: dict[str, Any]) -> dict[str, str]:
    """Build a 4-line problem-first cold email passing outbound-sales-engine checks."""
    biz = (prospect.get("business_name") or "your team").strip()
    owner = (prospect.get("owner_name") or "there").strip().split()[0]
    trade = (prospect.get("trade") or "HVAC").strip()
    city = (prospect.get("city") or "your area").strip()
    leak = int(float(prospect.get("monthly_leak") or 3800))
    custom_note = (prospect.get("audit_summary") or "").strip()

    hook = (
        f"I looked up {biz} in {city} and noticed {custom_note.rstrip('.')}."
        if custom_note
        else f"I checked {biz}'s site in {city} and noticed after-hours callers don't get an instant text-back."
    )

    body = "\n".join(
        [
            f"Hi {owner}, {hook}",
            f"Most {trade} owners we talk to lose 3–5 good jobs a month (~${leak:,}/mo) when they can't pick up on a job site.",
            "We install a 60-second missed-call text-back and old-quote revival engine — $0 upfront until it books 3 estimates in 14 days.",
            f"Open to seeing a quick 5-minute video showing how this works for {biz}?",
        ]
    )

    return {
        "subject": f"Quick question about missed calls at {biz}",
        "body": body,
    }


def render_proposal_html(data: dict[str, Any]) -> str:
    """Render a standalone, print-ready HTML proposal for a prospect."""
    biz = html.escape(str(data.get("business_name") or "Partner Company"))
    owner = html.escape(str(data.get("owner_name") or "Owner"))
    trade = html.escape(str(data.get("trade") or "Home Services"))
    website = html.escape(str(data.get("website_url") or "Not provided"))
    score = int(data.get("score") or 55)
    monthly_leak = int(float(data.get("monthly_leak") or 4250))
    yearly_leak = int(float(data.get("yearly_leak") or monthly_leak * 12))
    avg_job = int(float(data.get("avg_job_value") or 850))

    raw_leaks = data.get("leaks") or [
        "No instant <60 second SMS reply when a call goes to voicemail.",
        "Website lacks a fast mobile quote/chat catch for after-hours visitors.",
        "Unclosed estimates from the last 90 days are sitting untouched.",
    ]
    leaks_html = "".join(f"<li>{html.escape(str(item))}</li>" for item in raw_leaks)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>14-Day Revenue Rescue Plan for {biz} | RingBack Ops</title>
  <style>
    :root {{ --bg: #0f172a; --card: #ffffff; --accent: #ea580c; --text: #1e293b; --muted: #475569; }}
    * {{ box-sizing: border-box; }}
    body {{ margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f1f5f9; color: var(--text); line-height: 1.6; }}
    .wrap {{ max-width: 820px; margin: 32px auto; padding: 0 20px; }}
    .hero {{ background: var(--bg); color: #fff; padding: 36px; border-radius: 16px; }}
    .tag {{ display: inline-block; background: var(--accent); color: #fff; font-size: 12px; font-weight: 700; padding: 4px 10px; border-radius: 999px; letter-spacing: .04em; text-transform: uppercase; }}
    h1 {{ margin: 14px 0 8px; font-size: 28px; line-height: 1.2; }}
    .sub {{ color: #cbd5e1; margin: 0; font-size: 16px; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 16px; margin: 20px 0; }}
    .stat {{ background: var(--card); border: 1px solid #e2e8f0; border-radius: 12px; padding: 20px; }}
    .stat .label {{ font-size: 12px; text-transform: uppercase; color: var(--muted); font-weight: 700; }}
    .stat .val {{ font-size: 28px; font-weight: 800; color: var(--bg); margin-top: 4px; }}
    .stat .val.alert {{ color: #dc2626; }}
    .card {{ background: var(--card); border: 1px solid #e2e8f0; border-radius: 12px; padding: 28px; margin-bottom: 18px; }}
    h2 {{ margin-top: 0; font-size: 20px; color: var(--bg); }}
    ul {{ padding-left: 20px; margin: 10px 0 0; }}
    li {{ margin-bottom: 8px; }}
    .guarantee {{ background: #fff7ed; border: 2px solid #fb923c; border-radius: 12px; padding: 24px; margin-bottom: 18px; }}
    .cta {{ text-align: center; background: var(--bg); color: #fff; padding: 28px; border-radius: 14px; }}
    .btn {{ display: inline-block; margin-top: 12px; background: var(--accent); color: #fff; text-decoration: none; font-weight: 700; padding: 14px 26px; border-radius: 10px; }}
    @media print {{ body {{ background: #fff; }} .wrap {{ margin: 0; }} .btn {{ display: none; }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="hero">
      <span class="tag">Prepared For {biz} ({trade})</span>
      <h1>How {biz} Can Catch ${monthly_leak:,}/mo in Missed Jobs Without Buying More Ads</h1>
      <p class="sub">Prepared for {owner} &bull; Site reviewed: {website}</p>
    </div>

    <div class="grid">
      <div class="stat">
        <div class="label">Lead-Catch Score</div>
        <div class="val">{score} / 100</div>
      </div>
      <div class="stat">
        <div class="label">Estimated Monthly Leak</div>
        <div class="val alert">${monthly_leak:,} / mo</div>
      </div>
      <div class="stat">
        <div class="label">12-Month Impact</div>
        <div class="val">${yearly_leak:,} / yr</div>
      </div>
    </div>

    <div class="card">
      <h2>1. Where {biz} Is Losing Jobs Right Now</h2>
      <ul>
        {leaks_html}
      </ul>
    </div>

    <div class="card">
      <h2>2. What We Install in 48 Hours</h2>
      <ul>
        <li><strong>Under-60-Second Missed-Call Text-Back:</strong> Every call you miss while on a job gets an instant, human-sounding text so the homeowner stops calling competitors.</li>
        <li><strong>24/7 Web &amp; After-Hours Quote Catch:</strong> Turns late-night website visitors into booked estimate requests on your phone.</li>
        <li><strong>Old-Quote Revival Blast:</strong> Texts your last 50–100 unclosed estimates to pull cash jobs out of leads you already paid for.</li>
      </ul>
    </div>

    <div class="guarantee">
      <h2>3. The "3 Booked Estimates or You Pay $0" 14-Day Pilot</h2>
      <p>Just <strong>1 saved {trade} job (~${avg_job:,})</strong> covers our entire monthly fee. So we take the risk: run the 14-day pilot first. If we don't put at least <strong>3 qualified estimate requests</strong> on your calendar in 14 days, you pay <strong>$0</strong> and keep every lead.</p>
      <p>After the pilot proves itself: <strong>$797/month</strong>, month-to-month, cancel anytime with 7 days notice.</p>
    </div>

    <div class="cta">
      <h2 style="color:#fff;margin-bottom:6px;">Ready to Test It on {biz}'s Line?</h2>
      <p style="color:#cbd5e1;margin:0;">Reply "YES" to our email or click below to lock in your 14-day pilot slot.</p>
      <a class="btn" href="mailto:hello@ringbackops.com?subject=Start%2014-Day%20Pilot%20-%20{biz}">Start My Risk-Free 14-Day Pilot</a>
    </div>
  </div>
</body>
</html>
"""


def save_proposal_file(
    data: dict[str, Any], proposals_dir: Path | str = PROPOSALS_DIR
) -> tuple[Path, str]:
    """Write personalized HTML proposal to disk and return (path, html_content)."""
    out_dir = Path(proposals_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = slugify(str(data.get("business_name") or "client"))
    pid = data.get("id") or "custom"
    filename = f"proposal-{slug}-{pid}.html"
    path = out_dir / filename
    rendered = render_proposal_html(data)
    path.write_text(rendered, encoding="utf-8")
    return path, rendered
