const $ = (id) => document.getElementById(id);
const thread = $("thread"), input = $("input"), form = $("form"), sendBtn = form.querySelector(".send");
const LABEL = { answered: "Answered", partial: "Partly answered", not_covered: "Not in help centre", refused: "Can't do that" };

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
function scroll() { thread.scrollTop = thread.scrollHeight; }

async function openArticle(id) {
  const a = await (await fetch("/api/article/" + id)).json();
  $("dTitle").textContent = a.title;
  $("dMeta").textContent = `${a.id} · last updated ${a.updated}`;
  const body = $("dBody");
  body.replaceChildren(document.createTextNode(a.body));
  if (a.outdated_by) body.append(el("div", "stale", `Out of date: replaced by ${a.outdated_by}. The bot never uses this article.`));
  $("drawer").hidden = false;
}

function addUser(text) {
  $("welcome")?.remove();
  thread.append(el("div", "msg user", text));
  scroll();
}

function addBot(r) {
  const m = el("div", "msg bot");
  m.append(el("span", "badge " + r.status, LABEL[r.status] || r.status));
  m.append(el("div", "", r.answer));
  if (r.declined_promise) m.append(el("div", "note", "I can't promise or confirm this. The answer above is what the help centre says."));
  if (r.demo_miss) m.append(el("div", "note", "Offline mode only has stored answers for the 60 sample questions. Set GEMINI_API_KEY to ask other questions."));
  if (r.sources.length) {
    const s = el("div", "sources");
    s.append(el("span", "", "Source:"));
    r.sources.forEach((x) => {
      const b = el("button", "src");
      b.type = "button";
      b.append(el("b", "", x.id), document.createTextNode(x.title));
      b.onclick = () => openArticle(x.id);
      s.append(b);
    });
    m.append(s);
  }
  thread.append(m);
  scroll();
}

async function ask(q) {
  if (!q.trim()) return;
  addUser(q);
  input.value = "";
  sendBtn.disabled = true;
  const typing = el("div", "msg bot");
  typing.innerHTML = '<div class="typing"><i></i><i></i><i></i></div>';
  thread.append(typing);
  scroll();
  try {
    const res = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q }) });
    typing.remove();
    addBot(await res.json());
  } catch {
    typing.remove();
    addBot({ status: "not_covered", answer: "Something went wrong. Please try again.", sources: [] });
  }
  sendBtn.disabled = false;
  input.focus();
}

form.onsubmit = (e) => { e.preventDefault(); ask(input.value); };
$("dClose").onclick = () => ($("drawer").hidden = true);

$("reportBtn").onclick = async () => {
  const s = await (await fetch("/api/report")).json();
  $("dTitle").textContent = "Run report";
  $("dMeta").textContent = `All ${s.total} sample questions`;
  const body = $("dBody");
  body.replaceChildren();
  const grid = el("div", "stats");
  [["Answered", s.answered], ["Could not answer", s.could_not_answer], ["Not in help centre", s.not_covered], ["Promises declined", s.promises_declined]]
    .forEach(([k, v]) => { const c = el("div", "stat"); c.append(el("b", "", v), el("span", "", k)); grid.append(c); });
  body.append(grid, el("p", "note", "Not answered: " + (s.unanswered_ids.join(", ") || "none")));
  $("drawer").hidden = false;
};

fetch("/api/meta").then((r) => r.json()).then((m) => {
  $("mode").textContent = m.live ? "Live model · answers from " + m.articles + " articles" : "Offline demo · answers from " + m.articles + " articles";
  m.suggestions.forEach((q) => { const c = el("button", "chip", q); c.type = "button"; c.onclick = () => ask(q); $("chips").append(c); });
});
input.focus();
