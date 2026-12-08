"""Multi-Source Lead Hunter & 10-Signal Ratchet Enricher for RingBack Ops.

Ported and upgraded from Apex Enterprise (`ratchet_engine.py`, `lead_enricher.py`,
`keyword_recon.py`). Never locked to a single channel: cascades across:
  1. Google Maps Local Pack (system Chrome via Playwright)
  2. DuckDuckGo Organic (system Chrome + Lite HTTP fallback)
  3. Bing US Organic (system Chrome + HTTP base64 fallback)
  4. Photon OpenStreetMap POI search + Google Suggest intent expansion
  5. Direct Website 360 DOM Intelligence Extractor + 10-Signal Ratchet Gate
"""

from __future__ import annotations

import base64
import html
import json
import os
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from backend.auditor import analyze_html, compute_revenue_leak
from backend.db import DEFAULT_DB_PATH, save_audit, upsert_prospect
from backend.proposal_gen import PROPOSALS_DIR, generate_cold_email, save_proposal_file

CHROME_CANDIDATES = (
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
)

AGGREGATOR_DOMAINS = {
    "yelp.com",
    "angi.com",
    "angieslist.com",
    "homeadvisor.com",
    "thumbtack.com",
    "bbb.org",
    "yellowpages.com",
    "mapquest.com",
    "facebook.com",
    "instagram.com",
    "linkedin.com",
    "youtube.com",
    "wikipedia.org",
    "britannica.com",
    "indeed.com",
    "glassdoor.com",
    "nextdoor.com",
    "houzz.com",
    "porch.com",
    "bark.com",
    "expertise.com",
    "threebestrated.com",
    "chamberofcommerce.com",
    "manta.com",
    "birdeye.com",
    "reddit.com",
    "tiktok.com",
    "x.com",
    "twitter.com",
    "google.com",
    "bing.com",
    "duckduckgo.com",
    "microsoft.com",
    "apple.com",
    "buildzoom.com",
    "superpages.com",
    "citysearch.com",
    "carrier.com",
    "trane.com",
    "lennox.com",
    "rheem.com",
    "homedepot.com",
    "lowes.com",
    "forbes.com",
    "bobvila.com",
    "thisoldhouse.com",
    "consumeraffairs.com",
    "serviceatlas.org",
    "allbiz.com",
    "airbnb.com",
    "tripadvisor.com",
    "visitflorida.com",
    "hvac.com",
    "inspectandtest.net",
    "blogspot.com",
    "wordpress.com",
    "wix.com",
}

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def _find_browser_exe() -> str | None:
    """Return path to installed Chromium-based browser if available."""
    for path in CHROME_CANDIDATES:
        if os.path.exists(path):
            return path
    return None


def _http_get(url: str, timeout: float = 8.0, max_bytes: int = 450_000) -> str:
    """Fetch URL content safely with stdlib urllib."""
    req = urllib.request.Request(url, headers=HEADERS)
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        raw = resp.read(max_bytes)
        charset = resp.headers.get_content_charset() or "utf-8"
        return raw.decode(charset, errors="replace")


def _extract_domain(url: str) -> str:
    """Return normalized root domain without www."""
    try:
        netloc = urllib.parse.urlparse(url).netloc.lower()
    except Exception:
        return ""
    if ":" in netloc:
        netloc = netloc.split(":", 1)[0]
    if netloc.startswith("www."):
        netloc = netloc[4:]
    return netloc


def _is_direct_business_url(url: str) -> bool:
    """Reject directories, articles, and social giants so only contractor sites remain."""
    if not url or not url.startswith(("http://", "https://")):
        return False
    dom = _extract_domain(url)
    if not dom or "." not in dom:
        return False
    for agg in AGGREGATOR_DOMAINS:
        if dom == agg or dom.endswith("." + agg):
            return False
    path = urllib.parse.urlparse(url).path.lower()
    if any(bad in path for bad in ("/what-is-", "/guides/", "/articles/", "/wiki/", "/blog/what-")):
        return False
    return True


