// A customer's portal (Ovenly's, unless the console was started with another panes file): team chats, the shared memory, and moving between the screens.
// Under the hood is wire.js, the Agents page agents.js, the Map map.js.
{
const $ = (s, el = document) => el.querySelector(s);
const {steps, esc, MEMORY_RULES} = window.CosSteps;
const SECTIONS = [["promise", "Promises"], ["handling", "Being handled"], ["decision", "Decisions"],
  ["learned", "Learned"], ["plan", "Plans"], ["note", "Notes"]];
const panes = {};
const order = [];
let cfg = null;
let mem = null;
let lastOk = 0;
let allRuns = [];
let view = "chat";
let teamFilter = "";
let answer = null;   // the screen open beside a chat: {pane, key, url, seen}
const shown = new WeakMap();

function setHtml(el, html) {
  // Leave an element alone when nothing changed, so a half-typed message, token or note stays put.
  if (el && shown.get(el) !== html) { el.innerHTML = html; shown.set(el, html); return true; }
  return false;
}
const linkify = text => esc(text).replace(/(https?:\/\/[^\s)]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');
function ago(iso) {
  if (!iso) return "";
  const s = Math.max(0, Math.round((Date.now() - Date.parse(iso)) / 1000));
  if (s < 10) return "just now";
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  return `${Math.round(s / 3600)} h ago`;
}
// The story's own clock: each beat happens on a day of the week with Nimbus. A run takes the day
// and time of the beat it sends; anything typed freely, and anything that happens after a run
// (a head's answer, a write), takes the day of the latest run before it.
const DAYS = {Monday: "Mon", Tuesday: "Tue", Wednesday: "Wed", Thursday: "Thu", Friday: "Fri"};
// The opening beat comes before Beat 1, so beats 1 to 9 keep the numbers the story page uses.
function storyBeats() {
  const c = cfg || {};
  return [...(c.opening ? [{...c.opening, label: "Opening"}] : []),
          ...(c.beats || []).map((b, i) => ({...b, label: `Beat ${i + 1}`}))];
}
function beatOf(run) {
  const b = storyBeats().find(b => b.runs.some(r => r.pane === run.pane && r.message === run.message));
  return b ? {label: b.label, title: b.title, day: b.day, time: b.time} : null;
}
// What reaches the shared memory: the memory tools, and the two actions the server checks against it first.
// install_area_add and install_area_remove count too: the server writes a district's change to the memory.
const MEMORY_TOOLS = new Set(["memory_check", "commitment_record", "commitment_update", "commitment_close",
  "show_memory", "approval_request", "invoice_send", "account_hold", "install_area_add", "install_area_remove", "release_ship", "pause_test_site"]);
function storyOfRuns() {
  let last = null;
  return allRuns.map(r => {
    const b = beatOf(r);
    if (b) last = {day: b.day, time: b.time, label: b.label};
    return {at: Date.parse((r.events[0] || {}).t || "") || 0, story: last ? {...last} : null};
  }).sort((a, b) => a.at - b.at);
}
function storyAt(iso) {
  const t = Date.parse(iso || "");
  if (!t) return "";
  let s = null;
  for (const r of storyOfRuns()) if (r.at && r.at <= t + 1000 && r.story) s = r.story;
  return s ? `${DAYS[s.day] || s.day} ${s.time}` : "";
}
const when = iso => storyAt(iso) || ago(iso);
const rupees = n => `₹${Number(n).toLocaleString("en-IN")}`;

// ---------- team chats ----------

const tools = run => (run.events || []).filter(e => e.kind === "tool_call" || e.kind === "tool_rejected").map(e => e.tool);

// One quiet line under an answer: did it need the shared memory, was it stopped, and where to look closer.
function underAnswer(run) {
  const used = tools(run);
  if (!used.length) return `<p class="under muted">Own work, nothing for the shared memory</p>`;
  const stops = run.events.filter(e => e.kind === "tool_result" && MEMORY_RULES.has((((e.result || {}).error) || {}).error_code)).length;
  const word = stops ? `<span class="stopped">${stops === 1 ? "Stopped once" : `Stopped ${stops} times`}</span>`
    : used.some(t => MEMORY_TOOLS.has(t)) ? "Used shared memory" : used.includes("web_search") ? "Searched the web" : "Used its own team's tools";
  return `<p class="under muted">${word} <button type="button" class="link hood-link" data-run="${esc(run.key)}">See it under the hood</button></p>`;
}

// show_memory answers with a Prefab screen and its address. The last one this run asked for is the one to open.
function screenOf(run) {
  const got = (run.events || []).filter(e => e.kind === "tool_result" && e.tool === "show_memory" && (e.result || {}).screen_url).pop();
  return got ? got.result : null;
}

// The pages web_search found, from the tool's own answer, so a link is never one the model mistyped.
function sourcesOf(run) {
  const all = (run.events || []).filter(e => e.kind === "tool_result" && e.tool === "web_search").flatMap(e => (e.result || {}).results || []);
  const seen = new Set();
  const links = all.filter(x => /^https?:\/\//.test(x.url) && !seen.has(x.url) && seen.add(x.url)).slice(0, 5);
  return links.length ? `<p class="under muted sources">Found on the web: ${links.map(x => `<a href="${esc(x.url)}" title="${esc(x.title)}" target="_blank" rel="noopener noreferrer">${esc(x.site)}</a>`).join(", ")}</p>` : "";
}

function liveLine(run) {
  const rows = steps(run.events);
  const last = rows[rows.length - 1];
  if (!last || last.tone === "think") return "Thinking";
  if (last.tone === "busy") return last.tool === "memory_check" ? "Checking the shared memory" : last.title;
  return last.title;
}
function runHtml(p, run) {
  const agent = (p.who && p.who.name) || `${p.spec.team_name} agent`;
  const face = `<img class="face" src="/static/face-${esc(p.spec.id)}.svg" alt="" width="34" height="34">`;
  const mark = `<span class="mark" aria-hidden="true">${esc(p.spec.team_name.slice(0, 2))}</span>`;
  let body;
  if (!run.done) body = `<div class="bubble agent typing"><span class="who">${esc(agent)}</span><span class="muted">${esc(liveLine(run))}</span></div>`;
  else if (run.error) body = `<div class="bubble agent bad"><span class="who">${esc(agent)}</span>Sorry, I couldn't finish that. ${esc(run.error)}</div>`;
  else body = `<div class="bubble agent"><span class="who">${esc(agent)}</span>${linkify(run.reply || "Done.")}</div>`;
  const screen = run.done && screenOf(run);
  const open = answer && answer.key === run.key;
  const screenBtn = !screen ? "" : open ? `<p class="under muted">Open on the right</p>`
    : `<button type="button" class="screen-btn" data-screen="${esc(run.key)}">${{answer: "See the proof", report: "Open the report"}[screen.screen] || "Open the shared memory screen"}</button>`;
  return `<div class="msg me">${face}<div class="bubble me"><span class="who">${esc(p.spec.person)}</span>${esc(run.message)}</div></div>
    <div class="msg ag">${mark}<div class="ag-col">${body}${run.done && !run.error ? sourcesOf(run) : ""}${screenBtn}${run.done && !run.error ? underAnswer(run) : ""}</div></div>`;
}
function noteHtml(n) {
  return `<div class="sysnote ${n.status === "approved" ? "ok" : "no"}"><span class="dot"></span>${esc(n.text)}<span class="muted small"> ${esc(when(n.at))}</span></div>`;
}

// Where a beat stands: todo, working, waiting (on a head), failed or done. Done means its agents have replied
// and any request they left has been answered. The latest try of a message is the one that counts.
function beatState(b) {
  const tries = b.runs.map(r => allRuns.filter(x => x.pane === r.pane && x.message === r.message).pop());
  if (tries.some(r => r && !r.done)) return "working";
  if (tries.some(r => r && r.error)) return "failed";
  if (tries.some(r => !r)) return "todo";
  const asked = tries.flatMap(r => JSON.stringify(r.events.filter(e => ASKS.has(e.tool)).map(e => e.result || 0)).match(/\bappr-\w+/g) || []);
  const status = Object.fromEntries(((mem || {}).approvals || []).map(a => [a.id, a.status]));
  // A request the memory hasn't shown yet is still waiting, so a beat never looks done too early.
  return asked.some(id => (status[id] || "pending") === "pending") ? "waiting" : "done";
}
// The next beat to send, so each chat offers one message instead of the whole week. One that failed is offered again.
const nextBeat = () => storyBeats().find(b => ["todo", "failed"].includes(beatState(b)));

// A demo aid: the story's beats in order above the chats, and what comes next. The Menu hides it, for the recording.
let beatsOn = true;
try { beatsOn = localStorage.getItem("cos-beats") !== "off"; } catch (e) { /* no storage: it stays on */ }
const TICK = '<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 6.4L4.8 9.2L10 3.2" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
function renderBeats() {
  const all = storyBeats().map((b, i) => ({...b, i, state: beatState(b)})), on = beatsOn && all.length > 0;
  $("#beats").hidden = !on;
  $("#v-chat").classList.toggle("with-beats", on);
  $("#beats-switch").textContent = beatsOn ? "Hide the beat numbers" : "Show the beat numbers";
  $("#beats-switch").setAttribute("aria-pressed", String(beatsOn));
  if (!on) return;
  const team = b => b.runs.length > 1 && (four || b.state !== "todo") ? "all four chats" : panes[partOf(b).pane].spec.team_name;
  const SAY = {todo: "", working: ", the agent is working", waiting: ", waiting on a head", failed: ", didn't finish", done: ", done"};
  const open = all.find(b => b.state === "working") || all.find(b => b.state === "waiting");
  const next = all.find(b => ["todo", "failed"].includes(b.state)), now = open || next;
  const nums = all.map(b => `<button type="button" class="bt ${b.state}${b === now ? " now" : ""}" data-beat="${b.i}"${b === now ? ' aria-current="step"' : ""} title="${esc(`${b.label}, ${team(b)}: ${b.title}${SAY[b.state]}`)}" aria-label="${esc(`${b.label}, ${team(b)}: ${b.title}${SAY[b.state]}`)}">${b.state === "done" ? TICK : ""}${b.i || "Start"}</button>`).join("");
  // What just happened, then what to do. A request waiting on a head comes before the next beat.
  const last = allRuns.length ? beatOf(allRuns[allRuns.length - 1]) : null, was = last && all.find(b => b.label === last.label);
  const ask = waitingApprovals()[0];
  let words;
  if (open && open.state === "working") words = `<span class="muted">${esc(open.label)}: the agent is working</span>`;
  else if (ask) words = `<button type="button" class="bnext" data-request="${esc(ask.id)}"><b>${open ? `${esc(open.label)} isn't done yet:` : "First:"}</b> the ${esc(ask.approver_name)} must answer</button>`;
  else {
    const done = !next ? `<span class="bdone">${TICK}All beats done</span>` : was && was.state === "done" ? `<span class="bdone">${TICK}${esc(was.label)} done</span>` : "";
    words = done + (next ? `<button type="button" class="bnext" data-beat="${next.i}"><b>${next.state === "failed" ? "Try again" : "Next"}: ${esc(`${next.label}, ${team(next)}`)}</b> &nbsp;${esc(`${DAYS[next.day] || next.day} ${next.time} · ${next.title}`)}</button>` : "");
  }
  const first = !cfg.without_memory ? "" : `<button type="button" class="bt" data-view="alone" title="The same invoice, by the same agent, without shared memory">Without memory</button>`;
  setHtml($("#beats"), `<div class="bts">${first}${nums}</div>${words}`);
}
// Puts a beat's message in the chat it belongs to, ready to read and send.
function loadBeat(b) {
  closeAnswer();
  const parts = four ? b.runs : [partOf(b)], first = parts[0].pane;
  setWide(!four || panes[first].spec.aside ? first : null);
  for (const r of parts) {
    const box = $(`#pane-${r.pane} textarea`);
    box.value = r.message;
    box.dispatchEvent(new Event("input"));
    box.focus();
  }
}

function chipsHtml(p) {
  const next = (nextBeat() || {}).label;
  const mine = storyBeats().flatMap(b => b.runs.filter(r => r.pane === p.spec.id).map(r => ({b, r})));
  const chip = (label, message, title, cls) => `<button type="button" class="chip-btn ${cls}" data-say="${esc(message)}" title="${esc(title)}">${esc(label)}</button>`;
  const label = b => `${beatsOn ? `${b.label} · ` : ""}${DAYS[b.day] || b.day || ""} ${b.time || ""} · ${b.title}`.trim();
  const now = mine.filter(x => x.b.label === next).map(x => chip(label(x.b), x.r.message, x.b.server, "beat"));
  const rest = [...mine.filter(x => x.b.label !== next).map(x => chip(label(x.b), x.r.message, x.b.server, "")),
    ...(p.spec.extras || []).map(x => chip(x.label, x.message, "Try this after the story", ""))];
  return now.join("") + (rest.length ? `<details class="more"><summary>Other messages</summary><div>${rest.join("")}</div></details>` : "");
}

// One agent's chat fills the screen, as it would on that agent's own computer. All four together is one press away.
let four = false, current = "";
try { four = localStorage.getItem("cos-chats") === "four"; } catch (e) { /* no storage: one at a time */ }
function keepView(asFour) {
  four = asFour;
  try { localStorage.setItem("cos-chats", four ? "four" : "one"); } catch (e) { /* only for this visit */ }
}
// Shows one chat, or with no id goes back to what was chosen: the current chat alone, or all four.
function setWide(id) {
  if (id) current = id;
  const show = id || (four ? null : current);
  $("#teams").classList.toggle("one", !!show);
  document.querySelectorAll("#teams .team").forEach(el => {
    const wide = el.dataset.team === show;
    el.classList.toggle("wide", wide);
    el.querySelector("[data-expand]").textContent = wide ? "Show all four chats" : "Expand";
  });
}
// The other agents, one press away from the open chat. A dot says that one is working or waits on a head.
function whoElse(id) {
  return order.map(o => {
    const p = panes[o], waits = (((mem || {}).waiting_on || {})[(p.who || {}).agent] || []).length;
    const now = p.running ? "working" : waits ? "waiting on a head" : "";
    const name = `${p.spec.team_name}, ${p.spec.person}${now ? `, ${now}` : ""}`;
    return `<button type="button" data-go="${esc(o)}" aria-pressed="${o === id}" title="${esc(name)}" aria-label="${esc(name)}"><img src="/static/face-${esc(o)}.svg" alt="" width="30" height="30">${now ? `<i class="${p.running ? "busy" : "waits"}"></i>` : ""}</button>`;
  }).join("");
}
// The part of a beat to send next. The opening has four, one for each chat.
const partOf = b => b.runs.find(r => !allRuns.some(x => x.pane === r.pane && x.message === r.message)) || b.runs[0];
// Every Prefab screen opens in one place, beside the chat it belongs to. It comes from the MCP server, on this
// same machine: using the name this page was opened with keeps the head's own sign-in cookie working in it.
function openScreen(pane, key, address, title) {
  const url = new URL(address, serverBase());
  if (!/^https?:$/.test(url.protocol)) return;
  if (["localhost", "127.0.0.1"].includes(url.hostname)) url.hostname = location.hostname;
  answer = {pane, key, url: url.href, seen: memoryMark()};
  $("#answer-title").textContent = title;
  $("#answer-frame").src = answer.url;
  $("#answer").hidden = false;
  $("#v-chat").classList.add("with-answer");
  setWide(pane);
  for (const id of order) renderPane(id);
  renderInbox();
}
const serverBase = () => new URL(cfg.screens_url).origin;
const openAnswer = run => openScreen(run.pane, run.key, screenOf(run).screen_url, `${panes[run.pane].spec.title}'s ${{answer: "answer", report: "report"}[screenOf(run).screen] || "screen"}`);
function openRequest(id) {
  const a = waitingApprovals().find(x => x.id === id);
  const pane = a && order.find(o => (panes[o].who || {}).agent === a.requested_by);
  if (!pane) return;
  showView("chat");
  openScreen(pane, id, `/answer/approval/${encodeURIComponent(id)}`, `For the ${a.approver_name}`);
}
function closeAnswer() {
  if (!answer) return;
  answer = null;
  $("#answer").hidden = true;
  $("#answer-frame").src = "about:blank";
  $("#v-chat").classList.remove("with-answer");
  setWide(null);
  for (const id of order) renderPane(id);
  if (mem) renderInbox();
}
// Changes whenever the memory does, such as when a head answers, so the open screen can redraw itself.
const memoryMark = () => mem ? `${mem.last_change}|${(mem.approvals || []).map(a => a.status).join()}` : "";

function paneShell(id) {
  const p = panes[id];
  const who = p.who || {};
  const right = who.ok === false ? ((who.error || {}).message || "Not connected")
    : who.may_write === false ? "can read the shared memory, can't change it" : "";
  const el = document.createElement("section");
  el.className = `team${p.spec.aside ? " aside" : ""}`;
  el.id = `pane-${id}`;
  el.dataset.team = id;
  el.innerHTML = `
    <div class="team-head">
      <img class="face big" src="/static/face-${esc(id)}.svg" alt="${esc(p.spec.person)}" width="44" height="44">
      <div class="team-name"><h2>${esc(p.spec.team_name)}</h2>
        <span class="muted small">${esc(p.spec.person)}, ${esc(p.spec.role)}${right ? " · " + esc(right) : ""}</span></div>
      <span class="pill s-idle" data-status hidden></span>
      <div class="who-else" role="group" aria-label="Go to another agent" data-else></div>
      <button type="button" class="expand" data-expand>Expand</button>
    </div>
    <div class="log" data-log></div>
    <div data-ask></div>
    <div class="chips" data-chips></div>
    <form data-form><label class="sr" for="msg-${esc(id)}">Message</label>
      <textarea id="msg-${esc(id)}" rows="1" placeholder="${esc(p.spec.placeholder || "")}"></textarea>
      <button class="primary" type="submit">Send</button></form>`;
  const box = el.querySelector("textarea");
  const grow = () => { box.style.height = "auto"; box.style.height = `${Math.min(box.scrollHeight + 2, 150)}px`; };
  box.addEventListener("input", grow);
  el.querySelector("[data-chips]").addEventListener("click", ev => {
    const chip = ev.target.closest(".chip-btn");
    if (!chip) return;
    el.querySelectorAll("details.more").forEach(d => { d.open = false; });
    box.value = chip.dataset.say; grow(); box.focus();
  });
  el.querySelector("[data-expand]").onclick = () => {
    const wide = el.classList.contains("wide");
    keepView(wide);
    setWide(wide ? null : id);
  };
  box.addEventListener("keydown", ev => {
    if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); el.querySelector("[data-form]").requestSubmit(); }
  });
  el.querySelector("[data-form]").onsubmit = ev => {
    ev.preventDefault();
    const v = box.value.trim();
    if (v && !p.running) { box.value = ""; grow(); send(id, v); }
  };
  // A chat resting on its newest message stays there when the request under it comes or goes.
  const log = el.querySelector("[data-log]");
  log.addEventListener("scroll", () => { if (log.clientHeight === p.logHeight) p.scrolledUp = log.scrollHeight - log.scrollTop - log.clientHeight > 40; });
  new ResizeObserver(() => { p.logHeight = log.clientHeight; if (!p.scrolledUp) log.scrollTop = log.scrollHeight; }).observe(log);
  return el;
}
function renderPane(id) {
  const p = panes[id];
  const el = $(`#pane-${id}`);
  if (!el) return;
  const log = el.querySelector("[data-log]");
  // The chat, with a head's answer to this agent's requests in its place in time.
  const items = p.runs.map(r => {
    const at = Date.parse((r.events[0] || {}).t || "") || 0;
    const st = storyAt((r.events[0] || {}).t);
    return {at, day: st.split(" ")[0], html: runHtml(p, r)};
  });
  for (const n of ((mem || {}).notes || []).filter(n => n.agent === (p.who || {}).agent)) items.push({at: Date.parse(n.at) || 0, html: noteHtml(n)});
  items.sort((a, b) => a.at - b.at);
  let lastDay = "";
  const FULL = Object.fromEntries(Object.entries(DAYS).map(([k, v]) => [v, k]));
  let html = items.length ? items.map(x => {
    const div = x.day && x.day !== lastDay ? `<div class="daydiv"><span>${esc(FULL[x.day] || x.day)}</span></div>` : "";
    if (x.day) lastDay = x.day;
    return `${div}<div class="turn">${x.html}</div>`;
  }).join("")
    : `<p class="empty">No messages yet. Pick a message below, or type your own.</p>`;
  if (p.notice) html += `<p class="bad small">${esc(p.notice)}</p>`;
  if (setHtml(log, html)) {
    if (!p.scrolledUp || p.running) log.scrollTop = log.scrollHeight;
  }
  const pill = el.querySelector("[data-status]");
  const last = p.runs[p.runs.length - 1];
  // Waiting comes from the shared memory, not from the old run, so it clears the moment the head answers.
  const waitingOn = (((mem || {}).waiting_on || {})[(p.who || {}).agent] || []);
  const [word, cls] = p.running ? ["Working", "s-working"]
    : waitingOn.length ? [`Waiting on the ${waitingOn[0]}`, "s-waiting"]
    : last && last.error ? ["Didn't finish", "s-stopped"] : ["", "s-idle"];
  pill.innerHTML = p.running ? `<span class="dot"></span>${word}` : esc(word);
  pill.className = `pill ${cls}`; pill.hidden = !word;
  el.querySelector("[data-form] button").disabled = p.running;
  setHtml(el.querySelector("[data-chips]"), chipsHtml(p));
  setHtml(el.querySelector("[data-else]"), whoElse(id));
}
async function send(id, message) {
  const p = panes[id];
  p.notice = "";
  const r = await (await fetch("/api/run", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({pane: id, message})})).json();
  if (!r.ok) p.notice = r.message || "That didn't start.";
  await sync();
}

