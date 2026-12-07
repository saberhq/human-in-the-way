// world: kit.js core.js dbview.js tasks.js ideas.js start.js
// The Ideas tab: the list and the board drawn from the fixtures, an idea opened, its address, and the hostile draw.
var PAGE_DONE = (function () {
  "use strict";

  var say = typeof print === "function" ? print : function () {};
  var results = [];

  function check(name, ok, detail) {
    results.push({ name: name, ok: !!ok });
    say((ok ? "pass  " : "FAIL  ") + name + (ok || detail === undefined ? "" : "  (" + detail + ")"));
  }

  function el(id) { return document.getElementById(id); }
  function rows() { return el("p-ideas").querySelectorAll(".dbrow").filter(function (r) { return !r.classList.contains("dbhead"); }); }
  function row(id) { return rows().filter(function (r) { return r.dataset.dbrow === id; })[0]; }
  function ids() { return rows().map(function (r) { return r.dataset.dbrow; }).join(" "); }
  function text(node) { return node ? node.textContent.replace(/\s+/g, " ").trim() : ""; }
  function peek() { return document.querySelector("aside.peek"); }
  function dd(root, name) {
    var dts = root.querySelectorAll("dt"), found = null;
    dts.forEach(function (dt) { if (text(dt) === name) { var kids = dt.parentElement.children; found = kids[kids.indexOf(dt) + 1]; } });
    return found;
  }
  function idOnly(path) { return /(^|\.)(id|slug|owner)$/.test(path) || /\.(asks|ideas|tasks|cites|cited_by|co_owners)\[\d+\]$/.test(path); }

  async function run() {
    await DOM.settle();
    el("tab-ideas").click();
    await DOM.settle();

    // ------------------------------------------------ the list
    check("the list draws every idea, the newest outcome or opening first",
      ids() === "night-cooling-differs irrigated-lawns-confound sensor-height-bias satellite-as-truth heatwave-days-only paved-share-instead canopy-threshold citizen-sensors block-size-normalisation species-matters",
      ids());
    var head = el("p-ideas").querySelector(".dbhead");
    check("the columns are the status, the idea, what it claims, who proposed it, its tasks and when",
      head.children.map(text).join("|") === "status|idea|what it claims|proposed by|tasks|when ↓", head.children.map(text).join("|"));
    var r = row("sensor-height-bias");
    check("a row reads its status pill, its file's token, its claim, who proposed it, its open task and its day",
      text(r.children[0]) === "kept" && r.querySelector(".pill").classList.contains("s-kept") &&
      text(r.querySelector(".tok.ent.ent-idea")) === "[sensor-height-bias.md]" &&
      r.querySelector(".tok.ent").getAttribute("href") === "#/doc/ideas/sensor-height-bias.md" &&
      text(r.querySelector(".q")) === "Sensors mounted above three metres read cooler" && text(r.children[3]) === "agent" &&
      text(r.querySelector(".tks")) === "T3" && text(r.querySelector(".when")) === "Mar 11", text(r));
    var merged = row("paved-share-instead").querySelector(".pill");
    check("a status that is not one of the kit's words takes the neutral pill",
      text(merged) === "merged" && merged.className === "pill ");
    check("a set-aside idea is dimmed", row("satellite-as-truth").classList.contains("s-set-aside") &&
      row("paved-share-instead").classList.contains("s-set-aside") && !row("canopy-threshold").classList.contains("s-set-aside"));
    check("an idea whose only task is retired shows no open task", text(row("satellite-as-truth").querySelector(".tks")) === "—");
    check("an idea with no outcome is dated by its opening", text(row("canopy-threshold").querySelector(".when")) === "Mar 10");
    check("the count line counts each status",
      text(el("p-ideas").querySelector("[data-dbaside]")) === "10 of 10 ideas · 2 raw · 2 testing · 2 kept · 2 parked · 1 killed · 1 merged",
      text(el("p-ideas").querySelector("[data-dbaside]")));
    var filters = el("p-ideas").querySelectorAll(".tfilters .fk").map(text).join("|");
    check("the filters are the status and who proposed it", filters === "group by|status|proposed by", filters);

    // ------------------------------------------------ an idea opened in place
    DOM.fire(row("night-cooling-differs").querySelector(".q"), "click");
    var full = row("night-cooling-differs").querySelector(".full");
    check("a click opens the idea in place with its claim", text(full.querySelector(".tfull")) === "Trees cool afternoons more than nights");
    var named = full.querySelectorAll(".files2")[1].querySelectorAll(".tok.ent").map(text).join(" ");
    check("it lists what it cites and what cites it", text(full.querySelectorAll(".files2")[0]) === "no idea named" &&
      named === "[canopy-threshold.md] [heatwave-days-only.md]", named);
    check("it says its outcomes' count and latest date, its revisit note, and its tasks",
      text(dd(full, "outcomes")) === "1 · latest 2026-03-12" && text(dd(full, "revisit if")) === "none" &&
      text(dd(full, "tasks")) === "T5" && text(dd(full, "proposed by")) === "me");
    var tfile = full.querySelector("a.tfile");
    check("one control opens its file in Docs", tfile && tfile.getAttribute("href") === "#/doc/ideas/night-cooling-differs.md");
    DOM.fire(row("night-cooling-differs").querySelector(".q"), "click");
    DOM.fire(row("citizen-sensors").querySelector(".q"), "click");
    check("an idea that carries a revisit note says so", text(dd(row("citizen-sensors").querySelector(".full"), "revisit if")) === "written");
    DOM.fire(row("citizen-sensors").querySelector(".q"), "click");

    // ------------------------------------------------ filters and groups
    DOM.fire(el("p-ideas").querySelector('[data-dbf="proposed"][data-val="me"]'), "click");
    check("a proposed-by chip keeps those ideas", rows().length === 5 && rows().every(function (x) { return text(x.children[3]) === "me"; }));
    DOM.fire(el("p-ideas").querySelector("[data-dbreset]"), "click");
    DOM.fire(el("p-ideas").querySelector('[data-dbgroup="task"]'), "click");
    var heads = el("p-ideas").querySelectorAll(".dbgh").map(text).join("|");
    check("the list groups by task, newest task first, the ideas with no open task last",
      heads === "▸T61|▸T52|▸T41|▸T31|▸T11|▸no open task4", heads);
    DOM.fire(el("p-ideas").querySelector("[data-dbreset]"), "click");

    // ------------------------------------------------ the board
    DOM.fire(el("p-ideas").querySelector('[data-dbview="board"]'), "click");
    var cols = el("p-ideas").querySelectorAll(".dbcol").map(function (c) { return text(c.querySelector(".ch")) + (c.classList.contains("shut") ? " shut" : ""); });
    check("the board has a column per status in the kit's order, the set-aside ones folded",
      cols.join("|") === "▸raw2|▸testing2|▸kept2|▸parked2 shut|▸killed1 shut|▸merged1 shut", cols.join("|"));
    var groups = el("p-ideas").querySelectorAll("[data-dbgroup]").map(text).join("|");
    check("the board groups by status, who proposed it, or task", groups === "status|proposed by|task", groups);
    var card = el("p-ideas").querySelector('.dbcard[data-dbrow="irrigated-lawns-confound"]');
    check("a card shows its file's token, who proposed it, its claim, its task and its day",
      text(card.querySelector(".dbc-h")) === "[irrigated-lawns-confound.md]agent" &&
      text(card.querySelector(".dbc-t")) === "Watered lawns cool a block as much as its trees do" &&
      text(card.querySelector(".dbc-f")) === "T6Mar 12", text(card));
    DOM.fire(card.querySelector(".dbc-t"), "click");
    check("a click on a card opens it in the drawer", !peek().hidden && text(peek().querySelector(".pkt")) === "[irrigated-lawns-confound.md]testing");
    DOM.fire("document", "keydown", { key: "Escape" });
    DOM.fire(el("p-ideas").querySelector('[data-dbview="list"]'), "click");

    // ------------------------------------------------ an idea's address
    el("tab-board").click();
    kitRoute("#/idea/canopy-threshold");
    check("an idea's address opens the Ideas tab and the idea in the drawer",
      !el("view-ideas").hidden && !peek().hidden && /Below 15 % canopy/.test(text(peek().querySelector(".tfull"))));
    DOM.fire("document", "keydown", { key: "Escape" });

    // ------------------------------------------------ a file's problems
    var troubled = JSON.parse(JSON.stringify(FIXTURES["ideas.json"]));
    troubled.ideas[1].problems = ["its status is not one of the six words", "it has no Claim section"];
    DOM.routes["/api/ideas"] = troubled;
    await refresh(true);
    var warn = row("canopy-threshold").querySelector("a.warn");
    check("a file's problems are counted as a warning that opens the idea",
      warn && text(warn) === "2 problems" && warn.getAttribute("href") === "#/idea/canopy-threshold");
    DOM.fire(row("canopy-threshold").querySelector(".q .warn"), "click");
    check("a click on the warning opens the idea and lists its problems",
      !peek().hidden && /no Claim section/.test(text(peek().querySelector("dd.warn"))));
    DOM.fire("document", "keydown", { key: "Escape" });
    DOM.routes["/api/ideas"] = FIXTURES["ideas.json"];

    // ------------------------------------------------ the file's last edit
    var timed = JSON.parse(JSON.stringify(FIXTURES["docs.json"]));
    timed.folders.forEach(function (f) { (f.files || []).forEach(function (x) {
      x.changed = { "ideas/species-matters.md": "2026-03-12T18:00:00+00:00", "ideas/night-cooling-differs.md": "2026-03-06T18:00:00+00:00" }[x.path] || null;
    }); });
    DOM.routes["/api/docs"] = timed;
    DOC_TIMES.at = -Infinity;
    await refresh(true);
    await DOM.settle();
    var sm = row("species-matters").querySelector(".when"), nc = row("night-cooling-differs").querySelector(".when");
    check("an idea's day is its file's last edit when that is newer than its last outcome, and its hover says so",
      text(sm) === "Mar 12" && /\nfile last changed Mar 12 /.test(sm.getAttribute("title")) && ids().indexOf("species-matters") === 0, sm.getAttribute("title"));
    check("an outcome newer than the last edit keeps the outcome's day", text(nc) === "Mar 12" && /newest outcome 2026-03-12/.test(nc.getAttribute("title")));
    check("the when column's head says what it counts",
      /the newer of its last outcome and the file's last change/.test(el("p-ideas").querySelector('.dbhead [data-dbsort="when"]').getAttribute("title")));
    DOM.fire(row("species-matters").querySelector(".q"), "click");
    check("the opened idea's dates say when its file was edited",
      /edited 2026-03-12$/.test(text(dd(row("species-matters").querySelector(".full"), "dates"))), text(dd(row("species-matters").querySelector(".full"), "dates")));
    DOM.fire(row("species-matters").querySelector(".q"), "click");
    DOM.routes["/api/docs"] = FIXTURES["docs.json"];
    DOC_TIMES.at = -Infinity;
    await refresh(true);
    await DOM.settle();

    // ------------------------------------------------ the hostile draw
    DOM.routes["/api/state"] = HOSTILE.answer(FIXTURES["state.json"], idOnly);
    DOM.routes["/api/tasks"] = HOSTILE.answer(FIXTURES["tasks.json"], function (p) { return idOnly(p) || /\.status$/.test(p); });
    var hostile = HOSTILE.answer(FIXTURES["ideas.json"], idOnly);
    hostile.ideas.forEach(function (i) { i.problems = [HOSTILE.text(3)]; i.outcomes = 2; });
    DOM.routes["/api/ideas"] = hostile;
    await refresh(true);
    var list = el("p-ideas").innerHTML, bad = HOSTILE.check(list);
    check("the list drawn from hostile answers keeps their text out of its markup", bad.length === 0 && HOSTILE.shown(list) > 20, bad.join("; "));
    DOM.fire(rows()[0].querySelector(".q"), "click");
    var detail = rows()[0].querySelector(".full").innerHTML;
    bad = HOSTILE.check(detail);
    check("an opened idea drawn from a hostile answer keeps its text out of the markup", bad.length === 0 && HOSTILE.shown(detail) > 3, bad.join("; "));
    DOM.fire(el("p-ideas").querySelector('[data-dbview="board"]'), "click");
    el("p-ideas").querySelectorAll(".dbcol.shut .ch").forEach(function (c) { DOM.fire(c, "click"); });
    var board = el("p-ideas").innerHTML;
    bad = HOSTILE.check(board);
    check("the board drawn from hostile answers keeps their text out of its markup", bad.length === 0 && HOSTILE.shown(board) > 10, bad.join("; "));
    var odd = JSON.parse(JSON.stringify(FIXTURES["ideas.json"]));
    odd.ideas[0].slug = HOSTILE.text(11);
    odd.ideas[0].path = "../" + HOSTILE.text(12);
    odd.ideas[0].problems = ["x"];
    DOM.routes["/api/ideas"] = odd;
    await refresh(true);
    bad = HOSTILE.check(el("p-ideas").innerHTML);
    check("a slug or a path of the wrong shape becomes no address", bad.length === 0, bad.join("; "));
    DOM.fire(el("p-ideas").querySelector('[data-dbview="list"]'), "click");
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    DOM.routes["/api/tasks"] = FIXTURES["tasks.json"];
    DOM.routes["/api/ideas"] = FIXTURES["ideas.json"];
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
