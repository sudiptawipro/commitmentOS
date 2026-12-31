// Under the hood: the MCP messages of one finished run, played back one at a time.
// Every message shown is the JSON that really went over the wire, kept by the console while the agent ran.
(() => {
const {esc} = window.CosSteps;
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const wait = ms => new Promise(r => setTimeout(r, calm ? Math.min(ms, 30) : ms));
const $ = id => document.getElementById(`w-${id}`);
const kept = new Map();   // run key -> its messages, once the run is over
let list = [], memory = null, run = null, steps = [], at = 0, playing = false, turn = 0;

let company = "Ovenly";
let NAMES = {"inv-902": "invoice 902", "inv-881": "invoice 881", "tkt-311": "ticket 311", "ord-nimbus-40": "the 40-oven order",
  "ord-nimbus-next": "the 60-oven order", "cust-nimbus": "Nimbus Kitchens"};
const KINDS = {promise: "a promise", handling: "who is handling it", learned: "what was learned", decision: "a decision", note: "a note", plan: "a plan"};
// What each tool reaches behind the server.
const BACK = {whoami: [], project_read: ["mem"], search_tools: [], pincode_lookup: ["web", "file"], web_search: ["web"], install_area_read: ["file"], install_area_add: ["file", "mem"],
  install_area_remove: ["file", "mem"], show_memory: ["mem", "prefab"]};

// With tool search on, call_tool carries the real tool's name and arguments inside its own.
function really(m) {
  const args = (m.request.params || {}).arguments || {};
  return m.tool === "call_tool" && args.name ? {tool: args.name, args: args.arguments || {}} : {tool: m.tool, args};
}

// A title and one sentence for each message, from what it really said.
function words(m) {
  const {tool, args: a} = really(m), res = m.response.result || {}, c = res.structuredContent || {};
  if (m.method === "server/discover" || m.method === "initialize") return ["Hello, what can you do?", "The first message asks what the server offers. There is no session to open: every message carries its own version and token."];
  if (m.method === "tools/list") return ["Which tools are there?", `The server lists its ${(res.tools || []).length} tools. Each has a name, a description and the inputs it accepts. The model chooses from this list.`];
  if (m.method !== "tools/call") return [m.method, "A protocol message between the client and the server."];
  if (c.ok === false) {
    const e = c.error || {};
    return [`Stopped: ${e.error_code}`, `${e.message || ""}${(e.next_action || {}).instruction ? " The answer also carries next_action, so the agent knows what to do instead." : ""}`];
  }
  const who = NAMES[a.subject_id || a.customer_id] || a.subject_id || a.customer_id || "";
  switch (tool) {
    case "search_tools": return [`Look for a tool: ${a.query}`, `The server ranks its tools for these words and returns the best ${c.count}, with the arguments each one takes.`];
    case "whoami": return ["Who am I?", "The token in the header tells the server who is calling. The agent can't claim to be another team."];
    case "memory_check": return [`Check the memory on ${who}`, `Before acting, the agent asks what other teams already promised, planned or learned. Found: ${c.count}.`];
    case "customer_read": return [`Read the records of ${who}`, "Orders, invoices and tickets, from Ovenly's own records."];
    case "project_read": return [`Read the project records of ${who}`, `Releases, bugs, features and services, from ${company}'s own records.`];
    case "release_ship": return ["Ship the release", (c.left_out || []).length ? "The same tool, now without the change that would break a promise. This time the server says ok." : "The server checks every change against the promises in force, then ships it."];
    case "pause_test_site": return ["Take the test site down", "The server found no plan in the way."];
    case "pincode_lookup": return [`Look up pincode ${a.pincode}`, c.source === "india_post" ? "The server asks India Post online and returns the place. The agent only sees this JSON." : "The server finds the pincode in its offline copy of the India Post table. The agent only sees this JSON."];
    case "web_search": return ["Search the web", `The server asks Tavily, then cuts the ${c.count} results to plain text and marks them untrusted before the agent sees them.`];
    case "install_area_read": return ["Read the install-area file", `The server reads a file on disk and returns ${c.count} districts.`];
    case "install_area_add": return [`Add ${a.district} to the file`, "The server changes the file, and writes the decision to the shared memory so other teams see it."];
    case "install_area_remove": return [`Remove ${a.district} from the file`, "The server changes the file, and writes the decision to the shared memory so other teams see it."];
    case "show_memory": return ["Send a screen, not just text", "The answer holds a whole Prefab screen as JSON, under structuredContent. The portal opens it beside the chat."];
    case "invoice_send": return ["Send the invoice", (c.left_out || []).length ? "The same tool, now without the installation line. This time the server says ok." : "The server checks every line against the promises in force, then sends it."];
    case "account_hold": return ["Put the account on hold", "The server found no plan in the way."];
    case "approval_request": return [`Ask the ${(c.approval || c).approver_name || "head"}`, "The agent can ask, but no MCP tool can approve. The request stays pending until a person decides."];
    case "commitment_record": return [`Write down ${KINDS[a.kind] || "an item"}`, c.approval ? `Saved as pending, because it needs the ${c.approval.approver_name}'s OK first.` : "Saved. Every other agent sees it from now on."];
    case "commitment_update": return ["Change an item", "Saved, with a new version number."];
    case "commitment_close": return [`Close an item as ${a.outcome}`, "Closed, with the reason."];
    default: return [tool, ""];
  }
}

function build(messages) {
  const out = [];
  let listed = false;
  for (const m of messages) {
    if (m.method === "tools/list") { if (listed) continue; listed = true; }
    const [title, note] = words(m);
    const stopped = !!((m.response.result || {}).isError || m.response.error);
    out.push({...m, title, note, stopped, back: m.method === "tools/call" ? BACK[really(m).tool] || ["mem"] : []});
  }
  // A head's answer isn't MCP, and that is the point: it is shown as the step no agent can send.
  for (const a of (memory || {}).approvals || []) {
    if (!["approved", "declined"].includes(a.status) || !run.results.includes(a.id)) continue;
    out.push({person: a.approver_name, verb: a.status === "approved" ? "approve" : "decline", title: `The ${a.approver_name} ${a.status === "approved" ? "approves" : "declines"}`,
      note: `This step is not MCP. The ${a.approver_name} signs in and answers on a web page. No agent can send this message, because no tool for it exists.`, back: ["mem"]});
  }
  return out;
}

// Long answers are shortened to what matters; "Full message" shows every line.
const cut = (v, d) => {
  if (Array.isArray(v)) {
    if (d > 6) return v.length ? "…" : [];
    const o = v.slice(0, 2).map(x => cut(x, d + 1));
    if (v.length > 2) o.push(`… ${v.length - 2} more`);
    return o;
  }
  if (v && typeof v === "object") {
    if (d > 6) return "…";
    return Object.fromEntries(Object.entries(v).filter(([k, x]) => k !== "_meta" || (x || {}).ui).map(([k, x]) => [k, cut(x, d + 1)]));
  }
  return typeof v === "string" && v.length > 170 ? `${v.slice(0, 165)}…` : v;
};
function short(message, isAnswer) {
  const x = structuredClone(message);
  const res = isAnswer && x.result;
  if (!res) return cut(x, 0);
  if (res.structuredContent) delete res.content;  // the same answer again, as text
  if (res.tools) {
    const show = ["commitment_record", "show_memory"].map(n => res.tools.find(t => t.name === n)).filter(Boolean);
    const more = res.tools.length - show.length;
    res.tools = show.map(t => ({name: t.name, description: t.description.split("\n")[0], ...((t._meta || {}).ui ? {_meta: {ui: t._meta.ui}} : {})}));
    res.tools.push(`… ${more} more`);
    return x;
  }
  return cut(x, 0);
}
const HOT_SENT = /^\s*"(method|name)":/;
const HOT_GOT = /^\s*"(isError": true|(ok|error_code|message|instruction|status|count|supportedVersions|resourceUri|\$prefab|screen_url|approver_name|agent|io\.modelcontextprotocol\/ui)":)/;
const lines = (o, hot) => JSON.stringify(o, null, 2).split("\n").map(l => `<div class="${hot.test(l) ? "hot" : ""}">${l.replace(/&/g, "&amp;").replace(/</g, "&lt;")
  .replace(/^(\s*)("(?:[^"\\]|\\.)*")(:)/, '$1<span class="k">$2</span>$3')
  .replace(/(: |^\s*)("(?:[^"\\]|\\.)*")(,?)$/, '$1<span class="s">$2</span>$3')
  .replace(/: (-?[\d.]+|true|false|null)(,?)$/, ': <span class="n">$1</span>$2')}</div>`);

const SHELL = `
  <div class="w-top"><div><h1 id="w-title"></h1><p class="muted" id="w-sub"></p></div>
    <label class="sr" for="w-runs">Message to play</label><select id="w-runs"></select>
    <div class="w-ctl"><button type="button" id="w-prev">Back</button><button type="button" id="w-play">Play</button><button type="button" id="w-next">Next</button></div></div>
  <div class="w-stage" id="w-stage">
    <div class="w-node" id="w-agent"></div>
    <div class="w-wire" id="w-wire"><i>Request, POST /mcp</i><div class="w-pk" id="w-ask"></div><div class="w-pk" id="w-ans"></div><i>Response, JSON</i></div>
    <div class="w-node" id="w-srv"><b>MCP server</b><span>FastMCP, Streamable HTTP</span></div>
    <div class="w-back" id="w-back"><div data-b="mem">Shared memory</div><div data-b="file">Install-area file</div><div data-b="web">Internet</div><div data-b="prefab">Prefab screen</div></div>
  </div>
  <div class="w-why" aria-live="polite"><h2 id="w-what"></h2><p id="w-note"></p></div>
  <div class="w-low"><ol id="w-steps"></ol>
    <section class="w-js"><header><b>Agent sends</b><label><input type="checkbox" id="w-full">Full message</label></header><pre id="w-sent" tabindex="0"></pre></section>
    <section class="w-js"><header><b>Server answers</b><span class="muted" id="w-status"></span></header><pre id="w-got" tabindex="0"></pre></section></div>`;

const hood = l => `<div class="hd">${esc(l)}</div>`;
function still() {
  const m = steps[at];
  $("title").textContent = run.title;
  $("sub").textContent = `${run.when ? `${run.when}, s` : "S"}tep ${at + 1} of ${steps.length}`;
  $("agent").innerHTML = m.person ? `<b>${esc(m.person)}</b><span>A person, on a web page</span>`
    : `<img src="/static/face-${esc(run.pane)}.svg" alt=""><b>${esc(run.agent)}</b><span>MCP client</span>`;
  $("steps").innerHTML = steps.map((x, i) => `<li><button type="button" data-step="${i}" ${i === at ? 'aria-current="step"' : ""} class="${x.stopped ? "bad" : ""}"><em>${i + 1}</em>${esc(x.title).replace(/_/g, "_<wbr>")}</button></li>`).join("");
  const now = $("steps").children[at];
  $("steps").scrollTop = now.offsetTop - $("steps").offsetTop - $("steps").clientHeight / 2 + 20;
  $("what").textContent = m.title; $("note").textContent = m.note;
  $("wire").classList.toggle("notmcp", !!m.person);
  $("ask").textContent = m.person ? `${m.verb}, by web page` : m.tool ? `${m.method} ${m.tool}` : m.method;
  $("ans").textContent = m.person ? "saved" : m.stopped ? "isError: true" : "result";
  $("ans").className = `w-pk${m.stopped ? " bad" : ""}`;
  $("prev").disabled = at === 0; $("next").disabled = at === steps.length - 1;
  if (m.person) {
    $("sent").innerHTML = hood("No MCP message here.");
    $("got").innerHTML = hood("The answer goes from the head's signed-in page straight to the shared memory.");
    return [];
  }
  const full = $("full").checked;
  const heads = ["POST /mcp", "Authorization: Bearer (hidden)", ...Object.entries(m.headers).map(([k, v]) => `${k.replace(/(^|-)(\w)/g, (_, a, b) => a + b.toUpperCase())}: ${v}`)];
  $("sent").innerHTML = heads.map(hood).join("") + "<div>&nbsp;</div>" + lines(full ? m.request : short(m.request), HOT_SENT).join("");
  $("sent").scrollTop = 0;
  return lines(full ? m.response : short(m.response, true), HOT_GOT);
}
const light = back => $("back").querySelectorAll("div").forEach(d => d.classList.toggle("on", back.includes(d.dataset.b)));

async function show(moving) {
  const id = ++turn, m = steps[at], answer = still(), ask = $("ask"), ans = $("ans"), width = $("wire").clientWidth;
  const status = m.person ? "" : `${m.status}${m.stopped ? ", isError true" : " OK"}`;
  [ask, ans].forEach(x => { x.getAnimations().forEach(a => a.cancel()); x.style.opacity = 0; });
  $("srv").className = "w-node"; light([]); $("status").textContent = "";
  const end = () => {
    ask.style.opacity = .35; ask.style.left = `${Math.max(0, width - ask.offsetWidth)}px`;
    ans.style.opacity = 1; ans.style.left = "0px";
    $("srv").className = `w-node ${m.stopped ? "bad" : "on"}`; light(m.back);
    if (!m.person) { $("got").innerHTML = answer.join(""); $("status").textContent = status; }
    $("got").scrollTop = 0;
  };
  if (!moving || calm) { end(); return id === turn; }
  if (!m.person) $("got").innerHTML = hood("Waiting for the server");
  const go = (el, from, to) => el.animate([{left: `${from}px`}, {left: `${to}px`}], {duration: 1000, easing: "cubic-bezier(.45,.05,.3,1)", fill: "forwards"}).finished.catch(() => {});
  ask.style.opacity = 1;
  await go(ask, 0, Math.max(0, width - ask.offsetWidth)); if (id !== turn) return false;
  $("srv").className = "w-node on"; light(m.back);
  await wait(600); if (id !== turn) return false;
  $("srv").className = `w-node ${m.stopped ? "bad" : "on"}`; ans.style.opacity = 1; ask.style.opacity = .35;
  await go(ans, Math.max(0, width - ans.offsetWidth), 0); if (id !== turn) return false;
  if (!m.person) {
    $("status").textContent = status; $("got").innerHTML = "";
    for (let i = 0; i < answer.length; i += 2) {
      if (id !== turn) return false;
      $("got").insertAdjacentHTML("beforeend", answer.slice(i, i + 2).join(""));
      if (i < 60) await wait(30);
    }
  }
  return id === turn;
}

function stop() { playing = false; if ($("play")) $("play").textContent = "Play"; }
function leave() { stop(); turn += 1; }
async function play() {
  playing = true; $("play").textContent = "Pause";
  if (at === steps.length - 1) at = 0;
  for (;;) {
    const mine = await show(true);
    if (!mine || !playing) return;
    const id = turn;
    await wait(steps[at].stopped ? 3400 : 2000);
    if (!playing || id !== turn) return;
    if (at >= steps.length - 1) { stop(); return; }
    at += 1;
  }
}
function go(by) { stop(); const n = at + by; if (n >= 0 && n < steps.length) { at = n; show(by > 0); } }

async function pick(key) {
  stop();
  const next = list.find(r => r.key === key);
  if (!next) return;
  run = next;
  $("runs").value = key;
  if (!kept.has(key)) {
    let got;
    try { got = await (await fetch(`/api/wire/${encodeURIComponent(key)}`)).json(); } catch (e) { got = {}; }
    if (got.ok) kept.set(key, got.messages);
  }
  if (run.key !== key) return;
  steps = build(kept.get(key) || []);
  // Start where it gets interesting: the first call after the agent has said hello.
  at = Math.max(0, steps.findIndex(s => s.tool && s.tool !== "whoami"));
  if (steps.length) show(false); else empty("This run's messages weren't kept.");
}

function empty(text) {
  for (const id of ["agent", "steps", "sent", "got", "what", "ask", "ans"]) $(id).innerHTML = "";
  steps = []; $("title").textContent = "Under the hood"; $("sub").textContent = ""; $("note").textContent = text;
  $("prev").disabled = $("next").disabled = true;
}

// Called whenever the page is shown or a run ends. Never disturbs a run that is being played.
function render(root, runs, mem, key) {
  if (!root.firstChild) {
    root.innerHTML = SHELL;
    if (backs) $("back").querySelectorAll("[data-b]").forEach(d => { if (!backs.includes(d.dataset.b)) d.remove(); });
    $("runs").onchange = e => pick(e.target.value);
    $("steps").onclick = e => { const b = e.target.closest("[data-step]"); if (b) { stop(); at = +b.dataset.step; show(true); } };
    $("prev").onclick = () => go(-1); $("next").onclick = () => go(1);
    $("play").onclick = () => { if (playing) { leave(); show(false); } else if (steps.length) play(); };
    $("full").onchange = () => { if (steps.length) { stop(); show(false); } };
    document.addEventListener("keydown", e => {
      if (root.hidden || !steps.length || /^(INPUT|SELECT|TEXTAREA|PRE)$/.test(e.target.tagName)) return;
      if (e.key === "ArrowRight") go(1);
      if (e.key === "ArrowLeft") go(-1);
    });
  }
  const same = runs.map(r => r.key).join() === list.map(r => r.key).join() && list.length;
  list = runs; memory = mem;
  if (!same) {
    $("runs").innerHTML = list.map(r => `<option value="${esc(r.key)}">${esc(r.title)}</option>`).join("");
    $("runs").hidden = !list.length;
  }
  if (!list.length) { run = null; empty("Send a message in a team chat, then come back here to play what its agent and the server said to each other."); return; }
  if (key) { pick(key); return; }
  const still_here = run && list.find(r => r.key === run.key);
  if (!still_here) { pick((list.filter(r => r.used).pop() || list[list.length - 1]).key); return; }
  $("runs").value = run.key;
  if (!playing && kept.has(run.key)) {
    const built = build(kept.get(run.key));
    if (built.length !== steps.length) { steps = built; show(false); }  // a head has answered since
  }
}
// Another company's portal brings its own record names, and leaves out the places its server never reaches.
let backs = null;
const setup = o => { company = o.company; NAMES = o.names || NAMES; backs = o.backs; };
window.CosWire = {show: render, stop: leave, setup};
})();
