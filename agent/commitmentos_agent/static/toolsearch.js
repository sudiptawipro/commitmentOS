// Tool search: one question, answered once with every tool listed and once with tool search on.
// Every figure is read from the two runs, so the table says so when tool search costs more.
window.CosToolSearch = (() => {
  const {esc, secs, totals} = window.CosSteps;
  const num = n => Number(n).toLocaleString("en-IN");
  const ok = run => run && run.done && !run.error;

  function facts(run) {
    if (!run) return null;
    const start = run.events.find(e => e.kind === "run_start") || {};
    const choices = run.events.filter(e => e.kind === "model_choice");
    const sum = totals(run.events) || {};
    return {
      listed: (start.shown || start.tools || []).length,
      first: ((choices[0] || {}).usage || {}).tokens_in,
      all: sum.tokens_in,
      turns: choices.length,
      ms: sum.total_ms,
      used: run.events.filter(e => e.kind === "tool_call").map(e => e.tool),
    };
  }
  const cell = v => v === undefined || v === null || v === 0 ? `<span class="muted">Not reported</span>` : esc(v);
  function row(name, off, on, say) {
    return `<tr><th scope="row">${esc(name)}</th><td>${off ? cell(say(off)) : ""}</td><td>${on ? cell(say(on)) : ""}</td></tr>`;
  }
  function verdict(off, on) {
    if (!off.all || !on.all || !off.first || !on.first) return "";
    const pct = (a, b) => Math.round(Math.abs(a - b) / a * 100);
    const first = on.first < off.first ? `The first call reads ${pct(off.first, on.first)}% fewer tokens with tool search.`
      : "The first call reads no fewer tokens with tool search.";
    const whole = on.all < off.all ? `Over the whole answer it reads ${pct(off.all, on.all)}% fewer.`
      : on.all > off.all ? `Over the whole answer it reads ${pct(off.all, on.all)}% more, because looking tools up takes extra turns. That is why it is off here: it pays with many more tools than ${off.listed}.`
        : "Over the whole answer it comes to the same.";
    return `<p class="al-end">${esc(first)} ${esc(whole)}</p>`;
  }
  const reply = (run, live) => !run ? "" : !run.done ? `<span class="muted">${esc(live(run))}</span>`
    : esc(run.error ? `Didn't finish. ${run.error}` : run.reply || "");

  function html({spec, message, pair, live, ready}) {
    const {off, on, running} = pair || {};
    const a = facts(off), b = facts(on);
    const button = `<button type="button" id="run-search" class="${off ? "" : "primary"}"${ready && !running ? "" : " disabled"}>${running ? "Asking" : off ? "Ask both ways again" : "Ask both ways"}</button>`;
    const table = off ? `<div class="tw"><table class="tt ts"><thead><tr><th></th><th>Every tool listed</th><th>Tool search on</th></tr></thead><tbody>
      ${row("Tools the model is shown", a, b, f => f.listed)}
      ${row("Tokens read, first call", ok(off) ? a : null, ok(on) ? b : null, f => f.first && num(f.first))}
      ${row("Tokens read, whole answer", ok(off) ? a : null, ok(on) ? b : null, f => f.all && num(f.all))}
      ${row("Model calls", a, b, f => f.turns)}
      ${row("Time", ok(off) ? a : null, ok(on) ? b : null, f => secs(f.ms))}
      ${row("Tools it ran", a, b, f => f.used.join(", ") || "None yet")}
      <tr><th scope="row">Answer</th><td>${reply(off, live)}</td><td>${reply(on, live)}</td></tr></tbody></table></div>` : "";
    return `<p class="tl">Normally every tool's description goes to the model on every call. With tool search, the model sees three tools and looks up the others when it needs them. The server checks each call the same way in both.</p>
      <div class="al-h"><div class="bubble me"><span class="who">${esc(spec.person)}, both times</span>${esc(message)}</div>${button}</div>
      ${table}${ok(off) && ok(on) ? verdict(a, b) : ""}`;
  }
  return {html};
})();
