// Add a customer: everyone CommitmentOS could be for, then one of them opened up. Uses $, fail and setUp from page.html.
// To open one kind from elsewhere: choose("equipment"). To go back to the full list: chooseAgain().
let kinds = [];
let chosen = "equipment";

const node = (tag, props, ...kids) => { const el = Object.assign(document.createElement(tag), props); el.append(...kids); return el; };
const pair = (name, text) => node("div", {}, node("dt", {textContent: name}), node("dd", {textContent: text}));

function kindCard(k) {
  const card = node("button", {type: "button", className: `kind${k.ready ? " can" : ""}`},
    node("b", {textContent: k.name}), node("span", {className: "m", textContent: k.line}));
  if (k.ready) card.append(node("span", {className: "ok", textContent: `Set up today with ${k.company}`}));
  card.onclick = () => { fail($("err")); choose(k.id); scrollTo(0, 0); $("kindTitle").focus(); };
  return node("li", {}, card);
}

function chooseAgain() {
  fail($("err"));
  $("choose").hidden = false; $("chosen").hidden = true;
}

function choose(id) {
  const k = kinds.find(x => x.id === id);
  chosen = id;
  $("choose").hidden = true; $("chosen").hidden = false;
  $("kindTitle").textContent = k.name;
  $("kindLine").textContent = k.ready ? k.line : `${k.line}\nThis is an example, and can't be set up yet.`;
  $("form").hidden = !k.ready;
  $("co").value = k.company; $("admin").value = k.admin; $("go").textContent = `Set up ${k.company}`;
  $("without").textContent = k.without; $("with").textContent = k.with;
  $("who").replaceChildren(...k.who.map(w => node("span", {className: "chip", textContent: w})));
  $("topicsTitle").textContent = k.ready ? `What ${k.company}'s shared memory keeps` : "What its shared memory could keep";
  $("topicsSub").textContent = k.ready ? "These become the columns of its shared memory." : "Each kind of customer would start with its own topics.";
  $("topicList").replaceChildren(...k.topics.map(t => pair(t.name, t.example)));
  $("also").textContent = k.also; $("also").hidden = !k.also;
}

async function loadOfferings() {
  const all = await (await fetch("/api/offerings")).json();
  kinds = [...all.industries, ...all.groups];
  $("offers").replaceChildren(...all.offers.map(o => pair(o.name, o.text)));
  $("industries").replaceChildren(...all.industries.map(kindCard));
  $("groups").replaceChildren(...all.groups.map(kindCard));
  choose(chosen);
}

document.addEventListener("click", ev => { if (ev.target.closest('[data-go="add"]')) chooseAgain(); });
