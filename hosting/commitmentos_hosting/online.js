// Only online. Two differences from the laptop, both kept out of the portal's own code:
// - An agent's reply runs inside the request that asked for it, so that request answers late. The page
//   carries on after a moment and follows the run through /api/state, as it always does.
// - The page asks for news every few seconds. Vercel's free plan counts each question, so while nothing
//   is running an answer is reused for a little longer, and a hidden tab asks nothing.
(() => {
const real = window.fetch.bind(window);
const REUSE = {"/api/state": 5000, "/api/memory?subject=cust-nimbus": 5000};
const RUNS = new Set(["/api/run", "/api/without-memory"]);
const kept = new Map();
let busy = false;
const json = (text, status = 200) => new Response(text, {status, headers: {"Content-Type": "application/json"}});
const later = ms => new Promise(done => setTimeout(done, ms));

window.fetch = async (url, opt) => {
  if (opt && opt.method && opt.method !== "GET") {
    const asked = real(url, opt);
    asked.catch(() => {});
    try { return await (RUNS.has(url) ? Promise.race([asked, later(1200).then(() => json('{"ok":true}'))]) : asked); }
    finally { kept.clear(); if (RUNS.has(url)) busy = true; }
  }
  if (!(url in REUSE)) return real(url, opt);
  const old = kept.get(url);
  if (old && (busy ? Date.now() - old.at < 1000 : document.hidden || Date.now() - old.at < REUSE[url])) return json(old.text);
  const got = await real(url, opt), text = await got.text();
  if (got.ok) {
    if (url === "/api/state") {
      const all = JSON.parse(text), now = [...all.runs, all.alone].some(r => r && !r.done);
      if (busy && !now) kept.clear();
      busy = now;
    }
    kept.set(url, {at: Date.now(), text});
  }
  return json(text, got.status);
};
// Coming back to the tab, or pressing Approve in the screen beside the chat, should show at once.
document.addEventListener("visibilitychange", () => { if (!document.hidden) kept.clear(); });
document.addEventListener("load", ev => { if (ev.target.tagName === "IFRAME") kept.clear(); }, true);
})();
