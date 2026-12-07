// world: kit.js core.js reader.js dbview.js docview.js home.js tasks.js ideas.js docs.js lookup.js start.js page/every_kind.js
// A name in a file's text stays in the view: a task's id pins its card, an idea's opens its file there. A drawer
// opened by its address is shut by a click outside it. A file named outside the Docs view opens in the panel.
// What the stand-in document lacks and the reader asks for.
var scrollY = 0;
var NodeFilter = { SHOW_TEXT: 4 };
function requestAnimationFrame(fn) { return setTimeout(fn, 0); }
function getComputedStyle() { return { top: "128px" }; }
document.createTreeWalker = function (root) {
  var found = [];
  DOM.walk(root, function (n) { if (n.nodeType === 3) found.push(n); });
  var at = -1;
  return { currentNode: null, nextNode: function () { at += 1; this.currentNode = found[at] || null; return !!found[at]; } };
};
var proto = Object.getPrototypeOf(document.createElement("i"));
proto.replaceChild = function (made, old) { this.insertBefore(made, old); this.removeChild(old); return old; };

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
  function peek() { return document.querySelector("aside.peek"); }
  // the drawer's title, after the glyph a task's title leads with
  function shown() { return peek() && !peek().hidden ? text(peek().querySelector(".pkt")).replace(/^[○✓]/, "") : "no drawer"; }
  async function go(hash) { location.hash = hash; DOM.fire("window", "hashchange"); await DOM.settle(); }
  var EK = "docs/every-kind.md";
  // the page's links, prose or code, by address
  async function openPage() {
    el("tab-docs").click();
    await DOM.settle();
    await go("#docs=" + EK);
    return el("docview").querySelector(".dv-prose .s-doc");
  }
  function link(doc, href, code) {
    return doc.querySelectorAll('a.d-ref[href="' + href + '"]').filter(function (a) {
      return !!a.querySelector("code") === code; })[0];
  }

  async function run() {
    DOM.routes["/api/doc?path=" + encodeURIComponent(EK)] = EVERY_KIND;
    await DOM.settle();
    var T3 = FIXTURES["tasks.json"].tasks.filter(function (t) { return t.id === "T3"; })[0];
    var tip = el("tip");
    for (var i = 0; i < 2; i++) {
      var where = i ? "in prose" : "in code", doc = await openPage(), a = doc && link(doc, "#/task/T3", !i), hash = location.hash;
      check("the page holds a task's id " + where, !!a);
      if (!a) continue;
      DOM.fire(a, "mouseover");
      var e = DOM.fire(a, "click");
      await DOM.settle();
      check("a task's id " + where + " pins the task's card with its title, and no drawer opens",
        e.defaultPrevented && tip.classList.contains("on") && text(tip.querySelector(".h")).indexOf("T3") === 0 &&
        text(tip.querySelector(".tt")) === T3.title && a.getAttribute("title") === T3.title && shown() === "no drawer" &&
        onTab() === "tab-docs" && location.hash === hash, [text(tip).slice(0, 80), shown(), onTab(), location.hash].join(" | "));
      DOM.fire(doc, "click");
      check("a click elsewhere in the file takes the card away", !tip.classList.contains("on"));
    }
    for (var j = 0; j < 2; j++) {
      var place = j ? "in prose" : "in code", page = await openPage(), idea = page && link(page, "#/idea/canopy-threshold", !j);
      check("the page holds an idea's name " + place, !!idea);
      if (!idea) continue;
      var went = DOM.fire(idea, "click");
      await DOM.settle();
      check("an idea's name " + place + " opens the idea's file in the Docs view, and no drawer opens",
        went.defaultPrevented && shown() === "no drawer" && onTab() === "tab-docs" && panel() === "shut" &&
        location.hash === "#docs=ideas/canopy-threshold.md", [shown(), onTab(), panel(), location.hash].join(" | "));
    }

    // a drawer opened before is still shut by a click outside it, and by the next link's tab change
    await go("#/task/T3");
    check("a task's address opens its drawer", /^T3/.test(shown()), shown());
    DOM.fire(el("p-tasks"), "click");
    check("a click outside a drawer opened before shuts it", shown() === "no drawer", shown());
    await go("#/task/T3");
    var chipEl = el("p-tasks").querySelector("[data-dbf][data-val]");
    if (chipEl) DOM.fire(chipEl, "click");
    check("a click on a filter chip, which redraws the drawer's row in place, still shuts it",
      !!chipEl && shown() === "no drawer", chipEl ? shown() : "no chip");
    if (chipEl) DOM.fire(chipEl, "click");
    await panelChecks();
    check("no draw wrote to the console", DOM.errors.length === 0, DOM.errors.join("; "));
  }

  // ------------------------------------------------ a file named anywhere outside the Docs view opens in the panel
  function panel() { return el("reader").hidden ? "shut" : text(el("reader-who")); }
  function onTab() { return (document.querySelector('.tab[aria-selected="true"]') || {}).id || ""; }
  function shutPanel() { if (!el("reader").hidden) DOM.fire(el("reader-close"), "click"); }
  function pathOf(a) { return decodeURIComponent(/^#\/doc\/([^#]+)/.exec(a.getAttribute("href") || "")[1]); }
  // a plain click on `a`: the file opens in the panel, the tab and the address stay as they were
  async function opensInPanel(where, a, tab, keep) {
    check("the dashboard draws a file " + where, !!a);
    if (!a) return;
    if (!keep) shutPanel();
    var hash = location.hash, path = a.getAttribute("data-path") || pathOf(a);
    var e = DOM.fire(a, "click");
    await DOM.settle();
    var out = el("reader-when").querySelector('a[target="_blank"]');
    check("a plain click on a file " + where + " opens it in the panel, and the view stays where it was",
      e.defaultPrevented && panel() === path && onTab() === tab && location.hash === hash &&
      !!out && out.getAttribute("href").indexOf("#docs=" + path) === 0,
      [panel(), onTab(), location.hash, out && out.getAttribute("href")].join(" "));
    if (!keep) shutPanel();
  }
  async function panelChecks() {
    el("tab-board").click();
    await DOM.settle();
    DOM.routes["/api/state"] = FIXTURES["state.reads.json"];
    DOM.routes["/api/session/log?session=8b2d4f60"] = FIXTURES["session.log.json"];
    DOM.routes["/api/session/files?session=8b2d4f60"] = FIXTURES["session.files.json"];
    await refresh(true);
    selectSession("8b2d4f60");
    await DOM.settle();
    await DOM.settle();
    var open = document.querySelector("#sessions-cards .card.open");
    await opensInPanel("in a card's working on", open && open.querySelector(".files2 a.tok.ent"), "tab-board");
    open = document.querySelector("#sessions-cards .card.open");
    await opensInPanel("in a card's files read or changed", open && open.querySelector("#one-files a.fp"), "tab-board");
    await opensInPanel("in the pane's log", el("log-feed").querySelector("a.fp"), "tab-board");
    var cut = JSON.parse(JSON.stringify(FIXTURES["state.reads.json"]));
    cut.sessions[1].pointer.text = "docs/first-fit.md#the-result";
    DOM.routes["/api/state"] = cut;
    await refresh(true);
    await opensInPanel("named with a section in a card's working on",
      document.querySelector("#sessions-cards .card.open .files2 a.tok.ent"), "tab-board");
    DOM.routes["/api/state"] = FIXTURES["state.reads.json"];
    await refresh(true);

    // ⌘-click is the browser's: no script stops it, so it opens a new tab and this one stays as it was
    var a = document.querySelector("#sessions-cards .card.open .files2 a.tok.ent"), hash = location.hash;
    var mod = DOM.fire(a, "click", { metaKey: true });
    await DOM.settle();
    check("a ⌘-click on a file link is left to the browser, which opens it in a new tab; this tab does not move",
      !mod.defaultPrevented && panel() === "shut" && onTab() === "tab-board" && location.hash === hash);

    // the look-up bar's answer
    el("lk-in").focus(); el("lk-in").value = "T3"; DOM.fire(el("lk-in"), "input"); DOM.advance(400); await DOM.settle();
    DOM.fire(el("lk-in"), "keydown", { key: "Enter" }); DOM.advance(10); await DOM.settle();
    await opensInPanel("in the look-up bar's answer", el("lk-pop").querySelectorAll('a.lk-it[href^="#/doc/"]')[0], "tab-board");
    el("lk-in").blur();

    // inside the panel, a link to a heading of its own file stays in it, and a link to another file opens that one there
    selectSession("3f9a1c2e");
    await DOM.settle();
    DOM.fire(document.querySelector("#sessions-cards .card.open .files2 a.tok.ent"), "click");
    await DOM.settle();
    var shownPath = panel(), self = el("reader-body").querySelectorAll(".s-doc a.d-self")[1];
    var e2 = self && DOM.fire(self, "click");
    await DOM.settle();
    check("in the panel, a link to a heading of the file it shows stays on that file, in the panel",
      !!self && e2.defaultPrevented && panel() === shownPath && onTab() === "tab-board", [!!self, panel()].join(" "));
    var next = el("reader-body").querySelectorAll('.s-doc a.d-ref[href^="#/doc/reading/"]')[0];
    if (next) DOM.fire(next, "click");
    await DOM.settle();
    check("in the panel, a link to another file opens that file in the same panel",
      !!next && panel() === pathOf(next) && onTab() === "tab-board", panel());
    shutPanel();

    // in the panel, a task's id pins its card over the panel, and an idea's name opens the idea's file in the panel
    el("home-aside").innerHTML = '<a href="#docs=' + EK + '">x</a>';
    DOM.fire(el("home-aside").firstChild, "click");
    await DOM.settle();
    var inPanel = el("reader-body").querySelector(".s-doc"), tip = el("tip");
    var task = inPanel && link(inPanel, "#/task/T3", false), pinned = task && DOM.fire(task, "click");
    await DOM.settle();
    check("in the panel, a task's id pins its card and the panel stays open on its file",
      !!task && pinned.defaultPrevented && tip.classList.contains("on") && panel() === EK && onTab() === "tab-board" &&
      shown() === "no drawer", [panel(), onTab(), shown()].join(" | "));
    var named = inPanel && link(inPanel, "#/idea/canopy-threshold", false);
    if (named) DOM.fire(named, "click");
    await DOM.settle();
    check("in the panel, an idea's name opens the idea's file in the same panel",
      !!named && panel() === "ideas/canopy-threshold.md" && onTab() === "tab-board" && shown() === "no drawer",
      [panel(), onTab(), shown()].join(" | "));
    shutPanel();

    // a drawer's file tokens open the panel over the drawer
    await go("#/task/T3");
    await DOM.settle();
    await opensInPanel("in a task's drawer", peek() && peek().querySelectorAll(".tok.ent[data-path]")[0], "tab-tasks", true);
    check("and the drawer stays open beside the panel", /^T3/.test(shown()), shown());
    DOM.fire(el("reader-close"), "click");

    // inside the Docs view a file link still moves the view itself
    var doc = await openPage();
    var drift = doc && link(doc, "#/doc/docs/sensor-drift.md", false);
    if (drift) DOM.fire(drift, "click");
    await DOM.settle();
    check("inside the Docs view a file's link opens it in the Docs view, not in the panel",
      !!drift && panel() === "shut" && onTab() === "tab-docs" && location.hash.indexOf("#docs=docs/sensor-drift.md") === 0, location.hash);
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