// Everything here is read from the console, so a reload shows the same chats and the same memory.
let wasRunning = false;
async function sync() {
  let st;
  try { st = await (await fetch("/api/state")).json(); } catch (e) { return false; }
  if (!st.ok) return false;
  allRuns = st.runs; aloneRun = st.alone; searchPair = st.tool_search;
  let running = false;
  for (const id of order) {
    const p = panes[id];
    p.runs = st.runs.filter(r => r.pane === id);
    p.running = p.runs.some(r => !r.done);
    running = running || p.running;
    renderPane(id);
  }
  if (running || wasRunning) refreshMemory();
  wasRunning = running;
  // The auditor has no chat among the four, so when it is next in the story the bar says so.
  const next = nextBeat();
  const aside = next && (panes[next.runs[0].pane] || {spec: {}}).spec.aside;
  renderBeats();
  $("#next-aside").hidden = beatsOn || !aside || view !== "chat" || $("#pane-auditor").classList.contains("wide");
  if (aside) $("#next-aside").textContent = `Next: ${next.title}`;
  if (view === "hood") renderHood();
  if (view === "alone") renderAlone();
  if (view === "how") renderSearch();
  return running || !!(aloneRun && !aloneRun.done) || !!(searchPair && searchPair.running);
}

// ---------- the shared memory ----------

