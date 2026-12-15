"use strict";
/* Night Shift attendance console.
   Rendered from the state Klim pushes; every action goes back through the bridge. */
(function () {
  var A = { data: null, tab: "onsite", pick: null, toast: 0, prev: null, edit: null };
  window.__err = window.__err || 0;
  window.addEventListener("error", function () { window.__err += 1; });
  window.addEventListener("unhandledrejection", function () { window.__err += 1; });

  function byId(id) { return document.getElementById(id); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function send(name, args) {
    if (window.bridge) window.bridge.action(JSON.stringify({ name: name, args: args || {} }));
  }
  function initials(name) {
    var parts = String(name || "?").trim().split(/\s+/).slice(0, 2);
    return parts.map(function (p) { return p.charAt(0).toUpperCase(); }).join("") || "?";
  }
  function hhmm(t) {
    if (!t) return "—";
    var d = new Date(t * 1000);
    return ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2);
  }
  function hours(sec) {
    sec = Math.max(0, Math.round(sec || 0));
    if (!sec) return "—";
    var h = Math.floor(sec / 3600), m = Math.round((sec % 3600) / 60);
    return (h ? h + "h " : "") + m + "m";
  }
  function avatar(p) {
    return '<span class="att-av">' + (p.thumb ? '<img src="' + p.thumb + '" alt="">' : esc(initials(p.name))) + "</span>";
  }
  function dateLabel(iso, long) {
    var d = iso ? new Date(iso + "T12:00:00") : new Date();
    try {
      return d.toLocaleDateString(undefined, long
        ? { weekday: "short", day: "numeric", month: "short" }
        : { day: "numeric", month: "short" });
    } catch (e) { return iso || ""; }
  }
  function clockNow() {
    var d = new Date();
    return ("0" + d.getHours()).slice(-2) + ":" + ("0" + d.getMinutes()).slice(-2);
  }

  function roleButtons(feedId, roles) {
    var role = feedId != null && roles ? (roles[String(feedId)] || "sight") : "sight";
    var names = [["in", "Entry"], ["out", "Exit"], ["sight", "Sighting"]];
    return names.map(function (r) {
      return '<button data-att="role" data-role="' + r[0] + '"' + (role === r[0] ? ' class="on"' : "") +
        (feedId == null ? " disabled" : "") + ">" + r[1] + "</button>";
    }).join("");
  }

  function feedOptions(feeds, selected) {
    if (!feeds || feeds.length < 2) return "";
    return feeds.map(function (f) {
      return '<option value="' + f.id + '"' + (f.id === selected ? " selected" : "") + ">" +
        esc(f.name + " · " + f.label) + "</option>";
    }).join("");
  }

  /* ---------------------------------------------------------------- stage */
  function renderStage(s, att) {
    var feeds = s.feeds || [];
    var f = feeds.filter(function (x) { return x.id === s.selected; })[0] || feeds[0];
    document.body.classList.toggle("att-has-feed", !!f);
    byId("att-dot").className = "stage-dot" + (f && f.status === "live" ? " live" : "");
    byId("att-feedname").textContent = f ? f.name : "No camera";
    byId("att-feedmeta").textContent = f
      ? [(f.status === "live" ? "live" : String(f.status)), f.res || "—"].concat(f.afps ? [f.afps + " fps"] : []).join(", ")
      : "attach a source from the console";
    var sel = byId("att-feedsel");
    sel.innerHTML = feedOptions(feeds, f ? f.id : null);
    sel.style.display = feeds.length > 1 ? "" : "none";
    byId("att-roles").innerHTML = roleButtons(f ? f.id : null, att.roles);
    byId("att-date").textContent = dateLabel(att.day, true);
    renderCloud(s);
    renderLan(s);
    var st = att.settings || {};
    byId("att-day").textContent = st.start
      ? "Shift " + st.start + "\u2013" + st.end + ", " + (st.days || []).length + " days"
      : "No shift set";
  }

  function renderCloud(s) {
    var cl = s.cloud || null, btn = byId("att-cloud");
    if (!btn) return;
    btn.classList.toggle("off", !cl || !cl.configured);
    btn.classList.toggle("bad", !!(cl && cl.last_error));
    btn.title = !cl || !cl.configured
      ? "Off \u00b7 set KLIM_CLOUDFLARE_TOKEN to keep an off-machine copy of the book"
      : cl.last_error ? "Last backup failed: " + cl.last_error
      : !cl.last_ok ? "No backup yet \u00b7 click to back up now"
      : "Last backup " + cl.label + " \u00b7 " + cl.people + " people \u00b7 " + cl.events + " events" +
        (cl.pending ? " \u00b7 " + cl.pending + " waiting" : "");
  }

  function renderLan(s) {
    var lan = s.lan || null, btn = byId("att-phone");
    if (!btn) return;
    btn.classList.toggle("off", !lan || !lan.running);
    btn.title = lan && lan.running
      ? "Track on a phone: " + lan.url.replace(/\/$/, "") + " \u00b7 PIN " + lan.pin
      : (lan && lan.error) || "Phone tracking is off \u00b7 it starts with the console";
  }

  /* ----------------------------------------------------------------- hero */
  function renderHero(att) {
    var n = att.on_site, el = byId("att-count");
    if (el.textContent !== String(n)) {
      el.textContent = n;
      el.classList.remove("pop");
      void el.offsetWidth;
      el.classList.add("pop");
    }
    byId("att-hero-sub").textContent = "of " + att.enrolled + (att.enrolled === 1 ? " employee" : " employees");
    byId("att-bar").style.width = (att.enrolled ? Math.round(100 * n / att.enrolled) : 0) + "%";
    var onNow = (att.employees || []).filter(function (e) { return e.on_site; });
    byId("att-tokens").innerHTML = onNow.slice(0, 8).map(function (e) {
      return '<span class="tok" title="' + esc(e.name) + '">' + esc(initials(e.name)) + "</span>";
    }).join("") + (onNow.length > 8 ? '<span class="tok more">+' + (onNow.length - 8) + "</span>" : "");
    var shift = att.settings || {};
    byId("att-shift").textContent = shift.start
      ? "Shift " + shift.start + "\u2013" + shift.end + ", " + (shift.days || []).length + " days a week"
      : "No shift set";
    var last = null;
    (att.events || []).some(function (e) {
      if (e.kind === "in") { last = e; return true; }
      return false;
    });
    byId("att-last").textContent = last
      ? "Last in " + last.name + " at " + last.clock
      : "No check-ins today";
  }

  /* --------------------------------------------------------------- roster */
  function renderRoster(s, att) {
    var live = s.attendance_now || [];
    byId("att-list-note").textContent = A.tab === "log" ? att.events.length + " entries"
      : A.tab === "everyone" ? att.enrolled + " enrolled"
      : att.on_site + " of " + att.enrolled;

    if (A.tab === "log") {
      if (!att.events.length) {
        byId("att-list").innerHTML = emptyState("Nothing recorded yet",
          "Give an entry camera a role and the first person through lands here.");
        return;
      }
      byId("att-list").innerHTML = att.events.map(function (e) {
        var tag = e.kind === "in"
          ? '<span class="att-tag in">IN</span>'
          : '<span class="att-tag ' + (e.auto ? "auto" : "out") + '">' + (e.auto ? "AUTO OUT" : "OUT") + "</span>";
        return '<div class="att-ev"><span class="att-ev-time">' + esc(e.clock) + "</span>" +
          '<div class="att-ev-body"><b>' + esc(e.name) + "</b>" +
          "<span>" + esc(e.code || "") + '</span><span class="dept">' + esc(e.source || "camera") + "</span></div>" + tag + "</div>";
      }).join("");
      return;
    }

    var list = att.employees.slice();
    if (A.tab === "onsite") {
      list = list.filter(function (e) { return e.on_site; });
      list.sort(function (a, b) { return (b.since || 0) - (a.since || 0); });
    } else {
      list.sort(function (a, b) { return a.name.localeCompare(b.name); });
    }
    if (!list.length) {
      byId("att-list").innerHTML = A.tab === "onsite"
        ? emptyState("Nobody is on site yet", "Set a camera to Entry, then let people walk in.")
        : emptyState("No employees yet", "Add employee enrolls a face Klim already knows.");
      return;
    }

    var ids = {};
    list.forEach(function (e) { ids[e.id] = true; });
    byId("att-list").innerHTML = list.map(function (e) {
      var fresh = A.prev && !A.prev[e.id];
      var tag = e.status === "leave" ? '<span class="att-tag leave">leave</span>'
        : e.status === "absent" ? '<span class="att-tag absent">absent</span>'
        : e.status === "pending" ? '<span class="att-tag out">not in</span>'
        : e.on_site ? '<span class="att-tag in">' + esc(hhmm(e.since)) + "</span>"
        : '<span class="att-tag out">out</span>';
      var seen = live.indexOf(e.id) >= 0 ? '<span class="att-tag live">in view</span>' : "";
      if (e.late > 0) seen += '<span class="att-tag late">late ' + Math.round(e.late / 60) + "m</span>";
      var rm = A.tab === "everyone"
        ? '<button class="att-x" data-att="remove" data-person="' + e.id + '" title="Remove from the roster" aria-label="Remove ' +
          esc(e.name) + '">&times;</button>' : "";
      return '<div class="att-row' + (live.indexOf(e.id) >= 0 ? " is-live" : "") + (fresh ? " is-new" : "") + '">' +
        avatar(e) +
        '<div class="att-id"><b>' + esc(e.name) + '</b><span class="meta"><span class="code">' + esc(e.code) + '</span>' +
        (e.department ? '<span class="dept">' + esc(e.department) + '</span>' : '') + '</span></div>' + seen + tag + rm + '</div>';
    }).join("");
    A.prev = ids;
  }

  function emptyState(title, line) {
    return '<div class="att-empty"><b>' + esc(title) + "</b><span>" + esc(line) + "</span></div>";
  }

  /* ---------------------------------------------------------------- today */
  function renderToday(att) {
    if (!att.employees.length) {
      byId("att-today-body").innerHTML = emptyState("No shifts to show", "The day fills in as employees arrive.");
      return;
    }
    var rows = att.employees.slice().sort(function (a, b) {
      return (b.on_site - a.on_site) || a.name.localeCompare(b.name);
    });
    var h = '<table class="att-table"><thead><tr><th>Employee</th><th class="num">In</th><th class="num">Out</th>' +
      '<th class="num">Hours</th><th>State</th></tr></thead><tbody>';
    rows.forEach(function (e) {
      var state = e.status === "leave" ? '<span class="att-tag leave">leave</span>'
        : e.status === "absent" ? '<span class="att-tag absent">absent</span>'
        : e.status === "pending" ? '<span class="att-tag out">not in</span>'
        : e.on_site ? '<span class="att-tag in">on site</span>'
        : (e.today_in ? '<span class="att-tag out">done</span>' : '<span class="att-tag out">—</span>');
      h += '<tr><td><div class="who">' + avatar(e) + '<div><div class="att-name">' + esc(e.name) +
        '</div><div class="att-sub"><span class="code">' + esc(e.code) + "</span>" +
        (e.department ? '<span class="dept">' + esc(e.department) + "</span>" : "") +
        "</div></div></div></td>" +
        '<td class="num">' + esc(hhmm(e.today_in)) + "</td>" +
        '<td class="num">' + esc(hhmm(e.today_out)) + "</td>" +
        '<td class="num">' + esc(hours(e.hours)) + "</td><td>" + state + "</td></tr>";
    });
    byId("att-today-body").innerHTML = h + "</tbody></table>";
  }

  function render() {
    var att = A.data;
    if (!att) return;
    renderStage(state, att);
    renderHero(att);
    renderRoster(state, att);
    renderToday(att);
    renderReport(att);
  }

  G.attendance = function (s) {
    if (s.attendance) A.data = s.attendance;
    if (!document.body.classList.contains("mode-attendance")) return;
    if (!A.data) {
      byId("att-list").innerHTML = emptyState("Register unavailable",
        "Klim could not open face memory on this machine.");
      return;
    }
    render();
  };

  G.attNotice = function (msg, bad) {
    var el = byId("att-toast");
    el.textContent = msg || "";
    el.className = "att-toast" + (bad ? " bad" : "");
    clearTimeout(A.toast);
    A.toast = setTimeout(function () { el.className = "att-toast hidden"; }, 4200);
  };

  /* ------------------------------------------------------------ enrolment */
  function nextCode(att) {
    var max = 0;
    att.employees.forEach(function (e) {
      var m = /(\d+)\s*$/.exec(e.code || "");
      if (m) max = Math.max(max, parseInt(m[1], 10));
    });
    return "EMP-" + ("00" + (max + 1)).slice(-3);
  }

  function openEnrol(retry) {
    var att = A.data;
    if (!att) {
      if (!retry) {
        send("mode", { mode: "attendance" });
        setTimeout(function () { openEnrol(true); }, 700);
        return;
      }
      G.attNotice("Face memory is unavailable, so nobody can be enrolled.", true);
      return;
    }
    var pick = att.candidates.length ? att.candidates[0] : null;
    A.pick = pick ? pick.id : null;
    var picks = att.candidates.length
      ? att.candidates.map(function (p) {
          var sub = [p.name !== p.code ? p.code : "",
                     p.views + " view" + (p.views === 1 ? "" : "s"),
                     p.sightings + " sighting" + (p.sightings === 1 ? "" : "s")].filter(Boolean).join(", ");
          return '<button class="att-pick' + (p.id === A.pick ? " on" : "") + '" data-att="pick" data-person="' + p.id + '">' +
            avatar(p) + '<div class="att-id"><b>' + esc(p.name) + "</b><span>" + esc(sub) + "</span></div></button>";
        }).join("")
      : emptyState("No faces learned yet", "Let Klim watch someone for a moment, then come back.");

    byId("att-dialog").innerHTML =
      '<div class="att-dlg-head"><b>Add employee</b>' +
      "<span>Pick a face Klim already knows, then give them an employee code.</span></div>" +
      '<div class="att-dlg-body">' +
        (att.candidates.length
          ? '<div class="att-field"><label for="ef-q">Find a face</label>' +
            '<input id="ef-q" type="text" placeholder="Filter by name or code" autocomplete="off" spellcheck="false"></div>'
          : "") +
        '<div class="att-picks" id="ef-picks">' + picks + "</div>" +
        '<div class="att-field"><label for="ef-name">Name</label>' +
        '<input id="ef-name" type="text" value="' + esc(pick && pick.label ? pick.label : "") + '" autocomplete="off"></div>' +
        '<div class="att-grid2">' +
          '<div class="att-field"><label for="ef-code">Employee code</label>' +
          '<input id="ef-code" type="text" value="' + esc(nextCode(att)) + '" autocomplete="off"></div>' +
          '<div class="att-field"><label for="ef-dept">Department</label>' +
          '<input id="ef-dept" type="text" placeholder="Optional" autocomplete="off"></div>' +
        "</div>" +
        '<div class="att-hint">Attendance follows the face, so someone is only booked in while Klim recognises them on an entry camera.</div>' +
        '<div class="att-dlg-err" id="ef-err"></div>' +
      "</div>" +
      '<div class="att-dlg-foot">' +
        '<button class="att-btn ghost" data-att="close">Cancel</button>' +
        '<button class="att-btn signal" data-att="submit">Enrol employee</button>' +
      "</div>";

    byId("att-scrim").classList.remove("hidden");
    send("att_modal", { open: 1 });
    var q = byId("ef-q");
    if (q) {
      q.addEventListener("input", function () {
        var term = this.value.toLowerCase();
        Array.prototype.forEach.call(document.querySelectorAll("#ef-picks .att-pick"), function (row) {
          row.style.display = row.textContent.toLowerCase().indexOf(term) >= 0 ? "" : "none";
        });
      });
      setTimeout(function () { q.focus(); }, 20);
    } else {
      setTimeout(function () { var n = byId("ef-name"); if (n) n.focus(); }, 20);
    }
  }

  function closeEnrol() { closeDialog(); }

  function pickCandidate(row) {
    A.pick = parseInt(row.getAttribute("data-person"), 10);
    Array.prototype.forEach.call(document.querySelectorAll("#ef-picks .att-pick"), function (r) {
      r.classList.toggle("on", r === row);
    });
    var att = A.data, p = att && att.candidates.filter(function (c) { return c.id === A.pick; })[0];
    var name = byId("ef-name");
    if (p && p.label && name && !name.value.trim()) name.value = p.label;
  }

  function submitEnrol() {
    var err = byId("ef-err");
    function fail(msg) { err.textContent = msg; err.classList.add("show"); }
    err.classList.remove("show");
    if (A.pick == null) return fail("Pick the face you want to enrol.");
    var name = (byId("ef-name").value || "").trim();
    var code = (byId("ef-code").value || "").trim();
    var dept = (byId("ef-dept").value || "").trim();
    if (!name) return fail("A name is required.");
    if (!code) return fail("An employee code is required.");
    send("att_enrol", { person: String(A.pick), name: name, code: code, department: dept });
    closeEnrol();
  }

  function closeDialog() {
    byId("att-scrim").classList.add("hidden");
    byId("att-dialog").innerHTML = "";
    A.pick = null;
    A.edit = null;
    send("att_modal", { open: 0 });
  }

  function dialog(inner) {
    byId("att-dialog").innerHTML = inner;
    byId("att-scrim").classList.remove("hidden");
    send("att_modal", { open: 1 });
  }

  /* -------------------------------------------------------------- timesheet */
  function monthNow() {
    var d = new Date();
    return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2);
  }

  function shiftMonth(month, step) {
    var parts = String(month || monthNow()).split("-");
    var d = new Date(parseInt(parts[0], 10), parseInt(parts[1], 10) - 1 + step, 1);
    return d.getFullYear() + "-" + ("0" + (d.getMonth() + 1)).slice(-2);
  }

  function stat(label, value) {
    return '<div class="rep-stat"><b>' + esc(value) + "</b><span>" + esc(label) + "</span></div>";
  }

  var STATUS_TEXT = { present: "present", absent: "absent", leave: "leave", off: "day off",
                      extra: "extra", pending: "not in" };

  function statusTag(facts) {
    var cls = { present: "in", absent: "absent", leave: "leave", off: "out", extra: "auto",
                pending: "out" }[facts.status] || "out";
    var text = STATUS_TEXT[facts.status] || facts.status;
    if (facts.status === "present" && facts.late > 0) {
      cls = "late";
      text = "late " + Math.round(facts.late / 60) + "m";
    } else if (facts.status === "present" && facts.open) {
      text = "on site";
    }
    return '<span class="att-tag ' + cls + '">' + esc(text) + "</span>";
  }

  function dayRow(facts, person) {
    var span = (facts.in_at ? hhmm(facts.in_at) : "—") + " – " +
      (facts.out_at ? hhmm(facts.out_at) : (facts.open ? "now" : "—"));
    return '<div class="day-row">' +
      '<span class="day-date">' + esc(dateLabel(facts.day, false)) + "</span>" + statusTag(facts) +
      '<span class="day-span">' + esc(span) + "</span>" +
      '<span class="day-worked">' + hours(facts.worked) + "</span>" +
      (facts.manual ? '<span class="att-tag auto">fixed</span>' : "") +
      (facts.holiday ? '<span class="att-tag out">holiday</span>' : "") +
      (facts.note ? '<span class="day-note" title="' + esc(facts.note) + '">' + esc(facts.note) + "</span>" : "") +
      '<button class="att-x day-edit" data-att="day-edit" data-person="' + person + '" data-day="' + facts.day +
      '" title="Correct this day" aria-label="Correct ' + facts.day + '">&#9998;</button></div>';
  }

  function renderReport(att) {
    var r = att.report;
    byId("att").classList.toggle("reporting", !!r);
    if (window.__reportHole) setTimeout(window.__reportHole, 0);
    if (!r) return;
    byId("att-month").textContent = r.label;
    var t = r.totals || {};
    byId("att-report-summary").innerHTML =
      stat("scheduled", t.scheduled) + stat("present", t.present) + stat("late", t.late) +
      stat("absent", t.absent) + stat("leave", t.leave) + stat("hours", hours(t.worked)) +
      stat("overtime", hours(t.overtime));
    var head = '<thead><tr><th>Employee</th><th class="num">Sched</th><th class="num">In</th>' +
      '<th class="num">Late</th><th class="num">Absent</th><th class="num">Leave</th>' +
      '<th class="num">Hours</th><th class="num">OT</th><th></th></tr></thead>';
    var body = (r.rows || []).map(function (row) {
      return '<tr class="rep-row' + (r.person === row.id ? " on" : "") + '" data-att="report-person" data-person="' + row.id + '">' +
        '<td><div class="who">' + avatar(row) + '<div><div class="att-name">' + esc(row.name) + '</div><div class="att-sub">' +
        esc(row.code) + (row.department ? " · " + esc(row.department) : "") + "</div></div></div></td>" +
        '<td class="num">' + row.scheduled + '</td><td class="num">' + row.present + "</td>" +
        '<td class="num' + (row.late ? " warn" : "") + '">' + row.late + "</td>" +
        '<td class="num' + (row.absent ? " hot" : "") + '">' + row.absent + "</td>" +
        '<td class="num">' + row.leave + '</td><td class="num">' + hours(row.worked) + "</td>" +
        '<td class="num">' + hours(row.overtime) + '</td><td class="rep-go">&rsaquo;</td></tr>';
    }).join("");
    byId("att-report-table").innerHTML = head + "<tbody>" + body + "</tbody>";
    var det = byId("att-report-detail");
    if (r.person && r.days_list && r.days_list.length) {
      var emp = (r.rows || []).filter(function (x) { return x.id === r.person; })[0] || { name: "" };
      det.hidden = false;
      det.innerHTML = '<div class="det-head"><b>' + esc(emp.name) + "</b>" +
        '<button class="att-x" data-att="report-person" data-person="" aria-label="Back to everyone">&times;</button></div>' +
        '<div class="det-days">' + r.days_list.map(function (d) { return dayRow(d, r.person); }).join("") + "</div>";
    } else {
      det.hidden = true;
      det.innerHTML = "";
    }
  }

  function openSettings() {
    var st = (A.data && A.data.settings) || {};
    var names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    var days = st.days || [0, 1, 2, 3, 4];
    var boxes = names.map(function (name, i) {
      return '<label class="st-day"><input type="checkbox" class="st-check" data-day="' + i + '"' +
        (days.indexOf(i) >= 0 ? " checked" : "") + "><span>" + name + "</span></label>";
    }).join("");
    var autoHours = st.auto_out ? Math.round(st.auto_out / 1800) / 2 : 4;
    dialog(
      '<div class="att-dlg-head"><b>Shift</b><span>What a working day means. Everything in the timesheet is measured against this.</span></div>' +
      '<div class="att-dlg-body">' +
        '<div class="att-grid2">' +
          '<div class="att-field"><label for="st-start">Starts</label><input id="st-start" type="time" value="' + esc(st.start || "09:00") + '"></div>' +
          '<div class="att-field"><label for="st-end">Ends</label><input id="st-end" type="time" value="' + esc(st.end || "17:30") + '"></div>' +
        "</div>" +
        '<div class="att-grid2">' +
          '<div class="att-field"><label for="st-grace">Grace (minutes)</label><input id="st-grace" type="number" min="0" max="180" value="' + esc(st.grace == null ? 10 : st.grace) + '"></div>' +
          '<div class="att-field"><label for="st-auto">Auto check-out (hours)</label><input id="st-auto" type="number" min="0.5" max="24" step="0.5" value="' + esc(autoHours) + '"></div>' +
        "</div>" +
        '<div class="att-field"><label>Working days</label><div class="st-days">' + boxes + "</div></div>" +
        '<div class="att-dlg-err" id="st-err"></div>' +
      "</div>" +
      '<div class="att-dlg-foot"><button class="att-btn ghost" data-att="close">Cancel</button>' +
      '<button class="att-btn signal" data-att="settings-save">Save shift</button></div>');
  }

  function submitSettings() {
    var err = byId("st-err");
    function fail(msg) { err.textContent = msg; err.classList.add("show"); }
    err.classList.remove("show");
    var start = byId("st-start").value, end = byId("st-end").value;
    if (!start || !end) return fail("Set both shift times.");
    var days = [];
    Array.prototype.forEach.call(document.querySelectorAll(".st-check"), function (box) {
      if (box.checked) days.push(parseInt(box.getAttribute("data-day"), 10));
    });
    if (!days.length) return fail("Pick at least one working day.");
    send("att_settings", { start: start, end: end, grace: byId("st-grace").value,
                           auto_out: byId("st-auto").value, days: days });
    closeDialog();
  }

  function openDay(person, day) {
    var r = A.data && A.data.report, facts = null;
    ((r && r.days_list) || []).forEach(function (d) { if (d.day === day) facts = d; });
    A.edit = { person: person, day: day, holiday: !!(facts && facts.holiday) };
    var inVal = facts && facts.in_at ? hhmm(facts.in_at) : "";
    var outVal = facts && facts.out_at ? hhmm(facts.out_at) : "";
    var leave = facts && facts.leave ? facts.leave : "";
    dialog(
      '<div class="att-dlg-head"><b>Correct ' + esc(dateLabel(day, true)) + "</b>" +
      "<span>Manual punches replace what the cameras saw for this day only.</span></div>" +
      '<div class="att-dlg-body">' +
        '<div class="att-grid2">' +
          '<div class="att-field"><label for="df-in">Check-in</label><input id="df-in" type="time" value="' + esc(inVal) + '"></div>' +
          '<div class="att-field"><label for="df-out">Check-out</label><input id="df-out" type="time" value="' + esc(outVal) + '"></div>' +
        "</div>" +
        '<div class="att-field"><label for="df-leave">Day type</label><select id="df-leave">' +
          '<option value="">As recorded</option>' +
          '<option value="leave"' + (leave === "leave" ? " selected" : "") + ">Paid leave</option>" +
          '<option value="sick"' + (leave === "sick" ? " selected" : "") + ">Sick leave</option></select></div>" +
        '<div class="att-field"><label for="df-note">Note</label><input id="df-note" type="text" maxlength="120" value="' +
          esc(facts && facts.note ? facts.note : "") + '" placeholder="Why this was corrected"></div>' +
        '<label class="st-day st-holiday"><input type="checkbox" id="df-holiday"' +
          (facts && facts.holiday ? " checked" : "") + "><span>Company holiday</span></label>" +
        '<div class="att-dlg-err" id="df-err"></div>' +
      "</div>" +
      '<div class="att-dlg-foot"><button class="att-btn ghost" data-att="day-clear">Clear correction</button>' +
      '<button class="att-btn ghost" data-att="close">Cancel</button>' +
      '<button class="att-btn signal" data-att="day-save">Save day</button></div>');
  }

  function submitDay() {
    if (!A.edit) return;
    var err = byId("df-err");
    err.classList.remove("show");
    var inVal = byId("df-in").value, outVal = byId("df-out").value;
    if (inVal && outVal && outVal <= inVal) {
      err.textContent = "Check-out must be after check-in.";
      err.classList.add("show");
      return;
    }
    var holiday = byId("df-holiday");
    var args = { person: String(A.edit.person), day: A.edit.day, in: inVal, out: outVal,
                 leave: byId("df-leave").value, note: byId("df-note").value };
    if (holiday && holiday.checked !== !!A.edit.holiday) args.holiday = holiday.checked ? 1 : 0;
    send("att_day", args);
    closeDialog();
  }

  /* --------------------------------------------------------------- wiring */
  $(document).on("click", "[data-att]", function (e) {
    e.stopPropagation();
    var act = this.getAttribute("data-att");
    if (act === "mode") send("mode", { mode: this.getAttribute("data-mode") });
    else if (act === "tab") {
      A.tab = this.getAttribute("data-tab");
      Array.prototype.forEach.call(document.querySelectorAll(".roster-seg button"), function (b) {
        b.classList.toggle("on", b === this);
      }, this);
      render();
    } else if (act === "role") {
      if (state.selected == null) return;
      send("att_role", { feed: String(state.selected), role: this.getAttribute("data-role") });
    } else if (act === "enrol") openEnrol();
    else if (act === "close") closeEnrol();
    else if (act === "pick") pickCandidate(this);
    else if (act === "submit") submitEnrol();
    else if (act === "remove") send("att_remove", { person: this.getAttribute("data-person") });
    else if (act === "report") send("att_report", { month: (A.data && A.data.report && A.data.report.month) || monthNow() });
    else if (act === "report-close") send("att_report", { month: "" });
    else if (act === "month") {
      var base = (A.data && A.data.report && A.data.report.month) || "";
      send("att_report", { month: shiftMonth(base, parseInt(this.getAttribute("data-step"), 10)) });
    }
    else if (act === "today") send("att_report", { month: monthNow() });
    else if (act === "export") send("att_export", { month: (A.data && A.data.report && A.data.report.month) || monthNow() });
    else if (act === "report-person") {
      var month = (A.data && A.data.report && A.data.report.month) || monthNow();
      send("att_report", { month: month, person: this.getAttribute("data-person") || "" });
    }
    else if (act === "day-edit") openDay(parseInt(this.getAttribute("data-person"), 10), this.getAttribute("data-day"));
    else if (act === "day-save") submitDay();
    else if (act === "day-clear") {
      if (A.edit) send("att_day_clear", { person: String(A.edit.person), day: A.edit.day });
      closeDialog();
    }
    else if (act === "phone") send("phone");
    else if (act === "settings") openSettings();
    else if (act === "backup") send("cloud_backup", {});
    else if (act === "settings-save") submitSettings();

  });

  $(document).on("change", "#att-feedsel", function () {
    send("select", { feed: String(this.value) });
  });

  $(document).on("keydown", function (e) {
    if (e.key === "Escape" && !byId("att-scrim").classList.contains("hidden")) closeEnrol();
  });

  setInterval(function () {
    byId("att-clock").textContent = clockNow();
    if (!A.data || !document.body.classList.contains("mode-attendance")) return;
    renderToday(A.data);
    renderStage(state, A.data);
  }, 15000);
  byId("att-clock").textContent = clockNow();
})();
