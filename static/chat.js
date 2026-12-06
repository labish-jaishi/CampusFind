(function () {
  var box = document.getElementById("cbox"), fab = document.getElementById("cfab");
  if (!box || !fab) return;
  var msgs = document.getElementById("cmsgs"), chips = document.getElementById("cchips"), form = document.getElementById("cform"), input = document.getElementById("cinput");
  var csrf = box.dataset.csrf, hist = [], ready = false;
  function render(el, text) {                       // text only (no HTML injection); **bold** becomes <strong>
    el.textContent = "";
    text.split("**").forEach(function (part, i) { if (i % 2) { var b = document.createElement("strong"); b.textContent = part; el.appendChild(b); } else el.appendChild(document.createTextNode(part.replace(/\*/g, ""))); });
  }
  function add(role, text) { var d = document.createElement("div"); d.className = "m " + (role === "user" ? "me" : "bot"); render(d, text); msgs.appendChild(d); msgs.scrollTop = msgs.scrollHeight; return d; }
  function typing() { var d = document.createElement("div"); d.className = "m bot typing"; d.innerHTML = "<i></i><i></i><i></i>"; msgs.appendChild(d); msgs.scrollTop = msgs.scrollHeight; return d; }
  function post(url, body) { return fetch(url, { method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf }, body: JSON.stringify(body || {}) }); }
  function init() {
    if (ready) return; ready = true;
    fetch(box.dataset.config).then(function (r) { return r.json(); }).then(function (c) {
      fetch(box.dataset.history).then(function (r) { return r.json(); }).then(function (h) {
        if (h.messages && h.messages.length) h.messages.forEach(function (m) { add(m.role, m.content); hist.push(m); }); else add("assistant", c.welcome);
      });
      c.suggestions.forEach(function (q) { var b = document.createElement("button"); b.type = "button"; b.textContent = q; b.onclick = function () { send(q); }; chips.appendChild(b); });
    });
  }
  function send(text) {
    text = (text || "").trim(); if (!text) return;
    add("user", text); input.value = ""; var t = typing();
    post(box.dataset.send, { message: text, history: hist.slice(-8) }).then(function (r) { return r.json(); }).then(function (d) {
      setTimeout(function () { t.remove(); add("assistant", d.reply || d.error || "Sorry, something went wrong."); if (d.reply) { hist.push({ role: "user", content: text }, { role: "assistant", content: d.reply }); } }, 450);
    }).catch(function () { t.remove(); add("assistant", "I could not reach the server. Please try again."); });
  }
  function toggle(open) { box.classList.toggle("open", open); if (open) { init(); input.focus(); } }
  fab.onclick = function () { toggle(!box.classList.contains("open")); };
  document.getElementById("cclose").onclick = function () { toggle(false); };
  document.getElementById("cclear").onclick = function () { post(box.dataset.clear).then(function () { msgs.textContent = ""; hist = []; add("assistant", "Chat cleared. How can I help you?"); }); };
  form.addEventListener("submit", function (e) { e.preventDefault(); send(input.value); });
  if (box.dataset.autoopen) toggle(true);
})();