function recordLabel(r) {
  if (!r) return "";
  if (r.type === "Invoice") return `Invoice ${r.number}`;
  if (r.type === "Ticket") return `Ticket ${r.number || String(r.id || "").split("-").pop()}`;
  if (r.type === "Customer") return r.name;
  return r.name || r.id;
}

function card(c, d, fresh) {
  const names = d.names || {};
  const items = Object.fromEntries((d.live || []).map(x => [x.id, x]));
  const pending = (d.approvals || []).find(a => a.target && a.target.id === c.id && a.status === "pending");
  let badge = "";
  if (c.status === "pending") badge = `<span class="badge wait"><span class="dot"></span>Waiting on the ${esc(pending ? pending.approver_name : "head")}</span>`;
  else if (c.agreed_by) badge = `<span class="badge ok">Approved by the ${esc(names[c.agreed_by] || c.agreed_by)}</span>`;
  const lines = [];
  if (c.kind === "promise" && c.value) lines.push(`Worth ${rupees(c.value)}${c.ends_when ? `, until ${esc(c.ends_when)}` : ""}`);
  else if (c.ends_when) lines.push(`Until ${esc(c.ends_when)}`);
  if (c.kind === "decision" && c.reason) lines.push(`<b>Why:</b> ${esc(c.reason)}`);
  if (c.kind === "learned" && c.heard_from) lines.push(`<b>Heard from:</b> ${esc(c.heard_from)}`);
  if (c.kind === "plan" && c.happens_when) lines.push(`<b>When:</b> ${esc(c.happens_when)}`);
  if (c.kind === "note" && c.on && items[c.on]) lines.push(`<b>On:</b> ${esc(items[c.on].what)}`);
  const told = (d.before_you_act || []).filter(t => t.items.some(i => i.item_id === c.id)).map(t => t.name);
  const dim = teamFilter && !told.includes(teamFilter);
  return `<article class="mcard${fresh ? " fresh" : ""}${dim ? " dim" : ""}" data-id="${esc(c.id)}">${badge}
    <p class="mcard-what">${esc(c.what)}</p>
    ${lines.map(l => `<p class="mcard-line">${l}</p>`).join("")}
    <p class="mcard-by muted">${esc(names[c.owner] || names[c.made_by] || c.made_by || "An agent")}, ${esc(when(c.created_at || c.since))}</p></article>`;
}

