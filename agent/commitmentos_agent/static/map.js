// The Map: what the graph holds and how it connects, drawn from the same read as the columns. No library.
(() => {
const {esc} = window.CosSteps;
const STYLE = {record: ["#EFEBDD", "#A39F8E", 17], customer: ["#EFEBDD", "#A39F8E", 27], item: ["#F6D5C6", "#D97757", 21], agent: ["#FFFFFF", "#6B6A65", 14], head: ["#DCEADB", "#5C8A55", 14]};
const LINK = {wrote: "wrote", about: "about", for: "belongs to", agreed: "approved by", waits: "waits on", on: "is about"};
let places = {}, chosen = null, last = "", shown = null;

function graph(d, label) {
  const names = d.names || {}, nodes = new Map(), links = [];
  const add = (id, type, text, more) => { if (!nodes.has(id)) nodes.set(id, {id, type, text, ...more}); };
  const recs = Object.fromEntries((d.records || []).map(r => [r.id, r]));
  const record = id => {
    const r = recs[id];
    if (!r || nodes.has(id)) return;
    add(id, r.type === "Customer" ? "customer" : "record", label(r), {record: r});
    for (const f of r.for || []) if (recs[f]) { record(f); links.push([id, "for", f]); }
  };
  for (const c of d.live || []) add(c.id, "item", c.what, {item: c});
  for (const c of d.live || []) {
    if (c.made_by) { add(c.made_by, "agent", names[c.made_by] || c.made_by); links.push([c.made_by, "wrote", c.id]); }
    for (const id of c.about || []) if (recs[id]) { record(id); links.push([c.id, "about", id]); }
    if (c.on && nodes.has(c.on)) links.push([c.id, "on", c.on]);
    if (c.agreed_by) { add(c.agreed_by, "head", names[c.agreed_by] || c.agreed_by); links.push([c.id, "agreed", c.agreed_by]); }
  }
  for (const a of d.approvals || []) if (a.status === "pending" && a.target && nodes.has(a.target.id)) {
    add(a.approver, "head", a.approver_name); links.push([a.target.id, "waits", a.approver]);
  }
  return {nodes: [...nodes.values()], links};
}

// Springs along the links, a push between every pair, then a last pass that keeps the labels apart.
function layout(g, W, H) {
  const P = {}, n = g.nodes.length;
  g.nodes.forEach((v, i) => {
    const a = i * 2.39996, r = 40 + 190 * Math.sqrt((i + 1) / n);  // a spiral, so the same graph always starts the same way
    const old = places[v.id];
    P[v.id] = old ? {...old} : {x: W / 2 + r * Math.cos(a) * 1.4, y: H / 2 + r * Math.sin(a)};
  });
  const rest = Math.min(150, Math.sqrt(W * H / Math.max(n, 6)) * .62);
  for (let step = 0; step < 500; step++) {
    const heat = 14 * (1 - step / 500) + .4, F = {};
    for (const v of g.nodes) F[v.id] = {x: (W / 2 - P[v.id].x) * .012, y: (H / 2 - P[v.id].y) * .03};
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
      const a = g.nodes[i].id, b = g.nodes[j].id, dx = P[a].x - P[b].x || .1, dy = P[a].y - P[b].y || .1, q = dx * dx + dy * dy, f = rest * rest * 1.5 / q;
      F[a].x += dx * f; F[a].y += dy * f; F[b].x -= dx * f; F[b].y -= dy * f;
    }
    for (const [a, , b] of g.links) {
      const dx = P[b].x - P[a].x, dy = P[b].y - P[a].y, len = Math.hypot(dx, dy) || 1, f = (len - rest) * .09;
      F[a].x += dx / len * f * 5; F[a].y += dy / len * f * 5; F[b].x -= dx / len * f * 5; F[b].y -= dy / len * f * 5;
    }
    for (const v of g.nodes) { const f = F[v.id], len = Math.hypot(f.x, f.y) || 1, m = Math.min(len, heat); P[v.id].x += f.x / len * m; P[v.id].y += f.y / len * m; }
  }
  const xs = Object.values(P).map(p => p.x), ys = Object.values(P).map(p => p.y), lo = [Math.min(...xs), Math.min(...ys)], span = [Math.max(...xs) - lo[0] || 1, Math.max(...ys) - lo[1] || 1];
  const mx = 78, top = 34, low = 62, sx = Math.min((W - 2 * mx) / span[0], 1.7), sy = Math.min((H - top - low) / span[1], 1.7);
  for (const p of Object.values(P)) { p.x = W / 2 + (p.x - lo[0] - span[0] / 2) * sx; p.y = top + (H - top - low) / 2 + (p.y - lo[1] - span[1] / 2) * sy; }
  for (let step = 0; step < 260; step++) for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
    const a = P[g.nodes[i].id], b = P[g.nodes[j].id], ox = 148 - Math.abs(a.x - b.x), oy = 78 - Math.abs(a.y - b.y);
    if (ox <= 0 || oy <= 0) continue;
    if (ox / 148 < oy / 78) { const s = (a.x < b.x ? -1 : 1) * ox * .25; a.x += s; b.x -= s; } else { const s = (a.y < b.y ? -1 : 1) * oy * .25; a.y += s; b.y -= s; }
    for (const p of [a, b]) { p.x = Math.max(mx, Math.min(W - mx, p.x)); p.y = Math.max(top, Math.min(H - low, p.y)); }
  }
  places = P;
}