def _clean_title_to_name(raw_title: str, fallback_url: str) -> str:
    """Strip HTML tags and SEO suffixes to get a clean business name."""
    title = html.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
    name = re.split(r"\s*[\|\-\–\—:]\s*", title)[0].strip()
    if len(name) < 3 or name.lower().startswith(("what is ", "how to ", "top 10 ", "best ")):
        dom = _extract_domain(fallback_url)
        name = dom.split(".")[0].replace("-", " ").title() if dom else ""
    return name[:80]


def fetch_google_suggest_queries(seed: str) -> list[str]:
    """Pull live commercial intent variations from Google Suggest (`keyword_recon`)."""
    url = f"https://suggestqueries.google.com/complete/search?client=chrome&q={urllib.parse.quote(seed)}"
    try:
        data = json.loads(_http_get(url, timeout=5.0))
        if isinstance(data, list) and len(data) > 1 and isinstance(data[1], list):
            return [str(q) for q in data[1][:6] if isinstance(q, str)]
    except Exception:
        pass
    return [seed]


def hunt_browser_multi_source(trade: str, city: str, limit: int = 12) -> list[dict[str, Any]]:
    """Run Google Maps + DuckDuckGo + Bing in a single system-Chrome session."""
    leads: list[dict[str, Any]] = []
    exe = _find_browser_exe()
    if not exe:
        return leads
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return leads

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=exe, headless=True)
            context = browser.new_context(
                locale="en-US",
                user_agent=HEADERS["User-Agent"],
                viewport={"width": 1280, "height": 900},
            )
            page = context.new_page()

            # 1. Google Maps Local Pack
            try:
                q_maps = urllib.parse.quote(f"{trade} contractor {city}")
                page.goto(
                    f"https://www.google.com/maps/search/{q_maps}?hl=en",
                    wait_until="domcontentloaded",
                    timeout=20000,
                )
                page.wait_for_timeout(3200)
                # Scroll results feed once to load more cards
                feed = page.locator("div[role='feed']")
                if feed.count() > 0:
                    feed.evaluate("el => el.scrollBy(0, 1200)")
                    page.wait_for_timeout(1200)
                cards = page.eval_on_selector_all(
                    "div[role='article']",
                    """(els) => els.slice(0, 16).map(el => {
                        const titleEl = el.querySelector("a.hfpxzc");
                        const siteEl = el.querySelector("a[data-value='Website']");
                        const text = el.innerText || "";
                        const phoneMatch = text.match(/\\(?\\d{3}\\)?[-.\\s]\\d{3}[-.\\s]\\d{4}/);
                        const ratingMatch = text.match(/(\\d\\.\\d)\\((\\d[\\d,]*)\\)/);
                        return {
                            name: titleEl ? (titleEl.getAttribute("aria-label") || "").trim() : "",
                            website: siteEl ? (siteEl.href || "") : "",
                            phone: phoneMatch ? phoneMatch[0] : "",
                            rating: ratingMatch ? ratingMatch[1] : "",
                            reviews: ratingMatch ? ratingMatch[2] : ""
                        };
                    })""",
                )
                for c in cards:
                    if not c.get("name"):
                        continue
                    site = c.get("website") or ""
                    if site and not _is_direct_business_url(site):
                        site = ""
                    leads.append(
                        {
                            "business_name": c["name"][:80],
                            "website_url": site,
                            "phone": c.get("phone") or "",
                            "email": "",
                            "city": city,
                            "trade": trade,
                            "rating": c.get("rating") or "",
                            "reviews": c.get("reviews") or "",
                            "source": "Google Maps",
                            "trusted_listing": True,
                        }
                    )
            except Exception:
                pass

            # 2. DuckDuckGo Organic via Chrome DOM
            try:
                q_ddg = urllib.parse.quote(f"{trade} repair {city}")
                page.goto(
                    f"https://duckduckgo.com/?q={q_ddg}&kl=us-en",
                    wait_until="domcontentloaded",
                    timeout=18000,
                )
                page.wait_for_timeout(2500)
                ddg_items = page.eval_on_selector_all(
                    "a[data-testid='result-title-a']",
                    """(els) => els.slice(0, 12).map(el => ({
                        title: (el.innerText || "").trim(),
                        href: el.href || ""
                    }))""",
                )
                for item in ddg_items:
                    href = item.get("href") or ""
                    if not _is_direct_business_url(href):
                        continue
                    biz = _clean_title_to_name(item.get("title") or "", href)
                    if not biz:
                        continue
                    leads.append(
                        {
                            "business_name": biz,
                            "website_url": href,
                            "phone": "",
                            "email": "",
                            "city": city,
                            "trade": trade,
                            "source": "DuckDuckGo",
                            "trusted_listing": False,
                        }
                    )
            except Exception:
                pass

            # 3. Bing US Organic via Chrome DOM
            try:
                q_bing = urllib.parse.quote(f'"{city.split(",")[0].strip()}" {trade} contractor repair')
                page.goto(
                    f"https://www.bing.com/search?q={q_bing}&cc=US&setlang=en-US",
                    wait_until="domcontentloaded",
                    timeout=18000,
                )
                page.wait_for_timeout(2200)
                bing_items = page.eval_on_selector_all(
                    "li.b_algo h2 a",
                    """(els) => els.slice(0, 12).map(el => ({
                        title: (el.innerText || "").trim(),
                        href: el.href || ""
                    }))""",
                )
                for item in bing_items:
                    href = _decode_bing_href(item.get("href") or "")
                    if not _is_direct_business_url(href):
                        continue
                    biz = _clean_title_to_name(item.get("title") or "", href)
                    if not biz:
                        continue
                    leads.append(
                        {
                            "business_name": biz,
                            "website_url": href,
                            "phone": "",
                            "email": "",
                            "city": city,
                            "trade": trade,
                            "source": "Bing US",
                            "trusted_listing": False,
                        }
                    )
            except Exception:
                pass

            browser.close()
    except Exception:
        pass

    return leads[: limit * 3]