let known = null;
function renderMemory() {
  const d = mem;
  const items = d.live || [];
  const teamNames = (d.before_you_act || []).map(t => t.name);
  setHtml($("#filter"), ["", ...teamNames].map(t =>
    `<button type="button" aria-pressed="${t === teamFilter}" data-team="${esc(t)}" title="${esc(t ? `What ${t} must respect before it acts` : "Everything in force")}">${esc(t || "Everyone")}</button>`).join(""));
  const fresh = new Set();
  if (known) for (const c of items) if (known.get(c.id) !== `${c.status}:${c.version}`) fresh.add(c.id);
  known = new Map(items.map(c => [c.id, `${c.status}:${c.version}`]));
  // One column per kind, always shown, so the viewer watches each one fill beat by beat.
  const html = `<div class="lanes">${SECTIONS.map(([k, title]) => {
    const mine = items.filter(c => c.kind === k);
    return `<section class="lane k-${k}${mine.length ? "" : " empty"}" id="sec-${k}">
      <div class="lane-head"><h2>${esc(title)}</h2><span class="lane-n">${mine.length}</span></div>
      <div class="mcards">${mine.map(c => card(c, d, fresh.has(c.id))).join("") || `<p class="nothing">Nothing yet</p>`}</div>
    </section>`;
  }).join("")}</div>`;
  const kinds = $("#kinds");
  if (shown.get(kinds) !== html || fresh.size) { kinds.innerHTML = html; shown.set(kinds, html); }
  renderAnswered(d);
  if (view === "mem" && !$("#s-map").hidden) window.CosMap.draw($("#map"), $("#map-side"), d, recordLabel);
}