function wrap(text) {
  const out = [""];
  for (const w of text.split(" ")) {
    if ((out[out.length - 1] + " " + w).trim().length <= 19) out[out.length - 1] = (out[out.length - 1] + " " + w).trim();
    else if (out.length < 2) out.push(w); else { out[1] = out[1].replace(/[,;.]?$/, "…"); break; }
  }
  return out.filter(Boolean);
}

function paint(box, side) {
  const {g, W, H, d} = shown;
  const near = new Set([chosen]);
  for (const [a, , b] of g.links) if (a === chosen || b === chosen) { near.add(a); near.add(b); }
  const byId = Object.fromEntries(g.nodes.map(v => [v.id, v]));
  const edge = ([a, kind, b]) => {
    const p = places[a], q = places[b], hot = a === chosen || b === chosen, len = Math.hypot(q.x - p.x, q.y - p.y) || 1;
    const ux = (q.x - p.x) / len, uy = (q.y - p.y) / len, ra = STYLE[byId[a].type][2] + 2, rb = STYLE[byId[b].type][2] + 5;
    const line = `<line class="${hot ? "hot" : ""}${kind === "waits" ? " waits" : ""}" x1="${p.x + ux * ra}" y1="${p.y + uy * ra}" x2="${q.x - ux * rb}" y2="${q.y - uy * rb}" marker-end="url(#m-${hot ? "hot" : "arrow"})"/>`;
    return [hot, line, hot && len > 120 ? `<text class="el" x="${(p.x + q.x) / 2}" y="${(p.y + q.y) / 2 + 4}">${LINK[kind]}</text>` : ""];
  };
  const drawn = g.links.map(edge).sort((a, b) => a[0] - b[0]);
  const node = v => {
    const p = places[v.id], [fill, stroke, r] = STYLE[v.type];
    return `<g class="nd${near.has(v.id) ? "" : " far"}${v.id === chosen ? " pick" : ""}" data-node="${esc(v.id)}" tabindex="0" role="button" aria-label="${esc(v.text)}">
      <circle cx="${p.x}" cy="${p.y}" r="${r}" fill="${fill}" stroke="${stroke}"${v.item && v.item.status === "pending" ? ' stroke-dasharray="4 3"' : ""}/>
      ${wrap(v.text).map((t, i) => `<text x="${p.x}" y="${p.y + r + 16 + i * 15}">${esc(t)}</text>`).join("")}</g>`;
  };
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="group" aria-label="What is stored, and how it connects"><defs>
      <marker id="m-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L8 4L0 8z" fill="#C9C5B6"/></marker>
      <marker id="m-hot" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto"><path d="M0 0L8 4L0 8z" fill="#D97757"/></marker></defs>
    ${drawn.map(x => x[1]).join("")}${g.nodes.map(node).join("")}${drawn.map(x => x[2]).join("")}</svg>
    <div class="mapkey"><span style="--c:#EFEBDD;--s:#A39F8E">${esc(document.getElementById("co-name").textContent)}'s records</span><span style="--c:#F6D5C6;--s:#D97757">Written by agents</span><span style="--c:#fff;--s:#6B6A65">Agents</span><span style="--c:#DCEADB;--s:#5C8A55">Heads</span></div>`;
  const v = byId[chosen], c = v.item || {}, r = v.record || {};
  const facts = [["Kind", c.kind], ["Status", (c.status || r.status || "").replace(/_/g, " ")], ["Worth", c.value ? window.CosSteps.rupees(c.value) : ""], ["Why", c.reason], ["Until", c.ends_when], ["When", c.happens_when], ["Heard from", c.heard_from], ["Id", v.id]].filter(x => x[1]);
  const rel = g.links.filter(l => l[0] === chosen || l[2] === chosen).map(([a, kind, b]) => `<p>${a === chosen ? `<span>${LINK[kind]}</span> ${esc(byId[b].text)}` : `${esc(byId[a].text)} <span>${LINK[kind]}</span> this`}</p>`).join("");
  side.innerHTML = `<h2>${esc(v.text)}</h2><dl>${facts.map(([a, b]) => `<dt>${a}</dt><dd>${esc(b)}</dd>`).join("")}</dl><div class="maprel">${rel}</div>
    <p class="muted small">Read from the graph just now: ${g.nodes.length} nodes, ${g.links.length} relationships.</p>`;
}

function draw(box, side, d, label) {
  if (!box.clientWidth) return;
  const g = graph(d, label), W = Math.round(box.clientWidth), H = Math.round(Math.max(380, box.clientHeight - 46));
  side.hidden = !(d.live || []).length;
  if (side.hidden) { box.innerHTML = `<p class="muted pad">The map draws itself as the agents write.</p>`; last = ""; places = {}; return; }
  const mark = JSON.stringify([g.links, g.nodes.map(v => [v.id, v.text, (v.item || {}).status, (v.item || {}).version]), W, H]);
  if (mark === last) return;
  if (!shown || shown.W !== W || shown.H !== H) places = {};
  last = mark; shown = {g, W, H, d};
  if (!g.nodes.some(v => v.id === chosen)) chosen = (d.live[d.live.length - 1] || {}).id;
  layout(g, W, H);
  paint(box, side);
  const pick = ev => { const t = ev.target.closest("[data-node]"); if (t && (ev.type === "click" || ev.key === "Enter")) { chosen = t.dataset.node; paint(box, side); } };
  box.onclick = pick; box.onkeydown = pick;
}
window.CosMap = {draw};
})();