def _decode_bing_href(href: str) -> str:
    """Decode Bing ck/a u=a1... base64 redirect URLs back into direct HTTPS URLs."""
    if "bing.com/ck/a" not in href:
        return href
    parsed = urllib.parse.urlparse(html.unescape(href))
    u_val = urllib.parse.parse_qs(parsed.query).get("u", [""])[0]
    if u_val.startswith("a1"):
        b64 = u_val[2:]
        b64 += "=" * ((4 - len(b64) % 4) % 4)
        try:
            return base64.urlsafe_b64decode(b64).decode("utf-8", errors="ignore")
        except Exception:
            return ""
    return href


def hunt_photon_osm(trade: str, city: str, limit: int = 8) -> list[dict[str, Any]]:
    """Source 4: Query OpenStreetMap POIs via Photon API."""
    leads: list[dict[str, Any]] = []
    try:
        city_short = city.split(",")[0].strip()
        q = f"{trade} {city_short}"
        ph_url = "https://photon.komoot.io/api/?limit=12&q=" + urllib.parse.quote(q)
        data = json.loads(_http_get(ph_url, timeout=8.0))
        for feat in data.get("features", []):
            props = feat.get("properties") or {}
            name = (props.get("name") or "").strip()
            if not name or len(name) < 3:
                continue
            if any(skip in name.lower() for skip in ("supply", "united rentals", "cooling tower", "home depot")):
                continue
            leads.append(
                {
                    "business_name": name[:80],
                    "website_url": "",
                    "phone": "",
                    "email": "",
                    "city": props.get("city") or city,
                    "trade": trade,
                    "source": "OpenStreetMap Photon",
                    "trusted_listing": True,
                }
            )
            if len(leads) >= limit:
                break
    except Exception:
        pass
    return leads