function renderAnswered(d) {
  const done = (d.approvals || []).filter(a => a.status !== "pending").slice().reverse();
  setHtml($("#appr-done"), done.map(a => `<div class="mcard"><div class="mcard-top"><span class="badge ${a.status === "approved" ? "ok" : "no"}">${esc(a.status === "approved" ? "Approved" : a.status === "declined" ? "Declined" : "Expired")} by the ${esc(a.approver_name)}</span><span class="muted small">${esc(when(a.decided_at))}</span></div>
    <p class="mcard-what">${cfg.actions[a.action] ? `${esc(cfg.actions[a.action].ask)}, against "${esc(a.target.what)}"` : esc(a.target.what)}</p>${a.head_note ? `<p class="small mcard-line"><b>Their note:</b> ${esc(a.head_note)}</p>` : ""}</div>`).join("") || `<p class="muted small">Nothing answered yet.</p>`);
}

// ---------- approvals ----------

// The chat says who must decide. The request itself opens beside it, and only that head's own sign-in answers it.
function approvalHtml(a) {
  const what = a.target.what;
  const crossing = cfg.actions[a.action];
  const asks = {agree: `Approve "${what}"?`,
    commitment_update: `Change "${what}"?`, commitment_close: `Close "${what}"?`};
  return `<div class="ask"><div><b>The ${esc(a.approver_name)} decides</b><span>${esc(crossing ? `${crossing.ask}? It goes against "${what}".` : asks[a.action] || `${(a.action || "").replace(/_/g, " ")}: ${what}?`)}</span></div>
    ${answer && answer.key === a.id ? `<span class="muted small">Open on the right</span>` : `<button type="button" class="deep" data-request="${esc(a.id)}">Open the request</button>`}</div>`;
}
const waitingApprovals = () => ((mem || {}).approvals || []).filter(a => a.status === "pending");

