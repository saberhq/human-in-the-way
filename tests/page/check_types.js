// world: kit.js core.js reader.js dbview.js docview.js home.js tasks.js ideas.js docs.js lookup.js start.js
// A task's type and the task it sits under: the type's pill, column and filter in Tasks, its pill on the Board's strip
// and its colour on a task in flight, its chip on a task's file in Docs, the parent's link and the word filter that
// finds a task's children, and the hostile draw of both.
var PAGE_DONE = (function () {
  "use strict";

  var say = typeof print === "function" ? print : function () {};
  var results = [];

  function check(name, ok, detail) {
    results.push({ name: name, ok: !!ok });
    say((ok ? "pass  " : "FAIL  ") + name + (ok || detail === undefined ? "" : "  (" + detail + ")"));
  }

  function el(id) { return document.getElementById(id); }
  function text(node) { return node ? node.textContent.replace(/\s+/g, " ").trim() : ""; }
  function copy(x) { return JSON.parse(JSON.stringify(x)); }
  function rows() { return el("p-tasks").querySelectorAll(".dbrow").filter(function (r) { return !r.classList.contains("dbhead"); }); }
  function ids() { return rows().map(function (r) { return r.dataset.dbrow; }).join(" "); }
  function row(id) { return rows().filter(function (r) { return r.dataset.dbrow === id; })[0]; }
  function peek() { return document.querySelector("aside.peek"); }
  function chip(f, v) { return el("p-tasks").querySelector('[data-dbf="' + f + '"][data-val="' + v + '"]'); }
  function filterBox() { return el("p-tasks").querySelector("[data-dbq]"); }
  function type(q) { var box = filterBox(); box.value = q; DOM.fire(box, "input"); }
  async function go(hash) { location.hash = hash; DOM.fire("window", "hashchange"); await DOM.settle(); }
  // the classes an answer could reach: none of them may carry its text
  function classes(root) {
    var out = [];
    DOM.walk(root, function (n) { if (n.nodeType === 1 && n.getAttribute("class")) out.push(n.getAttribute("class")); });
    return out;
  }

  var TYPES = ["build", "measure", "write", "review", "research", "ops"];
  var TYPED = { T1: ["build", "T1"], T2: ["Build!", null], T3: ["measure", null], T4: ["odd-word", null],
    T5: ["build", null], T6: ["review", "T5"], T7: [null, "T5"], T8: ["ops", "T77"] };
  function typed(tasks) {
    var out = copy(tasks);
    out.tasks.forEach(function (t) { if (TYPED[t.id]) { t.type = TYPED[t.id][0]; t.parent = TYPED[t.id][1]; } });
    return out;
  }
  function typedState(state) {
    var out = copy(state);
    out.task_types = TYPES.slice();
    out.in_flight.forEach(function (f) { if (TYPED[f.id]) { f.type = TYPED[f.id][0]; f.parent = TYPED[f.id][1]; } });
    return out;
  }
  var T3 = FIXTURES["task.T3.json"].task;
  var T3_DOC = { v: 1, doc: { path: "tasks/T3.md", kind: "task", title: T3.title, html: T3.html, headings: T3.headings,
    entries: T3.entries, plain_text: false, trimmed: false, problem: null } };

  async function run() {
    await DOM.settle();
    DOM.routes["/api/state"] = typedState(FIXTURES["state.json"]);
    DOM.routes["/api/tasks"] = typed(FIXTURES["tasks.json"]);
    DOM.routes["/api/doc?path=" + encodeURIComponent("tasks/T3.md")] = T3_DOC;
    await refresh(true);

    // ------------------------------------------------ the project's list
    check("the project's list is read in its order, ten words at most, each once and of the allowed shape",
      JSON.stringify(taskTypesOf(["b", "a", "b", "Bad", "x".repeat(21), 7, "c-1", "d", "e", "f", "g", "h", "i", "j", "k"])) ===
      JSON.stringify(["b", "a", "c-1", "d", "e", "f", "g", "h", "i", "j"]) && taskTypesOf("build").length === 0 &&
      JSON.stringify(TASK_TYPES) === JSON.stringify(TYPES), JSON.stringify(TASK_TYPES));
    check("a type's colour is its place in the list, and a word the list does not hold has none",
      typeCls("build") === "ty-0" && typeCls("ops") === "ty-5" && typeCls("odd-word") === "" && typeCls("constructor") === "");

    // ------------------------------------------------ the Tasks list
    el("tab-tasks").click();
    await DOM.settle();
    var pill = function (id) { return row(id).querySelector(".type .pill"); };
    check("a typed task's row shows its type as a pill coloured by the type's place in the list",
      text(pill("T3")) === "measure" && pill("T3").getAttribute("class") === "pill ty ty-1" &&
      text(pill("T5")) === "build" && pill("T5").getAttribute("class") === "pill ty ty-0" &&
      pill("T8").getAttribute("class") === "pill ty ty-5");
    check("a type the list does not hold is drawn in the plain pill, and its hover says so",
      text(pill("T4")) === "odd-word" && pill("T4").getAttribute("class") === "pill ty" &&
      /not one of the project's task types/.test(pill("T4").getAttribute("title")));
    check("a type of the wrong shape is not drawn, and a row with no type shows a dash",
      !pill("T2") && text(row("T2").querySelector(".type")) === "—" && text(row("T7").querySelector(".type")) === "—" &&
      el("p-tasks").innerHTML.indexOf("Build!") < 0);
    var link = row("T6").querySelector(".q a.tpar");
    check("a task under another shows a link to that task's address after its id, before its title",
      !!link && text(link) === "↳ T5" && link.getAttribute("href") === "#/task/T5" && link.hasAttribute("data-peek") &&
      /the task it sits under: T5 · Fit the cooling effect/.test(link.getAttribute("title")) &&
      row("T6").querySelector(".q").firstChild === link, link ? link.getAttribute("title") : "no link");
    check("a parent that is no task still links, and says there is no task by that id; a task is never its own parent",
      /no task by this id/.test(row("T8").querySelector("a.tpar").getAttribute("title")) && !row("T1").querySelector("a.tpar"));

    // ------------------------------------------------ the type filter
    var values = el("p-tasks").querySelectorAll('[data-dbf="type"]').map(function (c) { return text(c); });
    check("the type filter has a chip per type in the list's order with its count, then a word outside it, then no type",
      values.join(" ") === "build2 measure1 write0 review1 research0 ops1 odd-word1 no type2", values.join(" "));
    check("a type's chip takes its colour, and a chip of a word outside the list takes none",
      chip("type", "review").getAttribute("class").split(" ").indexOf("ty-3") >= 0 &&
      chip("type", "odd-word").getAttribute("class").split(" ").every(function (c) { return !/^ty-/.test(c); }));
    DOM.fire(chip("type", "build"), "click");
    check("a type's chip keeps the tasks of that type", ids() === "T5 T1", ids());
    DOM.fire(chip("type", "measure"), "click");
    check("two types' chips keep the tasks of either", ids() === "T5 T3 T1", ids());
    var kept = JSON.parse(localStorage.getItem(Kit.prefix() + "board.db.tasks") || "{}");
    check("the type filter is kept on this device as the others are", kept.filters && kept.filters.type.join() === "build,measure",
      JSON.stringify(kept.filters));
    DOM.fire(chip("flag", "retired"), "click");
    check("the type filter combines with the state filter", ids() === "", ids());
    DOM.fire(chip("flag", "retired"), "click");
    type("t5");
    check("the type filter combines with the word filter", ids() === "T5", ids());
    DOM.fire(el("p-tasks").querySelector("[data-dbreset]"), "click");
    check("reset clears the type filter", ids() === "T8 T7 T6 T5 T4 T3 T2 T1", ids());

    // ------------------------------------------------ the word filter finds a task's children
    type("T5");
    check("a T-id in the word filter lists that task and the tasks under it", ids() === "T7 T6 T5", ids());
    type("review");
    check("a type's word in the word filter finds the tasks of that type", ids() === "T6", ids());
    type("");

    // ------------------------------------------------ the opened task, the card, the drawer
    DOM.fire(row("T5").querySelector(".q"), "click");
    await DOM.settle();
    var dl = row("T5").querySelector(".full").innerHTML;
    check("an opened task names its type and the tasks under it", /<dt>type<\/dt>/.test(dl) && /<dt>children<\/dt>/.test(dl) &&
      row("T5").querySelector(".full").querySelectorAll("dd .tok.tid").map(text).join(" ").indexOf("T6 T7") >= 0);
    DOM.fire(row("T5").querySelector(".q"), "click");
    DOM.fire(row("T6").querySelector(".q"), "click");
    await DOM.settle();
    check("an opened task names the task it sits under", /<dt>parent<\/dt><dd><span class="tok tid" data-id="T5"/.test(row("T6").querySelector(".full").innerHTML));
    DOM.fire(row("T6").querySelector(".q"), "click");
    DOM.fire(el("p-tasks").querySelector('[data-dbview="board"]'), "click");
    var head = el("p-tasks").querySelector('.dbcard[data-dbrow="T6"] .dbc-h');
    check("a card shows its glyph, then the parent's link and the type after the id",
      !!head && /^○T6↳ T5review/.test(text(head).replace(/ (?=review)/, "")) && !!head.querySelector("a.tpar") && !!head.querySelector(".pill.ty.ty-3"),
      text(head));
    DOM.fire(el("p-tasks").querySelector('[data-dbgroup="type"]'), "click");
    var cols = el("p-tasks").querySelectorAll(".dbcol").map(function (c) { return text(c.querySelector(".ch")); });
    check("the board groups by type, a column per type in the list's order, a word outside it, then no type",
      cols.join("|") === "▸build2|▸measure1|▸write0|▸review1|▸research0|▸ops1|▸odd-word1|▸no type2", cols.join("|"));
    check("grouped by type, a card leaves its type off", !el("p-tasks").querySelector(".dbcard .pill.ty"));
    DOM.fire(el("p-tasks").querySelector("[data-dbreset]"), "click");
    DOM.fire(row("T6").querySelector(".q a.tpar"), "click");
    await DOM.settle();
    check("a click on the parent's link opens that task in the drawer",
      peek() && !peek().hidden && /^○T5/.test(text(peek().querySelector(".pkt"))) && !!peek().querySelector(".pkt .pill.ty.ty-0"),
      peek() ? text(peek().querySelector(".pkt")) : "no drawer");
    DOM.fire("document", "keydown", { key: "Escape" });

    // ------------------------------------------------ a task's token
    DOM.fire(row("T3").querySelector(".tok.tid"), "click");
    check("a task token's card shows its type", !!document.querySelector("#tip .h .pill.ty.ty-1"), el("tip").innerHTML.slice(0, 200));
    DOM.fire("document", "keydown", { key: "Escape" });

    // ------------------------------------------------ the Board
    el("tab-board").click();
    await DOM.settle();
    var flight = el("home-flight").querySelectorAll(".tfl");
    var byId = {};
    flight.forEach(function (f) { byId[f.dataset.id] = f; });
    check("a task in flight takes its type's colour and names its type on the hover",
      byId.T3 && byId.T3.classList.contains("ty-1") && /type: measure/.test(byId.T3.getAttribute("title")) &&
      byId.T5 && byId.T5.classList.contains("ty-0") && byId.T1 && byId.T1.classList.contains("ty-0"),
      flight.map(function (f) { return f.getAttribute("class"); }).join(" / "));
    // the strip lists a task no card carries: with no card, each task in flight or with a question stands on it
    var shelved = typedState(FIXTURES["state.json"]);
    shelved.sessions = [];
    shelved.more_sessions = [];
    DOM.routes["/api/state"] = shelved;
    await refresh(true);
    var strip = el("home-tids").querySelectorAll("[data-askt]");
    var stripped = strip.map(function (c) { return c.dataset.askt + "=" + (c.querySelector(".pill") ? "pill" : "-"); });
    check("a chip of the Board's strip is plain: its task's id, no type pill",
      stripped.length > 2 && stripped.indexOf("T3=-") >= 0 && stripped.indexOf("T5=-") >= 0 &&
      stripped.every(function (c) { return /=-$/.test(c); }), stripped.join(" "));
    DOM.routes["/api/state"] = typedState(FIXTURES["state.json"]);
    await refresh(true);

    // ------------------------------------------------ a task's file in Docs
    el("tab-docs").click();
    await DOM.settle();
    await go("#docs=tasks/T3.md");
    var chips = el("docview").querySelectorAll(".dv-head .dv-chip");
    check("a task's file in Docs shows its type as a chip in the type's colour",
      chips.map(text).join("|") === "task|measure|p1" && chips[1].getAttribute("class") === "dv-chip ty ty-1",
      chips.map(function (c) { return text(c) + ":" + c.getAttribute("class"); }).join("|"));
    el("tab-board").click();
    await DOM.settle();

    // ------------------------------------------------ the hostile draw
    var hostileState = HOSTILE.answer(typedState(FIXTURES["state.json"]), function (p) {
      return /(^|\.)(id|owner|short)$/.test(p) || /\.(co_owners|named_by)\[\d+\]$/.test(p) || /\.(asks|ideas)\[\d+\]$/.test(p); });
    hostileState.task_types = [HOSTILE.text(901), HOSTILE.MARK + "-in", "build", HOSTILE.text(902)];
    var hostileTasks = HOSTILE.answer(typed(FIXTURES["tasks.json"]), function (p) {
      return /(^|\.)(id|owner|status|opened|retired)$/.test(p) || /\.(asks|ideas|co_owners)\[\d+\]$/.test(p); });
    hostileTasks.tasks[0].type = HOSTILE.MARK + "-in";
    hostileTasks.tasks[1].type = HOSTILE.MARK + "-out";
    hostileTasks.tasks[2].parent = "T5\"><b>x</b>";
    DOM.routes["/api/state"] = hostileState;
    DOM.routes["/api/tasks"] = hostileTasks;
    await refresh(true);
    el("tab-tasks").click();
    await DOM.settle();
    var list = el("p-tasks").innerHTML, bad = HOSTILE.check(list);
    var markClass = classes(el("p-tasks")).filter(function (c) { return c.indexOf(HOSTILE.MARK) >= 0; });
    check("the list drawn from hostile types and parents keeps their text out of its markup, and no class holds it",
      bad.length === 0 && markClass.length === 0 && HOSTILE.shown(list) > 10 && !el("p-tasks").querySelector("a.tpar"),
      bad.concat(markClass).join("; "));
    check("a hostile list keeps the words of the allowed shape: one in the list takes a colour by its place, never by its text",
      JSON.stringify(TASK_TYPES) === JSON.stringify([HOSTILE.MARK + "-in", "build"]) &&
      row("T1").querySelector(".type .pill").getAttribute("class") === "pill ty ty-0" &&
      row("T2").querySelector(".type .pill").getAttribute("class") === "pill ty", JSON.stringify(TASK_TYPES));
    DOM.fire(el("p-tasks").querySelector('[data-dbview="board"]'), "click");
    bad = HOSTILE.check(el("p-tasks").innerHTML).concat(classes(el("p-tasks")).filter(function (c) { return c.indexOf(HOSTILE.MARK) >= 0; }));
    check("the board drawn from hostile types keeps their text out of its markup", bad.length === 0, bad.join("; "));
    DOM.fire(el("p-tasks").querySelector('[data-dbview="list"]'), "click");
    el("tab-board").click();
    await DOM.settle();
    var hb = el("view-board").querySelector(".hbar");
    bad = HOSTILE.check(hb.innerHTML).concat(classes(hb).filter(function (c) { return c.indexOf(HOSTILE.MARK) >= 0; }));
    check("the Board's strip drawn from hostile types keeps their text out of its markup", bad.length === 0, bad.join("; "));
    var adapted = docsAdaptDoc(T3_DOC, { tasks: { tasks: [{ id: "T3", path: "tasks/T3.md", type: HOSTILE.text(903), priority: "p1" }] }, ideas: {} });
    var adapted2 = docsAdaptDoc(T3_DOC, { tasks: { tasks: [{ id: "T3", path: "tasks/T3.md", type: HOSTILE.MARK + "-in", priority: "p1" }] }, ideas: {} });
    check("a task's file drops a type of the wrong shape, and a type's chip class is its place, never its word",
      adapted.chips.every(function (c) { return c.key !== "type"; }) &&
      JSON.stringify(adapted2.chips[0]) === JSON.stringify({ key: "type", text: HOSTILE.MARK + "-in", cls: "ty ty-0" }),
      JSON.stringify(adapted2.chips));

    var plainState = copy(FIXTURES["state.json"]), plainTasks = copy(FIXTURES["tasks.json"]);
    delete plainState.task_types;
    plainState.in_flight.forEach(function (f) { delete f.type; delete f.parent; });
    plainTasks.tasks.forEach(function (t) { delete t.type; delete t.parent; });
    DOM.routes["/api/state"] = plainState;
    DOM.routes["/api/tasks"] = plainTasks;
    await refresh(true);
    el("tab-tasks").click();
    await DOM.settle();
    check("answers with no type and no parent draw a dash and no link, and the filter's chips are those of no list",
      rows().length === 8 && !el("p-tasks").querySelector("a.tpar,.type .pill") &&
      el("p-tasks").querySelectorAll('[data-dbf="type"]').map(text).join(" ") === "no type8",
      el("p-tasks").querySelectorAll('[data-dbf="type"]').map(text).join(" "));
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    DOM.routes["/api/tasks"] = FIXTURES["tasks.json"];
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
