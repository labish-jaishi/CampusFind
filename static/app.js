document.querySelectorAll("form[data-confirm]").forEach(function (f) {
  f.addEventListener("submit", function (e) { if (!confirm(f.dataset.confirm)) e.preventDefault(); });
});
var m = document.getElementById("menu"), s = document.getElementById("side");
if (m && s) m.addEventListener("click", function () { s.classList.toggle("open"); });
if ("IntersectionObserver" in window) {
  var io = new IntersectionObserver(function (es) { es.forEach(function (e) { if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); } }); }, { threshold: .12 });
  document.querySelectorAll(".reveal").forEach(function (el) { io.observe(el); });
} else document.querySelectorAll(".reveal").forEach(function (el) { el.classList.add("in"); });
