// Under the hood: the parts, one message drawn as a sequence of calls, the 14 tools and the tests.
// Everything a person reads here is plain words; the sequence is drawn from the run's own events.
(() => {
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

const GROUPS = [
  ["Memory", "var(--k-promise)", "#D97757", [
    ["memory_check", "Reads everything in force about a customer, order, invoice or ticket. Every agent calls it before it acts. With include_closed, it adds what was kept, withdrawn or declined, for an audit."],
    ["commitment_record", "Writes a promise, who's handling what, a decision with its reason, a lesson, a plan or a note. The rules run first."],
    ["commitment_update", "Changes an item. Refused if someone changed it since you read it."],
    ["commitment_close", "Closes an item as kept or withdrawn, with a reason."]]],
  ["Approvals", "var(--k-plan)", "#C09A3A", [
    ["approval_request", "Asks a head to allow a step that crosses another team's promise or plan. Agents can't approve."]]],
  ["Ovenly's records", "var(--k-handling)", "#5B7FA8", [
    ["customer_read", "Reads Nimbus with its orders, invoices and tickets from Ovenly's systems."],
    ["invoice_send", "Sends an invoice. Refused if a line breaks a promise in force."],
    ["account_hold", "Puts a customer on hold. Refused if it crosses a plan in force."]]],
  ["Install-area file", "var(--k-learned)", "#6F8F72", [
    ["install_area_read", "Reads the list of districts Ovenly installs in."],
    ["install_area_add", "Adds or updates a district. Installation only."],
    ["install_area_remove", "Removes a district. Installation only. The server also writes it to the shared memory as Installation's decision, with the reason."]]],
  ["Internet", "var(--k-decision)", "#8A6FB0", [
    ["pincode_lookup", "Asks the India Post API which district a pincode is in, then checks the install-area file."]]],
  ["Screen", "var(--k-note)", "#8A857A", [
    ["show_memory", "Draws Nimbus's shared memory as a Prefab UI screen, for the agent to show the person."],
    ["whoami", "Says who the server thinks is calling, from the token on the request."]]],
];
const TIP = Object.fromEntries(GROUPS.flatMap(g => g[3]));

const STORES = [
  ["Neo4j graph", "#8A6FB0", "The graph database. It holds the shared memory, the approvals and Ovenly's own records (Nimbus, its orders, invoices and ticket), all joined by links."],
  ["install_areas.json", "#6F8F72", "A small file on this laptop's disk with the districts Ovenly installs in. The assignment asks for tools that read and change a local file; these are them."],
  ["India Post API", "#5B7FA8", "A free public website that says which district and state a pincode belongs to. It's the internet tool, asked live during the demo."],
];

const ROWS = [
  ["Memory", "memory_check", "Any agent, the auditor", "The id exists", "NOT_FOUND: says which ids exist"],
  ["Memory", "commitment_record", "The four team agents", "The kind is allowed for the team; a decision has a reason; a lesson names who said it; nobody else is on it; the server works out the value; the same request twice writes once", "ALREADY_HANDLED: leave a note instead · REASON_REQUIRED · waits on the head"],
  ["Memory", "commitment_update", "Its own team", "The version you read is still current", "VERSION_CONFLICT: read it again, then retry"],
  ["Memory", "commitment_close", "Its own team; another only with a head's OK", "A reason; crossing another team's item needs a head", "OWNER_APPROVAL_REQUIRED: ask the owner's head"],
  ["Approvals", "approval_request", "The four team agents", "Only a signed-in head decides, in the inbox", "AGENT_CANNOT_APPROVE"],
  ["Ovenly's records", "customer_read", "Any agent, the auditor", "The id exists", "NOT_FOUND"],
  ["Ovenly's records", "invoice_send", "Finance", "No line breaks a promise in force", "PROMISE_IN_FORCE: send again without that line"],
  ["Ovenly's records", "account_hold", "Finance", "No plan in force says not to", "CROSSES_PLAN: ask the plan owner's head"],
  ["Internet", "pincode_lookup", "Any agent", "6 digits; the call gives up after a few seconds", "VALIDATION_ERROR · UPSTREAM_TIMEOUT"],
  ["Install-area file", "install_area_read", "Any agent, the auditor", "", ""],
  ["Install-area file", "install_area_add", "Installation only", "District and state given", "PERMISSION_DENIED_READ_ONLY for other teams"],
  ["Install-area file", "install_area_remove", "Installation only", "The district is on the list", "NOT_FOUND"],
  ["Screen", "show_memory", "Any agent, the auditor", "", ""],
  ["Screen", "whoami", "Anyone with a token", "The token is known", "UNAUTHENTICATED"],
];

const TESTS = [
  ["Who is calling", "the token decides who you are; an unknown token is refused; the auditor can't write"],
  ["The five gaps", "an invoice keeps a promise; a second handler is turned away; a decision needs its reason; a hold that crosses a plan goes to a head; a lesson must come from a person"],
  ["Approvals", "agents can't approve; a head decides inside the console; a credit can't skip its head; a declined hold is never applied"],
  ["Errors", "bad arguments, unknown ids and bad pincodes all get the same error shape, with the next step"],
  ["Safety", "a stale version is refused; the same request twice writes once; two agents writing at once don't clash"],
  ["Tools", "the install-area file can be added to, read and removed from; a slow India Post call gives up cleanly"],
  ["Screens", "the Prefab screens and Insights match what's in the graph"],
];

const STEPS4 = [
  ["#D97757", "Who is calling?", "The token on the request names the agent and its team. The prompt can't change it.", "UNAUTHENTICATED · read only"],
  ["#C09A3A", "Are the arguments right?", "Types, required fields, ids that exist, a 6-digit pincode.", "VALIDATION_ERROR · NOT_FOUND"],
  ["#5B7FA8", "Does the shared memory allow it?", "A promise in force, another team's plan, someone already on it, a head's limit, the install area.", "PROMISE_IN_FORCE · CROSSES_PLAN · ALREADY_HANDLED"],
  ["#8A6FB0", "Write it, once", "One transaction in Neo4j, with an event saved for Insights. The same request twice writes once.", "VERSION_CONFLICT"],
];

function partsHtml(agents) {
  const tools = GROUPS.map(([g, bg, c, ts]) => `<div class="tgrp" style="--g:${c};--gb:${bg}"><b>${esc(g)}</b><div class="chips2">${
    ts.map(([t, d]) => `<span class="tool" tabindex="0" data-tip="${esc(d)}">${esc(t)}</span>`).join("")}</div></div>`).join("");
  const ag = agents.map(a => `<div class="ab agent" tabindex="0" style="--g:${a.color}" data-tip="A Gemini model with the ${esc(a.name)}'s own token, so the server knows which team is calling.">${esc(a.name)}</div>`).join("");
  const st = STORES.map(([n, c, d]) => `<div class="ab store" tabindex="0" style="--g:${c}" data-tip="${esc(d)}">${esc(n)}</div>`).join("");
  return `<div class="archrow">
    <div class="col c1"><span class="ah">${agents.length} agents</span>${ag}<small>Each calls the server with its own token</small></div>
    <div class="arrow">MCP<br>over HTTP<br>→</div>
    <div class="col wide c2"><span class="ah">One MCP server · 14 tools</span>${tools}
      <small class="rules" tabindex="0" data-tip="Promise in force · crosses a plan · already handled · needs a head · outside the install area · read only. Each no comes back with a plain message and the next step.">Rules run here, before anything is written</small></div>
    <div class="arrow">→</div>
    <div class="col c3"><span class="ah">Where it lives</span>${st}</div></div>`;
}

function checksHtml() {
  const pipe = STEPS4.map(([c, b, s, codes], i) => `<div class="st1" style="--g:${c}"><span>${i + 1}</span><b>${esc(b)}</b><small>${esc(s)}</small><em>${esc(codes)}</em></div>`).join("");
  const rows = ROWS.map(([g, t, who, chk, no]) => `<tr><td><span class="grp">${esc(g)}</span><code data-tip="${esc(TIP[t] || "")}" tabindex="0">${esc(t)}</code></td><td>${esc(TIP[t] || "")}</td><td>${esc(who)}</td><td>${chk ? esc(chk) : `<span class="q">Nothing beyond the token</span>`}</td><td>${no ? esc(no) : `<span class="q">Doesn't refuse</span>`}</td></tr>`).join("");
  return `<div class="pipe">${pipe}</div>
    <p class="tl">Every tool call passes these four checks in order. A no stops at the first check it fails and comes back in one shape: a code, a plain message, and the next step to take.</p>
    <div class="tw"><table class="tt"><thead><tr><th>Tool</th><th>What it does</th><th>Who may call it</th><th>What the server checks</th><th>When it says no</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}

function testsHtml() {
  return `<ul class="tests">${TESTS.map(([a, b]) => `<li><b>${esc(a)}:</b> ${esc(b)}</li>`).join("")}</ul>`;
}

// ---- one run as a sequence of calls ----

const LANES = {P: ["Person", "var(--k-note)", "#8A857A"], A: ["Agent", "var(--k-promise)", "#D97757"], M: ["MCP server", "var(--k-handling)", "#5B7FA8"],
  G: ["Neo4j graph", "var(--k-decision)", "#8A6FB0"], F: ["install_areas.json", "var(--k-learned)", "#6F8F72"], I: ["India Post API", "var(--k-plan)", "#C09A3A"], H: ["Head", "var(--k-learned)", "#3FA35B"]};
const WRITES = new Set(["commitment_record", "commitment_update", "commitment_close", "approval_request", "invoice_send", "account_hold",
  "install_area_remove", "install_area_add"]);
const cut = (s, n) => { s = String(s ?? ""); return s.length > n ? s.slice(0, n - 1) + "…" : s; };

function argWords(tool, a) {
  a = a || {};
  if (tool === "memory_check" || tool === "show_memory") return a.subject_id || "";
  if (tool === "pincode_lookup") return a.pincode || "";
  if (tool === "commitment_record") return a.kind || "";
  if (tool === "invoice_send") return (a.invoice_id || "") + (a.lines ? `, ${a.lines.length} line${a.lines.length === 1 ? "" : "s"}` : "");
  if (tool === "account_hold") return a.customer_id || "";
  if (tool === "approval_request") return a.action || "";
  if (tool === "install_area_remove" || tool === "install_area_add") return a.district || "";
  if (tool === "commitment_close" || tool === "commitment_update") return a.outcome || "";
  return "";
}

function okWords(tool, r) {
  if (tool === "memory_check") return r.count ? `${r.count} item${r.count === 1 ? "" : "s"} in force` : "nothing in force";
  if (tool === "pincode_lookup") return `${r.district || "district found"}${r.installs === false ? ", not in the install area" : ", Ovenly installs there"}`;
  if (tool === "install_area_read") return `${r.count} districts on the list`;
  if (tool === "install_area_remove") return `removed ${(r.removed || {}).district || ""}`;
  if (tool === "install_area_add") return `${r.created ? "added" : "updated"} ${(r.area || {}).district || ""}`;
  if (tool === "commitment_record") {
    const c = r.commitment || {};
    return c.status === "pending" ? `saved, waiting on the ${(r.approval || {}).approver_name || "head"}` : `saved: ${c.kind || "item"} in force`;
  }
  if (tool === "invoice_send") return r.already_sent ? "already sent" : "invoice sent";
  if (tool === "account_hold") return "account on hold";
  if (tool === "approval_request") return `waiting on the ${(r.approval || {}).approver_name || "head"}`;
  if (tool === "show_memory") return "screen drawn";
  if (tool === "customer_read") return "Nimbus's records";
  return "done";
}

function backend(tool) {
  if (tool === "pincode_lookup") return ["I", "F"];
  // Taking a district off, or putting one back, is also written to the shared memory as a decision.
  if (tool === "install_area_remove" || tool === "install_area_add") return ["F", "G"];
  if (tool && tool.startsWith("install_area")) return ["F"];
  if (tool === "whoami") return [];
  return ["G"];
}

function policyHtml(d) {
  const tint = ["#5B7FA8", "#D97757", "#8A6FB0"];
  const layers = d.layers.map((l, i) => `<div class="pl" style="--g:${tint[i % 3]}"><div class="plh"><span class="pln">${i + 1}</span><b>${esc(l.name)}</b><em>${esc(l.who)}</em></div>
    <p class="plw">${esc(l.why)}</p><ul>${l.rules.map(r => `<li>${esc(r.when)}${r.writes ? ` <span class="arrow">→</span> ${esc(r.writes)}` : ""}${r.code ? ` <code>${esc(r.code)}</code>` : ""}${r.tool ? ` <small>${esc(r.tool)}</small>` : ""}</li>`).join("")}</ul></div>`).join("");
  return `<p class="ptest">The test for every line: <b>${esc(d.test)}</b></p><div class="pgrid">${layers}</div>
    <div class="pown"><b>Stays as own work</b>, with no call to the shared memory: ${d.own_work.map(esc).join(" · ")}</div>
    <p class="tl">The list lives in the Ovenly pack. The server serves it at /data/policy, and the core reads it without importing the pack.</p>`;
}

function sequence(run, personName, agentName, rules, width) {
  // Rows: the person's message, then for each call: the agent's call, what the server touches
  // (one row, both ways for a read), and the server's answer. Drawn at its real size, to fit the
  // panel's width, so nothing is scaled up or cut off.
  const steps = [["P", "A", "say", cut(run.message, 34), run.message]];
  const calls = [];
  for (const e of run.events || []) {
    if (e.kind === "tool_call") calls.push({tool: e.tool, args: e.arguments, result: null});
    else if (e.kind === "tool_rejected") calls.push({tool: e.tool || "(not sent)", args: e.arguments, result: e.result});
    else if (e.kind === "tool_result") {
      const c = calls.find(x => x.tool === e.tool && x.result == null);
      if (c) c.result = e.result; else calls.push({tool: e.tool, args: null, result: e.result});
    }
  }
  for (const c of calls) {
    const arg = argWords(c.tool, c.args);
    steps.push(["A", "M", "call", c.tool, arg ? `(${cut(arg, 18)})` : ""]);
    const r = c.result || {};
    if (r.ok === false) {
      const err = r.error || {};
      const nxt = err.next_action || {};
      steps.push(["M", "M", "rule", `${rules.has(err.error_code) ? "Rule" : "Check"}: ${err.error_code || "refused"}`]);
      steps.push(["M", "A", "refuse", cut(`No: ${nxt.instruction || err.message || ""}`, 46), nxt.instruction || err.message || ""]);
      continue;
    }
    for (const b of backend(c.tool)) {
      const write = WRITES.has(c.tool) && b === "G";
      const what = write ? `write ${c.tool === "invoice_send" ? "the invoice" : c.tool === "account_hold" ? "the hold" : c.tool.startsWith("install_area_") ? "the decision" : "the item"}`
        : b === "I" ? "which district?" : b === "F" ? (c.tool.startsWith("install_area_") && c.tool !== "install_area_read" ? "change the list" : "check the list")
        : c.tool === "memory_check" ? "read what's in force" : c.tool === "customer_read" ? "read Nimbus's records" : c.tool === "show_memory" ? "read for the screen" : "read";
      steps.push(["M", b, write ? "write" : "read", what]);
    }
    if (c.tool === "approval_request") steps.push(["M", "H", "call", "into the head's inbox", ""]);
    steps.push(["M", "A", "ret", cut(c.result ? okWords(c.tool, r) : "waiting...", 40)]);
  }
  if (run.done) steps.push(["A", "P", "ret", cut(run.reply || run.error || "Done.", 40), run.reply || run.error || ""]);
  const order = "PAMGIFH";
  const used = [...order].filter(l => steps.some(s => s[0] === l || s[1] === l));
  const W = Math.max(720, Math.min(width || 1000, 1240));
  const pad = 62, gap = (W - 2 * pad) / Math.max(1, used.length - 1);
  const bw = Math.min(124, gap - 14);
  const X = Object.fromEntries(used.map((l, i) => [l, pad + i * gap]));
  const names = {P: personName, A: agentName};
  const top = 56, row = 26, H = top + steps.length * row + 14;
  const out = [`<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" class="seq" role="img" aria-label="Each call this message made, in order"><defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="context-stroke"/></marker></defs>`];
  for (const l of used) {
    const [nm, bg, c] = LANES[l]; const x = X[l]; const label = names[l] || nm; const sub = names[l] ? nm : "";
    out.push(`<line class="life" x1="${x}" y1="${top - 6}" x2="${x}" y2="${H - 6}" stroke="${c}"/>`,
      `<rect x="${x - bw / 2}" y="4" width="${bw}" height="40" rx="10" fill="${bg}" stroke="${c}" stroke-width="1.5"/>`,
      `<text class="lh" x="${x}" y="${sub ? 21 : 28}" text-anchor="middle">${esc(cut(label, 18))}</text>`,
      sub ? `<text class="ls" x="${x}" y="36" text-anchor="middle">${esc(sub)}</text>` : "");
  }
  steps.forEach(([a, b, k, t, more], i) => {
    const y = top + i * row + row / 2 + 4;
    if (a === b) {
      const x = X[a], w = Math.min(260, t.length * 6.6 + 20);
      out.push(`<rect x="${x + 8}" y="${y - 11}" width="${w}" height="20" rx="6" class="rulebox"/><text class="rt" x="${x + 18}" y="${y + 3}">${esc(t)}</text>`);
      return;
    }
    const x1 = X[a], x2 = X[b], d = x2 > x1 ? 1 : -1;
    const cls = {say: "c", call: "c", ret: "r", refuse: "x", write: "w", read: "c"}[k];
    const both = k === "read" ? ` marker-start="url(#ah)"` : "";
    out.push(`<line class="ar ${cls}" x1="${x1 + d * 4}" y1="${y}" x2="${x2 - d * 5}" y2="${y}" marker-end="url(#ah)"${both}/>`);
    // The label sits just above its arrow, starting next to where the arrow starts, so it stays clear of the other lifelines.
    const lx = d > 0 ? x1 + 8 : x2 + 8;
    const label = k === "call" && more !== undefined ? `<tspan class="tn">${esc(t)}</tspan>${esc(more || "")}` : esc(t);
    const tip = more && k !== "call" ? `<title>${esc(more)}</title>` : "";
    out.push(`<text class="al ${cls}" x="${lx}" y="${y - 5}">${tip}${label}</text>`);
  });
  out.push("</svg>");
  return out.join("");
}

window.CosHood = {partsHtml, checksHtml, testsHtml, policyHtml, sequence, esc};
})();