let seenRequests = null;
function renderInbox() {
  const waiting = waitingApprovals();
  $("#n-wait").hidden = !waiting.length;
  $("#n-wait").textContent = waiting.length;
  setHtml($("#appr-wait"), waiting.map(a => approvalHtml(a)).join("") || `<p class="muted">Nothing waits on a head right now.</p>`);
  for (const id of order) setHtml($(`#pane-${id} [data-ask]`), waiting.filter(a => a.requested_by === (panes[id].who || {}).agent).map(a => approvalHtml(a)).join(""));
  if (seenRequests && view !== "chat") for (const a of waiting) if (!seenRequests.has(a.id)) toast(`New request for the ${a.approver_name}: ${a.target.what}`);
  seenRequests = new Set(waiting.map(a => a.id));
}

function toast(text) {
  const t = document.createElement("button");
  t.type = "button"; t.className = "toast"; t.textContent = text;
  t.onclick = () => { showView("chat"); t.remove(); };
  $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), 9000);
}

function setConn(ok) {
  if (ok) lastOk = Date.now();
  $("#conn").hidden = Date.now() - lastOk < 12000;
}

async function refreshMemory() {
  try {
    const d = await (await fetch(`/api/memory?subject=${encodeURIComponent(cfg.customer.id)}`)).json();
    if (!d.ok) { setConn(false); return; }
    mem = d;
    setConn(true);
    renderMemory();
    renderInbox();
    renderBeats();
    for (const id of order) renderPane(id);
    if (answer && answer.seen !== memoryMark()) { answer.seen = memoryMark(); $("#answer-frame").src = answer.url; }
  } catch (e) { setConn(false); }
}

