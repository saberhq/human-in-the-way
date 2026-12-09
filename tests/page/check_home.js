// world: kit.js core.js home.js start.js
// The Board's checks: the strip, the rail of session cards, Needs you, the flags, one session's pane, and the writes.
var PAGE_DONE = (function () {
  "use strict";

  var say = typeof print === "function" ? print : function () {};
  var results = [];

  function check(name, ok, detail) {
    results.push({ name: name, ok: !!ok });
    say((ok ? "pass  " : "FAIL  ") + name + (ok || detail === undefined ? "" : "  (" + detail + ")"));
  }

  function el(id) { return document.getElementById(id); }
  function all(sel, root) { return (root || document).querySelectorAll(sel); }
  function text(node) { return node ? node.textContent.replace(/\s+/g, " ").trim() : ""; }
  function key(name) { return DOM.fire("document", "keydown", { key: name }); }
  function copy(x) { return JSON.parse(JSON.stringify(x)); }
  function posts(path) {
    return DOM.requests.filter(function (r) { return r.url === path && r.method === "POST"; })
      .map(function (r) { return JSON.parse(r.body); });
  }
  async function handlers() { await Promise.all(DOM.pendingHandlers.splice(0)); await DOM.settle(); }
  function card(sid) { return document.querySelector('#sessions-cards .card[data-sess="' + sid + '"]'); }
  function row(id) { return document.querySelector('#asks-rows .row.ask[data-open="' + id + '"]'); }
  function seenOf(id) { return row(id).querySelector("[data-dismiss]"); }
  function reads() { return DOM.requests.filter(function (r) { return r.url === "/api/state"; }).length; }

  // The events a pointer sends for one click on `node`, in the browser's order, the mouse's twins included. A mouse
  // moves onto the node first when `move` is true, and rests where it was otherwise; a finger sends its mouse events
  // after it lifts, in a later task.
  var XY = 0;
  function pointer(node, type, kind) {
    DOM.fire(node, type, { pointerType: kind || "mouse", isPrimary: true, clientX: XY, clientY: 0 });
  }
  function mouseClick(node, move) {
    if (move) { XY += 1; pointer(node, "pointermove"); pointer(node, "mousemove"); pointer(node, "mouseover"); }
    pointer(node, "pointerdown"); pointer(node, "mousedown"); pointer(node, "pointerup"); pointer(node, "mouseup");
    DOM.fire(node, "click", { detail: 1 });
  }
  function fingerDown(node) { pointer(node, "pointerdown", "touch"); }
  function fingerUp(node) {
    pointer(node, "pointerup", "touch"); DOM.advance(30); pointer(node, "mousedown"); pointer(node, "mouseup");
    DOM.fire(node, "click", { detail: 1 });
  }
  // A person's click: the dashboard still for a moment, the pointer moved onto the control, then the click.
  async function press(find) {
    DOM.advance(700); await DOM.settle();
    var node = find();
    mouseClick(node, true);
    return node;
  }

  // A state with one question snoozed, in the shape the server gives a deferred question.
  function snoozed() {
    var s = copy(FIXTURES["state.json"]);
    var a7 = s.needs_you.filter(function (a) { return a.id === "A7"; })[0];
    s.needs_you = s.needs_you.filter(function (a) { return a.id !== "A7"; });
    a7.deferred_until = "2026-03-13T15:30:00+00:00";
    s.deferred = [a7];
    return s;
  }

  async function run() {
    await DOM.settle();
    await refresh(true);

    // ------------------------------------------------ the rail
    var cards = all("#sessions-cards .card");
    check("the active rail draws one card per session still at work, newest activity first; an ended one is not there",
      cards.map(function (c) { return c.dataset.sess; }).join(" ") === "8b2d4f60 3f9a1c2e e05b7d92 c47e9a13",
      cards.map(function (c) { return c.dataset.sess; }).join(" "));
    var c1 = card("3f9a1c2e");
    check("a card shows its id, its task, its state and its open questions",
      text(c1.querySelector(".tok.sess")) === "3f9a1c2e" && text(c1.querySelector(".tids")) === "T3" &&
      text(c1.querySelector(".st")) === "waiting" && c1.querySelector(".st").classList.contains("waiting") &&
      text(c1.querySelector(".asks.blk")) === "2 asks" && c1.querySelector(".dot").classList.contains("wait"));
    check("a decision or a review still open locks the card's archive box",
      c1.querySelector(".carch.locked") !== null && /A7/.test(c1.querySelector(".carch.locked").getAttribute("title")));
    var c2 = card("8b2d4f60");
    check("a named card shows its name beside its id, and its helpers and background work as one count",
      text(c2.querySelector(".sd")) === "• the fit" && text(c2.querySelectorAll(".asks")[0]) === "2 running" &&
      /1 helper running, 1 finished · 1 task in the background/.test(c2.querySelectorAll(".asks")[0].getAttribute("title")));
    var c3 = card("e05b7d92");
    check("a refused report marks the state in amber and says so on the state's hover, never beside the clock",
      c3.classList.contains("flag-idle") && !/refused/.test(text(c3.querySelector(".ago"))) &&
      /was refused/.test(c3.querySelector(".st").getAttribute("title")));
    check("a card's clock is how long since it was last active, the time on its hover",
      text(c3.querySelector(".ago")) === "58 min" && /^last active /.test(c3.querySelector(".ago").getAttribute("title")) &&
      text(c1.querySelector(".ago")) === "38 min");
    check("a card with only a note to see is not locked", card("c47e9a13").querySelector(".carch:not(.locked)") !== null);
    check("no card carries a cell for tokens, context or spend", all("#sessions-cards .tk").length === 0);
    check("the rail's head counts the two views, the ended session under archived, and the overview counts the tasks in flight",
      text(el("sessions-aside")) === "active 4 archived 1" && /4 in flight/.test(text(el("sessions-top"))) &&
      /6 asks/.test(text(el("sessions-top"))), text(el("sessions-aside")));
    DOM.fire(document.querySelector('#sessions-aside [data-sessview="archived"]'), "click");
    check("a session that ended sits under archived at once, with a grey dot and no archive box",
      all("#sessions-cards .card").map(function (c) { return c.dataset.sess; }).join(" ") === "1d6a3b78" &&
      card("1d6a3b78").querySelector(".dot").classList.contains("off") && card("1d6a3b78").querySelector(".carch") === null);
    DOM.fire(document.querySelector('#sessions-aside [data-sessview="active"]'), "click");

    // ------------------------------------------------ the rail's order, a long rest, and an open card's tasks
    var moved = copy(FIXTURES["state.json"]);
    moved.sessions[3].last = "2026-03-12T15:29:00+00:00";
    moved.sessions[2].refused = null;
    moved.sessions[2].since = moved.sessions[2].last = "2026-03-12T12:29:00+00:00";
    moved.sessions[3].state = "idle"; moved.sessions[3].since = "2026-03-12T12:31:00+00:00";
    moved.in_flight[0].owner = "3f9a1c2e";
    DOM.routes["/api/state"] = moved;
    await refresh(true);
    check("a session that moves goes to the head of the active rail",
      all("#sessions-cards .card").map(function (c) { return c.dataset.sess; }).join(" ") === "c47e9a13 8b2d4f60 3f9a1c2e e05b7d92",
      all("#sessions-cards .card").map(function (c) { return c.dataset.sess; }).join(" "));
    check("a session idle for 3 hours turns its state word amber and says so on its hover; 2 h 59 min does not",
      card("e05b7d92").classList.contains("flag-idle") && /quiet over 3 h/.test(card("e05b7d92").querySelector(".st").getAttribute("title")) &&
      !card("c47e9a13").classList.contains("flag-idle") && !/quiet over/.test(card("c47e9a13").querySelector(".st").getAttribute("title")));
    selectSession("3f9a1c2e");
    var heads = all("#sessions-cards .card.open .onx .onh");
    check("the open card heads every task the session holds, each with its title and its type",
      heads.map(function (h) { return text(h.querySelector(".tok")) + "=" + text(h.querySelector(".type")); }).join(" ") === "T3=review T1=ops" &&
      text(heads[1].querySelector(".ont")) === FIXTURES["tasks.json"].tasks[0].title,
      heads.map(text).join(" | "));
    var none = copy(moved); none.closed = 0;
    DOM.routes["/api/state"] = none;
    await refresh(true);
    check("with no closed question, a session's pane offers none to show", el("one-asks").querySelector("[data-oneclosed]") === null);
    selectSession("");
    check("and neither does Needs you", el("asks-rows").querySelector("[data-askclosed]") === null);
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    await refresh(true);

    // ------------------------------------------------ the strip
    check("the strip shows each task in flight as a chip, then the open questions counted",
      all("#home-flight .tfl").map(function (c) { return c.dataset.id; }).join(" ") === "T1 T3 T5 T6" &&
      text(el("home-aside")) === "6 open questions · 2 blocking");
    check("the strip's chips are the tasks no card in the view carries, each a plain chip with no type pill",
      all("#home-tids [data-askt]").map(function (c) { return c.dataset.askt; }).join(" ") === "T1" &&
      el("home-tids").querySelector(".pill") === null, text(el("home-tids")));

    // ------------------------------------------------ Needs you
    var rows = all("#asks-rows .row.ask");
    check("Needs you lists the decisions and reviews, blocking first, then the notes",
      rows.map(function (r) { return r.dataset.open; }).join(" ") === "A2 A7 A3 A6 A4 A5",
      rows.map(function (r) { return r.dataset.open; }).join(" "));
    check("the panel's head counts what is open and blocking", text(el("asks-aside")) === "6 open · 2 blocking");
    check("a blocking question has the blocking pill; a review its type",
      text(row("A2").querySelector(".pill")) === "blocking" && row("A3").querySelector(".pill.type-review") !== null);
    check("a note has `seen`, a decision or review has `snooze`, and nothing else",
      text(row("A4").querySelector(".acts")) === "seen" && text(row("A7").querySelector(".acts")) === "snooze" &&
      row("A4").querySelector(".ansin") === null && row("A7").querySelector(".ansin") !== null);
    check("a question whose session ended says where an answer goes, before the question",
      text(row("A2").querySelector(".ahome")) === "waits for T1's next session ·");
    check("an answered question that is still open says so, and its detail names who gave the answer",
      text(row("A6").querySelector(".ahome")) === "answered ·" &&
      /^answer · yours, relayed by 8b2d4f60 · .*: Looked at it\./.test(text(row("A6").querySelector(".detail .opts"))));
    check("an answer's line says whether its session has been told it",
      / · not yet told to its session: Looked at it\./.test(text(row("A6").querySelector(".detail .opts"))));
    check("a decision's detail holds its recommendation and where its answer goes",
      text(row("A7").querySelector(".rec")) === FIXTURES["state.json"].needs_you[1].rec &&
      /an answer goes to 3f9a1c2e/.test(text(row("A7").querySelector(".detail"))));
    check("the chips hold `seen all fyi` with its count", text(el("asks-chips")) === "seen all fyi2");
    DOM.fire(row("A7"), "click");
    check("a click on a row opens it, and the open survives a refresh", row("A7").classList.contains("open") &&
      (await refresh(true), row("A7").classList.contains("open")));
    DOM.fire(row("A7"), "click");

    // ------------------------------------------------ the flags
    check("the flags panel is shut at first and counts what the kit's checks found",
      el("p-flags").classList.contains("shut") && text(el("flags-aside")) === "1 outstanding" &&
      text(document.querySelector("#flags-rows .chk")) === "sessions" &&
      document.querySelector('#flags-rows [data-gosess="e05b7d92"]') !== null);
    var flagged = copy(FIXTURES["state.json"]);
    flagged.store = { state: "paused", reason: null, skipped_lines: 3 };
    flagged.sessions[0].overdue = true;
    var tasks = copy(FIXTURES["tasks.json"]);
    tasks.tasks[2].problems = ["no lede"];
    var ideas = copy(FIXTURES["ideas.json"]);
    ideas.ideas[0].problems = ["no proposed_by"];
    DOM.routes["/api/state"] = flagged; DOM.routes["/api/tasks"] = tasks; DOM.routes["/api/ideas"] = ideas;
    await refresh(true);
    var chk = all("#flags-rows .chk").map(function (c) { return c.textContent; }).join(" ");
    check("file problems, late sessions and the records' state are flags, each under its check",
      chk === "tasks ideas sessions records" && text(el("flags-aside")) === "6 outstanding" &&
      document.querySelector('#flags-rows a.tok[href="#/task/T3"]') !== null &&
      document.querySelector('#flags-rows a.tok[href="#/idea/' + ideas.ideas[0].slug + '"]') !== null &&
      /3 lines of the records could not be read/.test(text(el("flags-rows"))), chk + " / " + text(el("flags-aside")));
    check("an overdue session's card says so on its state word, in amber, its clock left as it is",
      /overdue/.test(card("3f9a1c2e").querySelector(".st").getAttribute("title")) &&
      card("3f9a1c2e").classList.contains("flag-idle") && text(card("3f9a1c2e").querySelector(".ago")) === "38 min");
    DOM.routes["/api/state"] = FIXTURES["state.json"]; DOM.routes["/api/tasks"] = FIXTURES["tasks.json"];
    DOM.routes["/api/ideas"] = FIXTURES["ideas.json"];

    // ------------------------------------------------ the kit's three states, under the check `kit`
    function kitState(kit) { var s = copy(FIXTURES["state.json"]); s.kit = Object.assign(copy(s.kit), kit); return s; }
    function kitLines() {
      var row = all("#flags-rows .frow").filter(function (r) { return text(r.querySelector(".chk")) === "kit"; })[0];
      return row ? all(".fp", row).map(text) : [];
    }
    await refresh(true);
    check("the shipped kit, neither behind, ahead nor old, raises no flag", kitLines().length === 0 &&
      text(el("flags-aside")) === "1 outstanding");
    DOM.routes["/api/state"] = kitState({ project_version: "0.0.9", behind: true });
    await refresh(true);
    var said = kitLines();
    check("a project set up with an older kit is one line under kit, with both versions and /setup",
      said.length === 1 && said[0].indexOf("set up with the kit's 0.0.9, older than the installed " + FIXTURES["state.json"].kit.version) >= 0 &&
      /\/setup in a session/.test(said[0]) && text(all("#flags-rows .chk")[0]) === "kit", said.join(" | "));
    DOM.routes["/api/state"] = kitState({ project_version: "0.2.0", ahead: true, old: true, age_days: 400 });
    await refresh(true);
    said = kitLines();
    check("a newer project and an old kit are a line each, the age in months, each saying how to update",
      said.length === 2 && said[0].indexOf("newer than the installed " + FIXTURES["state.json"].kit.version) >= 0 &&
      /released 13 months ago, and it never checks for newer releases itself/.test(said[1]) &&
      said.every(function (line) { return /--version shows how to update the plugin/.test(line); }), said.join(" | "));
    DOM.routes["/api/state"] = kitState({ project_version: '0.2.0"><img src=x onerror=alert(1)>', ahead: true,
      behind: true, version: "<b>1</b>", old: true, age_days: "<i>9</i>" });
    await refresh(true);
    var flagsHtml = el("flags-rows").innerHTML;
    check("a hostile project version, version or age draws no line and no markup of its own",
      kitLines().length === 0 && !/<img|<b>|<i>|onerror/.test(flagsHtml) && HOSTILE.shown(flagsHtml) === 0, flagsHtml);
    DOM.routes["/api/state"] = kitState({ project_version: "0.0.1<script>", behind: true });
    await refresh(true);
    check("a project version that is not three numbers draws nothing", kitLines().length === 0);
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    await refresh(true);
    await refresh(true);

    // ------------------------------------------------ one session: its card opens, its questions fill the pane
    DOM.fire(card("3f9a1c2e"), "click");
    c1 = card("3f9a1c2e");
    check("a click on a card picks it: it opens in place, the pane shows its questions, and the address names it",
      c1.classList.contains("open") && c1.classList.contains("on") && el("home-all").hidden && !el("home-one").hidden &&
      location.hash === "#board=3f9a1c2e" && localStorage.getItem("demo.board.home") === "3f9a1c2e");
    var cx = c1.querySelector(".cx");
    check("the open card shows the task's title and its plain words",
      text(cx.querySelector(".ont")) === FIXTURES["state.json"].sessions[0].task.title &&
      text(cx.querySelector(".rf")) === FIXTURES["state.json"].sessions[0].task.plain &&
      /T3 in plain words/.test(text(cx.querySelector(".rfsrc"))));
    var ptr = cx.querySelector("a.tok.ent");
    check("the file it pointed at is a link into Docs", ptr && ptr.getAttribute("href") === "#/doc/docs/sensor-drift.md" &&
      text(ptr) === "docs/sensor-drift.md");
    var flight = all(".tier", cx)[0], line = flight.querySelector(".row.qtask:not(.qhd)");
    check("in flight is a table under its heading: task, under it, blocked by, last; then what it waits on and until when",
      text(flight.querySelector(".sh")) === "in flight1task" && text(flight.querySelector(".row.qtask.qhd")) === "taskunder itblocked bylast" &&
      flight.querySelectorAll(".row.qtask:not(.qhd)").length === 1 && /you · until/.test(text(flight.querySelector(".rows+.kv"))),
      text(flight));
    check("its line names the task and its type, nothing under it, the open questions on the task as what blocks it, and when it last moved",
      text(line.querySelector(".task")) === "T3 review" && text(line.querySelector(".under")) === "—" &&
      all(".blk .tok.ask", line).map(function (t) { return t.textContent; }).join(" ") === "A7 A3" &&
      /^\d+ min$/.test(text(line.querySelector(".when"))) && line.querySelector(".tg.none") !== null && line.querySelectorAll(".qitem").length === 0,
      text(line));
    check("the open card holds the name box and no log, files or helpers' list",
      cx.querySelector('input.nickin[data-nick="3f9a1c2e"]') !== null && cx.querySelectorAll(".kids,.fdig,.tier.log").length === 0);
    var dts = all(".kv dt", cx).map(text), names = cx.querySelector(".kv dd.names");
    check("who it is reads session, names and started, as the person's own dashboard does; nothing reads since or asks",
      dts.join(" ").indexOf("session names started") >= 0 && dts.indexOf("since") < 0 && dts.indexOf("asks") < 0, dts.join(" "));
    check("with the reading off, the names row is the nickname box alone, and started has no time but says when it last spoke",
      names.querySelector(".nickin").getAttribute("placeholder") === "nickname" && text(names) === "" &&
      /names\s*started\s*— · last spoke \d+ min ago$/.test(text(names.parentNode)), text(names.parentNode));
    check("working on needs no reading: the file of its report, under its kind's heading, a link into Docs",
      /^working on/.test(text(all(".tier", cx)[1])) && text(cx.querySelector(".files2 .fk")) === "docs" &&
      cx.querySelector(".files2 a.tok.ent").getAttribute("data-path") === "docs/sensor-drift.md" &&
      all(".kv dt", cx).map(text).indexOf("pointer") < 0);
    check("the pane heads with the session and lists its open questions",
      text(el("one-head").querySelector(".tok.sess")) === "3f9a1c2e" && /^needs you2open1 blocking/.test(text(el("one-asks").querySelector(".sh"))) &&
      all("#one-asks .row.ask").map(function (r) { return r.dataset.open; }).join(" ") === "A7 A3");
    var p1 = card("8b2d4f60");
    DOM.fire(p1, "click");
    check("a broken pointer is drawn as text, not a link", (function () {
      var s = copy(FIXTURES["state.json"]); s.sessions[1].pointer.broken = true; DOM.routes["/api/state"] = s; return true; })() &&
      (await refresh(true), card("8b2d4f60").querySelector(".cx a.tok.ent") === null &&
       card("8b2d4f60").querySelector(".cx .tok.ent.broken") !== null));
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    await refresh(true);
    DOM.fire(document.querySelector("#sessions-top .card.all"), "click");
    check("`overview` puts the whole bench back in the pane", !el("home-all").hidden && el("home-one").hidden &&
      location.hash === "#board");

    // ------------------------------------------------ the closed questions, asked when their fold opens
    var before = DOM.requests.filter(function (r) { return r.url === "/api/asks"; }).length;
    check("the closed questions are not asked for until their fold opens, and the fold counts them from the state",
      before === 0 && /show the 1 closed/.test(text(el("asks-rows"))), text(el("asks-rows")).slice(-40));
    DOM.fire(document.querySelector('#asks-rows [data-askclosed]'), "click");
    await handlers();
    check("opening the fold asks for them and lists each under the session that raised it",
      DOM.requests.filter(function (r) { return r.url === "/api/asks"; }).length === 1 &&
      document.querySelector("#asks-rows .arcgrp .sid").textContent === "1d6a3b78" &&
      text(document.querySelector("#asks-rows .arcrow .ans")) === "→ Drop the 61. Keep the list, I may want them back for the gaps question." &&
      /hide the 1 closed/.test(text(el("asks-rows"))));
    DOM.fire(document.querySelector('#asks-rows [data-askclosed]'), "click");

    // ------------------------------------------------ the writes
    var box = row("A7").querySelector(".ansin");
    box.focus(); box.value = "  Drop them.  ";
    key("Enter");
    await handlers();
    check("enter in the answer box sends the trimmed answer for that question, and says where it goes",
      JSON.stringify(posts("/api/ask/answer").slice(-1)[0]) === JSON.stringify({ id: "A7", text: "Drop them." }) &&
      /A7 answered · an answer goes to 3f9a1c2e/.test(el("toast").textContent));
    await press(function () { return seenOf("A4"); });
    await handlers();
    check("`seen` closes a note as seen", JSON.stringify(posts("/api/ask/close").slice(-1)[0]) === JSON.stringify({ id: "A4", text: "seen" }));
    await press(function () { return row("A3").querySelector(".answer [data-dismiss]"); });
    await handlers();
    check("`close unanswered` closes a decision or review with no text",
      JSON.stringify(posts("/api/ask/close").slice(-1)[0]) === JSON.stringify({ id: "A3", text: "" }));
    var n0 = posts("/api/ask/close").length;
    await press(function () { return document.querySelector('#asks-chips [data-seenall]'); });
    await handlers();
    check("`seen all fyi` closes each note in view, one at a time",
      posts("/api/ask/close").slice(n0).map(function (b) { return b.id + ":" + b.text; }).join(" ") === "A4:seen A5:seen");
    var stray = document.createElement("button");
    stray.setAttribute("data-dismiss", "A99"); el("asks-rows").appendChild(stray);
    DOM.advance(700); await DOM.settle();
    var m0 = DOM.requests.length;
    mouseClick(stray, true);
    await handlers();
    check("a write for an id the state does not hold is never sent", DOM.requests.length === m0);
    stray.remove();
    DOM.fire(card("3f9a1c2e"), "click");
    var nick = card("3f9a1c2e").querySelector("input.nickin");
    nick.focus(); nick.value = "cleaning";
    key("Enter");
    await handlers();
    check("enter in the name box names the session",
      JSON.stringify(posts("/api/session/name").slice(-1)[0]) === JSON.stringify({ session: "3f9a1c2e", name: "cleaning" }));
    DOM.fire(card("8b2d4f60"), "click");
    nick = card("8b2d4f60").querySelector("input.nickin");
    check("a session's name stands in its box as the box's value", nick.value === "the fit");
    var names0 = posts("/api/session/name").length;
    nick.focus(); key("Enter");
    await handlers();
    check("enter on the name unchanged sends nothing", posts("/api/session/name").length === names0);
    nick.value = "the fit, again"; DOM.fire(nick, "input");
    nick.blur(); await refresh(true); DOM.fire(document.querySelector("#sessions-top .card.all"), "click");
    DOM.fire(card("8b2d4f60"), "click");
    nick = card("8b2d4f60").querySelector("input.nickin");
    check("a changed name is a draft: it survives a redraw of its card", nick.value === "the fit, again");
    nick.value = ""; DOM.fire(nick, "input");
    nick.focus(); key("Enter");
    await handlers();
    check("enter in the box cleared clears the name",
      JSON.stringify(posts("/api/session/name").slice(-1)[0]) === JSON.stringify({ session: "8b2d4f60", name: "" }));
    nick.blur();
    DOM.fire(document.querySelector("#sessions-top .card.all"), "click");
    await press(function () { return card("c47e9a13").querySelector(".carch"); });
    await handlers();
    check("the archive box archives the session",
      JSON.stringify(posts("/api/session/archive").slice(-1)[0]) === JSON.stringify({ session: "c47e9a13", archived: true }));
    var archiveAnswer = DOM.routes["/api/session/archive"];
    DOM.routes["/api/session/archive"] = { refuse: "has-open-question" };
    DOM.advance(700); await DOM.settle();
    var before = card("c47e9a13").outerHTML, sent0 = posts("/api/session/archive").length;
    mouseClick(card("c47e9a13").querySelector(".carch"), true);
    await handlers();
    check("an archive refused for an open question says so and leaves the card as it was",
      posts("/api/session/archive").length === sent0 + 1 &&
      el("toast").textContent === "This session holds a question that waits for you: answer it or close it first." &&
      Kit.sentence("has-open-question") === el("toast").textContent && card("c47e9a13").outerHTML === before &&
      !card("c47e9a13").querySelector(".carch").disabled, el("toast").textContent);
    DOM.routes["/api/session/archive"] = archiveAnswer;
    var a0 = posts("/api/session/archive").length;
    DOM.fire(card("3f9a1c2e").querySelector(".carch"), "click");
    await handlers();
    check("a locked archive box sends nothing and says why", posts("/api/session/archive").length === a0 &&
      /locked: 2 open questions/.test(el("toast").textContent));
    DOM.routes["/api/ask/close"] = { refuse: "paused" };
    await press(function () { return seenOf("A5"); });
    await handlers();
    check("a refused write says the refusal's sentence", el("toast").textContent === Kit.sentence("paused") &&
      text(row("A5").querySelector("[data-dismiss]")) === "failed");
    DOM.routes["/api/ask/close"] = FIXTURES["writes.json"]["/api/ask/close"].answer;
    await refresh(true);

    // ------------------------------------------------ snooze
    await press(function () { return row("A7").querySelector("[data-snooze]"); });
    var menu = el("snzmenu");
    check("`snooze` opens its menu: 4 h, a day, three days", !menu.hidden &&
      all("button", menu).map(function (b) { return b.textContent; }).join("|") === "4 h|1 day|3 days");
    DOM.routes["/api/ask/defer"] = { ok: true };
    mouseClick(all("button", menu)[1], true);
    await handlers();
    check("a choice in the menu puts the question off for its hours, and the menu shuts",
      JSON.stringify(posts("/api/ask/defer").slice(-1)[0]) === JSON.stringify({ id: "A7", hours: 24 }) && menu.hidden);
    DOM.routes["/api/state"] = snoozed();
    await refresh(true);
    check("a snoozed question leaves the list and the panel's count, and the `snoozed` chip counts it",
      row("A7") === null && /^5 open/.test(text(el("asks-aside"))) && /snoozed1/.test(text(el("asks-chips"))));
    DOM.fire(document.querySelector("#asks-chips [data-asksnz]"), "click");
    var held = document.querySelector('#asks-rows .ask.is-held[data-open="A7"]');
    check("the chip shows the snoozed rows, each with `wake` and when it comes back",
      held !== null && text(held.querySelector(".acts")) === "wake" && /^in /.test(text(held.querySelector(".age"))));
    await press(function () { return document.querySelector('#asks-rows .ask.is-held[data-open="A7"] [data-defer]'); });
    await handlers();
    check("`wake` brings it back now", JSON.stringify(posts("/api/ask/defer").slice(-1)[0]) === JSON.stringify({ id: "A7", hours: 0 }));
    DOM.fire(document.querySelector("#asks-chips [data-asksnz]"), "click");
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    DOM.routes["/api/ask/defer"] = { refuse: "not-found" };
    await refresh(true);
    await press(function () { return row("A7").querySelector("[data-snooze]"); });
    mouseClick(all("#snzmenu button")[0], true);
    await handlers();
    check("a server with no snooze says so in the toast", el("toast").textContent === Kit.sentence("not-found"));

    // ------------------------------------------------ an answer's origin
    var foreign = copy(FIXTURES["state.json"]);
    foreign.needs_you[1].answers = [{ at: "2026-03-12T15:10:00+00:00", by: "human", session: null, relayed: false, text: "keep them", foreign: true }];
    foreign.needs_you[0].route = "owner"; foreign.needs_you[0].goes_to = "8b2d4f60";
    DOM.routes["/api/state"] = foreign;
    await refresh(true);
    check("an answer no dashboard of this machine wrote is drawn with the kit's phrase, never as yours",
      /answer · not written by the dashboard on this machine · .*keep them/.test(text(row("A7").querySelector(".detail"))) &&
      !/yours/.test(text(row("A7").querySelector(".detail"))));
    check("a question whose only answer is not one to act on is open, says why, and never says answered",
      /open: its answers are material to read, not a reason to act/.test(text(row("A7").querySelector(".detail"))) &&
      row("A7").querySelector(".ahome") === null);
    check("an answered question's card says how many of its questions are answered", /1 answered and not yet closed/.test(
      card("8b2d4f60").querySelector(".asks:not(:first-child)") ? card("8b2d4f60").querySelectorAll(".asks")[1].getAttribute("title") : ""));
    check("a question whose session ended goes to the task's holder, and says with whom",
      text(row("A2").querySelector(".ahome")) === "with 8b2d4f60 ·");
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    await refresh(true);

    // ------------------------------------------------ a question's address
    el("tab-tasks").click();
    DOM.fire(card("3f9a1c2e"), "click");
    kitRoute("#/ask/A3");
    check("a question's address opens the Board on the overview with its row open",
      !el("view-board").hidden && !el("home-all").hidden && row("A3").classList.contains("open"));
    var asked = DOM.requests.filter(function (r) { return r.url === "/api/asks"; }).length;
    kitRoute("#/ask/A1");
    await handlers();
    check("a closed question's address opens the closed questions",
      DOM.requests.filter(function (r) { return r.url === "/api/asks"; }).length === asked + 1 &&
      /hide the 1 closed/.test(text(el("asks-rows"))));
    DOM.fire(document.querySelector('#asks-rows [data-askclosed]'), "click");
    OPEN.delete("A3"); OPEN.delete("A1");

    // ------------------------------------------------ the task filter, and Esc
    ASK_T.add("T3"); saveAskT(); renderHome(CURRENT);
    check("a picked task filters the rail and the questions together",
      all("#sessions-cards .card").length === 1 && text(el("asks-aside")) === "2 of 6 open · 1 blocking" &&
      JSON.parse(localStorage.getItem("demo.board.askt"))[0] === "T3" &&
      document.querySelector('#home-tids .chip.on[data-askt="T3"]') !== null);
    DOM.fire(document.querySelector("#home-tids [data-asktclear]"), "click");
    check("`all tasks` drops the pick", all("#sessions-cards .card").length === 4);
    DOM.fire(card("e05b7d92"), "click");
    key("Escape");
    check("Esc puts the Board back to its first state", !el("home-all").hidden && el("home-one").hidden &&
      document.querySelector("#sessions-cards .card.on") === null);

    // ------------------------------------------------ a press writes only for what the person saw and aimed at
    var without = function (ids) {
      var s = copy(FIXTURES["state.json"]);
      s.needs_you = s.needs_you.filter(function (a) { return ids.indexOf(a.id) < 0; });
      s.notes = s.notes.filter(function (a) { return ids.indexOf(a.id) < 0; });
      return s;
    };
    // the dashboard drawn from `state`, and then still for a moment
    async function settleAt(state) { DOM.routes["/api/state"] = state; await refresh(true); DOM.advance(700); await DOM.settle(); }
    function closes(from) { return posts("/api/ask/close").slice(from).map(function (b) { return b.id; }).join(" "); }
    function heard() { var t = el("toast").textContent; el("toast").textContent = ""; return t; }
    function rest(node) { XY += 1; pointer(node, "pointermove"); pointer(node, "mousemove"); pointer(node, "mouseover"); }

    await settleAt(FIXTURES["state.json"]);
    var rows0 = el("asks-rows").firstChild;
    await refresh(true);
    check("a refresh that changes nothing leaves the questions' container as it was", el("asks-rows").firstChild === rows0);

    // a double-click: the write's own refresh puts the next note's `seen` under the second click
    var c0 = posts("/api/ask/close").length; heard();
    DOM.routes["/api/state"] = without(["A4"]);
    mouseClick(seenOf("A4"), true);
    DOM.advance(60); await handlers();
    DOM.advance(60);
    mouseClick(seenOf("A5"), false);
    await handlers();
    check("a double-click writes once: the second click, on the note the write's refresh moved under it, is refused and said",
      closes(c0) === "A4" && heard() === MOVED, closes(c0));
    DOM.advance(700);
    mouseClick(seenOf("A5"), false);
    await handlers();
    check("the next click there, once the list has been still, writes for what is now under the pointer", closes(c0) === "A4 A5",
      closes(c0));

    // a note closed by its session while the pointer rests on its `seen`: the next note's `seen` comes under the pointer
    await settleAt(FIXTURES["state.json"]);
    var c1 = posts("/api/ask/close").length; heard();
    rest(seenOf("A4"));
    DOM.routes["/api/state"] = without(["A4"]);
    var r0 = reads();
    DOM.advance(5000); await DOM.settle();
    check("no container is left undrawn while a pointer rests on a write control in it",
      reads() === r0 + 1 && row("A4") === null && row("A5") !== null && /^5 open/.test(text(el("asks-aside"))));
    DOM.advance(700);
    mouseClick(seenOf("A5"), false);
    await handlers();
    check("a press on the control that came under the resting pointer is refused once, and said", closes(c1) === "" &&
      heard() === MOVED, closes(c1));
    DOM.advance(100);
    mouseClick(seenOf("A5"), false);
    await handlers();
    check("the press after it, on what the person now sees, goes through", closes(c1) === "A5", closes(c1));

    // the pointer rests on a `seen` that the draw puts back unchanged
    await settleAt(FIXTURES["state.json"]);
    var c2 = posts("/api/ask/close").length; heard();
    rest(seenOf("A5"));
    DOM.routes["/api/state"] = without(["A2"]);
    DOM.advance(5000); await DOM.settle();
    var drawnUnder = row("A2") === null;
    mouseClick(seenOf("A5"), false);
    await handlers();
    check("a press on the control that rested under the pointer, unchanged by the draw a moment before, is never refused",
      drawnUnder && closes(c2) === "A5" && heard() !== MOVED, closes(c2));

    // a row that slides in, and a pointer that moves onto it at once
    await settleAt(FIXTURES["state.json"]);
    var c3 = posts("/api/ask/close").length; heard();
    DOM.routes["/api/state"] = without(["A4"]);
    DOM.advance(5000); await DOM.settle();
    DOM.advance(200);
    mouseClick(seenOf("A5"), true);
    await handlers();
    check("a press 200 ms after its container was drawn is refused and said, though the pointer moved onto it",
      closes(c3) === "" && heard() === MOVED, closes(c3));

    // a finger: no hover, and the browser's mouse events only after it lifts
    await settleAt(FIXTURES["state.json"]);
    var c4 = posts("/api/ask/close").length; heard();
    var f5 = seenOf("A5");
    fingerDown(f5);
    DOM.routes["/api/state"] = without(["A2"]);
    await refresh();
    check("while a finger is down the draw waits", row("A2") !== null && seenOf("A5") === f5);
    fingerUp(f5);
    await handlers();
    DOM.advance(0); await DOM.settle();
    check("the tap writes for what the finger landed on, and the draw follows it", closes(c4) === "A5" && row("A2") === null,
      closes(c4));
    await settleAt(FIXTURES["state.json"]);
    DOM.routes["/api/state"] = without(["A4"]);
    await refresh();
    DOM.advance(150);
    var c5 = posts("/api/ask/close").length; heard();
    fingerDown(seenOf("A5")); fingerUp(seenOf("A5"));
    await handlers();
    check("a tap 150 ms after its container was drawn is refused and said", closes(c5) === "" && heard() === MOVED, closes(c5));
    await settleAt(FIXTURES["state.json"]);
    var g5 = seenOf("A5"), c6 = posts("/api/ask/close").length; heard();
    fingerDown(g5);
    DOM.routes["/api/state"] = without(["A2"]);
    await refresh();
    DOM.advance(1900); await DOM.settle();
    var waited = row("A2") !== null;
    DOM.advance(200); await DOM.settle();
    check("a finger held down holds the draw back for two seconds at most", waited && row("A2") === null);
    pointer(el("asks-rows"), "pointerup", "touch");
    await handlers();
    check("a press whose control a draw removed is said on release, and sends nothing", closes(c6) === "" && heard() === MOVED);

    // the keyboard
    await settleAt(FIXTURES["state.json"]);
    var c7 = posts("/api/ask/close").length; heard();
    seenOf("A5").focus();
    DOM.routes["/api/state"] = without(["A2"]);
    DOM.advance(5000); await DOM.settle();
    var k5 = seenOf("A5");
    check("a write control that holds the focus holds no draw, and the focus goes back to the same control",
      row("A2") === null && DOM.focused() === k5);
    DOM.advance(100);
    key("Enter"); DOM.fire(k5, "click", { detail: 0 });
    await handlers();
    check("Enter on it 100 ms after the draw is refused and said", closes(c7) === "" && heard() === MOVED, closes(c7));
    DOM.advance(700);
    key(" "); DOM.fire("document", "keyup", { key: " " }); DOM.fire(k5, "click", { detail: 0 });
    await handlers();
    check("Space on it once the list has been still writes for it", closes(c7) === "A5", closes(c7));
    k5.blur();

    // a release on another control, and a click no pointer or key made
    await settleAt(FIXTURES["state.json"]);
    var c8 = posts("/api/ask/close").length; heard();
    rest(seenOf("A5")); pointer(seenOf("A5"), "pointerdown"); pointer(seenOf("A5"), "mousedown");
    pointer(seenOf("A4"), "pointerup"); pointer(seenOf("A4"), "mouseup");
    DOM.fire(seenOf("A4"), "click", { detail: 1 });
    await handlers();
    check("a click on a control other than the one that took the press sends nothing and says so",
      closes(c8) === "" && heard() === MOVED);
    DOM.routes["/api/state"] = without(["A2"]);
    await refresh(true);
    DOM.advance(100);
    DOM.fire(seenOf("A4"), "click");
    await handlers();
    check("a click with no press of its own is judged as a press made then: 100 ms after a draw it is refused",
      closes(c8) === "" && heard() === MOVED);
    await press(function () { return seenOf("A4"); });
    await handlers();
    check("a click on the control that took the press writes", closes(c8) === "A4");
    check("a write's own refresh draws the control it marked as busy again", text(row("A4").querySelector(".acts")) === "seen" &&
      !row("A4").querySelector("[data-dismiss]").disabled);
    DOM.advance(700);
    rest(card("c47e9a13").querySelector(".carch")); pointer(card("c47e9a13").querySelector(".carch"), "pointerdown");
    var arch0 = posts("/api/session/archive").length;
    DOM.fire(card("e05b7d92").querySelector(".carch"), "click", { detail: 1 });
    await handlers();
    check("so does the archive box", posts("/api/session/archive").length === arch0);
    pointer(el("asks-rows"), "pointerup");

    // a box that holds the focus: empty, it holds nothing; with words, only its own container waits
    await settleAt(FIXTURES["state.json"]);
    OPEN.add("A7"); renderAsks(CURRENT);
    row("A7").querySelector(".ansin").focus();
    DOM.routes["/api/state"] = without(["A2"]);
    var r1 = reads();
    DOM.advance(5000); await DOM.settle();
    check("an empty answer box that holds the focus holds nothing: the timer asks and its container is drawn",
      reads() === r1 + 1 && row("A2") === null);
    var wb = row("A7").querySelector(".ansin");
    check("and the new box takes the focus", DOM.focused() === wb);
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    wb.value = "Drop the nine"; DOM.fire(wb, "input");
    DOM.advance(5000); await DOM.settle();
    check("with words in it, the timer still asks and the rest is drawn, while its own container waits",
      reads() === r1 + 2 && /^6 open/.test(text(el("asks-aside"))) && row("A2") === null &&
      row("A7").querySelector(".ansin") === wb);
    wb.blur(); DOM.fire(wb, "focusout");
    DOM.advance(0); await DOM.settle();
    check("once the box loses the focus its container is drawn, the words in place",
      row("A2") !== null && row("A7").querySelector(".ansin").value === "Drop the nine");
    wb = row("A7").querySelector(".ansin");
    wb.focus(); wb.value = "Drop the nine, keep two"; DOM.fire(wb, "input");
    DOM.routes["/api/state"] = without(["A2"]);
    DOM.advance(5000); await DOM.settle();
    var stillWaits = row("A2") !== null;
    DOM.advance(10000); await DOM.settle();
    var wb2 = row("A7").querySelector(".ansin");
    check("ten seconds without a key end the wait: the container is drawn, the words, the focus and the box kept",
      stillWaits && row("A2") === null && wb2 !== wb && wb2.value === "Drop the nine, keep two" && DOM.focused() === wb2);
    wb2.value = ""; DOM.fire(wb2, "input"); wb2.blur(); OPEN.delete("A7");

    // one question, two boxes: the session's pane and Needs you
    await settleAt(FIXTURES["state.json"]);
    DOM.fire(card("3f9a1c2e"), "click");
    var paneBox = el("one-asks").querySelector('[data-answer="A7"]');
    paneBox.focus(); paneBox.value = "Keep the nine wall sensors out"; DOM.fire(paneBox, "input");
    check("words typed in one box of a question show in its other box at once",
      el("asks-rows").querySelector('[data-answer="A7"]').value === "Keep the nine wall sensors out");
    paneBox.blur();
    DOM.fire(document.querySelector("#sessions-top .card.all"), "click");
    el("asks-rows").querySelector('[data-answer="A7"]').value = "";
    await refresh(true); await refresh(true);
    check("and every draw puts them back in each box, its markup changed or not",
      el("asks-rows").querySelector('[data-answer="A7"]').value === "Keep the nine wall sensors out" &&
      paneBox.value === "Keep the nine wall sensors out");
    var overBox = el("asks-rows").querySelector('[data-answer="A7"]');
    overBox.focus(); overBox.value = "Keep them"; DOM.fire(overBox, "input");
    key("Enter"); await handlers();
    check("the words sent from one box leave every box of the question",
      JSON.stringify(posts("/api/ask/answer").slice(-1)[0]) === JSON.stringify({ id: "A7", text: "Keep them" }) &&
      paneBox.value === "" && el("asks-rows").querySelector('[data-answer="A7"]').value === "" && DRAFTS.size === 0);

    // `seen all` closes what its chip listed
    await settleAt(FIXTURES["state.json"]);
    var chip = document.querySelector("#asks-chips [data-seenall]");
    check("`seen all` carries the ids it counts", chip.getAttribute("data-seenall") === "A4 A5" &&
      text(chip.querySelector("b")) === "2" && /the 2 open fyis/.test(chip.getAttribute("title")));
    var c9 = posts("/api/ask/close").length;
    CURRENT.asks = CURRENT.asks.filter(function (a) { return a.id !== "A5"; })
      .concat([{ id: "A8", type: "fyi", from_id: "e05b7d92", tid: "T6", answers: [] }]);
    mouseClick(chip, true);
    await handlers();
    check("`seen all` closes the notes its chip listed that are still open, and no other", closes(c9) === "A4", closes(c9));

    // ------------------------------------------------ typed words survive every redraw
    OPEN.add("A7"); renderAsks(CURRENT);
    var b7 = row("A7").querySelector(".ansin");
    b7.value = "Drop the nine wall sensors"; DOM.fire(b7, "input");
    var survived = [];
    el("refresh").click(); await handlers();
    survived.push(row("A7").querySelector(".ansin").value);
    DOM.fire(document.querySelector("#asks-rows [data-foldall]") || document.querySelector('[data-foldall="asks"]'), "click");
    survived.push(row("A7") ? row("A7").querySelector(".ansin").value : "(no row)");
    DOM.fire(document.querySelector('[data-foldall="asks"]'), "click");
    DOM.fire(document.querySelector('#asks-rows [data-askclosed]'), "click"); await handlers();
    survived.push(row("A7").querySelector(".ansin").value);
    DOM.fire(document.querySelector('#asks-rows [data-askclosed]'), "click");
    await press(function () { return seenOf("A4"); }); await handlers();
    survived.push(row("A7").querySelector(".ansin").value);
    DOM.fire(card("3f9a1c2e"), "click");
    survived.push(el("one-asks").querySelector('[data-answer="A7"]').value);
    DOM.fire(document.querySelector("#sessions-top .card.all"), "click");
    survived.push(row("A7").querySelector(".ansin").value);
    check("typed words survive the refresh button, the fold-all control, the closed fold, a write's refresh and a card's click",
      survived.every(function (v) { return v === "Drop the nine wall sensors"; }), survived.join(" | "));
    OPEN.clear(); OPEN.add("A7"); renderAsks(CURRENT);
    var b7now = row("A7").querySelector(".ansin");
    b7now.focus(); b7now.setSelectionRange(5, 8); DOM.fire(b7now, "keyup", { key: "ArrowLeft" });
    DOM.advance(10000); await DOM.settle();
    OPEN.add("A3"); renderAsks(CURRENT);
    var b7after = row("A7").querySelector(".ansin");
    check("a draw that replaces the box that holds the focus, ten seconds after its last key, gives the new box the focus and the caret back",
      b7after !== b7now && DOM.focused() === b7after && b7after.selectionStart === 5 && b7after.selectionEnd === 8,
      [b7after !== b7now, DOM.focused() === b7after, b7after.selectionStart, b7after.selectionEnd].join(","));
    OPEN.delete("A3");
    key("Enter"); await handlers();
    b7after.blur(); OPEN.add("A3"); renderAsks(CURRENT); OPEN.delete("A3"); OPEN.delete("A7"); renderAsks(CURRENT);
    check("a sent answer's draft is dropped", DRAFTS.size === 0 && (OPEN.add("A7"), renderAsks(CURRENT), row("A7").querySelector(".ansin").value === ""));
    OPEN.delete("A7");

    // ------------------------------------------------ `seen all` only while its panel is open
    var head = document.querySelector("#p-asks>.ph");
    head.click();
    check("`seen all` is gone while Needs you is shut, and back when it opens",
      document.querySelector("#asks-chips [data-seenall]") === null && (head.click(), document.querySelector("#asks-chips [data-seenall]") !== null));
    head.click();
    var stale = document.createElement("button"); stale.setAttribute("data-seenall", "1"); el("asks-chips").appendChild(stale);
    var s0 = posts("/api/ask/close").length;
    DOM.fire(stale, "click"); await handlers();
    check("a `seen all` in a shut panel sends nothing", posts("/api/ask/close").length === s0);
    stale.remove(); head.click();

    // ------------------------------------------------ a parked task's id and other ids the draw does not need
    var parked = copy(FIXTURES["state.json"]);
    parked.sessions[2].archived = true;
    parked.in_flight.forEach(function (f) { if (f.owner === parked.sessions[2].short) f.id = HOSTILE.text(902); });
    DOM.routes["/api/state"] = parked;
    await refresh(true);
    var topBad = HOSTILE.check(el("sessions-top").innerHTML);
    check("a parked task's hostile id stays text in the overview card", topBad.length === 0 &&
      HOSTILE.shown(el("sessions-top").innerHTML) > 0, topBad.join("; "));
    var noted = copy(FIXTURES["state.json"]);
    var quiet = { short: noted.notes[0].session };
    noted.notes[0].id = HOSTILE.text(903);
    DOM.routes["/api/state"] = noted;
    await refresh(true);
    var box = el("sessions-cards").querySelector('.carch[data-act="archive"][data-archive="' + quiet.short + '"]');
    var boxBad = HOSTILE.check(el("sessions-cards").innerHTML);
    check("a note whose id is no question id is left out, and its session's archive box draws clean", !!box && boxBad.length === 0 &&
      HOSTILE.shown(box.outerHTML) === 0 && !/fyi \(/.test(box.getAttribute("title")), (box ? "" : "no archive box; ") + boxBad.join("; "));
    DOM.routes["/api/state"] = parked;
    await refresh(true);
    var SIDS = /(\.|^)(short|owner|co_owners\[\d+\]|named_by\[\d+\]|session|goes_to)$/;
    var QID = /^(needs_you|notes|deferred|asks)\[\d+\]\.id$/;
    var keepIds = function (path) { return SIDS.test(path) || QID.test(path); };
    var hs = HOSTILE.answer(FIXTURES["state.json"], keepIds);
    hs.sessions[2].archived = true;
    DOM.routes["/api/state"] = hs;
    DOM.routes["/api/tasks"] = HOSTILE.answer(FIXTURES["tasks.json"]);
    DOM.routes["/api/asks"] = HOSTILE.answer(FIXTURES["asks.json"], keepIds);
    await refresh(true);
    DOM.fire(document.querySelector('#asks-rows [data-askclosed]'), "click"); await handlers();
    var idsBad = HOSTILE.check(el("view-board").innerHTML);
    check("hostile task ids, titles and names, with the session and question ids kept, stay out of the markup",
      idsBad.length === 0 && HOSTILE.shown(el("view-board").innerHTML) > 20 && all("#asks-rows .row.ask").length === 6, idsBad.join("; "));
    DOM.fire(document.querySelector('#asks-rows [data-askclosed]'), "click");
    DOM.routes["/api/state"] = FIXTURES["state.json"]; DOM.routes["/api/tasks"] = FIXTURES["tasks.json"];
    DOM.routes["/api/asks"] = FIXTURES["asks.json"];
    await refresh(true);

    // ------------------------------------------------ the hostile draw
    var ID = /(\.|^)(short|id|session|goes_to|task|owner|co_owners\[\d+\]|named_by\[\d+\]|slug)$/;
    DOM.routes["/api/state"] = HOSTILE.answer(FIXTURES["state.json"], function (path) { return ID.test(path); });
    DOM.routes["/api/tasks"] = HOSTILE.answer(FIXTURES["tasks.json"], function (path) { return ID.test(path); });
    DOM.routes["/api/ideas"] = HOSTILE.answer(FIXTURES["ideas.json"], function (path) { return ID.test(path); });
    DOM.routes["/api/asks"] = HOSTILE.answer(FIXTURES["asks.json"], function (path) { return ID.test(path); });
    DOM.routes["/api/state"].sessions[1].refused = DOM.routes["/api/state"].sessions[2].refused;
    DOM.routes["/api/tasks"].tasks[0].problems = [HOSTILE.text(901)];
    await refresh(true);
    selectSession("1d6a3b78");
    DOM.fire(document.querySelector("#one-asks [data-oneclosed]"), "click");
    await handlers();
    var board = el("view-board").innerHTML;
    var bad = HOSTILE.check(board);
    check("the Board drawn from hostile answers keeps their text out of its markup", bad.length === 0 &&
      HOSTILE.shown(board) > 20 && el("one-asks").querySelector(".arcrow") !== null, bad.join("; "));
    DOM.fire(document.querySelector("#sessions-top .card.all"), "click");
    DOM.fire(document.querySelector('#sessions-aside [data-sessview="active"]'), "click");
    DOM.fire(document.querySelector('#asks-rows [data-askclosed]'), "click");
    await handlers();
    board = el("view-board").innerHTML;
    bad = HOSTILE.check(board);
    check("so do the overview, its open rows, the flags and the closed questions", bad.length === 0 &&
      el("asks-rows").querySelector(".arcrow") !== null && el("flags-rows").querySelector(".fp") !== null, bad.join("; "));
    DOM.routes["/api/state"] = HOSTILE.answer(FIXTURES["state.json"]);
    DOM.routes["/api/tasks"] = HOSTILE.answer(FIXTURES["tasks.json"]);
    DOM.routes["/api/ideas"] = HOSTILE.answer(FIXTURES["ideas.json"]);
    await refresh(true);
    bad = HOSTILE.check(el("view-board").innerHTML);
    check("hostile ids leave out what cannot be named safely and break nothing", bad.length === 0 &&
      HOSTILE.shown(el("view-board").innerHTML) > 0, bad.join("; "));
    DOM.routes["/api/state"] = FIXTURES["state.json"]; DOM.routes["/api/tasks"] = FIXTURES["tasks.json"];
    DOM.routes["/api/ideas"] = FIXTURES["ideas.json"]; DOM.routes["/api/asks"] = FIXTURES["asks.json"];
    await refresh(true);
    check("no draw wrote to the console", DOM.errors.length === 0, DOM.errors.join("; "));

    // ------------------------------------------------ signing out, last: it stops everything
    OPEN.add("A7"); renderAsks(CURRENT);
    var last = row("A7").querySelector(".ansin");
    last.value = "Keep the <b>nine</b>"; DOM.fire(last, "input");
    DOM.routes["/api/x-out"] = { refuse: "not-signed-in" };
    await Kit.api("/api/x-out").catch(function () {});
    var lines = document.body.children.map(function (p) { return p.textContent; });
    check("signing out shows the words typed and not sent under its sentence, as plain text with their question",
      /no longer signed in/.test(document.body.textContent) && lines.join("|") ===
      "Words typed here and not sent:|A7 · not saved: Keep the <b>nine</b>" &&
      document.body.children.every(function (p) { return p.tagName === "P" && p.children.length === 0; }), lines.join("|"));
  }

  return run().then(function () {
    return 0;
  }, function (error) {
    check("the checks ran to the end", false, error && error.stack ? error.stack : String(error));
    return 0;
  }).then(function () {
    var failedCount = results.filter(function (r) { return !r.ok; }).length;
    say(failedCount ? "failed " + failedCount : "ok " + results.length);
    return failedCount;
  });
})();
