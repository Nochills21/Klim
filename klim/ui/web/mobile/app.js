/* Klim tracking, on the phone. Read-only: it never writes to the book. */
(function () {
  "use strict";

  var $ = function (id) { return document.getElementById(id); };
  // The PIN is never kept: it buys a token once, and only the token is reused.
  var token = sessionStorage.getItem("klimToken") || "";
  try { localStorage.removeItem("klimPin"); } catch (e) { /* older builds stored it here */ }
  var data = null;
  var month = new Date().toISOString().slice(0, 7);
  var tab = "now";
  var timer = 0;
  var busy = false;

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }

  function initials(name) {
    var parts = String(name || "?").trim().split(/\s+/);
    return esc((parts[0] || "?").charAt(0) + (parts.length > 1 ? parts[parts.length - 1].charAt(0) : ""));
  }

  function banner(text) {
    var el = $("banner");
    el.textContent = text || "";
    el.hidden = !text;
  }

  function stale(on) {
    var live = $("live");
    live.classList.toggle("stale", !!on);
    live.querySelector("span").textContent = on ? "offline" : "live";
  }

  function askPin(message) {
    $("pinpad").hidden = false;
    $("pinerr").textContent = message || "";
    setTimeout(function () { $("pininput").focus(); }, 60);
  }

  function signedOut(message) {
    var had = !!token;
    token = "";
    try { sessionStorage.removeItem("klimToken"); } catch (e) {}
    askPin(message || (had ? "That sign-in expired. Enter the PIN again." : ""));
  }

  function api(path) {
    var headers = token ? { "X-Klim-Token": token } : {};
    return fetch(path, { headers: headers, cache: "no-store" }).then(function (response) {
      if (response.status === 401) {
        signedOut();
        throw new Error("pin");
      }
      if (response.status === 429) {
        return response.json().catch(function () { return {}; }).then(function (body) {
          signedOut("Too many tries. Wait " + (body.retry || 120) + "s and try again.");
          throw new Error("pin");
        });
      }
      if (!response.ok) {
        return response.json().catch(function () { return {}; }).then(function (body) {
          throw new Error(body.error || ("HTTP " + response.status));
        });
      }
      return response.json();
    });
  }

  function signIn(value) {
    return fetch("/api/session", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pin: value }),
      cache: "no-store"
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (body) {
        if (response.ok && body.token) {
          token = body.token;
          try { sessionStorage.setItem("klimToken", token); } catch (e) {}
          $("pininput").value = "";
          $("pinerr").textContent = "";
          $("pinpad").hidden = true;
          refresh(true);
          return true;
        }
        $("pinerr").textContent = response.status === 429
          ? "Too many tries. Wait " + (body.retry || 120) + "s."
          : (body.error || "That PIN was refused.");
        return false;
      });
    }).catch(function () {
      $("pinerr").textContent = "Could not reach Klim.";
      return false;
    });
  }

  /* --------------------------------------------------------------- render */
  function renderNow(payload) {
    $("onsite").textContent = payload.counts.on_site;
    $("enrolled").textContent = payload.counts.enrolled + " enrolled";
    var shift = payload.shift || {};
    var parts = [];
    if (shift.start) parts.push(shift.start + "–" + shift.end);
    if (shift.days && shift.days.length) parts.push(shift.days.length + " days");
    if (payload.holiday) parts.push("holiday");
    $("shift").textContent = parts.length ? parts.join(", ") : "No shift set";

    var onNow = peopleOnSite(payload);
    $("tokens").innerHTML = onNow.slice(0, 8).map(function (p) {
      return '<span class="tok" title="' + esc(p.name) + '">' + initials(p.name) + "</span>";
    }).join("") + (onNow.length > 8 ? '<span class="tok more">+' + (onNow.length - 8) + "</span>" : "");

    $("stats").innerHTML =
      stat(payload.counts["in"], "in") + stat(payload.counts.out, "out") +
      stat(payload.counts.late, "late") + stat(payload.counts.absent, "absent");

    var people = payload.people || [];
    if (!people.length) {
      $("people").innerHTML = '<p class="empty"><b>No employees yet.</b><br>' +
        "Add people to the book on the workstation.</p>";
      return;
    }
    $("people").innerHTML = people.map(function (p) {
      var status = String(p.status || "unknown");
      var right = p.on_site
        ? "<b>" + esc(p.in || "") + "</b><span>" + hours(p.hours) + "</span>"
        : "<b>" + (p.in ? esc(p.in) : "—") + "</b><span>" +
          (p.out ? "to " + esc(p.out) : (p.note ? esc(p.note) : "")) + "</span>";
      return '<article class="person' + (p.on_site ? " on" : "") + '">' +
        '<div class="avatar" aria-hidden="true">' + initials(p.name) + "</div>" +
        '<div class="id"><b>' + esc(p.name) + "</b>" +
        '<span class="meta"><span class="code">' + esc(p.code) + "</span>" +
        (p.department ? '<span class="dept">' + esc(p.department) + "</span>" : "") + "</span>" +
        '<span class="chip ' + esc(status) + '">' + esc(status.replace("-", " ")) + "</span></div>" +
        '<div class="right">' + right + "</div></article>";
    }).join("");
  }

  function peopleOnSite(payload) {
    return (payload.people || []).filter(function (p) { return p.on_site; });
  }

  function stat(value, label) {
    return "<div><b>" + esc(value == null ? 0 : value) + "</b><span>" + esc(label) + "</span></div>";
  }

  function hours(value) {
    var num = Number(value || 0);
    if (!num) return "0h";
    var whole = Math.floor(num);
    var mins = Math.round((num - whole) * 60);
    return whole + "h" + (mins ? " " + mins + "m" : "");
  }

  function renderToday(payload) {
    var log = payload.log || [];
    $("todaycount").textContent = log.length ? log.length + " punches" : "";
    if (!log.length) {
      $("log").innerHTML = '<li><div class="who"><b>No punches yet today.</b>' +
        "<span>The cameras book people in and out.</span></div></li>";
      return;
    }
    $("log").innerHTML = log.map(function (ev) {
      var kind = ev.kind === "out" ? "out" : "in";
      return "<li><time>" + esc(ev.clock) + "</time>" +
        '<span class="dir ' + kind + '">' + kind + "</span>" +
        '<div class="who"><b>' + esc(ev.name) + "</b><span>" + esc(ev.code) + "</span>" +
        "<span>" + esc(ev.feed) + "</span></div>" +
        (ev.auto ? '<span class="auto">auto</span>' : "") + "</li>";
    }).join("");
  }

  function renderMonth(payload) {
    month = payload.month || month;
    $("monthlabel").textContent = payload.label || payload.month;
    var totals = payload.totals || {};
    $("mtotals").innerHTML =
      stat(totals.present, "present") + stat(totals.late, "late") +
      stat(totals.absent, "absent") + stat(hours(totals.hours), "hours");

    var rows = payload.rows || [];
    if (!rows.length) {
      $("mtable").tBodies[0].innerHTML = '<tr><td class="who" colspan="6">No one is on the book.</td></tr>';
      return;
    }
    $("mtable").tBodies[0].innerHTML = rows.map(function (r) {
      return '<tr><td class="who"><b>' + esc(r.name) + "</b><span>" + esc(r.code) + "</span>" +
        (r.department ? '<span class="dept">' + esc(r.department) + "</span>" : "") + "</td>" +
        '<td class="num">' + esc(r.present) + "</td>" +
        '<td class="num">' + esc(r.late) + "</td>" +
        '<td class="num">' + esc(r.absent) + "</td>" +
        '<td class="num">' + esc(hours(r.hours)) + "</td>" +
        '<td class="num">' + (r.overtime ? esc(hours(r.overtime)) : "—") + "</td></tr>";
    }).join("");
  }

  /* ---------------------------------------------------------------- loads */
  function loadOverview() {
    return api("/api/overview").then(function (payload) {
      data = payload;
      renderNow(payload);
      renderToday(payload);
      $("where").textContent = payload.day;
      stale(false);
      banner("");
    }).catch(function (e) {
      if (e.message === "pin") return;
      stale(true);
      banner("Can't reach Klim — " + (e.message === "Failed to fetch"
        ? "is the workstation on the same Wi-Fi?" : e.message));
    });
  }

  function loadMonth() {
    return api("/api/month?month=" + encodeURIComponent(month)).then(function (payload) {
      renderMonth(payload);
      banner("");
    }).catch(function (e) {
      if (e.message === "pin") return;
      banner("Timesheet unavailable — " + e.message);
    });
  }

  function refresh(force) {
    if (busy) return;
    if (document.hidden && data && !force) return;
    busy = true;
    var work = tab === "month" ? loadMonth() : loadOverview();
    work.catch(function () {}).then(function () { busy = false; });
  }

  /* ----------------------------------------------------------------- tabs */
  function show(next) {
    tab = next;
    ["now", "today", "month"].forEach(function (name) {
      $("tab-" + name).hidden = name !== next;
    });
    Array.prototype.forEach.call(document.querySelectorAll(".tabs button"), function (b) {
      var on = b.getAttribute("data-tab") === next;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    window.scrollTo(0, 0);
    refresh(true);
  }

  /* ------------------------------------------------------------------- go */
  document.querySelector(".tabs").addEventListener("click", function (e) {
    var button = e.target.closest("button[data-tab]");
    if (button) show(button.getAttribute("data-tab"));
  });

  $("prev").addEventListener("click", function () {
    var parts = month.split("-").map(Number);
    var d = new Date(Date.UTC(parts[0], parts[1] - 2, 1));
    month = d.toISOString().slice(0, 7);
    loadMonth();
  });

  $("next").addEventListener("click", function () {
    var parts = month.split("-").map(Number);
    var d = new Date(Date.UTC(parts[0], parts[1], 1));
    var next = d.toISOString().slice(0, 7);
    if (next > new Date().toISOString().slice(0, 7)) return;
    month = next;
    loadMonth();
  });

  $("pinform").addEventListener("submit", function (e) {
    e.preventDefault();
    var value = ($("pininput").value || "").replace(/\D/g, "");
    if (!value) return;
    signIn(value);
  });

  document.addEventListener("visibilitychange", function () {
    if (!document.hidden) refresh();
  });

  timer = setInterval(function () { refresh(); }, 20000);
  window.addEventListener("pagehide", function () { clearInterval(timer); });

  if ("serviceWorker" in navigator && location.protocol === "https:") {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/sw.js").catch(function () {});
    });
  }

  refresh();
})();
