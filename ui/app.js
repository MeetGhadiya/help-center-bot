const $ = (id) => document.getElementById(id);
const thread = $("thread"), input = $("input"), form = $("form"), sendBtn = form.querySelector(".send");
const newChatBtn = $("newChatBtn"), welcomeTemplate = $("welcomeTemplate");
const HISTORY_KEY = "hearth-fibre-chat-history";
const ACTIVE_CHAT_KEY = "hearth-fibre-active-chat";
const THEME_KEY = "hearth-fibre-theme";
const LABEL = { answered: "Answered", partial: "Partly answered", not_covered: "Not in help centre", refused: "Can't do that" };
let suggestions = [];
let requestId = 0;
localStorage.removeItem(HISTORY_KEY);
localStorage.removeItem(ACTIVE_CHAT_KEY);
let chats = [];
let activeChatId = null;
let messages = [];

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
function scroll() { thread.scrollTop = thread.scrollHeight; }

function showWelcome() {
  thread.replaceChildren(welcomeTemplate.content.cloneNode(true));
  thread.scrollTop = 0;
  const chips = $("chips");
  suggestions.forEach((question) => {
    const chip = el("button", "chip", question);
    chip.type = "button";
    chip.onclick = () => ask(question);
    chips.append(chip);
  });
}

function resetChat() {
  requestId += 1;
  sendBtn.disabled = false;
  activeChatId = null;
  messages = [];
  localStorage.removeItem(ACTIVE_CHAT_KEY);
  input.value = "";
  $("drawer").hidden = true;
  $("historyDrawer").hidden = true;
  showWelcome();
  input.focus();
}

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
  messages.push({ role: "user", text });
  saveActiveChat();
  scroll();
}

function createBotMessage(r) {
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
  return m;
}

function addBot(r) {
  thread.append(createBotMessage(r));
  messages.push({ role: "bot", response: r });
  saveActiveChat();
  scroll();
}

function saveActiveChat() {
  if (!messages.length) return;
  const firstQuestion = messages.find((message) => message.role === "user")?.text || "New chat";
  activeChatId ||= `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
  const existing = chats.find((chat) => chat.id === activeChatId);
  const chat = {
    id: activeChatId,
    title: firstQuestion.length > 52 ? firstQuestion.slice(0, 49) + "…" : firstQuestion,
    updatedAt: new Date().toISOString(),
    messages,
  };
  if (existing) Object.assign(existing, chat);
  else chats.push(chat);
  chats.sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
  localStorage.setItem(HISTORY_KEY, JSON.stringify(chats));
  localStorage.setItem(ACTIVE_CHAT_KEY, activeChatId);
}

function openChat(chat) {
  activeChatId = chat.id;
  messages = chat.messages;
  localStorage.setItem(ACTIVE_CHAT_KEY, activeChatId);
  $("welcome")?.remove();
  $("drawer").hidden = true;
  $("historyDrawer").hidden = true;
  thread.replaceChildren();
  messages.forEach((message) => {
    if (message.role === "user") thread.append(el("div", "msg user", message.text));
    else if (message.role === "bot") thread.append(createBotMessage(message.response));
  });
  scroll();
  input.focus();
}

function renderHistory() {
  const list = $("historyList");
  list.replaceChildren();
  if (!chats.length) {
    list.append(el("p", "history-empty", "Your saved chats will appear here."));
    return;
  }
  chats.forEach((chat) => {
    const item = el("button", "history-item");
    item.type = "button";
    item.append(
      el("span", "history-title", chat.title),
      el("span", "history-date", new Date(chat.updatedAt).toLocaleString())
    );
    item.onclick = () => openChat(chat);
    list.append(item);
  });
}

function startNewChat() {
  if (messages.length) saveActiveChat();
  resetChat();
}

function showHistory() {
  $("drawer").hidden = true;
  renderHistory();
  $("historyDrawer").hidden = false;
}

async function ask(q) {
  if (!q.trim() || sendBtn.disabled) return;
  const currentRequest = ++requestId;
  addUser(q);
  input.value = "";
  sendBtn.disabled = true;
  const typing = el("div", "msg bot");
  typing.innerHTML = '<div class="typing"><i></i><i></i><i></i></div>';
  thread.append(typing);
  scroll();
  try {
    const res = await fetch("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q }) });
    if (currentRequest !== requestId) return;
    typing.remove();
    addBot(await res.json());
  } catch {
    if (currentRequest !== requestId) return;
    typing.remove();
    addBot({ status: "not_covered", answer: "Something went wrong. Please try again.", sources: [] });
  } finally {
    if (currentRequest === requestId) sendBtn.disabled = false;
  }
  if (currentRequest === requestId) input.focus();
}

form.onsubmit = (e) => { e.preventDefault(); ask(input.value); };
$("dClose").onclick = () => ($("drawer").hidden = true);
$("historyBtn").onclick = showHistory;
$("historyClose").onclick = () => ($("historyDrawer").hidden = true);
newChatBtn.onclick = startNewChat;

const themeBtn = $("themeBtn");
const storedTheme = localStorage.getItem(THEME_KEY);
const systemTheme = window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
let currentTheme = storedTheme === "dark" || storedTheme === "light" ? storedTheme : systemTheme;

function updateThemeButton() {
  themeBtn.textContent = currentTheme === "dark" ? "Light mode" : "Dark mode";
  themeBtn.setAttribute("aria-label", `Switch to ${currentTheme === "dark" ? "light" : "dark"} mode`);
  themeBtn.setAttribute("aria-pressed", String(currentTheme === "dark"));
}

if (storedTheme === "dark" || storedTheme === "light") {
  document.documentElement.dataset.theme = storedTheme;
}
updateThemeButton();
themeBtn.onclick = () => {
  currentTheme = currentTheme === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = currentTheme;
  localStorage.setItem(THEME_KEY, currentTheme);
  updateThemeButton();
};

showWelcome();

fetch("/api/meta").then((r) => r.json()).then((m) => {
  const state = m.live ? "Live model" : "Offline demo";
  $("mode").textContent = `Hearth Fibre · ${state}`;
  suggestions = m.suggestions;
  const chips = $("chips");
  if (chips) showWelcome();
});
input.focus();
