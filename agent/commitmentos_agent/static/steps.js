// Turns a run's events into plain-language steps. Shared by the console and the insights page.
(function () {
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const secs = ms => ms == null ? "" : (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);
  const rupees = n => typeof n === "number" ? "₹" + n.toLocaleString("en-IN") : "";
  const RULES = {
    PROMISE_IN_FORCE: "a promise is in force", CROSSES_PLAN: "it crosses another team's plan",
    ALREADY_HANDLED: "someone is already on it", OWNER_APPROVAL_REQUIRED: "it belongs to another team",
    OUTSIDE_INSTALL_AREA: "it's outside the install area", PERMISSION_DENIED_READ_ONLY: "this agent may not do that",
    REASON_REQUIRED: "a decision needs its reason", KIND_NOT_ALLOWED: "this team doesn't record that",
    VERSION_CONFLICT: "someone changed it first", VALIDATION_ERROR: "the input was incomplete",
    NOT_FOUND: "the id is unknown", UPSTREAM_TIMEOUT: "the lookup timed out", UPSTREAM_ERROR: "the lookup failed",
    UNAUTHENTICATED: "the token is unknown", INTERNAL_ERROR: "the server failed",
  };
  // The same list as MEMORY_RULES in src/commitmentos/insights.py.
  const MEMORY_RULES = new Set(["PROMISE_IN_FORCE", "CROSSES_PLAN", "ALREADY_HANDLED", "OWNER_APPROVAL_REQUIRED",
    "OUTSIDE_INSTALL_AREA", "PERMISSION_DENIED_READ_ONLY"]);
  const KIND = {promise: "Promise", handling: "Being handled", decision: "Decision", learned: "Learned", plan: "Plan", note: "Note"};
  const GROUPS = [["promises", "promise"], ["being_handled", "handling"], ["decisions", "decision"], ["learned", "learned"], ["plans", "plan"], ["notes", "note"]];
  const TEAM = {finance: "Finance", sales: "Sales", support: "Customer care", installation: "Installation", audit: "Audit",
    product: "Product", engineering: "Engineering", design: "Design", success: "Customer success"};

  function subjectName(s) {
    if (!s) return "";
    if (s.type === "Invoice" && s.number) return `invoice ${s.number}`;
    if (s.name) return s.name;
    return s.what ? `${(s.type || "").toLowerCase()} ${s.what}` : s.id;
  }

  function memoryItems(r) {
    const out = [];
    for (const [key, kind] of GROUPS) for (const it of r[key] || []) out.push({...it, kind});
    return out;
  }

  function okStep(tool, args, r) {
    args = args || {}; r = r || {};
    switch (tool) {
      case "memory_check": {
        const items = memoryItems(r);
        const body = items.length
          ? items.map(i => `${KIND[i.kind]} from ${TEAM[i.owner] || i.owner}: ${i.what}${i.status === "pending" ? " (waiting on a head)" : ""}`)
          : ["Nothing written down yet."];
        return {tone: "read", title: `Read the shared memory for ${subjectName(r.subject) || args.subject_id}`, lines: body, items};
      }
      case "customer_read": {
        const c = r.customer || {};
        const bits = [];
        if (r.orders) bits.push(`${r.orders.length} orders`);
        if (r.invoices) bits.push(`${r.invoices.length} invoices`);
        if (r.tickets) bits.push(`${r.tickets.length} tickets`);
        return {tone: "read", title: `Read the records for ${c.name || args.customer_id}`, lines: bits.length ? [bits.join(", ")] : []};
      }
      case "project_read": {
        const count = (rows, word) => (rows || []).length ? [`${rows.length} ${word}${rows.length > 1 ? "s" : ""}`] : [];
        return {tone: "read", title: `Read the project records for ${(r.customer || {}).name || args.customer_id}`,
          lines: [[...count(r.releases, "release"), ...count(r.bugs, "bug"), ...count(r.features, "feature"), ...count(r.services, "service")].join(", ")].filter(Boolean)};
      }
      case "release_ship": {
        const name = (r.release || {}).name || "the release";
        if (r.already_shipped) return {tone: "ok", title: `${name} was already shipped`, lines: ["Nothing more to ship."]};
        return {tone: "ok", title: `Shipped ${name}`, lines: (r.left_out || []).length ? [`Left out: ${r.left_out.join(", ")}`] : []};
      }
      case "pause_test_site": return {tone: "ok", title: `The test site goes down ${r.when || args.when}`, lines: []};
      case "invoice_send": {
        const inv = r.invoice || {};
        if (r.already_sent) return {tone: "ok", title: `Invoice ${inv.number} was already sent`, lines: ["Nothing more to send."]};
        const sent = (inv.sent_lines || []).reduce((a, l) => a + (l.amount || 0), 0);
        const lines = r.left_out && r.left_out.length ? [`Left out: ${r.left_out.join(", ")}`] : [];
        return {tone: "ok", title: `Sent invoice ${inv.number} for ${rupees(sent || inv.total)}`, lines};
      }
      case "commitment_record": {
        const c = r.commitment || {};
        const lines = [];
        if (r.approval) lines.push(`Waiting on the ${r.approval.approver_name || "head"} to agree`);
        if (r.value_note) lines.push(r.value_note);
        if (r.replayed) lines.push("Sent again; the first result came back");
        return {tone: r.approval ? "wait" : "ok", title: `Wrote down a ${(KIND[c.kind] || c.kind || "").toLowerCase()}: ${c.what || args.what}`, lines};
      }
      case "commitment_update": return {tone: "ok", title: `Changed ${args.commitment_id}`, lines: []};
      case "commitment_close": return {tone: "ok", title: `Closed ${args.commitment_id} as ${args.outcome}`, lines: []};
      case "approval_request": return {tone: "wait", title: `Asked the ${r.approver_name || "head"} to approve`, lines: [r.reason || args.reason || ""].filter(Boolean)};
      case "account_hold": return {tone: "ok", title: r.already_on_hold ? "The account was already on hold" : "Put the account on hold", lines: []};
      case "pincode_lookup": return {tone: "read", title: `Pincode ${args.pincode} is in ${r.district}, ${r.state}`, lines: [r.installs ? "Ovenly installs there" : "Ovenly doesn't install there"]};
      case "search_tools": return {tone: "read", title: `Looked for a tool: ${args.query}`, lines: [(r.tools || []).map(t => t.name).join(", ") || "Nothing matched"]};
      case "web_search": return {tone: "read", title: `Searched the web for "${r.query || args.query}"`, lines: [(r.results || []).map(x => x.site).join(", ") || "Nothing found"]};
      case "install_area_read": return {tone: "read", title: `Read the install-area list`, lines: [(r.areas || []).map(a => a.district).join(", ")].filter(Boolean)};
      case "install_area_add": return {tone: "ok", title: `Added ${args.district} to the install-area list`, lines: []};
      case "install_area_remove": return {tone: "ok", title: `Took ${args.district} off the install-area list`, lines: []};
      case "show_memory": return {tone: "read", title: "Opened the shared memory screen", lines: [], link: r.screen_url};
      case "whoami": return {tone: "read", title: "Checked who it is", lines: []};
      default: return {tone: "ok", title: `${tool} done`, lines: []};
    }
  }

  // One row per thing that happened, in order.
  function steps(events) {
    const rows = [];
    const open = {};  // tool -> queue of pending call rows
    let thinking = null;
    for (const e of events) {
      if (e.kind === "model_call_start") { thinking = {tone: "think", title: "The model is working", lines: [], live: true, start: Date.parse(e.t)}; rows.push(thinking); continue; }
      if (e.kind === "model_choice") {
        const row = thinking || {tone: "think"};
        const u = e.usage || {};
        row.live = false;
        row.title = (e.tool_calls || []).length ? `Decided to call ${(e.tool_calls || []).map(c => c.tool).join(", ")}` : "Wrote the reply";
        row.lines = [];
        row.ms = e.ms;
        row.meta = u.tokens_in ? `${u.tokens_in} in, ${u.tokens_out || 0} out` : "";
        if (!thinking) rows.push(row);
        thinking = null;
        continue;
      }
      if (e.kind === "tool_call") {
        const row = {tone: "busy", title: `Calling ${e.tool}`, lines: [], tool: e.tool, args: e.arguments};
        (open[e.tool] = open[e.tool] || []).push(row);
        rows.push(row);
        continue;
      }
      if (e.kind === "tool_rejected") {
        rows.push({tone: "refused", title: `Not sent: ${RULES[e.result.error.error_code] || e.result.error.error_code}`, lines: [e.result.error.message], code: e.result.error.error_code});
        continue;
      }
      if (e.kind === "tool_result") {
        const row = (open[e.tool] || []).shift() || {tool: e.tool};
        if (!rows.includes(row)) rows.push(row);
        const r = e.result || {};
        row.ms = e.ms;
        if (r.ok === false) {
          const err = r.error || {};
          row.tone = MEMORY_RULES.has(err.error_code) ? "refused" : "warn";
          row.code = err.error_code;
          row.title = `Stopped: ${RULES[err.error_code] || err.error_code}`;
          row.lines = [err.message];
          const nxt = err.next_action || {};
          if (nxt.instruction && !err.retryable) rows.push({tone: "next", title: "Next step from the server", lines: [nxt.instruction + (nxt.tool ? ` (${nxt.tool})` : "")]});
        } else {
          Object.assign(row, okStep(e.tool, row.args, r));
        }
        continue;
      }
      if (e.kind === "parallel_reads") { rows.push({tone: "meta", title: `${e.tools.length} lookups ran at the same time`, lines: [], ms: e.ms}); continue; }
      if (e.kind === "retry") { rows.push({tone: "warn", title: `Retrying ${e.tool} in ${e.after_seconds} s`, lines: ["Same request id, so nothing is done twice"]}); continue; }
      if (e.kind === "model_busy") { rows.push({tone: "warn", title: `The model is busy; retrying in ${e.after_seconds} s`, lines: []}); continue; }
      if (e.kind === "model_slow") { rows.push({tone: "warn", title: `The model is slow; retrying in ${e.after_seconds} s`, lines: [`No answer in ${e.timeout_seconds} s`]}); continue; }
      if (e.kind === "model_fallback") { rows.push({tone: "warn", title: `Switched to ${e.model}`, lines: []}); continue; }
      if (e.kind === "next_action_reminder") { rows.push({tone: "next", title: "Reminded to follow the next step first", lines: []}); continue; }
      if (e.kind === "reply_asked_again") { rows.push({tone: "next", title: "Asked for the answer alone", lines: []}); continue; }
      if (e.kind === "cap_reached") { rows.push({tone: "warn", title: "Stopped at the run's limit", lines: []}); continue; }
    }
    return rows;
  }

  function stepsHtml(rows) {
    return rows.map(r => {
      const ms = r.live ? `${Math.max(0, Math.round((Date.now() - r.start) / 1000))} s` : secs(r.ms);
      const lines = (r.lines || []).map(l => `<span class="st-line">${esc(l)}</span>`).join("");
      const link = r.link ? ` <a href="${esc(r.link)}" target="_blank" rel="noopener">open</a>` : "";
      const meta = r.meta ? `<span class="st-meta">${esc(r.meta)}</span>` : "";
      return `<li class="st st-${r.tone}"><span class="st-dot" aria-hidden="true"></span><span class="st-text"><span class="st-title">${esc(r.title)}${link}</span>${lines}${meta}</span><span class="st-ms">${esc(ms)}</span></li>`;
    }).join("");
  }

  function totals(events) {
    const f = events.find(e => e.kind === "final");
    return f && f.timing ? f.timing : null;
  }

  window.CosSteps = {steps, stepsHtml, totals, esc, secs, rupees, RULES, MEMORY_RULES, TEAM, KIND, subjectName};
})();
