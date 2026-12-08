(() => {
  const STAGES = ["new", "inbound_lead", "emailed", "replied", "demo_sent", "pilot", "won", "lost"];
  const prospectForm = document.getElementById("prospectForm");
  const huntForm = document.getElementById("huntForm");
  const huntBtn = document.getElementById("huntBtn");
  const huntStatus = document.getElementById("huntStatus");
  const prospectRows = document.getElementById("prospectRows");
  const prospectCount = document.getElementById("prospectCount");
  const storageModeBadge = document.getElementById("storageModeBadge");
  const crmFormStatus = document.getElementById("crmFormStatus");
  const refreshBtn = document.getElementById("refreshBtn");
  const exportCsvLink = document.getElementById("exportCsvLink");
  const emailModal = document.getElementById("emailModal");
  const emailSubject = document.getElementById("emailSubject");
  const emailBody = document.getElementById("emailBody");
  const copyEmailBtn = document.getElementById("copyEmailBtn");

  let backendOnline = false;
  let currentProspects = [];

  function escapeHtml(str) {
    return String(str || "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function formatMoney(n) {
    return "$" + Math.round(Number(n) || 0).toLocaleString("en-US");
  }

  function buildColdEmailLocal(p) {
    const owner = (p.owner_name || "there").trim().split(/\s+/)[0];
    const city = p.city || "your area";
    const leak = Math.round(Number(p.monthly_leak) || 3800).toLocaleString("en-US");
    const hook = p.audit_summary
      ? `I looked up ${p.business_name} in ${city} and noticed ${p.audit_summary.replace(/\.$/, "")}.`
      : `I checked ${p.business_name}'s site in ${city} and noticed after-hours callers don't get an instant text-back.`;

    return {
      subject: `Quick question about missed calls at ${p.business_name}`,
      body: [
        `Hi ${owner}, ${hook}`,
        `Most ${p.trade || "HVAC"} owners we talk to lose 3-5 good jobs a month (~$${leak}/mo) when they can't pick up on a job site.`,
        "We install a 60-second missed-call text-back and old-quote revival engine — $0 upfront until it books 3 estimates in 14 days.",
        `Open to seeing a quick 5-minute video showing how this works for ${p.business_name}?`,
      ].join("\n"),
    };
  }

  async function loadProspects() {
    try {
      const resp = await fetch("/api/crm");
      if (!resp.ok) throw new Error("No backend");
      const data = await resp.json();
      backendOnline = true;
      storageModeBadge.textContent = "Local SQLite Mode (Live Server)";
      storageModeBadge.classList.add("live");
      currentProspects = data.prospects || [];
    } catch (_err) {
      backendOnline = false;
      storageModeBadge.textContent = "Browser Local Mode (Static Host)";
      storageModeBadge.classList.remove("live");
      currentProspects = JSON.parse(localStorage.getItem("ringback_leads") || "[]");
    }
    renderTable();
  }

  function renderTable() {
    prospectCount.textContent = String(currentProspects.length);
    if (!currentProspects.length) {
      prospectRows.innerHTML = '<tr><td colspan="5">No prospects yet. Use the Multi-Source Lead Hunter above or add one manually.</td></tr>';
      return;
    }

    prospectRows.innerHTML = "";
    currentProspects.forEach((p) => {
      const tr = document.createElement("tr");
      const stageOptions = STAGES.map(
        (s) => `<option value="${s}" ${p.stage === s ? "selected" : ""}>${s}</option>`
      ).join("");

      const proposalLink = p.proposal_file
        ? `<a class="btn btn-outline btn-sm" href="${escapeHtml(p.proposal_file)}" target="_blank" rel="noopener">Plan</a>`
        : "";
      const siteLink = p.website_url
        ? `<a href="${escapeHtml(p.website_url)}" target="_blank" rel="noopener" style="font-size:12px;">Website</a>`
        : "";

      tr.innerHTML = `
        <td>
          <strong>${escapeHtml(p.business_name)}</strong><br />
          <span style="font-size:12px;color:#64748b;">${escapeHtml(p.trade)} ${p.city ? "&bull; " + escapeHtml(p.city) : ""} ${siteLink ? "&bull; " + siteLink : ""}</span>
        </td>
        <td>
          ${escapeHtml(p.owner_name || "Owner")}<br />
          <span style="font-size:12px;color:#64748b;">${escapeHtml(p.phone || "-")}</span><br />
          <span style="font-size:12px;color:#64748b;">${escapeHtml(p.email || "")}</span>
        </td>
        <td><strong>${formatMoney(p.monthly_leak)}/mo</strong><br /><span style="font-size:12px;color:#64748b;">Score: ${p.score || 0}/100</span></td>
        <td>
          <select class="stage-select" data-id="${p.id}" aria-label="Stage for ${escapeHtml(p.business_name)}">
            ${stageOptions}
          </select>
        </td>
        <td>
          <div class="action-wrap">
            <button class="btn btn-outline btn-sm gen-email-btn" data-id="${p.id}" type="button">Email</button>
            <button class="btn btn-secondary btn-sm gen-prop-btn" data-id="${p.id}" type="button">Proposal</button>
            ${proposalLink}
          </div>
        </td>
      `;
      prospectRows.appendChild(tr);
    });
  }

  huntForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    huntStatus.classList.add("hidden");
    if (!backendOnline) {
      huntStatus.className = "notice-err";
      huntStatus.textContent = "Multi-Source Lead Hunter requires running `python backend/server.py` locally.";
      huntStatus.classList.remove("hidden");
      return;
    }
    huntBtn.disabled = true;
    huntBtn.textContent = "Hunting...";
    try {
      const resp = await fetch("/api/hunt", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          trade: document.getElementById("huntTrade").value,
          city: document.getElementById("huntCity").value.trim(),
          max_leads: Number(document.getElementById("huntLimit").value || 8),
        }),
      });
      const data = await resp.json();
      if (!resp.ok || !data.ok) throw new Error(data.error || "Hunt failed");
      const h = data.hunt;
      huntStatus.className = "notice-ok";
      huntStatus.textContent = `Found & enriched ${h.unique_enriched} verified ${h.trade} leads in ${h.city} in ${h.elapsed_sec}s!`;
      huntStatus.classList.remove("hidden");
      await loadProspects();
    } catch (err) {
      huntStatus.className = "notice-err";
      huntStatus.textContent = err.message || "Hunt error";
      huntStatus.classList.remove("hidden");
    } finally {
      huntBtn.disabled = false;
      huntBtn.textContent = "Find Leads Now";
    }
  });

  prospectForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const payload = {
      business_name: document.getElementById("pBiz").value.trim(),
      owner_name: document.getElementById("pOwner").value.trim(),
      trade: document.getElementById("pTrade").value,
      city: document.getElementById("pCity").value.trim(),
      monthly_leak: Number(document.getElementById("pLeak").value || 4250),
      website_url: document.getElementById("pSite").value.trim(),
      email: document.getElementById("pEmail").value.trim(),
      phone: document.getElementById("pPhone").value.trim(),
      audit_summary: document.getElementById("pNote").value.trim(),
      stage: "new",
    };

    if (backendOnline) {
      const resp = await fetch("/api/crm", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!resp.ok) {
        crmFormStatus.className = "notice-err";
        crmFormStatus.textContent = "Could not save prospect.";
        crmFormStatus.classList.remove("hidden");
        return;
      }
    } else {
      currentProspects.unshift({ ...payload, id: Date.now(), created_at: new Date().toISOString() });
      localStorage.setItem("ringback_leads", JSON.stringify(currentProspects));
    }

    prospectForm.reset();
    document.getElementById("pLeak").value = "4250";
    crmFormStatus.className = "notice-ok";
    crmFormStatus.textContent = "Saved to CRM.";
    crmFormStatus.classList.remove("hidden");
    await loadProspects();
  });

  prospectRows.addEventListener("change", async (e) => {
    const sel = e.target.closest(".stage-select");
    if (!sel) return;
    const id = Number(sel.dataset.id);
    const stage = sel.value;

    if (backendOnline) {
      await fetch("/api/crm", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id, stage }),
      });
    } else {
      currentProspects = currentProspects.map((p) => (Number(p.id) === id ? { ...p, stage } : p));
      localStorage.setItem("ringback_leads", JSON.stringify(currentProspects));
    }
  });

  prospectRows.addEventListener("click", async (e) => {
    const emailBtn = e.target.closest(".gen-email-btn");
    if (emailBtn) {
      const id = Number(emailBtn.dataset.id);
      const p = currentProspects.find((x) => Number(x.id) === id);
      if (!p) return;

      let draft = buildColdEmailLocal(p);
      if (backendOnline) {
        const resp = await fetch("/api/email-draft", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(p),
        });
        if (resp.ok) {
          const data = await resp.json();
          draft = data.draft;
        }
      }
      emailSubject.textContent = `Subject: ${draft.subject}`;
      emailBody.textContent = draft.body;
      emailModal.classList.remove("hidden");
      return;
    }

    const propBtn = e.target.closest(".gen-prop-btn");
    if (propBtn) {
      const id = Number(propBtn.dataset.id);
      const p = currentProspects.find((x) => Number(x.id) === id);
      if (!p) return;

      if (backendOnline) {
        const resp = await fetch("/api/proposal", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ prospect_id: id }),
        });
        if (resp.ok) {
          const data = await resp.json();
          await loadProspects();
          window.open(data.proposal_url, "_blank", "noopener");
        }
      } else {
        const html = `<!DOCTYPE html><html><head><meta charset="UTF-8"><title>Proposal - ${escapeHtml(p.business_name)}</title></head><body style="font-family:sans-serif;max-width:700px;margin:40px auto;"><h1>14-Day Revenue Rescue Plan for ${escapeHtml(p.business_name)}</h1><p>Estimated Leak: <strong>${formatMoney(p.monthly_leak)}/mo</strong></p><p>Guarantee: 3 booked estimates in 14 days or you pay $0.</p></body></html>`;
        const blob = new Blob([html], { type: "text/html" });
        window.open(URL.createObjectURL(blob), "_blank", "noopener");
      }
    }
  });

  copyEmailBtn.addEventListener("click", async () => {
    const text = `${emailSubject.textContent}\n\n${emailBody.textContent}`;
    await navigator.clipboard.writeText(text).catch(() => {});
    copyEmailBtn.textContent = "Copied!";
    setTimeout(() => {
      copyEmailBtn.textContent = "Copy";
    }, 1500);
  });

  exportCsvLink.addEventListener("click", (e) => {
    if (backendOnline) return;
    e.preventDefault();
    const headers = ["business_name", "owner_name", "trade", "city", "email", "phone", "stage", "monthly_leak"];
    const lines = [headers.join(",")];
    currentProspects.forEach((p) => {
      lines.push(headers.map((h) => `"${String(p[h] || "").replaceAll('"', '""')}"`).join(","));
    });
    const blob = new Blob([lines.join("\n")], { type: "text/csv" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "ringback-crm.csv";
    a.click();
  });

  refreshBtn.addEventListener("click", loadProspects);
  loadProspects();
})();
