/* Kings Tower. One page, one view model, no framework. */

(function () {
  "use strict";

  var state = null;
  var TIMERS = [];

  var $ = function (id) { return document.getElementById(id); };

  function esc(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function money(value, digits) {
    if (value == null || isNaN(value)) return "—";
    var d = digits == null ? 0 : digits;
    var sign = value > 0 ? "+" : value < 0 ? "-" : "";
    return sign + "$" + Math.abs(value).toLocaleString(undefined, {
      minimumFractionDigits: d, maximumFractionDigits: d
    });
  }

  function num(value, digits) {
    if (value == null || isNaN(value)) return "—";
    return Number(value).toLocaleString(undefined, {
      minimumFractionDigits: digits == null ? 2 : digits,
      maximumFractionDigits: digits == null ? 2 : digits
    });
  }

  function toneClass(value) {
    return value == null || value === 0 ? "" : value > 0 ? "up" : "down";
  }

  function level(value) {
    return value == null ? null : Number(value);
  }

  /* ------------------------------------------------------------ pills */
  function pills(s) {
    var out = [];
    var phase = s.session.phase;
    var cls = phase === "rth" ? "live" : phase === "globex" ? "" : "warn";
    out.push('<span class="pill ' + cls + '"><span class="led"></span>' + esc(s.session.label) + "</span>");
    out.push('<span class="pill ' + (s.tape.ok ? "live" : "off") + '"><span class="led"></span>' +
      (s.tape.ok ? "Tape " + esc(s.tape.source) : "Tape offline") + "</span>");
    out.push('<span class="pill">' + esc(s.contract.code) + "</span>");
    if (s.demo) out.push('<span class="pill demo">Demo</span>');
    return out.join("");
  }

  /* ------------------------------------------------------------ city */
  function padHeight(pad) {
    if (pad.coming_soon) return 84;
    if (pad.tone === "up") return 168;
    if (pad.tone === "down") return 132;
    return 150;
  }

  function padHtml(pad, s) {
    var lit = pad.live && pad.tone !== "empty" ? " lit" : "";
    var cls = "pad" + lit + (pad.coming_soon ? " empty" : "");
    var tag = pad.coming_soon ? '<span class="pad-tag">Coming soon</span>' : "";
    return '<button class="' + cls + '" data-pad="' + esc(pad.id) + '" aria-label="' + esc(pad.name) + '">' +
      tag +
      '<span class="beam"></span>' +
      '<span class="tower" style="--h:' + padHeight(pad) + 'px"></span>' +
      '<span class="pad-name">' + esc(pad.name) + "</span>" +
      '<span class="pad-signal">' + esc(pad.coming_soon ? "No strategy yet" : pad.signal) + "</span>" +
      "</button>";
  }

  function hqHtml(s) {
    var hq = s.hq;
    var signal = hq.bots_live + " live · " + hq.pads_open + " open";
    return '<button class="pad hq lit" data-pad="hq" aria-label="HQ">' +
      '<span class="beam"></span>' +
      '<span class="tower" style="--h:196px"></span>' +
      '<span class="pad-name">HQ</span>' +
      '<span class="pad-signal">' + esc(signal) + "</span>" +
      "</button>";
  }

  function renderCity(s) {
    $("city").innerHTML =
      '<div class="city-top"><h2>The tower</h2><span class="muted">' +
      esc(s.contract.label) + " · " + esc(s.focus_day) + "</span></div>" +
      '<div class="pads">' + hqHtml(s) + s.pads.map(function (p) { return padHtml(p, s); }).join("") + "</div>";
  }

  /* ------------------------------------------------------------ ladder */
  function ladderHtml(levels, plan) {
    var onh = levels ? level(levels.onh) : null;
    var onl = levels ? level(levels.onl) : null;
    if (onh == null || onl == null) {
      return '<div class="empty">No overnight levels stored for this day.</div>';
    }
    var span = Math.max(onh - onl, 0.25);
    var pos = function (value) {
      return Math.min(100, Math.max(0, ((Number(value) - onl) / span) * 100));
    };
    var last = level(levels.last);
    var marker = last == null ? "" :
      '<span class="ladder-marker" style="left:' + pos(last).toFixed(2) + '%" title="Last ' + num(last) + '"></span>';
    var ticks = "";
    if (plan) {
      if (plan.entry != null) ticks += '<span class="ladder-tick entry" style="left:' + pos(plan.entry).toFixed(2) + '%" title="Entry"></span>';
      if (plan.stop != null) ticks += '<span class="ladder-tick stop" style="left:' + pos(plan.stop).toFixed(2) + '%" title="Stop"></span>';
    }
    var under = last == null
      ? '<span>Last price not available</span>'
      : "<span>Last <strong>" + num(last) + "</strong></span>" +
        "<span>" + (levels.to_onh != null ? num(levels.to_onh, 0) + " to high · " + num(levels.to_onl, 0) + " to low" : "") + "</span>";
    return '<div class="ladder">' +
      '<div class="ladder-labels"><span>Overnight low ' + num(onl) + "</span><span>Overnight high " + num(onh) + "</span></div>" +
      '<div class="ladder-track">' + marker + ticks + "</div>" +
      '<div class="ladder-legend">' + under + "</div>" +
      "</div>";
  }

  /* ------------------------------------------------------------ call panel */
  function rowsHtml(plan, levels) {
    if (!plan) {
      return '<div class="empty">No plan stored for this day yet. The tower makes one at 9:25 on a trading day.</div>';
    }
    var items = [
      ["Entry", num(plan.entry)],
      ["Stop", num(plan.stop)],
      ["Target", num(plan.tp1)],
      ["Size", plan.size ? esc(plan.size) + " MNQ" : "stand aside"],
      ["Risk", plan.risk_usd == null ? "—" : money(plan.risk_usd, 0)],
      ["Last", levels && levels.last != null ? num(levels.last) : "—"]
    ];
    return '<div class="rows">' + items.map(function (item) {
      return '<div class="row"><div class="k">' + item[0] + '</div><div class="v">' + item[1] + "</div></div>";
    }).join("") + "</div>";
  }

  function timelineHtml(pad) {
    return '<div class="timeline">' + (pad.timeline || []).map(function (step) {
      return '<div class="step ' + (step.state === "done" ? "done" : "") + '">' +
        '<span class="dot"></span><span>' + esc(step.label) + "</span></div>";
    }).join("") + "</div>";
  }

  function notesHtml(pad) {
    var notes = (pad.notes || []).filter(Boolean);
    if (!notes.length) return "";
    return '<ul class="notes">' + notes.map(function (note) {
      return "<li>" + esc(note) + "</li>";
    }).join("") + "</ul>";
  }

  function callHtml(s) {
    var pad = s.pads.filter(function (p) { return !p.coming_soon; })[0];
    if (!pad) {
      return '<div class="card-head"><div><h2>No strategy yet</h2><p class="sub">Add a bot to fill a pad.</p></div></div>';
    }
    var badge = pad.tone === "up" ? "up" : pad.tone === "down" ? "down" : pad.tone === "live" ? "live" : "";
    return '<div class="call-head">' +
      "<div><h2>" + esc(pad.name) + '</h2><p class="sub">' + esc(pad.strategy) + " · " + esc(pad.source === "record" ? "from the record" : pad.source === "tower" ? "made by the tower" : "no plan") + "</p></div>" +
      '<span class="badge ' + badge + '">' + esc(pad.status) + "</span>" +
      "</div>" +
      ladderHtml(pad.levels, pad.plan) +
      rowsHtml(pad.plan, pad.levels) +
      timelineHtml(pad) +
      notesHtml(pad);
  }

  /* ------------------------------------------------------------ standing */
  function standingHtml(s) {
    var record = s.hq.record;
    var rate = s.hq.win_rate;
    var source = s.record_source;
    return '<div class="card-head"><h2>Standing</h2><span class="muted">' + esc(source.label) + "</span></div>" +
      '<div class="metrics">' +
      '<div class="metric"><div class="k">Record</div><div class="v num">' + esc(record) + "</div>" +
      '<div class="s">' + (rate == null ? "no graded days" : (rate * 100).toFixed(0) + "% calls right") + "</div>" +
      '<div class="bar"><span style="width:' + (rate == null ? 0 : Math.round(rate * 100)) + '%"></span></div></div>' +
      '<div class="metric"><div class="k">Sim P&amp;L</div><div class="v num ' + toneClass(s.hq.sim_pnl) + '">' +
      money(s.hq.sim_pnl) + '</div><div class="s">' + (s.hq.today_pnl == null ? "today not graded" : "today " + money(s.hq.today_pnl)) + "</div></div>" +
      "</div>" +
      '<div style="margin-top:14px">' +
      '<div class="mini"><span class="k">Next job</span><span>' + esc(s.session.next ? s.session.next.label + " · " + formatWhen(s.session.next.at) : "none scheduled") + "</span></div>" +
      '<div class="mini"><span class="k">Focus day</span><span class="num">' + esc(s.focus_day) + "</span></div>" +
      '<div class="mini"><span class="k">Contract</span><span>' + esc(s.contract.label) + "</span></div>" +
      "</div>" +
      (source.kind === "sample" ? '<p class="muted" style="margin-top:14px">' + esc(source.reason) + "</p>" : "");
  }

  function formatWhen(iso) {
    if (!iso) return "—";
    var when = new Date(iso);
    if (isNaN(when.getTime())) return String(iso);
    return when.toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  }

  /* ------------------------------------------------------------ tape */
  function tapeHtml(s) {
    var tape = s.tape;
    var body;
    if (!tape.ok || tape.last == null) {
      body = '<div class="empty">' + esc(tape.reason || "The price tape is offline.") + "<br>The record and the plan still show.</div>";
    } else {
      var bars = tape.bars || [];
      var first = bars.length ? bars[0].c : tape.last;
      var change = tape.last - first;
      body = '<div class="metrics">' +
        '<div class="metric"><div class="k">' + esc(tape.source === "sample" ? "Sample price" : "Last") + "</div>" +
        '<div class="v num">' + num(tape.last) + '</div><div class="s">' +
        (tape.source === "sample" ? "made up for the demo" : "read-only feed") + "</div></div>" +
        '<div class="metric"><div class="k">Session move</div><div class="v num ' + toneClass(change) + '">' +
        (change >= 0 ? "+" : "") + num(change, 0) + '</div><div class="s">over the shown bars</div></div>' +
        "</div>";
    }
    return '<div class="card-head"><h2>Tape</h2><span class="muted">' + esc(tape.symbol || "") + "</span></div>" + body;
  }

  /* ------------------------------------------------------------ towers */
  function towerCardHtml(pad) {
    var badge = pad.tone === "up" ? "up" : pad.tone === "down" ? "down" : pad.tone === "live" ? "live" : "";
    var body = "";
    if (pad.plan) {
      body = '<div class="rows" style="margin-top:14px">' +
        '<div class="row"><div class="k">Signal</div><div class="v">' + esc(pad.signal) + "</div></div>" +
        '<div class="row"><div class="k">Entry</div><div class="v">' + num(pad.plan.entry) + "</div></div>" +
        '<div class="row"><div class="k">Stop</div><div class="v">' + num(pad.plan.stop) + "</div></div>" +
        '<div class="row"><div class="k">Target</div><div class="v">' + num(pad.plan.tp1) + "</div></div>" +
        "</div>";
    } else if (pad.coming_soon) {
      body = '<p class="muted" style="margin-top:12px">Empty pad. A bot is a class registered in kings_tower/bots.</p>';
    } else {
      body = '<p class="muted" style="margin-top:12px">' + esc(pad.status) + ". No plan stored for " + esc(state.focus_day) + ".</p>";
    }
    return '<article class="card tower-card' + (pad.coming_soon ? " empty" : "") + '" id="tower-' + esc(pad.id) + '">' +
      '<span class="stripe"></span>' +
      '<div class="state"><h3>' + esc(pad.name) + "</h3>" +
      (pad.coming_soon ? '<span class="badge">Coming soon</span>' : '<span class="badge ' + badge + '">' + esc(pad.status) + "</span>") +
      "</div>" +
      '<p class="strategy">' + esc(pad.strategy) + "</p>" +
      body +
      (pad.record && pad.record.label ? '<div class="mini" style="margin-top:14px"><span class="k">Record</span><span class="num">' + esc(pad.record.label) + " · " + money(pad.record.sim_pnl) + "</span></div>" : "") +
      "</article>";
  }

  function renderTowers(s) {
    $("towers").innerHTML = s.pads.map(towerCardHtml).join("");
  }

  /* ------------------------------------------------------------ performance */
  function renderPerformance(s) {
    var sum = s.performance.summary;
    var tiles = [
      ["Record", esc(sum.label), sum.days + " graded"],
      ["Win rate", sum.win_rate == null ? "—" : (sum.win_rate * 100).toFixed(0) + "%", "calls right"],
      ["Sim P&L", money(sum.sim_pnl), "all graded days"],
      ["Best / worst", (money(sum.best) + " / " + money(sum.worst)), "single day"]
    ];
    $("perf-tiles").innerHTML = tiles.map(function (tile) {
      return '<div class="tile"><div class="k">' + tile[0] + '</div><div class="v num">' + tile[1] +
        '</div><div class="s">' + tile[2] + "</div></div>";
    }).join("");

    var cells = s.performance.cells || [];
    var peak = cells.reduce(function (max, cell) { return Math.max(max, Math.abs(cell.pnl)); }, 0) || 1;
    $("heat").innerHTML = cells.length
      ? cells.map(function (cell) {
          var weight = Math.min(0.85, 0.16 + (Math.abs(cell.pnl) / peak) * 0.7);
          var colour = cell.pnl > 0 ? "rgba(78,201,160," + weight.toFixed(2) + ")"
            : cell.pnl < 0 ? "rgba(224,115,107," + weight.toFixed(2) + ")" : "rgba(255,255,255,0.03)";
          return '<div class="cell" style="background:' + colour + '" title="' + esc(cell.date) + " · " + money(cell.pnl, 2) + '">' +
            esc(cell.date.slice(5)) + "</div>";
        }).join("")
      : '<div class="empty">No graded days yet. The record fills this after 4:30.</div>';

    var rows = (s.performance.journal || []).map(function (row) {
      return "<tr><td>" + esc(row.date) + "</td><td>" + esc(row.call) + "</td><td>" + esc(row.first_touch) +
        '</td><td class="num">' + esc(row.time || "—") + "</td><td>" + verdict(row.correct) +
        '</td><td class="num ' + toneClass(row.pnl) + '">' + money(row.pnl) + "</td></tr>";
    }).join("");
    $("perf-table").innerHTML = rows
      ? "<table><thead><tr><th>Day</th><th>Call</th><th>First touch</th><th>Time</th><th>Right</th><th>Sim</th></tr></thead><tbody>" + rows + "</tbody></table>"
      : '<div class="empty">Nothing graded yet.</div>';
    $("perf-count").textContent = (s.performance.journal || []).length + " shown";
  }

  function verdict(value) {
    if (value === true || value === 1) return '<span class="tag win">Right</span>';
    if (value === false || value === 0) return '<span class="tag loss">Wrong</span>';
    return '<span class="tag">Not graded</span>';
  }

  /* ------------------------------------------------------------ journal */
  function renderJournal(s) {
    var rows = (s.performance.journal || []).map(function (row) {
      return "<tr><td>" + esc(row.date) + "</td><td>" + esc(row.call) + "</td><td>" + esc(row.first_touch) +
        '</td><td class="num">' + esc(row.time || "—") + "</td><td>" + esc(row.result || "—") +
        "</td><td>" + verdict(row.correct) +
        '</td><td class="num ' + toneClass(row.pnl) + '">' + money(row.pnl) + "</td></tr>";
    }).join("");
    $("journal-count").textContent = (s.performance.journal || []).length + " days · " + s.record_source.label;
    $("journal").innerHTML = rows
      ? "<table><thead><tr><th>Day</th><th>Call</th><th>First touch</th><th>Time</th><th>Result</th><th>Right</th><th>Sim</th></tr></thead><tbody>" + rows + "</tbody></table>"
      : '<div class="empty">The journal fills as days are graded.</div>';

    var pad = s.pads.filter(function (p) { return !p.coming_soon; })[0];
    $("journal-today").innerHTML = pad
      ? timelineHtml(pad) + notesHtml(pad)
      : '<div class="empty">No bot yet.</div>';
  }

  /* ------------------------------------------------------------ about */
  function renderAbout(s) {
    $("about").innerHTML =
      '<div class="card-head"><h2>About Kings Tower</h2><span class="muted">v' + esc(s.version) + "</span></div>" +
      '<div class="about-grid">' +
      "<div><h3>Safety</h3><ul>" +
      "<li>Read-only. It never places, changes or cancels a trade.</li>" +
      "<li>It never writes into the King's Call folder. The notebook is opened read-only.</li>" +
      "<li>The phone page is view-only and never sees the PIN of any trading account.</li>" +
      "<li>No trading keys are stored by this app.</li></ul></div>" +
      "<div><h3>Sources</h3><ul>" +
      "<li>Record: " + esc(s.record_source.label) + ".</li>" +
      "<li>Plan, update and grade: made by the tower at 9:25, 10:00 and 16:30 Eastern on trading days.</li>" +
      "<li>Prices: one read-only chart request to a public feed.</li></ul></div>" +
      "<div><h3>Add a bot</h3><p>Make a class and register it in one place:</p>" +
      "<pre>@register\nclass MyBot(Bot):\n    id = \"my_bot\"\n    name = \"My Bot\"\n    strategy = \"What it watches\"\n\n    def snapshot(self, ctx):\n        return Pad(...)</pre></div>" +
      "</div>";
  }

  /* ------------------------------------------------------------ chrome */
  function renderBanner(s) {
    var messages = (s.warnings || []).filter(Boolean).slice();
    if (s.demo) messages.unshift("Demo mode: sample record and sample prices. No network.");
    var box = $("banner");
    box.hidden = messages.length === 0;
    box.innerHTML = messages.map(esc).join(" · ");
  }

  function renderFoot(s) {
    $("foot").innerHTML = "<span>" + esc(s.safety) + "</span><span>Updated " +
      esc(new Date(s.generated_at).toLocaleTimeString()) + "</span>";
    $("rail-clock").textContent = s.session.label + " · " + s.session.clock;
  }

  var TITLES = {
    dashboard: ["Dashboard", "Every pad, the plan and the record."],
    towers: ["Towers", "One pad per strategy."],
    performance: ["Performance", "Simulated results from the record."],
    journal: ["Journal", "Each graded day, newest first."],
    about: ["About", "What this app reads, and what it will not do."]
  };

  function showView(name) {
    if (!TITLES[name]) name = "dashboard";
    Object.keys(TITLES).forEach(function (key) {
      var section = $("view-" + key);
      if (section) section.hidden = key !== name;
    });
    document.querySelectorAll("#nav a").forEach(function (link) {
      link.classList.toggle("on", link.getAttribute("data-view") === name);
    });
    $("view-title").textContent = TITLES[name][0];
    $("view-sub").textContent = TITLES[name][1];
  }

  function render() {
    if (!state) return;
    $("pills").innerHTML = pills(state);
    renderBanner(state);
    renderCity(state);
    $("call").innerHTML = callHtml(state);
    $("standing").innerHTML = standingHtml(state);
    $("tape").innerHTML = tapeHtml(state);
    renderTowers(state);
    renderPerformance(state);
    renderJournal(state);
    renderAbout(state);
    renderFoot(state);
  }

  function loading(text) {
    $("view-sub").textContent = text;
  }

  function load() {
    return fetch("/api/state", { credentials: "same-origin", cache: "no-store" })
      .then(function (response) {
        if (!response.ok) throw new Error("HTTP " + response.status);
        return response.json();
      })
      .then(function (payload) {
        state = payload;
        document.body.dataset.mode = payload.demo ? "demo" : "live";
        render();
      })
      .catch(function (error) {
        loading("Cannot read the tower (" + error.message + "). Retrying.");
      });
  }

  function start() {
    showView((location.hash || "#dashboard").slice(1));
    window.addEventListener("hashchange", function () {
      showView((location.hash || "#dashboard").slice(1));
    });
    document.addEventListener("click", function (event) {
      var target = event.target.closest("[data-pad]");
      if (!target) return;
      var id = target.getAttribute("data-pad");
      if (id === "hq") { location.hash = "#towers"; return; }
      location.hash = "#towers";
      var card = document.getElementById("tower-" + id);
      if (card) card.scrollIntoView({ behavior: "smooth", block: "center" });
    });
    load();
    TIMERS.push(setInterval(load, 30000));
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) load();
    });
  }

  window.towerRefresh = load;
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