def _extract_valid_emails(raw_html: str) -> list[str]:
    """Extract real contact emails while rejecting JS package strings like react@18.3.1."""
    emails: list[str] = []
    pattern = r"\b([a-zA-Z][a-zA-Z0-9_.+-]{1,40}@[a-zA-Z0-9-]+\.[a-zA-Z]{2,10})\b"
    for em in re.findall(pattern, raw_html):
        em_low = em.lower()
        if em_low.endswith((".png", ".jpg", ".jpeg", ".svg", ".webp", ".gif", ".css", ".js", ".woff")):
            continue
        if any(bad in em_low for bad in ("sentry", "wixpress", "example.", "domain.com", "email.com", "yourdomain")):
            continue
        if em_low not in emails:
            emails.append(em_low)
    return emails[:3]


def _is_relevant_contractor_site(raw_html: str, trade: str, city: str, phones: list[str]) -> bool:
    """Reject irrelevant non-contractor pages."""
    low = raw_html.lower()
    city_word = city.split(",")[0].strip().lower()
    trade_words = {
        "hvac": ("hvac", "heating", "cooling", "air conditioning", "furnace", "ac repair"),
        "plumbing": ("plumb", "drain", "water heater", "sewer", "pipe", "leak"),
        "roofing": ("roof", "shingle", "gutter", "siding", "storm damage"),
        "electrical": ("electric", "wiring", "panel", "breaker", "lighting"),
    }.get(trade.lower(), (trade.lower(),))

    has_trade = any(w in low for w in trade_words)
    has_city = city_word in low if len(city_word) >= 3 else True
    return has_trade and (has_city or len(phones) > 0)


