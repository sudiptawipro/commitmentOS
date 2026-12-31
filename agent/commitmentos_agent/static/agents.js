// The Admin side of the portal: who connects to this company's memory, what each agent may do, and letting one more in.
(() => {
const {esc} = window.CosSteps;
let data = null, chosen = null, side = null, listEl = null;
let fresh = null;    // the new agent's token and command, held only on this page and only until it reloads
let calls = null, busy = "", problem = "";

const KINDS = {Sales: "promises, plans and notes", "Customer care": "promises, decisions and notes", Finance: "decisions, plans and notes", Installation: "plans and notes"};
function limits(a) {
  if (a.limits) return [a.limits.may, a.limits.not];
  const may = ["Read the shared memory and records", "Show a screen beside the chat"], not = [];
  if (a.may_write) may.push(`Write ${KINDS[a.team] || "notes"}`); else not.push("Write or change anything");
  (a.rights.includes("billing") ? may : not).push("Send invoices", "Put an account on hold");
  (a.rights.includes("install_areas") ? may : not).push("Change the install areas");
  not.push("Approve a request, only a head can");
  return [may, not];
}
const everyone = () => [...data.agents, ...(data.joiner ? [{...data.joiner, id: "joiner", connected: data.joiner.joined}] : [])];

function render() {
  if (!data) return;
  const rows = everyone();
  if (!rows.some(a => a.id === chosen)) chosen = data.joiner ? "joiner" : rows[0].id;
  listEl.innerHTML = rows.map(a => {
    const face = a.id === "joiner" ? `<i class="agface" aria-hidden="true">W</i>` : `<img class="agface" src="/static/face-${esc(a.id)}.svg" alt="">`;
    const where = a.id === "joiner" ? `${a.team}, runs in ${a.client}` : a.id === "auditor" ? `${a.person}, reads only${data.ask_aside ? "" : ", in Claude Desktop"}` : `${a.person}, ${a.team}`;
    const state = a.id === "joiner" && !a.joined ? `<span class="muted">Not joined yet</span>`
      : a.connected ? `<span class="okdot">${a.id === "joiner" ? "Joined" : "Connected"}</span>` : `<span class="nodot">Not connected</span>`;
    return `<button type="button" class="agrow" data-agent="${esc(a.id)}" aria-pressed="${a.id === chosen}">${face}<span><b>${esc(a.name)}</b><small>${esc(where)}</small><small class="tok">${esc(a.token) || "No token"}</small></span>${state}</button>`;
  }).join("");
  const a = rows.find(x => x.id === chosen);
  const [may, not] = limits(a);
  const ul = xs => `<ul>${xs.map(x => `<li>${esc(x)}</li>`).join("")}</ul>`;
  side.innerHTML = `<h2>${esc(a.name)}</h2>${a.problem ? `<p class="bad">${esc(a.problem)}</p>` : ""}
    <div class="aglimits"><div><h3>It may</h3>${ul(may)}</div><div><h3>It may not</h3>${ul(not)}</div></div>
    <p class="muted small">${esc(data.company)}'s pack sets this. The server checks it on every call, whatever the agent asks for.</p>
    ${a.id === "joiner" ? joinerHtml(a) : a.id === "auditor" ? desktopHtml() : `<h3>Where it works</h3><p>In Team chats, started by ${esc(a.person)}. It runs on Gemini and reaches the memory only over MCP.</p>`}`;
}

function joinerHtml(a) {
  const err = problem ? `<p class="bad" role="alert">${esc(problem)}</p>` : "";
  if (!a.joined) return `<h3>Let it in</h3><p>It gets a token of its own. The server starts again with it, which takes a few seconds, and the memory stays as it is.</p>
    <button type="button" class="deep" data-join ${busy ? "disabled" : ""}>${busy === "join" ? "Letting it in" : "Create its token"}</button>${err}`;
  const command = fresh ? fresh.command : `claude mcp add --transport http commitmentos ${data.server_url} --header "Authorization: Bearer ${a.token}"`;
  const rows = (calls || []).map(c => {
    const r = c.result, no = r.ok === false;
    const said = no ? `Stopped. ${(r.error || {}).message || ""}` : c.tool === "whoami" ? `${r.name}, ${a.team}` : c.tool === "memory_check" ? `Read what the other teams wrote: ${r.count} ${r.count === 1 ? "item" : "items"}` : "Done";
    return `<div class="agcall"><code>${esc(c.tool)}</code><span class="${no ? "bad" : ""}">${esc(said)}</span></div>`;
  }).join("");
  return `<h3>Connect it from Claude Code</h3><div class="agcode"><code>${esc(command)}</code>${fresh ? `<button type="button" data-copy="command">Copy</button>` : ""}</div>
    <p class="muted small">The token is in .env on this computer.</p>
    <h3>Its first calls</h3>${rows || `<p>Who am I, what do the others remember, and one thing it may not do.</p>`}
    <button type="button" class="${calls ? "" : "deep"}" data-calls ${busy ? "disabled" : ""}>${busy === "calls" ? "Calling the server" : calls ? "Make them again" : "Make its first calls"}</button>
    <span class="muted small">Real calls, made here with this agent's own token.</span>${err}`;
}
function desktopHtml() {
  if (data.ask_aside) return `<h3>Where it works</h3><p>In this portal: Menu, ${esc(data.ask_aside)}.</p>`;
  if (!data.desktop) return `<h3>Where it works</h3><p>In Claude Desktop, or from Menu, Ask the auditor.</p>`;
  return `<h3>Connect it from Claude Desktop</h3><div class="agcode tall"><code>${esc(JSON.stringify(data.desktop, null, 2))}</code><button type="button" data-copy="desktop">Copy</button></div>
    <p class="muted small">Goes in Claude Desktop's settings file. It holds no token: the connector reads it from .env.</p>`;
}

async function refresh() {
  try { data = await (await fetch("/api/agents")).json(); } catch (e) { return; }
  render();
}
async function post(path, name, then) {
  busy = name; problem = ""; render();
  let out;
  try { out = await (await fetch(path, {method: "POST"})).json(); } catch (e) { out = {ok: false, message: "The portal didn't answer."}; }
  busy = "";
  if (out.ok) then(out); else problem = out.message || "That didn't work.";
  await refresh();
}
document.addEventListener("click", async ev => {
  if (!side || !side.contains(ev.target) && !listEl.contains(ev.target)) return;
  const at = s => ev.target.closest(s);
  let t;
  if (t = at("[data-agent]")) { chosen = t.dataset.agent; render(); }
  else if (at("[data-join]")) post("/api/joiner", "join", out => { fresh = out; calls = null; });
  else if (at("[data-calls]")) post("/api/joiner/first-calls", "calls", out => { calls = out.calls; });
  else if (t = at("[data-copy]")) {
    const text = t.dataset.copy === "command" ? fresh.command : JSON.stringify(data.desktop, null, 2);
    try { await navigator.clipboard.writeText(text); t.textContent = "Copied"; } catch (e) { t.textContent = "Select it to copy"; }
  }
});
window.CosAgents = {load(list, detail) { listEl = list; side = detail; if (!data) list.innerHTML = `<p class="muted pad">Asking the server who connects...</p>`; refresh(); }};
})();
