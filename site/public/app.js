// Klim site: small touches only. Everything else is static.
(function () {
  "use strict";

  // Mark the nav link for the section in view.
  var links = Array.prototype.slice.call(document.querySelectorAll(".top nav a"));
  var sections = links
    .map(function (a) { return document.querySelector(a.getAttribute("href")); })
    .filter(Boolean);

  if ("IntersectionObserver" in window && sections.length) {
    var seen = {};
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) { seen[e.target.id] = e.isIntersecting; });
      links.forEach(function (a) {
        var id = a.getAttribute("href").slice(1);
        a.style.color = seen[id] ? "var(--text)" : "";
      });
    }, { rootMargin: "-40% 0px -50% 0px" });
    sections.forEach(function (s) { io.observe(s); });
  }

  // Note the platform under the download button instead of pretending every visitor runs Windows.
  var fine = document.querySelector("#download .fine");
  if (fine && !/Windows/i.test(navigator.userAgent)) {
    var note = document.createElement("p");
    note.className = "fine";
    note.textContent = "Klim runs on this machine only through Windows 10 or 11, 64-bit.";
    fine.after(note);
  }
})();
