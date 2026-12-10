document.querySelectorAll("form[data-confirm]").forEach(function (f) {
  f.addEventListener("submit", function (e) { if (!confirm(f.dataset.confirm)) e.preventDefault(); });
});
var m = document.getElementById("menu"), s = document.getElementById("side");
if (m && s) m.addEventListener("click", function () { s.classList.toggle("open"); });
if ("IntersectionObserver" in window) {
  var io = new IntersectionObserver(function (es) { es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }); }, { threshold: .12 });
  document.querySelectorAll(".reveal").forEach(function (el) { io.observe(el); });
} else document.querySelectorAll(".reveal").forEach(function (el) { el.classList.add("in"); });
/* feed tabs: filter the dashboard cards by lost / found without reloading */
document.querySelectorAll("[data-tabs=feed]").forEach(function (bar) {
  var cards = document.querySelectorAll("#feed .item"), empty = document.getElementById("feed-empty");
  bar.addEventListener("click", function (e) {
    var t = e.target.closest(".tab"); if (!t) return;
    bar.querySelectorAll(".tab").forEach(function (b) { b.classList.toggle("on", b === t); });
    var shown = 0;
    cards.forEach(function (c) { var ok = t.dataset.filter === "all" || (c.dataset.groups || c.dataset.kind).split(" ").indexOf(t.dataset.filter) > -1; c.hidden = !ok; if (ok) shown++; });
    if (empty) empty.hidden = shown > 0 || !cards.length;
  });
});
/* report form: previews of every selected photo, AI description suggestion, live duplicate warning */
(function () {
  var input = document.getElementById("image-input"), box = document.getElementById("preview"), form = document.getElementById("report-form");
  if (!input || !box) return;
  var csrf = form ? form.querySelector("[name=csrf_token]").value : "";
  input.addEventListener("change", function () {
    box.textContent = "";
    var files = Array.prototype.slice.call(input.files || []), max = parseInt(input.dataset.max || "4", 10);
    if (files.length > max) { alert("You can upload up to " + max + " photos."); input.value = ""; box.hidden = true; return; }
    for (var i = 0; i < files.length; i++) if (files[i].size > 4 * 1024 * 1024) { alert("Each photo must be 4 MB or smaller."); input.value = ""; box.hidden = true; return; }
    files.forEach(function (f) { var im = document.createElement("img"), fr = new FileReader(); im.alt = "Selected photo preview"; fr.onload = function () { im.src = fr.result; }; fr.readAsDataURL(f); box.appendChild(im); });   /* data: URLs satisfy the CSP; blob: would be blocked */
    box.hidden = !files.length;
    if (files.length) describe(files[0]);
  });
  var ai = document.getElementById("ai-box"), aiText = document.getElementById("ai-text"), aiNote = document.getElementById("ai-note"), aiUse = document.getElementById("ai-use"), desc = form.querySelector("[name=description]"), colour = form.querySelector("[name=color]");
  function describe(file) {
    if (!ai) return;
    var fd = new FormData(); fd.append("image", file); ai.hidden = false; aiText.textContent = "Analysing the photo…"; aiNote.textContent = ""; aiUse.hidden = true;
    fetch(ai.dataset.url, { method: "POST", headers: { "X-CSRF-Token": csrf }, body: fd }).then(function (r) { return r.json(); }).then(function (d) {
      if (d.error) { aiText.textContent = d.error; return; }
      aiText.textContent = d.description; aiNote.textContent = d.note; aiUse.hidden = false;
      aiUse.onclick = function () { desc.value = d.description + (desc.value && desc.value.indexOf(d.description) < 0 ? " " + desc.value : ""); if (colour && !colour.value) { for (var i = 0; i < colour.options.length; i++) if (colour.options[i].value.toLowerCase() === d.colour.toLowerCase()) colour.selectedIndex = i; } desc.focus(); };
    }).catch(function () { aiText.textContent = "Could not analyse the photo. Please describe the item yourself."; });
  }
  var warn = document.getElementById("dup-warn"), timer = null;
  function checkDup() {
    if (!warn || !form.dataset.dupUrl) return;
    var fd = new FormData(form); fd.delete("images"); fd.delete("image");
    fetch(form.dataset.dupUrl, { method: "POST", headers: { "X-CSRF-Token": csrf }, body: fd }).then(function (r) { return r.json(); }).then(function (d) {
      warn.textContent = ""; var list = d.duplicates || []; warn.hidden = !list.length; if (!list.length) return;
      warn.appendChild(document.createTextNode("Possible duplicate: "));
      list.forEach(function (x, i) { var a = document.createElement("a"); a.href = x.url; a.textContent = x.title + " (" + x.score + "% similar" + (x.mine ? ", yours" : "") + ")"; warn.appendChild(a); if (i < list.length - 1) warn.appendChild(document.createTextNode(", ")); });
    }).catch(function () {});
  }
  ["title", "description", "category", "location"].forEach(function (n) { var el = form.querySelector("[name=" + n + "]"); if (el) el.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(checkDup, 700); }); });
})();
/* search suggestions */
(function () {
  var q = document.querySelector("input[data-suggest]"); if (!q) return;
  var box = document.createElement("div"); box.className = "sg"; box.hidden = true; q.parentNode.classList.add("suggest"); q.parentNode.appendChild(box);
  var t = null;
  q.addEventListener("input", function () {
    clearTimeout(t); var v = q.value.trim(); if (v.length < 2) { box.hidden = true; return; }
    t = setTimeout(function () {
      fetch(q.dataset.suggest + "?q=" + encodeURIComponent(v)).then(function (r) { return r.json(); }).then(function (d) {
        box.textContent = ""; var all = [].concat(d.categories.map(function (x) { return ["Category: " + x, x]; }), d.keywords.map(function (x) { return [x, x]; }), d.locations.map(function (x) { return ["Place: " + x, x]; }));
        box.hidden = !all.length;
        all.slice(0, 10).forEach(function (p) { var b = document.createElement("button"); b.type = "button"; b.textContent = p[0]; b.onclick = function () { q.value = p[1]; box.hidden = true; q.form.submit(); }; box.appendChild(b); });
      });
    }, 250);
  });
  document.addEventListener("click", function (e) { if (!box.contains(e.target) && e.target !== q) box.hidden = true; });
})();
/* keep message threads scrolled to the newest message */
(function () { var c = document.getElementById("chatlog"); if (c) c.scrollTop = c.scrollHeight; })();

