(() => {
  const auditForm = document.getElementById("auditForm");
  const leadForm = document.getElementById("leadForm");
  const scanBtn = document.getElementById("scanBtn");
  const auditError = document.getElementById("auditError");
  const auditResults = document.getElementById("auditResults");
  const scanModeBadge = document.getElementById("scanModeBadge");
  const resMonthly = document.getElementById("resMonthly");
  const resYearly = document.getElementById("resYearly");
  const resScore = document.getElementById("resScore");
  const resLeaks = document.getElementById("resLeaks");
  const leadStatus = document.getElementById("leadStatus");

  let lastAudit = null;

  function formatMoney(n) {
    return "$" + Math.round(Number(n) || 0).toLocaleString("en-US");
  }

  function escapeHtml(str) {
    return String(str || "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function localFallbackAudit(payload) {
    const missedMonth = payload.missed_calls_per_week * 4.33;
    const recoverable = missedMonth * 0.3;
    const monthlyLeak = Math.round(recoverable * payload.avg_job_value);
    const yearlyLeak = monthlyLeak * 12;
    const hasSite = Boolean(payload.website_url.trim());
    const leaks = [
      "Missed calls while on a job need an automatic <60s SMS reply.",
      hasSite
        ? `Static host mode: run local server for live HTML inspection of ${payload.website_url}.`
        : "No website URL entered — relying only on phone and Google Business Profile.",
      "Unclosed estimates from the last 90 days need a 2-step SMS check-in.",
    ];
    return {
      business_name: payload.business_name,
      trade: payload.trade,
      website_url: payload.website_url,
      missed_calls_per_week: payload.missed_calls_per_week,
      avg_job_value: payload.avg_job_value,
      monthly_leak: monthlyLeak,
      yearly_leak: yearlyLeak,
      score: hasSite ? 55 : 40,
      scan_mode: "browser_calculator",
      leaks,
    };
  }

  function buildDownloadableProposalHtml(data) {
    const biz = escapeHtml(data.business_name);
    const owner = escapeHtml(data.owner_name || "Owner");
    const trade = escapeHtml(data.trade);
    const site = escapeHtml(data.website_url || "Not provided");
    const leaksHtml = (data.leaks || []).map((l) => `<li>${escapeHtml(l)}</li>`).join("");
    return `<!DOCTYPE html><html><head><meta charset="UTF-8"><title>14-Day Rescue Plan - ${biz}</title>
<style>body{font-family:sans-serif;max-width:760px;margin:32px auto;padding:0 20px;color:#0f172a;line-height:1.6}
.hero{background:#0f172a;color:#fff;padding:28px;border-radius:12px}.box{border:1px solid #cbd5e1;border-radius:10px;padding:20px;margin:16px 0}
.alert{color:#dc2626;font-size:26px;font-weight:800}</style></head>
<body><div class="hero"><h1>${biz} — 14-Day Revenue Rescue Plan</h1><p>Prepared for ${owner} (${trade}) | Site: ${site}</p></div>
<div class="box"><div>Estimated Monthly Leak</div><div class="alert">${formatMoney(data.monthly_leak)}/mo (${formatMoney(data.yearly_leak)}/yr)</div>
<p>Lead-Catch Score: <strong>${data.score}/100</strong></p></div>
<div class="box"><h2>Top Leaks Found</h2><ul>${leaksHtml}</ul></div>
<div class="box"><h2>14-Day Risk-Free Pilot</h2><p>We install <60s missed-call text-back + 50-lead old-quote revival. If we don't book 3+ qualified estimates in 14 days, you pay $0.</p></div>
</body></html>`;
  }

  function renderAudit(audit) {
    lastAudit = audit;
    resMonthly.textContent = formatMoney(audit.monthly_leak);
    resYearly.textContent = formatMoney(audit.yearly_leak);
    resScore.textContent = `${audit.score}/100`;

    if (audit.scan_mode === "live") {
      scanModeBadge.textContent = "Live Website Scan Complete";
      scanModeBadge.classList.add("live");
    } else if (audit.scan_mode === "unreachable") {
      scanModeBadge.textContent = "Site Unreachable — Leak Math Ready";
      scanModeBadge.classList.remove("live");
    } else {
      scanModeBadge.textContent = "Leak Calculator Complete";
      scanModeBadge.classList.remove("live");
    }

    resLeaks.innerHTML = "";
    (audit.leaks || []).forEach((item) => {
      const li = document.createElement("li");
      li.textContent = item;
      resLeaks.appendChild(li);
    });

    auditResults.classList.remove("hidden");
  }

  auditForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    auditError.classList.add("hidden");
    leadStatus.classList.add("hidden");
    scanBtn.disabled = true;
    scanBtn.textContent = "Scanning...";

    const payload = {
      business_name: document.getElementById("bizName").value.trim(),
      trade: document.getElementById("trade").value,
      website_url: document.getElementById("websiteUrl").value.trim(),
      missed_calls_per_week: Number(document.getElementById("missedCalls").value || 6),
      avg_job_value: Number(document.getElementById("avgJob").value || 850),
    };

    try {
      const resp = await fetch("/api/audit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!resp.ok) {
        const errData = await resp.json().catch(() => ({}));
        if (resp.status === 404 || resp.status === 405) {
          renderAudit(localFallbackAudit(payload));
          return;
        }
        throw new Error(errData.error || "Scan failed.");
      }
      const data = await resp.json();
      renderAudit(data.audit);
    } catch (_err) {
      // Graceful fallback when running as static site (GitHub Pages / Netlify)
      renderAudit(localFallbackAudit(payload));
    } finally {
      scanBtn.disabled = false;
      scanBtn.textContent = "Scan My Business Free";
    }
  });

  leadForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!lastAudit) return;

    const leadPayload = {
      audit_id: lastAudit.audit_id || null,
      business_name: lastAudit.business_name,
      owner_name: document.getElementById("ownerName").value.trim(),
      email: document.getElementById("ownerEmail").value.trim(),
      phone: document.getElementById("ownerPhone").value.trim(),
      trade: lastAudit.trade,
      website_url: lastAudit.website_url,
      monthly_leak: lastAudit.monthly_leak,
      yearly_leak: lastAudit.yearly_leak,
      avg_job_value: lastAudit.avg_job_value,
      score: lastAudit.score,
      leaks: lastAudit.leaks,
    };

    try {
      const resp = await fetch("/api/lead", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(leadPayload),
      });
      if (resp.ok) {
        const data = await resp.json();
        leadStatus.className = "notice-ok";
        leadStatus.innerHTML = `Saved! Your custom 1-page plan is ready: <a href="${data.proposal_url}" target="_blank" rel="noopener"><strong>Open Your Custom Fix Plan &rarr;</strong></a>`;
        leadStatus.classList.remove("hidden");
        return;
      }
    } catch (_err) {
      // Static mode fallback below
    }

    // Static hosting fallback: store locally + offer instant downloadable HTML fix plan
    const stored = JSON.parse(localStorage.getItem("ringback_leads") || "[]");
    stored.unshift({ ...leadPayload, id: Date.now(), stage: "inbound_lead", created_at: new Date().toISOString() });
    localStorage.setItem("ringback_leads", JSON.stringify(stored));

    const htmlDoc = buildDownloadableProposalHtml(leadPayload);
    const blob = new Blob([htmlDoc], { type: "text/html" });
    const url = URL.createObjectURL(blob);

    leadStatus.className = "notice-ok";
    leadStatus.innerHTML = `Plan generated! <a href="${url}" download="RingBack-Fix-Plan.html"><strong>Download Your Custom 1-Page Fix Plan</strong></a>`;
    leadStatus.classList.remove("hidden");
  });
})();