def enrich_lead_360(
    candidate: dict[str, Any],
    missed_calls_per_week: float = 6.0,
    avg_job_value: float = 850.0,
) -> dict[str, Any] | None:
    """Deep-crawl website (`lead_enricher` + `auditor` + 10-signal Ratchet score)."""
    t0 = time.perf_counter()
    site = (candidate.get("website_url") or "").strip()
    biz_name = (candidate.get("business_name") or "").strip()
    trade = (candidate.get("trade") or "HVAC").strip()
    city = (candidate.get("city") or "").strip()
    trusted = bool(candidate.get("trusted_listing", False))

    phones = [candidate["phone"]] if candidate.get("phone") else []
    emails = [candidate["email"]] if candidate.get("email") else []
    socials: dict[str, str] = {}
    services: list[str] = []
    page_title = ""
    meta_desc = ""
    raw_html = ""
    scrape_status = "NO_URL"
    latency_ms = 0

    if site:
        if not site.startswith(("http://", "https://")):
            site = "https://" + site
        try:
            start = time.perf_counter()
            raw_html = _http_get(site, timeout=7.5, max_bytes=524_288)
            latency_ms = int((time.perf_counter() - start) * 1000)
            scrape_status = "SUCCESS"

            for p in re.findall(r"\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}", raw_html):
                digits = re.sub(r"\D", "", p)
                if len(digits) == 10 and not digits.startswith(("000", "111", "555")):
                    fmt = f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
                    if fmt not in phones:
                        phones.append(fmt)

            if not _is_relevant_contractor_site(raw_html, trade, city, phones):
                return None

            t_m = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.I | re.S)
            if t_m:
                page_title = html.unescape(re.sub(r"\s+", " ", t_m.group(1))).strip()[:120]

            d_m = re.search(
                r'<meta[^>]*name=["\']description["\'][^>]*content=["\'](.*?)["\']',
                raw_html,
                re.I | re.S,
            )
            if d_m:
                meta_desc = html.unescape(re.sub(r"\s+", " ", d_m.group(1))).strip()[:200]

            for h2 in re.findall(r"<h2[^>]*>(.*?)</h2>", raw_html, re.I | re.S):
                txt = html.unescape(re.sub(r"<[^>]+>", "", h2)).strip()
                if 4 < len(txt) < 55 and not any(
                    bad in txt.lower() for bad in ("cookie", "privacy", "menu", "copyright")
                ):
                    if txt not in services:
                        services.append(txt)
            services = services[:5]

            for em in _extract_valid_emails(raw_html):
                if em not in emails:
                    emails.append(em)

            for label, pat in (
                ("facebook", r'href=["\'](https?://(?:www\.)?facebook\.com/[^"\']+)["\']'),
                ("instagram", r'href=["\'](https?://(?:www\.)?instagram\.com/[^"\']+)["\']'),
                ("linkedin", r'href=["\'](https?://(?:www\.)?linkedin\.com/[^"\']+)["\']'),
            ):
                m = re.search(pat, raw_html, re.I)
                if m:
                    socials[label] = m.group(1)
        except Exception:
            scrape_status = "UNREACHABLE"
            if not trusted:
                return None

    # Do not keep generic web links that yielded neither contact info nor live crawl
    if not trusted and scrape_status != "SUCCESS":
        return None

    leak_math = compute_revenue_leak(missed_calls_per_week, avg_job_value)
    if scrape_status == "SUCCESS":
        audit = analyze_html(site, raw_html, latency_ms)
        low = raw_html.lower()
        has_meta_pixel = "fbq(" in low or "connect.facebook.net" in low
        has_ga = "googletagmanager.com" in low or "gtag(" in low
        leaks = list(audit["leaks"])
        if has_meta_pixel and not audit["checks"].get("instant_booking_or_chat"):
            leaks.insert(0, "Paying for ads (Meta Pixel active) with no 24/7 instant chat catch.")
        checks = {**audit["checks"], "has_meta_pixel": has_meta_pixel, "has_ga": has_ga}
        lead_catch_score = audit["score"]
    else:
        leaks = [
            "No live website booking or instant after-hours SMS catch detected.",
            "Missed calls while on a job go straight to voicemail.",
        ]
        checks = {"latency_ms": latency_ms}
        lead_catch_score = 40

    ratchet_score = 0.0
    if phones:
        ratchet_score += 20.0
    if emails:
        ratchet_score += 20.0
    if page_title:
        ratchet_score += 10.0
    if meta_desc:
        ratchet_score += 10.0
    if services:
        ratchet_score += 15.0
    if socials:
        ratchet_score += 10.0
    if leaks:
        ratchet_score += 15.0

    elapsed = round(time.perf_counter() - t0, 2)
    return {
        "business_name": biz_name,
        "owner_name": "",
        "trade": trade,
        "city": city,
        "website_url": site,
        "phone": phones[0] if phones else "",
        "all_phones": phones[:4],
        "email": emails[0] if emails else "",
        "all_emails": emails[:3],
        "rating": candidate.get("rating", ""),
        "reviews": candidate.get("reviews", ""),
        "page_title": page_title,
        "meta_description": meta_desc,
        "services_identified": services,
        "social_profiles": socials,
        "source": candidate.get("source", "Multi-Source"),
        "scrape_status": scrape_status,
        "score": lead_catch_score,
        "ratchet_completeness": ratchet_score,
        "latency_sec": elapsed,
        "missed_calls_per_week": missed_calls_per_week,
        "avg_job_value": avg_job_value,
        **leak_math,
        "leaks": leaks[:5],
        "checks": checks,
        "scan_mode": "live" if scrape_status == "SUCCESS" else "unreachable",
    }


