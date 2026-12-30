// How it's built: the parts, what goes in memory, the 15 tools and the tests, in plain words.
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
    ["invoice_send", "Sends an invoice. Finance only. Refused if a line breaks a promise in force."],
    ["account_hold", "Puts a customer on hold. Finance only. Refused if it crosses a plan in force."]]],
  ["Install-area file", "var(--k-learned)", "#6F8F72", [
    ["install_area_read", "Reads the list of districts Ovenly installs in."],
    ["install_area_add", "Adds or updates a district. Installation only."],
    ["install_area_remove", "Removes a district. Installation only. The server also writes it to the shared memory as Installation's decision, with the reason."]]],
  ["Internet", "var(--k-decision)", "#8A6FB0", [
    ["pincode_lookup", "Asks the India Post API which district a pincode is in, then checks the install-area file."],
    ["web_search", "Searches the public web through Tavily and brings back a few results with their links. They are cleaned and marked untrusted."]]],
  ["Screen", "var(--k-note)", "#8A857A", [
    ["show_memory", "Sends a Prefab screen when words aren't enough: the proof behind a promise for Sales, the week's report for the auditor, the whole memory for everyone else."],
    ["whoami", "Says who the server thinks is calling, from the token on the request."]]],
];
const TIP = Object.fromEntries(GROUPS.flatMap(g => g[3]));

const STORES = [
  ["Neo4j graph", "#8A6FB0", "The graph database. It holds the shared memory, the approvals and Ovenly's own records (Nimbus, its orders, invoices and ticket), all joined by links."],
  ["install_areas.json", "#6F8F72", "A small file on this laptop's disk with the districts Ovenly installs in. The assignment asks for tools that read and change a local file; these are them."],
  ["India Post API", "#5B7FA8", "A free public website that says which district and state a pincode belongs to. It's asked live during the demo."],
  ["Tavily web search", "#5B7FA8", "A search service with a free plan. The server sends it the question and gets back links and short snippets."],
];

const ROWS = [
  ["Memory", "memory_check", "Any agent, the auditor", "The id exists", "NOT_FOUND: says which ids exist"],
  ["Memory", "commitment_record", "The four team agents", "The kind is allowed for the team; a decision has a reason; a lesson names who said it; nobody else is on it; the server works out the value; the same request twice writes once", "ALREADY_HANDLED: leave a note instead · REASON_REQUIRED · waits on the head"],
  ["Memory", "commitment_update", "Its own team", "The version you read is still current", "VERSION_CONFLICT: read it again, then retry"],
  ["Memory", "commitment_close", "Its own team; another only with a head's OK", "A reason; crossing another team's item needs a head", "OWNER_APPROVAL_REQUIRED: ask the owner's head"],
  ["Approvals", "approval_request", "The four team agents", "Only the head decides, with their own sign-in", "AGENT_CANNOT_APPROVE"],
  ["Ovenly's records", "customer_read", "Any agent, the auditor", "The id exists", "NOT_FOUND"],
  ["Ovenly's records", "invoice_send", "Finance", "No line breaks a promise in force", "PROMISE_IN_FORCE: send again without that line"],
  ["Ovenly's records", "account_hold", "Finance", "No plan in force says not to", "CROSSES_PLAN: ask the plan owner's head"],
  ["Internet", "pincode_lookup", "Any agent", "6 digits; the call gives up after a few seconds", "VALIDATION_ERROR · UPSTREAM_TIMEOUT"],
  ["Internet", "web_search", "Any agent; in the portal, Sales and the auditor", "No record id, email or phone number in the question; results are cut to plain text and marked untrusted", "VALIDATION_ERROR · UPSTREAM_ERROR · UPSTREAM_TIMEOUT"],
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
    <div class="col wide c2"><span class="ah">One MCP server · 15 tools</span>${tools}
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

function policyHtml(d) {
  const tint = ["#5B7FA8", "#D97757", "#8A6FB0"];
  const layers = d.layers.map((l, i) => `<div class="pl" style="--g:${tint[i % 3]}"><div class="plh"><span class="pln">${i + 1}</span><b>${esc(l.name)}</b><em>${esc(l.who)}</em></div>
    <p class="plw">${esc(l.why)}</p><ul>${l.rules.map(r => `<li>${esc(r.when)}${r.writes ? ` <span class="arrow">→</span> ${esc(r.writes)}` : ""}${r.code ? ` <code>${esc(r.code)}</code>` : ""}${r.tool ? ` <small>${esc(r.tool)}</small>` : ""}</li>`).join("")}</ul></div>`).join("");
  return `<p class="ptest">The test for every line: <b>${esc(d.test)}</b></p><div class="pgrid">${layers}</div>
    <div class="pown"><b>Stays as own work</b>, with no call to the shared memory: ${d.own_work.map(esc).join(" · ")}</div>
    <p class="tl">The list lives in the Ovenly pack. The server serves it at /data/policy, and the core reads it without importing the pack.</p>`;
}

window.CosHood = {partsHtml, checksHtml, testsHtml, policyHtml};
})();
