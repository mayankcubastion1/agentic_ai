const messagesEl = document.getElementById("messages");
const metaEl = document.getElementById("meta-body");
const form = document.getElementById("chat-form");
const input = document.getElementById("input");
const mode = document.getElementById("mode");

let conversationId = null;

function headers() {
  const h = { "Content-Type": "application/json", "X-SSC-Channel": "web" };
  const val = mode.value;
  if (val !== "public") {
    h["X-SSC-Subject"] = val;
    h["X-SSC-Role"] = "candidate";
    h["X-SSC-Session"] = `sess-${val}`;
  }
  return h;
}

function addBubble(role, text, tag) {
  const div = document.createElement("div");
  div.className = `bubble ${role}`;
  div.textContent = text;
  if (tag) {
    const t = document.createElement("div");
    t.className = "tag";
    t.textContent = tag;
    div.appendChild(t);
  }
  messagesEl.appendChild(div);
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  const message = input.value.trim();
  if (!message) return;
  input.value = "";
  addBubble("user", message);

  const res = await fetch("/v1/chat", {
    method: "POST",
    headers: headers(),
    body: JSON.stringify({ message, conversation_id: conversationId, channel: "web" }),
  });
  const data = await res.json();
  conversationId = data.conversation_id;
  addBubble(
    "assistant",
    data.answer,
    `${data.evidence_state} · ${(data.tools_invoked || []).join(",") || "no-tools"}`
  );
  metaEl.textContent = JSON.stringify(
    {
      evidence_state: data.evidence_state,
      disclaimer: data.disclaimer,
      tools_invoked: data.tools_invoked,
      language: data.language,
      latency_ms: data.latency_ms,
      citations: data.citations,
    },
    null,
    2
  );
});

addBubble(
  "assistant",
  "Namaste. Ask public questions (CGL age limit / fee) without login, or switch mode to a candidate to check application status."
);
