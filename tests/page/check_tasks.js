// world: kit.js core.js dbview.js tasks.js start.js
// The Tasks tab: the list and the board drawn from the fixtures, a task opened, its address, and the hostile draw.
var PAGE_DONE = (function () {
  "use strict";

  var say = typeof print === "function" ? print : function () {};
  var results = [];

  function check(name, ok, detail) {
    results.push({ name: name, ok: !!ok });
    say((ok ? "pass  " : "FAIL  ") + name + (ok || detail === undefined ? "" : "  (" + detail + ")"));
  }

  function el(id) { return document.getElementById(id); }
  function rows() { return el("p-tasks").querySelectorAll(".dbrow").filter(function (r) { return !r.classList.contains("dbhead"); }); }
  function row(id) { return rows().filter(function (r) { return r.dataset.dbrow === id; })[0]; }
  function cells(r) { return r.children.filter(function (c) { return !c.classList.contains("full"); }); }
  function text(node) { return node ? node.textContent.replace(/\s+/g, " ").trim() : ""; }
  function peek() { return document.querySelector("aside.peek"); }
  function idOnly(path) { return /(^|\.)(id|owner|slug)$/.test(path) || /\.(asks|ideas|co_owners)\[\d+\]$/.test(path); }

  // the docs answer with a time of change on each task file: T1 on the 5th of March, T2 on the 6th, and so on
  var CHANGED = { T1: "05", T2: "06", T3: "11", T4: "07", T5: "08", T6: "09", T7: "10", T8: "04" };
  function timedDocs() {
    var d = JSON.parse(JSON.stringify(FIXTURES["docs.json"]));
    d.folders.forEach(function (f) { (f.files || []).forEach(function (x) {
      var m = /^tasks\/(T\d+)\.md$/.exec(x.path);
      x.changed = m && CHANGED[m[1]] ? "2026-03-" + CHANGED[m[1]] + "T18:00:00+00:00" : null;
    }); });
    return d;
  }

  async function run() {
    await DOM.settle();
    DOM.routes["/api/docs"] = timedDocs();
    el("tab-tasks").click();
    await DOM.settle();

    // ------------------------------------------------ the list
    check("the list draws one row per task, newest id first",
      rows().map(function (r) { return r.dataset.dbrow; }).join(" ") === "T8 T7 T6 T5 T4 T3 T2 T1",
      rows().map(function (r) { return r.dataset.dbrow; }).join(" "));
    var head = el("p-tasks").querySelector(".dbhead");
    check("the columns are the state's glyph, the id, the priority, the type, the status, the task, the hold, its ideas, the day it was opened and the day it last moved",
      head.children.map(text).join("|") === "|id ↓|pri|type|status|task|hold|ideas|opened|moved", head.children.map(text).join("|"));
    var glyphs = rows().map(function (r) { return r.dataset.dbrow + "=" + text(cells(r)[0]); }).join(" ");
    check("each row leads with its state's glyph: a circle while open, a tick once retired",
      glyphs === "T8=✓ T7=○ T6=○ T5=○ T4=○ T3=○ T2=○ T1=○" && cells(row("T8"))[0].classList.contains("g") &&
      cells(row("T8"))[0].getAttribute("title") === "retired", glyphs);
    var words = rows().map(function (r) { return r.dataset.dbrow + "=" + text(r.querySelector(".tst")); }).join(" ");
    check("a task's status is in flight when a session holds it, on hold with a hold word, retired, else open",
      words === "T8=retired T7=on hold T6=in flight T5=in flight T4=on hold T3=in flight T2=open T1=open", words);
    check("the count line says how many show, how many are open and retired, and the next free id",
      text(el("p-tasks").querySelector("[data-dbaside]")) === "8 of 8 ids · 7 open · 1 retired · next free T9",
      text(el("p-tasks").querySelector("[data-dbaside]")));
    var t3 = row("T3");
    check("a row reads its title and its lede, its priority and its opening day",
      text(cells(t3)[2]) === "p1" && text(t3.querySelector(".q .ld")) === FIXTURES["tasks.json"].tasks[2].lede &&
      /^Clean the sensor readings/.test(text(t3.querySelector(".q"))) && text(cells(t3)[8]) === "Mar 4", text(cells(t3)[8]));
    var moved = cells(t3)[9];
    check("its moved day is its file's last change while its claims are not yet read, and its hover says what it counts",
      text(moved) === "Mar 11" && /^the newest of:\nits file last changed Mar 11 /.test(moved.getAttribute("title")) &&
      /\nits claims: counted once the task has been opened$/.test(moved.getAttribute("title")), moved.getAttribute("title"));
    check("the times of change are asked once", DOM.requests.filter(function (r) { return r.url === "/api/docs"; }).length === 1);
    DOM.fire(el("p-tasks").querySelector('.dbhead [data-dbsort="when"]'), "click");
    check("the moved column sorts, the latest first", rows().map(function (r) { return r.dataset.dbrow; }).join(" ") === "T3 T7 T6 T5 T4 T2 T1 T8",
      rows().map(function (r) { return r.dataset.dbrow; }).join(" "));
    DOM.fire(el("p-tasks").querySelector("[data-dbreset]"), "click");
    await refresh(true);
    check("a refresh within the minute does not ask for them again", DOM.requests.filter(function (r) { return r.url === "/api/docs"; }).length === 1);
    t3 = row("T3");
    var idea = t3.querySelector(".ideas .tok.ent");
    check("a task's idea is its file's token, a link that reads the file in Docs",
      text(idea) === "[sensor-height-bias.md]" && idea.getAttribute("href") === "#/doc/ideas/sensor-height-bias.md" &&
      idea.classList.contains("ent-idea"));
    var t5 = row("T5");
    check("a second idea is counted beside the first", text(t5.querySelector(".ideas")) === "[night-cooling-differs.md]+1");
    check("a hold word is its pill, and a retired row is dimmed",
      text(row("T4").querySelector(".hold .pill.hold")) === "blocked" && row("T8").classList.contains("f-retired"));
    check("no row of the demo shows a problem", !el("p-tasks").querySelector(".warn"));
    DOM.fire(row("T8").querySelector(".tok.tid"), "click");
    check("a retired task's card ends with the day it was retired",
      / · retired 2026-03-11$/.test(text(el("tip").querySelector(".m"))) && el("tip").classList.contains("on"), text(el("tip").querySelector(".m")));
    DOM.fire(row("T3").querySelector(".tok.tid"), "click");
    check("an open task's card names no retirement", !/retired/.test(text(el("tip").querySelector(".m"))), text(el("tip").querySelector(".m")));
    DOM.fire("document", "keydown", { key: "Escape" });

    // ------------------------------------------------ a task opened in place
    DOM.fire(t3.querySelector(".q"), "click");
    check("a click on a row opens it in place, with its lede while its whole answer is asked",
      row("T3").classList.contains("open") && text(row("T3").querySelector(".full .tfull")) === FIXTURES["tasks.json"].tasks[2].lede);
    await DOM.settle();
    var full = row("T3").querySelector(".full");
    check("the detail asks for the task's whole answer once", DOM.requests.filter(function (r) { return r.url === "/api/task?id=T3"; }).length === 1);
    check("the opened task shows its plain words once",
      text(full.querySelector(".tfull")) === FIXTURES["task.T3.json"].task.plain && full.querySelectorAll(".tfull").length === 1);
    var dl = {};
    full.querySelectorAll("dt").forEach(function (dt) { dl[text(dt)] = dt.nextSibling && dt.nextSibling.nodeType === 1 ? dt.nextSibling : dt.parentElement.children[dt.parentElement.children.indexOf(dt) + 1]; });
    check("it says who holds it, in what state and since when", /^3f9a1c2e · waiting since Mar 12 \d\d:\d\d$/.test(text(dl.owner)) &&
      !!dl.owner.querySelector(".tok.sid"), text(dl.owner));
    check("it names the ideas that name it", dl["named by"].querySelectorAll(".tok.ent.ent-idea").map(text).join(" ") === "[sensor-height-bias.md]",
      text(dl["named by"]));
    check("once its claims are read its moved day takes its newest claim", text(cells(row("T3"))[9]) === "Mar 12" &&
      /\nits newest claim Mar 12 /.test(cells(row("T3"))[9].getAttribute("title")));
    check("its open questions are tokens, each with its kind and its question",
      dl.questions.querySelectorAll(".tok.ask").map(text).join(" ") === "A3 A7" && /review/.test(text(dl.questions)));
    var files = full.querySelectorAll(".files2 .tok.ent").map(function (a) { return text(a) + ">" + a.getAttribute("href"); });
    check("its ideas and its hand-offs are listed as files that read in Docs",
      files.join(" ") === "[sensor-height-bias.md]>#/doc/ideas/sensor-height-bias.md 2026-03-09-t3-drift-rules.md>#/doc/handoffs/2026-03-09-t3-drift-rules.md",
      files.join(" "));
    var tfile = full.querySelector("a.tfile");
    check("one control opens the task's file in Docs, and the file itself is not drawn",
      tfile && tfile.getAttribute("href") === "#/doc/tasks/T3.md" && !full.querySelector(".s-doc,h1,h2"));
    var opened = [];
    openDocPath = function (path) { opened.push(path); };
    var ev = DOM.fire(tfile, "click");
    check("the control goes through the dashboard's own address", ev.defaultPrevented && opened.join() === "tasks/T3.md");
    DOM.fire(row("T3").querySelector(".q"), "click");
    check("a second click shuts it", !row("T3").classList.contains("open"));

    // ------------------------------------------------ filters, kept on this device
    DOM.fire(el("p-tasks").querySelector('[data-dbf="hold"][data-val="blocked"]'), "click");
    check("a hold chip keeps the tasks that carry that word", rows().map(function (r) { return r.dataset.dbrow; }).join() === "T4");
    var kept = JSON.parse(localStorage.getItem("demo.board.db.tasks") || "{}");
    check("the view is kept under the kit's prefix", kept.filters && kept.filters.hold.join() === "blocked");
    DOM.fire(el("p-tasks").querySelector("[data-dbreset]"), "click");
    check("reset brings every task back", rows().length === 8);
    var q = el("p-tasks").querySelector("[data-dbq]");
    q.value = "t5";
    DOM.fire(q, "input");
    check("a T-id in the filter box finds that task and the tasks under it", rows().map(function (r) { return r.dataset.dbrow; }).join() === "T6,T5");
    q.value = "";
    DOM.fire(q, "input");

    // ------------------------------------------------ the board
    DOM.fire(el("p-tasks").querySelector('[data-dbview="board"]'), "click");
    var cols = el("p-tasks").querySelectorAll(".dbcol").map(function (c) { return text(c.querySelector(".ch")); });
    check("the board has a column per status, each with its count",
      cols.join("|") === "▸in flight3|▸open2|▸on hold2|▸retired1", cols.join("|"));
    var groups = el("p-tasks").querySelectorAll("[data-dbgroup]").map(text).join(" ");
    check("the board groups by status, priority, type, hold or owner", groups === "status priority type hold owner", groups);
    DOM.fire(el("p-tasks").querySelector('[data-dbgroup="owner"]'), "click");
    var keptView = JSON.parse(localStorage.getItem(Kit.prefix() + "board.db.tasks") || "{}");
    check("the owner grouping is kept under its own name, in the view's third version",
      el("p-tasks").querySelectorAll("[data-dbgroup]").map(function (b) { return b.getAttribute("data-dbgroup"); }).join(" ") ===
      "status priority type hold owner" && keptView.group === "owner" && keptView.v === 3, JSON.stringify(keptView));
    DOM.fire(el("p-tasks").querySelector('[data-dbgroup="status"]'), "click");
    check("a claim ends on the word the kit's claims write, and on no other",
      liveClaims({ claims: [{ id: "a", state: "done" }] }).length === 1 && liveClaims({ claims: [{ id: "b", state: "zzz" }] }).length === 1 &&
      liveClaims({ claims: [{ id: "c", state: "release" }] }).length === 0);
    var card = el("p-tasks").querySelector('.dbcard[data-dbrow="T3"]');
    check("a card shows its id, type, priority, idea, its open questions and its day",
      text(card.querySelector(".dbc-h")) === "○T3reviewp1" && /\[sensor-height-bias\.md\]/.test(text(card.querySelector(".dbc-f"))) &&
      /2 questions/.test(text(card.querySelector(".dbc-f"))) && /Mar 12$/.test(text(card.querySelector(".dbc-f"))) &&
      /^the newest of:/.test(card.querySelector(".dbc-f .when").getAttribute("title")), text(card));
    DOM.fire(card.querySelector(".dbc-t"), "click");
    await DOM.settle();
    check("a click on a card opens it in the drawer, with the same detail",
      peek() && !peek().hidden && document.body.classList.contains("has-peek") &&
      text(peek().querySelector(".pkt")) === "○T3reviewin flight · p1" &&
      text(peek().querySelector(".tfull")) === FIXTURES["task.T3.json"].task.plain &&
      el("p-tasks").querySelector('.dbcard[data-dbrow="T3"]').classList.contains("on"));
    DOM.fire("document", "keydown", { key: "Escape" });
    check("Esc shuts the drawer", peek().hidden && !document.body.classList.contains("has-peek"));
    DOM.fire(el("p-tasks").querySelector('[data-dbgroup="hold"]'), "click");
    cols = el("p-tasks").querySelectorAll(".dbcol").map(function (c) { return text(c.querySelector(".ch")); });
    check("grouped by hold, the tasks with no word stand first", cols.join("|") === "▸workable5|▸blocked1|▸later1|▸none1", cols.join("|"));
    DOM.fire(el("p-tasks").querySelector('[data-dbview="list"]'), "click");

    // ------------------------------------------------ a task's address
    el("tab-board").click();
    kitRoute("#/task/T5");
    await DOM.settle();
    check("a task's address opens the Tasks tab and the task in the drawer",
      !el("view-tasks").hidden && !peek().hidden && text(peek().querySelector(".pkt")).indexOf("○T5") === 0);
    check("a task the server does not answer for still shows what the list knows",
      text(peek().querySelector(".tfull")) === FIXTURES["tasks.json"].tasks[4].lede);
    DOM.fire("document", "keydown", { key: "Escape" });

    // ------------------------------------------------ a file's problems
    var troubled = JSON.parse(JSON.stringify(FIXTURES["tasks.json"]));
    troubled.tasks[1].problems = ["its priority is not one of p1, p2 or p3"];
    DOM.routes["/api/tasks"] = troubled;
    await refresh(true);
    var warn = row("T2").querySelector("a.warn");
    check("a file's problems are counted as a warning that opens the task",
      warn && text(warn) === "1 problem" && warn.getAttribute("href") === "#/task/T2");
    DOM.fire(row("T2").querySelector(".q"), "click");
    await DOM.settle();
    check("the opened task lists its problems", /its priority is not one of/.test(text(row("T2").querySelector(".full dd.warn"))));
    DOM.fire(row("T2").querySelector(".q"), "click");
    DOM.routes["/api/tasks"] = FIXTURES["tasks.json"];

    // ------------------------------------------------ every claim of a task, with its state and since when
    var claimed = JSON.parse(JSON.stringify(FIXTURES["task.T3.json"]));
    claimed.task.claims = [
      { at: "2026-03-09T18:00:00+00:00", session: "8b2d4f60", event: "claim", via: "cli" },
      { at: "2026-03-10T18:00:00+00:00", session: "e05b7d92", event: "claim", via: "pick-up" },
      { at: "2026-03-11T18:00:00+00:00", session: "e05b7d92", event: "release", via: "returned" }
    ].concat(claimed.task.claims);
    DOM.routes["/api/task?id=T3"] = claimed;
    await refresh(true);
    DOM.fire(row("T3").querySelector(".q"), "click");
    await DOM.settle();
    var holders = {};
    row("T3").querySelectorAll(".full dt").forEach(function (dt) { if (text(dt) === "owner") { var kids = dt.parentElement.children; holders = kids[kids.indexOf(dt) + 1]; } });
    var said = holders.querySelectorAll(".sub").map(text);
    check("the holder row lists every session that claimed it, newest first, a released claim closed and one whose session no longer holds it orphaned",
      said.length === 3 && /^3f9a1c2e · waiting since Mar 12 /.test(said[0]) && /^e05b7d92 · idle · closed since Mar 11 /.test(said[1]) &&
      /^8b2d4f60 · running · orphaned since Mar 9 /.test(said[2]), said.join(" | "));
    DOM.fire(row("T3").querySelector(".q"), "click");
    DOM.routes["/api/task?id=T3"] = FIXTURES["task.T3.json"];

    // ------------------------------------------------ the next free id is the server's
    function aside() { return el("p-tasks").querySelector("[data-dbaside]"); }
    var ranged = JSON.parse(JSON.stringify(FIXTURES["tasks.json"]));
    ranged.next_task_id = "T13";
    DOM.routes["/api/tasks"] = ranged;
    await refresh(true);
    var free = aside().querySelector("span[title]");
    check("the next free id is the one the server gives, not the highest plus one, and its title says it skips kept ranges",
      / · next free T13$/.test(text(aside())) && free && /outside every kept range/.test(free.getAttribute("title")),
      text(aside()));
    ranged.next_task_id = null;
    await refresh(true);
    check("with no id left the count line names none", !/next free/.test(text(aside())), text(aside()));
    ranged.next_task_id = "T13<b>x</b>";
    await refresh(true);
    check("an id of the wrong shape is not drawn", !/next free/.test(text(aside())) && !aside().querySelector("b b"), text(aside()));
    DOM.routes["/api/tasks"] = FIXTURES["tasks.json"];

    // ------------------------------------------------ the hostile draw
    DOM.routes["/api/state"] = HOSTILE.answer(FIXTURES["state.json"], idOnly);
    DOM.routes["/api/tasks"] = HOSTILE.answer(FIXTURES["tasks.json"], function (path) { return idOnly(path) || /\.(status|opened|retired)$/.test(path); });
    DOM.routes["/api/ideas"] = HOSTILE.answer(FIXTURES["ideas.json"], idOnly);
    DOM.routes["/api/task?id=T3"] = HOSTILE.answer(FIXTURES["task.T3.json"], idOnly);
    var hostileTasks = DOM.routes["/api/tasks"];
    hostileTasks.tasks.forEach(function (t) { t.problems = [HOSTILE.text(7)]; });
    await refresh(true);
    var list = el("p-tasks").innerHTML, bad = HOSTILE.check(list);
    check("the list drawn from hostile answers keeps their text out of its markup", bad.length === 0 && HOSTILE.shown(list) > 20, bad.join("; "));
    DOM.fire(row("T3").querySelector(".q"), "click");
    await DOM.settle();
    var detail = row("T3").querySelector(".full").innerHTML;
    bad = HOSTILE.check(detail);
    check("an opened task drawn from a hostile answer keeps its text out of the markup", bad.length === 0 && HOSTILE.shown(detail) > 5, bad.join("; "));
    DOM.fire(el("p-tasks").querySelector('[data-dbview="board"]'), "click");
    var board = el("p-tasks").innerHTML;
    bad = HOSTILE.check(board);
    check("the board drawn from hostile answers keeps their text out of its markup", bad.length === 0 && HOSTILE.shown(board) > 10, bad.join("; "));
    DOM.fire(el("p-tasks").querySelector('.dbcard[data-dbrow="T3"] .dbc-t'), "click");
    await DOM.settle();
    bad = HOSTILE.check(peek().innerHTML);
    check("the drawer drawn from hostile answers keeps their text out of its markup", bad.length === 0 && HOSTILE.shown(peek().innerHTML) > 5, bad.join("; "));
    DOM.fire("document", "keydown", { key: "Escape" });
    var odd = JSON.parse(JSON.stringify(FIXTURES["tasks.json"]));
    odd.tasks[0].id = HOSTILE.text(8);
    odd.tasks[0].path = "../" + HOSTILE.text(9);
    odd.tasks[0].problems = ["x"];
    DOM.routes["/api/tasks"] = odd;
    await refresh(true);
    bad = HOSTILE.check(el("p-tasks").innerHTML);
    check("an id or a path of the wrong shape becomes no address", bad.length === 0, bad.join("; "));
    DOM.fire(el("p-tasks").querySelector('[data-dbview="list"]'), "click");
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    DOM.routes["/api/tasks"] = FIXTURES["tasks.json"];
    DOM.routes["/api/ideas"] = FIXTURES["ideas.json"];
    DOM.routes["/api/task?id=T3"] = FIXTURES["task.T3.json"];
    await refresh(true);
    check("no draw wrote to the console", DOM.errors.length === 0, DOM.errors.join("; "));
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
