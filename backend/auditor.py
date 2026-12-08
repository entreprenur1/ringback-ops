"""Live website & missed-call revenue leak auditor for local trades."""

from __future__ import annotations

import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from typing import Any

MAX_BODY_BYTES = 524_288
FETCH_TIMEOUT_SEC = 8.0
RECOVERY_CLOSE_RATE = 0.30

BOOKING_KEYWORDS = (
    "book now",
    "schedule online",
    "schedule service",
    "request estimate",
    "free estimate",
    "get a quote",
    "calendly",
    "servicetitan",
    "housecallpro",
    "jobber",
    "leadconnector",
    "podium",
    "intercom",
    "drift",
    "tidio",
    "text us",
)

TRUST_KEYWORDS = (
    "review",
    "testimonial",
    "5-star",
    "five star",
    "licensed",
    "insured",
    "guarantee",
    "warranty",
    "bbb",
)


class _PageInspector(HTMLParser):
    """Lightweight stdlib HTML parser to detect conversion elements."""

    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.title_parts: list[str] = []
        self.has_viewport = False
        self.tel_links: list[str] = []
        self.form_count = 0
        self.has_input_field = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag_lower = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if tag_lower == "title":
            self.in_title = True
        elif tag_lower == "meta" and attr_map.get("name", "").lower() == "viewport":
            self.has_viewport = True
        elif tag_lower == "a":
            href = attr_map.get("href", "").strip()
            if href.lower().startswith("tel:"):
                self.tel_links.append(href)
        elif tag_lower == "form":
            self.form_count += 1
        elif tag_lower in ("input", "textarea"):
            input_type = attr_map.get("type", "text").lower()
            if input_type not in ("hidden", "submit", "button"):
                self.has_input_field = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self.in_title = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)


