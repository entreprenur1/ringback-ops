(() => {
  const auditForm = document.getElementById("auditForm");
  const leadForm = document.getElementById("leadForm");
  const pilotReserveForm = document.getElementById("pilotReserveForm");
  const scanBtn = document.getElementById("scanBtn");
  const auditError = document.getElementById("auditError");
  const auditResults = document.getElementById("auditResults");
  const scanModeBadge = document.getElementById("scanModeBadge");
  const resMonthly = document.getElementById("resMonthly");
  const resYearly = document.getElementById("resYearly");
  const resScore = document.getElementById("resScore");
  const resLeaks = document.getElementById("resLeaks");
  const leadStatus = document.getElementById("leadStatus");
  const pilotReserveStatus = document.getElementById("pilotReserveStatus");

  const missedCallsInput = document.getElementById("missedCalls");
  const missedCallsVal = document.getElementById("missedCallsVal");
  const avgJobInput = document.getElementById("avgJob");
  const liveBannerAmt = document.getElementById("liveBannerAmt");

  // Interactive Phone Demo Elements
  const tradeTabs = document.querySelectorAll(".tab-btn");
  const playDemoBtn = document.getElementById("playDemoBtn");
  const demoHeaderBiz = document.getElementById("demoHeaderBiz");
  const phoneThread = document.getElementById("phoneThread");

  const TRADE_DEMOS = {
    HVAC: {
      biz: "Summit Air & Heat",
      defaultJob: 850,
      steps: [
        { type: "event", text: "2:15 PM • Incoming Call Missed (Tech on roof)", ok: false },
        {
          type: "out",
          text: "Hey! This is Summit Air & Heat — sorry we missed your call just now. How can we help with your AC or heating today?",
          meta: "Sent automatically in 14 seconds",
        },
        {
          type: "in",
          text: "AC is blowing warm air in Phoenix. Can someone check it tomorrow morning?",
          meta: "Homeowner • 2:16 PM",
        },
        {
          type: "out",
          text: "Got you covered! We have an 8:30 AM or 11:00 AM estimate window open tomorrow. Which works better, and what's your street address?",
          meta: "Instant reply • 2:16 PM",
        },
        { type: "event", text: "Estimate Booked • Text alert sent to your cell", ok: true },
      ],
    },
    Plumbing: {
      biz: "Dallas Flow Plumbing",
      defaultJob: 750,
      steps: [
        { type: "event", text: "7:40 PM • After-Hours Call Missed", ok: false },
        {
          type: "out",
          text: "Hi! Dallas Flow Plumbing here — sorry we missed your call. Is this a leak/drain backup or a water heater quote?",
          meta: "Sent automatically in 12 seconds",
        },
        {
          type: "in",
          text: "Water heater is leaking in the garage. Need a replacement quote ASAP.",
          meta: "Homeowner • 7:41 PM",
        },
        {
          type: "out",
          text: "We can send a tech out first thing tomorrow at 8:00 AM. Reply with your address and we'll lock that slot in for you.",
          meta: "Instant reply • 7:41 PM",
        },
        { type: "event", text: "High-Ticket Water Heater Job Saved", ok: true },
      ],
    },
    Roofing: {
      biz: "Tampa Bay Roofing",
      defaultJob: 4200,
      steps: [
        { type: "event", text: "11:20 AM • Call Missed (Owner on ladder)", ok: false },
        {
          type: "out",
          text: "Hey! Tampa Bay Roofing here — sorry we missed your call on a roof right now. Are you looking for a leak repair or full roof quote?",
          meta: "Sent automatically in 15 seconds",
        },
        {
          type: "in",
          text: "Missing shingles after last night's wind. Need a free inspection.",
          meta: "Homeowner • 11:21 AM",
        },
        {
          type: "out",
          text: "Happy to check it out free. Do you prefer tomorrow afternoon at 2:00 PM or Thursday morning? Drop your address and we'll confirm.",
          meta: "Instant reply • 11:21 AM",
        },
        { type: "event", text: "$4,200+ Roof Inspection Locked In", ok: true },
      ],
    },
  };

  let lastAudit = null;
  let activeDemoTrade = "HVAC";
  let demoTimers = [];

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

  function updateLiveCalculatorBanner() {
    const calls = Number(missedCallsInput.value || 6);
    const job = Number(avgJobInput.value || 850);
    missedCallsVal.textContent = String(calls);
    const monthly = Math.round(calls * 4.33 * 0.3 * job);
    liveBannerAmt.textContent = `${formatMoney(monthly)}/mo`;
  }

  missedCallsInput.addEventListener("input", updateLiveCalculatorBanner);
  avgJobInput.addEventListener("input", updateLiveCalculatorBanner);
  updateLiveCalculatorBanner();

  function renderPhoneStep(step) {
    if (step.type === "event") {
      const div = document.createElement("div");
      div.className = `sms-event${step.ok ? " ok" : ""}`;
      div.textContent = step.text;
      phoneThread.appendChild(div);
      return;
    }
    const div = document.createElement("div");
    div.className = `bubble ${step.type}`;
    div.innerHTML = `${escapeHtml(step.text)}<small>${escapeHtml(step.meta)}</small>`;
    phoneThread.appendChild(div);
  }

  function renderFullDemo(tradeKey, animated = false) {
    demoTimers.forEach((t) => clearTimeout(t));
    demoTimers = [];
    const cfg = TRADE_DEMOS[tradeKey] || TRADE_DEMOS.HVAC;
    demoHeaderBiz.textContent = cfg.biz;
    phoneThread.innerHTML = "";

    if (!animated) {
      cfg.steps.forEach((s) => renderPhoneStep(s));
      return;
    }

    cfg.steps.forEach((s, idx) => {
      const timer = setTimeout(() => {
        renderPhoneStep(s);
      }, idx * 550);
      demoTimers.push(timer);
    });
  }

  tradeTabs.forEach((btn) => {
    btn.addEventListener("click", () => {
      tradeTabs.forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activeDemoTrade = btn.dataset.trade || "HVAC";
      renderFullDemo(activeDemoTrade, true);
    });
  });

  playDemoBtn.addEventListener("click", () => {
    renderFullDemo(activeDemoTrade, true);
  });

  function localFallbackAudit(payload) {
    const missedMonth = payload.missed_calls_per_week * 4.33;
    const recoverable = missedMonth * 0.3;
    const monthlyLeak = Math.round(recoverable * payload.avg_job_value);
    const yearlyLeak = monthlyLeak * 12;
    const hasSite = Boolean(payload.website_url.trim());
    const leaks = [
      "Missed calls while on a job need an automatic <60s SMS reply.",
      hasSite
        ? `Browser scan: check ${payload.website_url} for tap-to-call and 24/7 SMS quote widget.`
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
<div class="box"><h2>14-Day Risk-Free Pilot</h2><p>We install &lt;60s missed-call text-back + 50-lead old-quote revival. If we don't book 3+ qualified estimates in 14 days, you pay $0.</p></div>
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
      scanModeBadge.textContent = "Leak Scan Ready";
      scanModeBadge.classList.remove("live");
    }

    resLeaks.innerHTML = "";
    (audit.leaks || []).forEach((item) => {
      const li = document.createElement("li");
      li.textContent = item;
      resLeaks.appendChild(li);
    });

    // Pre-fill pilot reservation form downstream
    const pBiz = document.getElementById("pReserveBiz");
    if (pBiz && !pBiz.value) pBiz.value = audit.business_name;

    auditResults.classList.remove("hidden");
  }

  async function submitLeadPayload(leadPayload, targetEl, includeProposalLink = true) {
    try {
      const resp = await fetch("/api/lead", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(leadPayload),
      });
      if (resp.ok) {
        const data = await resp.json();
        targetEl.className = "notice-ok";
        targetEl.innerHTML = includeProposalLink
          ? `Your 1-page plan is unlocked! <a href="${data.proposal_url}" target="_blank" rel="noopener"><strong>Open Your Custom Fix Plan &rarr;</strong></a> &bull; <a href="#reserve-pilot"><strong>Claim your $0 Pilot Slot below</strong></a>`
          : `Slot reserved! Your custom pilot checklist is ready: <a href="${data.proposal_url}" target="_blank" rel="noopener"><strong>View Your Pilot Plan &rarr;</strong></a>`;
        targetEl.classList.remove("hidden");
        return;
      }
    } catch (_err) {
      // Static fallback below
    }

    const stored = JSON.parse(localStorage.getItem("ringback_leads") || "[]");
    stored.unshift({
      ...leadPayload,
      id: Date.now(),
      stage: leadPayload.status === "pilot_reserved" ? "pilot" : "inbound_lead",
      created_at: new Date().toISOString(),
    });
    localStorage.setItem("ringback_leads", JSON.stringify(stored));

    const htmlDoc = buildDownloadableProposalHtml(leadPayload);
    const blob = new Blob([htmlDoc], { type: "text/html" });
    const url = URL.createObjectURL(blob);

    targetEl.className = "notice-ok";
    targetEl.innerHTML = includeProposalLink
      ? `Plan unlocked! <a href="${url}" download="RingBack-Fix-Plan.html"><strong>Download Your Custom Fix Plan</strong></a> &bull; <a href="#reserve-pilot"><strong>Lock in your $0 Pilot below</strong></a>`
      : `Pilot slot reserved! <a href="${url}" download="RingBack-Pilot-Plan.html"><strong>Download Your Custom 14-Day Pilot Plan</strong></a>`;
    targetEl.classList.remove("hidden");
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
      missed_calls_per_week: Number(missedCallsInput.value || 6),
      avg_job_value: Number(avgJobInput.value || 850),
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
      renderAudit(localFallbackAudit(payload));
    } finally {
      scanBtn.disabled = false;
      scanBtn.textContent = "Reveal My Exact Leaks →";
    }
  });

  leadForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!lastAudit) return;

    const ownerName = document.getElementById("ownerName").value.trim();
    const ownerEmail = document.getElementById("ownerEmail").value.trim();
    const ownerPhone = document.getElementById("ownerPhone").value.trim();

    document.getElementById("pReserveOwner").value = ownerName;
    document.getElementById("pReserveEmail").value = ownerEmail;
    document.getElementById("pReservePhone").value = ownerPhone;

    await submitLeadPayload(
      {
        audit_id: lastAudit.audit_id || null,
        business_name: lastAudit.business_name,
        owner_name: ownerName,
        email: ownerEmail,
        phone: ownerPhone,
        trade: lastAudit.trade,
        website_url: lastAudit.website_url,
        monthly_leak: lastAudit.monthly_leak,
        yearly_leak: lastAudit.yearly_leak,
        avg_job_value: lastAudit.avg_job_value,
        score: lastAudit.score,
        leaks: lastAudit.leaks,
      },
      leadStatus,
      true
    );
  });

  pilotReserveForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const biz = document.getElementById("pReserveBiz").value.trim();
    const owner = document.getElementById("pReserveOwner").value.trim();
    const email = document.getElementById("pReserveEmail").value.trim();
    const phone = document.getElementById("pReservePhone").value.trim();

    const baseAudit = lastAudit || localFallbackAudit({
      business_name: biz,
      trade: document.getElementById("trade").value || "HVAC",
      website_url: "",
      missed_calls_per_week: Number(missedCallsInput.value || 6),
      avg_job_value: Number(avgJobInput.value || 850),
    });

    await submitLeadPayload(
      {
        audit_id: baseAudit.audit_id || null,
        business_name: biz,
        owner_name: owner,
        email,
        phone,
        trade: baseAudit.trade,
        website_url: baseAudit.website_url,
        monthly_leak: baseAudit.monthly_leak,
        yearly_leak: baseAudit.yearly_leak,
        avg_job_value: baseAudit.avg_job_value,
        score: baseAudit.score,
        leaks: baseAudit.leaks,
        status: "pilot_reserved",
        notes: "Reserved 14-Day $0 Pilot Slot from funnel CTA",
      },
      pilotReserveStatus,
      false
    );
  });
})();