// ---------- views ----------

const company = () => (cfg.company || {}).name || "Ovenly";
const HASH = {agents: "agents", alone: "without-memory", chat: "chats", mem: "memory", hood: "hood", how: "how"};
const TITLE = {agents: "Agents", alone: "Without shared memory", chat: "Team chats", mem: "Shared memory", hood: "Under the hood", how: "How it's built"};
// A portal without a comparison or a page about its own build leaves those screens out.
const missing = v => (v === "alone" && !cfg.without_memory) || (v === "how" && !cfg.tool_search);
function showView(v) {
  if (missing(v)) v = "chat";
  view = v;
  for (const id of Object.keys(HASH)) $(`#v-${id}`).hidden = id !== v;
  const side = v === "agents" ? "admin" : "work";
  document.querySelectorAll("[data-side]").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.side === side)));
  document.querySelectorAll("#views [data-view]").forEach(b => {
    b.hidden = b.dataset.in !== side;
    if (b.dataset.view === v) b.setAttribute("aria-current", "page"); else b.removeAttribute("aria-current");
  });
  $("#menu").open = false;
  document.title = `${company()} · ${TITLE[v]}`;
  history.replaceState(null, "", `#${HASH[v]}`);
  if (v === "hood") renderHood(); else window.CosWire.stop();
  if (v === "mem" && mem) renderMemory();
  if (v === "alone") renderAlone();
  if (v === "agents") window.CosAgents.load($("#ag-list"), $("#ag-side"));
}
// The same invoice twice: a run of the same agent with no shared memory, and the week's own run once it's played.
let aloneRun = null;
function renderAlone() {
  const w = cfg.without_memory, spec = panes[w.pane].spec;
  const beat = storyBeats().find(b => b.label !== "Opening" && b.runs.some(r => r.pane === w.pane));  // the server picks the same one
  const message = beat.runs.find(r => r.pane === w.pane).message;
  const real = allRuns.filter(r => r.pane === w.pane && r.message === message).pop();
  setHtml($("#v-alone"), window.CosAlone.html({w, spec, message, beat, alone: aloneRun, real, live: liveLine, ready: cfg.model_ready}));
}
async function runAlone() {
  const r = await (await fetch("/api/without-memory", {method: "POST"})).json();
  if (!r.ok) toast(r.message || "That didn't start.");
  await sync();
}
// The same question with every tool listed, then with tool search on. Kept out of the chats, like the run above.
let searchPair = null;
function renderSearch() {
  const t = cfg.tool_search;
  setHtml($("#h-search"), window.CosToolSearch.html({spec: panes[t.pane].spec, message: t.message, pair: searchPair, live: liveLine, ready: cfg.model_ready}));
}
async function runSearch() {
  const r = await (await fetch("/api/tool-search", {method: "POST"})).json();
  if (!r.ok) toast(r.message || "That didn't start.");
  await sync();
}
function showSub(s) {
  for (const id of ["lanes", "appr", "map"]) $(`#s-${id}`).hidden = id !== s;
  document.querySelectorAll("#subtabs [data-sub]").forEach(b => b.setAttribute("aria-selected", String(b.dataset.sub === s)));
  $("#filter").hidden = s !== "lanes";
  if (mem) renderMemory();
}
function showHow(h) {
  for (const id of ["parts", "policy", "tools", "search", "tests"]) $(`#h-${id}`).hidden = id !== h;
  document.querySelectorAll("#hsubtabs [data-hsub]").forEach(b => b.setAttribute("aria-selected", String(b.dataset.hsub === h)));
  if (h === "policy") loadPolicy();
  if (h === "search") renderSearch();
}
// What goes into the shared memory, as the server's pack sets it: three layers and what stays own work.
async function loadPolicy() {
  let d;
  try { d = await (await fetch("/api/policy")).json(); } catch (e) { d = null; }
  if (!d || !d.layers) { setHtml($("#policy"), `<p class="muted small">The server didn't send its list.</p>`); return; }
  setHtml($("#policy"), window.CosHood.policyHtml(d));
}
// The tools that can leave a request waiting on a head, so a head's answer is shown with the run that asked.
const ASKS = new Set(["commitment_record", "commitment_update", "commitment_close", "approval_request", "account_hold"]);
function renderHood(key) {
  const list = allRuns.filter(r => r.done).map(r => {
    const b = beatOf(r), p = panes[r.pane];
    return {key: r.key, pane: r.pane, agent: p.spec.title, used: tools(r).length > 0, message: r.message,
      title: b && b.label !== "Opening" ? b.title : `${p.spec.person}: ${r.message.slice(0, 44)}${r.message.length > 44 ? "..." : ""}`,
      when: b ? `${b.day} ${b.time}` : storyAt((r.events[0] || {}).t), results: JSON.stringify(r.events.filter(e => ASKS.has(e.tool)).map(e => e.result || 0))};
  });
  window.CosWire.show($("#v-hood"), list, mem, key);
}