def normalize_url(raw_url: str) -> str:
    """Normalize a user-provided website URL, returning empty string if blank."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        return ""
    if not re.match(r"^https?://", cleaned, re.IGNORECASE):
        cleaned = f"https://{cleaned}"
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise ValueError("Please enter a valid http:// or https:// website URL.")
    return cleaned


def compute_revenue_leak(
    missed_calls_per_week: float,
    avg_job_value: float,
    recovery_rate: float = RECOVERY_CLOSE_RATE,
) -> dict[str, float]:
    """Calculate conservative monthly and yearly lost revenue from missed calls."""
    missed_week = max(0.0, float(missed_calls_per_week))
    job_val = max(0.0, float(avg_job_value))
    missed_month = round(missed_week * 4.33, 1)
    recoverable_jobs = round(missed_month * recovery_rate, 1)
    monthly_leak = round(recoverable_jobs * job_val)
    yearly_leak = round(monthly_leak * 12)
    return {
        "missed_calls_per_month": missed_month,
        "recoverable_jobs_per_month": recoverable_jobs,
        "monthly_leak": monthly_leak,
        "yearly_leak": yearly_leak,
    }


def analyze_html(url: str, html_text: str, latency_ms: int) -> dict[str, Any]:
    """Inspect fetched HTML and return deterministic checks, score, and leaks."""
    parser = _PageInspector()
    parser.feed(html_text)
    lower_html = html_text.lower()

    is_https = url.lower().startswith("https://")
    fast_load = latency_ms <= 2000
    has_viewport = parser.has_viewport
    has_tap_to_call = len(parser.tel_links) > 0
    has_lead_form = parser.form_count > 0 and parser.has_input_field
    has_booking_or_chat = any(kw in lower_html for kw in BOOKING_KEYWORDS)
    has_trust = any(kw in lower_html for kw in TRUST_KEYWORDS)

    checks = {
        "https": is_https,
        "fast_load": fast_load,
        "latency_ms": latency_ms,
        "mobile_viewport": has_viewport,
        "tap_to_call": has_tap_to_call,
        "lead_form": has_lead_form,
        "instant_booking_or_chat": has_booking_or_chat,
        "trust_signals": has_trust,
        "page_title": " ".join(parser.title_parts).strip()[:120],
    }

    score = 100
    leaks: list[str] = []
    wins: list[str] = []

    if is_https:
        wins.append("Site uses HTTPS security.")
    else:
        score -= 12
        leaks.append("Missing HTTPS security warning scares away mobile visitors.")

    if fast_load:
        wins.append(f"Fast initial server response ({latency_ms} ms).")
    else:
        score -= 10
        leaks.append(f"Slow initial load ({latency_ms} ms) causes ad clicks to bounce.")

    if has_viewport:
        wins.append("Mobile viewport tag detected.")
    else:
        score -= 15
        leaks.append("Missing mobile viewport tag makes phone users pinch and zoom.")

    if has_tap_to_call:
        wins.append(f"Found {len(parser.tel_links)} clickable tap-to-call link(s).")
    else:
        score -= 20
        leaks.append("No clickable tap-to-call (tel:) link found on homepage.")

    if has_lead_form:
        wins.append("On-page quote/contact form detected.")
    else:
        score -= 18
        leaks.append("No quick estimate/contact form detected above the fold.")

    if has_booking_or_chat:
        wins.append("Online booking or instant chat trigger detected.")
    else:
        score -= 20
        leaks.append("No instant SMS/chat widget or 24/7 online booking flow found.")

    if has_trust:
        wins.append("Reviews or license/guarantee trust signals found.")
    else:
        score -= 5
        leaks.append("Weak social proof — add Google review count and guarantee near CTA.")

    # Missed-call text-back cannot be seen from static HTML alone; always flag as key check
    leaks.append("After-hours & missed-call instant SMS back: needs live test call check.")

    return {
        "score": max(0, min(100, score)),
        "checks": checks,
        "leaks": leaks[:5],
        "wins": wins,
    }


def run_audit(
    business_name: str,
    trade: str = "HVAC",
    website_url: str = "",
    missed_calls_per_week: float = 5.0,
    avg_job_value: float = 850.0,
) -> dict[str, Any]:
    """Run full revenue leak math and live HTML inspection if URL is supplied."""
    clean_name = (business_name or "Your Business").strip()
    clean_trade = (trade or "HVAC").strip()
    leak_math = compute_revenue_leak(missed_calls_per_week, avg_job_value)

    normalized_url = normalize_url(website_url) if website_url and website_url.strip() else ""
    if not normalized_url:
        return {
            "business_name": clean_name,
            "trade": clean_trade,
            "website_url": "",
            "missed_calls_per_week": float(missed_calls_per_week),
            "avg_job_value": float(avg_job_value),
            **leak_math,
            "score": 40,
            "scan_mode": "calculator_only",
            "fetch_error": "",
            "checks": {},
            "leaks": [
                "No website URL entered — relying only on phone/Google Business Profile.",
                "Missed calls during active jobs go straight to the next Google listing.",
                "No 60-second automated SMS follow-up for after-hours callers.",
            ],
            "wins": ["Revenue leak calculation completed from your weekly numbers."],
        }

    req = urllib.request.Request(
        normalized_url,
        headers={
            "User-Agent": "RingBackOps-SiteAuditor/1.0 (+https://ringbackops.local)",
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        },
    )
    ssl_ctx = ssl.create_default_context()
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT_SEC, context=ssl_ctx) as resp:
            raw_bytes = resp.read(MAX_BODY_BYTES)
            latency_ms = int((time.perf_counter() - start) * 1000)
            final_url = resp.geturl()
            charset = resp.headers.get_content_charset() or "utf-8"
            html_text = raw_bytes.decode(charset, errors="replace")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ssl.SSLError) as exc:
        latency_ms = int((time.perf_counter() - start) * 1000)
        return {
            "business_name": clean_name,
            "trade": clean_trade,
            "website_url": normalized_url,
            "missed_calls_per_week": float(missed_calls_per_week),
            "avg_job_value": float(avg_job_value),
            **leak_math,
            "score": 45,
            "scan_mode": "unreachable",
            "fetch_error": str(exc),
            "checks": {"latency_ms": latency_ms, "https": normalized_url.startswith("https://")},
            "leaks": [
                f"Could not reach site cleanly ({exc.__class__.__name__}) — mobile customers may bounce.",
                "Missed calls while your crew is on a job need an instant <60s text-back.",
                "Add a 24/7 SMS quote widget and tap-to-call button above the fold.",
            ],
            "wins": [],
        }

    analysis = analyze_html(final_url, html_text, latency_ms)
    return {
        "business_name": clean_name,
        "trade": clean_trade,
        "website_url": final_url,
        "missed_calls_per_week": float(missed_calls_per_week),
        "avg_job_value": float(avg_job_value),
        **leak_math,
        "score": analysis["score"],
        "scan_mode": "live",
        "fetch_error": "",
        "checks": analysis["checks"],
        "leaks": analysis["leaks"],
        "wins": analysis["wins"],
    }
