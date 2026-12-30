// "Without shared memory": the same agent, model and message, once with its memory tools taken away and once in
// the week itself. Every figure is read from what invoice_send answered, so if a run goes another way it says so.
window.CosAlone = (() => {
  const {esc} = window.CosSteps;
  const rupees = n => `₹${Number(n).toLocaleString("en-IN")}`;
  const sent = run => {
    const got = ((run || {}).events || []).filter(e => e.kind === "tool_result" && e.tool === "invoice_send" && (e.result || {}).ok !== false).pop();
    return got ? got.result.invoice : null;
  };
  const charged = (inv, item) => (inv.sent_lines || []).filter(l => l.item === item).reduce((n, l) => n + l.amount, 0);

  function slip(inv, item) {
    const kept = new Set((inv.sent_lines || []).map(l => l.item));
    const rows = inv.lines.map(l => kept.has(l.item)
      ? `<div class="${l.item === item ? "wrong" : ""}"><span>${esc(l.what || l.item)}</span><span>${rupees(l.amount)}</span></div>`
      : `<div class="gone"><span>${esc(l.what || l.item)}</span><span>Free, as promised</span></div>`).join("");
    return `<div class="al-slip"><div><span>Invoice ${esc(inv.number)}, as it was sent</span></div>${rows}<div class="sum"><span>Total</span><span>${rupees(inv.sent_total)}</span></div></div>`;
  }
  function reply(spec, run, live) {
    if (!run) return "";
    return !run.done ? `<div class="bubble agent typing"><span class="who">${esc(spec.title)}</span><span class="muted">${esc(live(run))}</span></div>`
      : `<div class="bubble agent${run.error ? " bad" : ""}"><span class="who">${esc(spec.title)}</span>${esc(run.error ? `Sorry, I couldn't finish that. ${run.error}` : run.reply || "Done.")}</div>`;
  }
  function verdict(run, item) {
    if (!run || !run.done || run.error) return "";
    const inv = sent(run);
    if (!inv) return `<p class="al-end">This time the agent didn't send the invoice.</p>`;
    const n = charged(inv, item);
    return slip(inv, item) + (n ? `<p class="al-end no">Nimbus is charged ${rupees(n)} for what Ravi promised free.</p>`
      : `<p class="al-end yes">Ravi's promise is kept.</p>`);
  }
  function html({w, spec, message, beat, alone, real, live, ready}) {
    const busy = alone && !alone.done;
    const go = busy ? "" : `<button type="button" id="run-alone" class="${alone ? "" : "primary"}"${ready ? "" : " disabled"}>${alone ? "Send it again" : "Send it without shared memory"}</button>`;
    return `<div class="al-top"><h1>One invoice, with and without shared memory</h1>
      <p class="muted">The same agent, model and message. Without shared memory, its memory tools are taken away and it works on a separate copy of the records.</p>
      <div class="bubble me"><span class="who">${esc(spec.person)}, both times</span>${esc(message)}</div></div>
      <div class="al-two"><section class="card2 al-side"><div class="al-h"><h2>Without shared memory</h2>${alone ? go : ""}</div><p class="al-know">${esc(w.before)}</p>
        ${reply(spec, alone, live)}${verdict(alone, w.item)}${alone ? "" : go}</section>
      <section class="card2 al-side"><h2>With CommitmentOS</h2><p class="al-know">Ravi's promise is in the shared memory, where every agent looks before it acts.</p>
        ${real ? reply(spec, real, live) + verdict(real, w.item)
          : `<p class="muted">Play the week up to ${esc(beat.label)}, and the same invoice shows here.</p><button type="button" data-view="chat">Go to the team chats</button>`}</section></div>`;
  }
  return {html};
})();