def hunt_leads(
    trade: str = "HVAC",
    city: str = "Phoenix, AZ",
    max_leads: int = 12,
    save_to_crm: bool = True,
    use_browser: bool = True,
    db_path: Path | str = DEFAULT_DB_PATH,
    proposals_dir: Path | str = PROPOSALS_DIR,
) -> dict[str, Any]:
    """Run all discovery sources, deduplicate, enrich 360, and save verified leads to CRM."""
    t_start = time.perf_counter()
    city_short = city.split(",")[0].strip()
    suggest_queries = fetch_google_suggest_queries(f"{trade} repair {city_short}")

    raw_candidates: list[dict[str, Any]] = []
    source_counts: dict[str, int] = {}

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(hunt_photon_osm, trade, city, max(5, max_leads // 2))]
        if use_browser:
            futs.append(pool.submit(hunt_browser_multi_source, trade, city, max_leads))
        for fut in as_completed(futs):
            try:
                for item in fut.result():
                    src = item.get("source", "Web")
                    source_counts[src] = source_counts.get(src, 0) + 1
                    raw_candidates.append(item)
            except Exception:
                continue

    # Deduplicate by root domain or normalized business name; prefer entries with websites/phones
    merged: dict[str, dict[str, Any]] = {}
    for c in raw_candidates:
        dom = _extract_domain(c.get("website_url", ""))
        name_key = re.sub(r"[^a-z0-9]+", "", c["business_name"].lower())
        key = dom or name_key
        if not key:
            continue
        if key not in merged:
            merged[key] = c
        else:
            if c.get("phone") and not merged[key].get("phone"):
                merged[key]["phone"] = c["phone"]
            if c.get("website_url") and not merged[key].get("website_url"):
                merged[key]["website_url"] = c["website_url"]

    unique_candidates = list(merged.values())[: max_leads * 2]

    enriched: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        fut_map = {pool.submit(enrich_lead_360, cand): cand for cand in unique_candidates}
        for fut in as_completed(fut_map):
            try:
                res = fut.result()
                if res is not None:
                    enriched.append(res)
            except Exception:
                continue

    enriched.sort(
        key=lambda x: (
            1 if (x["phone"] and x["website_url"]) else 0,
            1 if (x["phone"] or x["email"]) else 0,
            x["ratchet_completeness"],
            -x["score"],
        ),
        reverse=True,
    )
    enriched = enriched[:max_leads]

    if save_to_crm:
        for item in enriched:
            save_audit(item, db_path)
            first_leak = item["leaks"][0] if item["leaks"] else "after-hours callers get voicemail"
            rating_note = f" | Rating: {item['rating']} ({item['reviews']})" if item.get("rating") else ""
            pid = upsert_prospect(
                {
                    "business_name": item["business_name"],
                    "owner_name": item.get("owner_name", ""),
                    "trade": item["trade"],
                    "city": item["city"],
                    "website_url": item["website_url"],
                    "email": item["email"],
                    "phone": item["phone"],
                    "stage": "new",
                    "score": item["score"],
                    "monthly_leak": item["monthly_leak"],
                    "audit_summary": first_leak,
                    "notes": (
                        f"Source: {item['source']} | Ratchet: {item['ratchet_completeness']}%{rating_note} | "
                        f"Services: {', '.join(item['services_identified'][:3]) or 'N/A'}"
                    ),
                },
                db_path,
            )
            item["prospect_id"] = pid
            prop_path, _ = save_proposal_file({**item, "id": pid}, proposals_dir)
            item["proposal_url"] = f"/proposals/{prop_path.name}"
            upsert_prospect({"id": pid, "proposal_file": item["proposal_url"]}, db_path)
            item["cold_email"] = generate_cold_email(
                {
                    "business_name": item["business_name"],
                    "owner_name": "there",
                    "trade": item["trade"],
                    "city": item["city"],
                    "monthly_leak": item["monthly_leak"],
                    "audit_summary": first_leak,
                }
            )

    return {
        "trade": trade,
        "city": city,
        "suggest_queries": suggest_queries,
        "source_counts": source_counts,
        "total_discovered": len(raw_candidates),
        "unique_enriched": len(enriched),
        "elapsed_sec": round(time.perf_counter() - t_start, 2),
        "leads": enriched,
    }


if __name__ == "__main__":
    import sys

    t_arg = sys.argv[1] if len(sys.argv) > 1 else "HVAC"
    c_arg = sys.argv[2] if len(sys.argv) > 2 else "Phoenix, AZ"
    limit_arg = int(sys.argv[3]) if len(sys.argv) > 3 else 10
    res = hunt_leads(trade=t_arg, city=c_arg, max_leads=limit_arg, save_to_crm=True)
    out_file = Path(__file__).resolve().parent.parent / "data" / "hunted_leads.json"
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(
        f"Hunted {res['unique_enriched']} verified {t_arg} leads in {c_arg} "
        f"in {res['elapsed_sec']}s (sources: {res['source_counts']})."
    )