document.addEventListener("click", ev => {
  const at = s => ev.target.closest(s);
  let t;
  if (!at("#menu")) $("#menu").open = false;
  if (t = at("[data-side]")) showView(t.dataset.side === "admin" ? "agents" : "chat");
  else if (at("#run-alone")) runAlone();
  else if (at("#run-search")) runSearch();
  else if (t = at("[data-view]")) showView(t.dataset.view);
  else if (t = at("[data-sub]")) showSub(t.dataset.sub);
  else if (t = at("[data-hsub]")) showHow(t.dataset.hsub);
  else if (t = at("#filter [data-team]")) { teamFilter = t.dataset.team; renderMemory(); }
  else if (t = at("[data-screen]")) openAnswer(allRuns.find(r => r.key === t.dataset.screen));
  else if (at("#answer-close")) closeAnswer();
  else if (t = at(".hood-link")) { const key = t.dataset.run; showView("hood"); renderHood(key); }
  else if (t = at("[data-request]")) openRequest(t.dataset.request);
  else if (t = at("[data-go]")) setWide(t.dataset.go);
  else if (t = at("[data-beat]")) loadBeat(storyBeats()[+t.dataset.beat]);
  else if (at("#beats-switch")) {
    beatsOn = !beatsOn;
    try { localStorage.setItem("cos-beats", beatsOn ? "on" : "off"); } catch (e) { /* only for this visit */ }
    $("#menu").open = false; sync();
  }
  else if (at("#ask-auditor") || at("#next-aside")) { closeAnswer(); showView("chat"); setWide("auditor"); $("#next-aside").hidden = true; }
  else if (at("#open-screen")) { $("#menu").open = false; window.open(cfg.screens_url, "_blank", "noopener"); }
});

async function boot() {
  cfg = await (await fetch("/api/config")).json();
  const m = $("#model");
  m.textContent = cfg.model_ready ? `${cfg.model} · backup ${cfg.backup_model || "none"}`
    : (cfg.model ? "No model key: set GEMINI_API_KEY in .env" : "No model: set GEMINI_MODEL in .env");
  if (!cfg.model_ready) m.classList.add("bad");
  $("#co-name").textContent = company();
  $(".pmark").textContent = company()[0];
  $("#v-agents h1").textContent = `Who connects to ${company()}'s memory`;
  document.querySelectorAll("#menu [data-view]").forEach(b => { b.hidden = missing(b.dataset.view); });
  if (cfg.ask_aside) $("#ask-auditor").textContent = cfg.ask_aside;
  window.CosWire.setup({company: company(), names: cfg.names, backs: cfg.backs});
  for (const spec of cfg.panes) {
    panes[spec.id] = {spec, who: spec.whoami || {}, runs: [], running: false};
    order.push(spec.id);
    $("#teams").appendChild(paneShell(spec.id));
  }
  const COLORS = {sales: "#D97757", support: "#6F8F72", billing: "#C09A3A", install: "#4F8A8B"};
  setHtml($("#parts"), window.CosHood.partsHtml(cfg.panes.filter(s => !s.aside).map(s => ({name: s.title, color: COLORS[s.id] || "#8A857A"}))));
  setHtml($("#checks"), window.CosHood.checksHtml());
  setHtml($("#tests"), window.CosHood.testsHtml());
  $("#start-over").onclick = async () => {
    if (!confirm("Start over? This empties the shared memory and every chat. The company's records stay.")) return;
    const r = await (await fetch("/api/reset", {method: "POST"})).json();
    if (!r.ok) alert(r.message || "That didn't work.");
    known = null; seenRequests = null; closeAnswer(); $("#menu").open = false;
    await sync(); await refreshMemory();
    current = partOf(nextBeat() || storyBeats()[0]).pane; setWide(null);
  };
  await refreshMemory();
  const start = Object.keys(HASH).find(v => `#${HASH[v]}` === location.hash) || "chat";
  await sync();
  // Open on the chat the story is at: the one a head must answer in, else the one the next beat belongs to.
  const ask = waitingApprovals()[0], next = nextBeat();
  current = (ask && order.find(o => (panes[o].who || {}).agent === ask.requested_by)) || (next ? partOf(next).pane : order[0]);
  setWide(null);
  showView(start);
  addEventListener("hashchange", () => { const v = Object.keys(HASH).find(k => `#${HASH[k]}` === location.hash); if (v && v !== view) showView(v); });
  const loop = async () => { const busy = await sync(); setTimeout(loop, busy ? 700 : 2500); };
  loop();
  setInterval(refreshMemory, 3000);
  setInterval(() => setConn(false), 5000);
}
boot();
}
