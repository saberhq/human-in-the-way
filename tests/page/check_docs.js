// world: kit.js core.js reader.js docview.js docs.js start.js page/every_kind.js
// The Docs view's checks: the tree, the landing page, the reader with its rail, the panel over the dashboard, the kit's
// file addresses, every kind of name a file's text links, searching the text, the week's changes, and the hostile draw.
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
// Where a link of the text lands: the views and the look-up bar that open these are not in this world.
var LANDED = [];
function openTask(id) { LANDED.push("task " + id); }
function openAsk(id) { LANDED.push("ask " + id); }
function openIdea(slug) { LANDED.push("idea " + slug); }
function lkOpenCard(sid) { LANDED.push("card " + sid); }

var PAGE_DONE = (function () {
  "use strict";

  var say = typeof print === "function" ? print : function () {};
  var results = [];

  function check(name, ok, detail) {
    results.push({ name: name, ok: !!ok });
    say((ok ? "pass  " : "FAIL  ") + name + (ok || detail === undefined ? "" : "  (" + detail + ")"));
  }

  function el(id) { return document.getElementById(id); }
  function dv(sel) { return el("docview").querySelector(sel); }
  function dvAll(sel) { return el("docview").querySelectorAll(sel); }
  function text(node) { return node ? node.textContent : ""; }
  function asked(url) { return DOM.requests.filter(function (r) { return r.url === url; }).length; }
  function clone(x) { return JSON.parse(JSON.stringify(x)); }
  function key(name) { return DOM.fire("document", "keydown", { key: name }); }
  async function go(hash) {
    location.hash = hash;
    DOM.fire("window", "hashchange");
    await DOM.settle();
  }

  var DRIFT = "docs/sensor-drift.md";
  var DRIFT_URL = "/api/doc?path=" + encodeURIComponent(DRIFT);
  var T3_URL = "/api/doc?path=" + encodeURIComponent("tasks/T3.md");
  var T3 = FIXTURES["task.T3.json"].task;
  // A file of the task folder, answered as `/api/doc` answers it, from the task fixture's own rendering.
  var T3_DOC = { v: 1, doc: { path: "tasks/T3.md", kind: "task", title: T3.title, html: T3.html, headings: T3.headings,
    entries: T3.entries, plain_text: false, trimmed: false, problem: null } };
  // What `/api/docsearch` answers: the files that hold every word, where their first lines sit.
  var HITS = { v: 1, q: "drift rule", words: ["drift", "rule"], files: 2, lines: 5, hits: [
    { path: DRIFT, kind: "doc", title: "Drift, gaps and sun: the cleaning rules", n: 4,
      snips: [{ line: 12, text: "the drift rule", h: "md-2-drift" }] },
    { path: "tasks/T3.md", kind: "task", title: T3.title, n: 1, snips: [{ line: 30, text: "drift rule written", h: null }] }] };

  async function run() {
    await DOM.settle();
    DOM.routes[T3_URL] = T3_DOC;
    DOM.routes["/api/docsearch?q=" + encodeURIComponent("drift rule")] = HITS;

    // ------------------------------------------------ the tree
    var before = asked("/api/docs");
    el("tab-docs").click();
    await DOM.settle();
    check("the Docs tab mounts the reader and asks for the list of files once", asked("/api/docs") === before + 1 &&
      !!dv(".dv .dv-files .dv-filter") && !el("view-docs").hidden);
    var groups = dvAll(".dv-groups .dv-g").map(function (g) {
      return text(g.querySelector(".gl")) + "=" + text(g.querySelector("summary .c"));
    });
    check("one shelf holds the listed folders in the server's order, each with its count",
      groups.join("|") === "Tasks=8|Handoffs=3|Ideas=10|Reading=2|Docs=4" &&
      dvAll(".dv-groups .dv-shelf").map(text).join("|") === "Files", groups.join("|"));
    check("the first folder is open and the others shut", dvAll(".dv-groups .dv-g").map(function (g) {
      return g.hasAttribute("open") ? 1 : 0; }).join("") === "10000");
    var t1 = dv('.dv-f[data-path="tasks/T1.md"]');
    check("a task's row is its id with its title beside it", text(t1.querySelector(".dv-nm")) === "T1" &&
      text(t1.querySelector(".t")) === "Collect a year of hourly readings from the city's public sensor network" &&
      t1.querySelector(".dv-nm").classList.contains("k-task"));
    var typed = FIXTURES["tasks.json"].tasks.filter(function (t) { return !!t.type; });
    var rows = dvAll('.dv-groups .dv-f[data-path^="tasks/"]');
    check("the file list draws no task's type: a task's row is its id and its title, as in the rest of the rail",
      typed.length > 0 && rows.length >= typed.length && dvAll(".pill").length === 0 && !!dv(".dv-home") &&
      rows.every(function (a) { return a.children.map(function (c) { return c.getAttribute("class"); }).join(" ").replace(/\s+/g, " ") ===
        a.querySelector(".dv-nm").getAttribute("class") + (a.querySelector(".t") ? " t" : ""); }),
      rows.map(function (a) { return a.innerHTML; }).join(" | ").slice(0, 300));
    check("an idea's row is its slug in brackets in the idea colour, a hand-off's date a step quieter",
      text(dv('.dv-f[data-path="ideas/canopy-threshold.md"] .dv-nm')) === "[canopy-threshold]" &&
      dv('.dv-f[data-path="ideas/canopy-threshold.md"] .dv-nm').classList.contains("k-idea") &&
      text(dv('.dv-f[data-path="handoffs/2026-03-09-t3-drift-rules.md"] .dd')) === "2026-03-09-");
    check("a row links to its file by the view's own address",
      dv('.dv-f[data-path="docs/sensor-drift.md"]').getAttribute("href") === "#docs=docs/sensor-drift.md");
    // a group's body as its sub-headings with their counts and its rows, in order
    var body = function (i) {
      return dvAll(".dv-groups .dv-g")[i].querySelector(".dv-gb").children.map(function (n) {
        return n.classList.contains("dv-sub") ? "[" + text(n.querySelector(".w")) + " " + text(n.querySelector(".c")) + "]"
          : n.querySelector(".dv-f").getAttribute("data-path").split("/").pop().replace(/\.md$/, ""); }).join(" ");
    };
    check("the tasks sit under their priority, the newest id first, the retired last, each heading with its count",
      body(0) === "[p1 3] T3 T2 T1 [p2 3] T6 T5 T4 [p3 1] T7 [retired 1] T8", body(0));
    check("the ideas sit under their status in the kit's order, by name inside each",
      body(2) === "[raw 2] canopy-threshold heatwave-days-only [testing 2] irrigated-lawns-confound night-cooling-differs " +
      "[kept 2] block-size-normalisation sensor-height-bias [parked 2] citizen-sensors species-matters " +
      "[killed 1] satellite-as-truth [merged 1] paved-share-instead", body(2));
    check("the hand-offs sit under their month, the newest first",
      body(1) === "[2026-03 3] 2026-03-11-t1-sensor-download 2026-03-09-t3-drift-rules 2026-03-09-t2-canopy-map", body(1));
    check("a folder of plain files and the reading notes have no sub-heading",
      dvAll(".dv-groups .dv-g")[3].querySelectorAll(".dv-sub").length === 0 &&
      dvAll(".dv-groups .dv-g")[4].querySelectorAll(".dv-sub").length === 0);

    // ------------------------------------------------ the landing page
    check("the landing page carries the project's title and counts the files, with no week while no file is dated",
      text(dv(".dv-mast-t")) === "street-trees" && text(dv(".dv-mast-c")) === "27 files" &&
      dvAll(".dv-kick").map(text).indexOf("This week") < 0, text(dv(".dv-mast-c")));
    check("with nothing read yet it starts with the first folder's first five files, in the list's order",
      text(dv(".dv-hs-lead .dv-kick")) === "Start here" && dvAll(".dv-hs-lead .dv-hf").map(function (a) {
        return a.getAttribute("data-path"); }).join(" ") === "tasks/T3.md tasks/T2.md tasks/T1.md tasks/T6.md tasks/T5.md");
    check("nothing is pinned yet, and it says so", /nothing pinned yet/.test(text(dv(".dv-home"))));
    var index = dvAll(".dv-sidehome .dv-ix").map(function (a) { return text(a.querySelector("span")) + "=" + text(a.querySelector("b")); });
    check("the right rail lists the folders with their counts", index.join("|") === "Tasks=8|Handoffs=3|Ideas=10|Reading=2|Docs=4" &&
      /27/.test(text(dv(".dv-sidehome .dv-rail-h"))), index.join("|"));
    check("the ideas are counted by status in the kit's order",
      text(dv(".dv-sidehome .dv-substats")) === "2 raw2 testing2 kept2 parked1 killed1 merged", text(dv(".dv-sidehome .dv-substats")));
    check("getting around lists the keys that exist here", dvAll(".dv-sidehome .dv-keys dt").map(text).join("|") ===
      "/ /|Enter · Esc|[ ] F|click|#docs=…|B D T I");
    var addressKey = dvAll(".dv-sidehome .dv-keys dd")[4];
    check("the address's key says a reload or the back button returns to the place while the dashboard runs",
      text(addressKey) === "the address names the file and the section you are on, so a reload or the back button returns " +
      "to them while the dashboard runs", text(addressKey));

    // ------------------------------------------------ the filter and the search
    var box = dv(".dv-filter");
    box.value = "cleaning";
    DOM.fire(box, "input");
    check("the filter keeps the files whose name or title matches, and counts them",
      dvAll(".dv-groups .dv-f").map(function (a) { return a.getAttribute("data-path"); }).join(" ") === DRIFT &&
      text(dv(".dv-groups .dv-g summary .c")) === "1 / 4");
    box.value = "drift rule";
    DOM.fire(box, "input");
    DOM.advance(250);
    await DOM.settle();
    var hits = dvAll(".dv-hits .dv-hit");
    check("three letters or more also search the text: one line per file, opening where its first match sits",
      asked("/api/docsearch?q=drift%20rule") === 1 && hits.length === 2 &&
      hits[0].getAttribute("href") === "#docs=docs/sensor-drift.md&h=md-2-drift" && text(hits[0].querySelector(".n")) === "4" &&
      hits[1].getAttribute("href") === "#docs=tasks/T3.md" && text(dv(".dv-hits .dv-shelf .c")) === "2");
    check("an answer that does not say more files may match draws no note under the hits", dv(".dv-hits .dv-hits-more") === null);
    var MORE = "More files may hold these words than are listed here.";
    DOM.routes["/api/docsearch?q=" + encodeURIComponent("drift rules")] = Object.assign(clone(HITS), { files: 40, more: true });
    box.value = "drift rules";
    DOM.fire(box, "input");
    DOM.advance(250);
    await DOM.settle();
    check("an answer that says more files may match draws its one sentence under the hits",
      dvAll(".dv-hits .dv-hit").length === 2 && text(dv(".dv-hits .dv-hits-more")) === MORE &&
      dv(".dv-hits").lastChild === dv(".dv-hits .dv-hits-more"), text(dv(".dv-hits")));
    DOM.routes["/api/docsearch?q=" + encodeURIComponent("drift rulez")] = { v: 1, q: "drift rulez", words: ["drift rulez"],
      hits: [], files: 0, lines: 0, more: true };
    box.value = "drift rulez";
    DOM.fire(box, "input");
    DOM.advance(250);
    await DOM.settle();
    check("a search that stopped before it found a file says more may match, never that no file has the words",
      text(dv(".dv-hits .dv-hits-more")) === MORE && !/no file has/.test(text(dv(".dv-hits"))), text(dv(".dv-hits")));
    DOM.routes["/api/docsearch?q=" + encodeURIComponent("drift rulex")] = { v: 1, q: "drift rulex", words: ["drift rulex"],
      hits: [], files: 0, lines: 0, more: "yes" };
    box.value = "drift rulex";
    DOM.fire(box, "input");
    DOM.advance(250);
    await DOM.settle();
    check("only a true `more` draws the note", dv(".dv-hits .dv-hits-more") === null && /no file has all those words/.test(text(dv(".dv-hits"))));
    DOM.routes["/api/docsearch?q=" + encodeURIComponent("sensor drift")] = { refuse: "busy" };
    box.value = "sensor drift";
    DOM.fire(box, "input");
    DOM.advance(250);
    await DOM.settle();
    check("a search that failed says so with its code's sentence, never that no file has the words",
      text(dv(".dv-hits .dv-none")) === Kit.sentence("busy") && !/no file has/.test(text(dv(".dv-hits"))), text(dv(".dv-hits")));
    DOM.offline = true;
    box.value = "sensor drifts";
    DOM.fire(box, "input");
    DOM.advance(250);
    await DOM.settle();
    DOM.offline = false;
    check("so does a search the dashboard did not answer", text(dv(".dv-hits .dv-none")) === Kit.sentence("unreachable"));
    DOM.routes["/api/docsearch?q=" + encodeURIComponent("cleaning")] = { refuse: "bad-request" };
    box.value = "cleaning";
    DOM.fire(box, "input");
    DOM.advance(250);
    await DOM.settle();
    check("a query the server will not search leaves the box filtering names, and searching on",
      text(dv(".dv-hits")) === "" && dvAll(".dv-groups .dv-f").length > 0 &&
      box.getAttribute("placeholder") === "filter, or search the text  ( / )");
    box.value = "drift rule";
    DOM.fire(box, "input");
    DOM.advance(250);
    await DOM.settle();

    // ------------------------------------------------ one file
    await go("#docs=" + DRIFT);
    check("an address opens its file: one request, the bar with its name and path, its kind and its title",
      asked(DRIFT_URL) === 1 && text(dv(".dv-bar .dv-nm")) === "sensor-drift.md" && text(dv(".dv-path")) === DRIFT &&
      text(dv(".dv-chip.kind")) === "doc" && text(dv(".dv-title")) === "Drift, gaps and sun: the cleaning rules" &&
      text(dv(".dv-dates")) === "54 lines", text(dv(".dv-dates")));
    var doc = dv(".dv-prose .s-doc");
    check("the text is the server's, placed by the reader's one function",
      !!doc && doc.querySelectorAll("h2").length === 6 && DOM.html.indexOf(FIXTURES["doc.sensor-drift.json"].doc.html) >= 0);
    var toc = dvAll(".dv-side .dv-toc .dv-t");
    check("the rail lists the file's headings at their anchors, and counts them", toc.length === 6 &&
      toc[1].getAttribute("href") === "#docs=docs/sensor-drift.md&h=md-2-drift" && toc[1].getAttribute("data-id") === "md-2-drift" &&
      text(toc[1]) === "2. Drift" && text(dv(".dv-side .dv-rail-h .c")) === "6");
    check("the words searched for are marked in the text", dvAll(".dv-prose mark.dv-found").length > 0 &&
      dvAll(".dv-prose mark.dv-found").every(function (m) { return /^(drift|rule)$/i.test(text(m)); }));
    check("its row among the search's hits is lit", dvAll(".dv-hits .dv-f.on").map(function (a) { return a.getAttribute("data-path"); }).join(" ") === DRIFT);
    var target = doc.querySelector("#md-3-gaps");
    var scrolled = target.scrolled;
    await go("#docs=" + DRIFT + "&h=md-3-gaps");
    check("a heading in the address scrolls the open file there without asking again",
      target.scrolled === scrolled + 1 && asked(DRIFT_URL) === 1);
    await go("#docs=" + DRIFT + "&h=reader");
    check("an id the file's rail does not hold scrolls nowhere", asked(DRIFT_URL) === 1 && DOM.errors.length === 0);
    box.value = "";
    DOM.fire(box, "keydown", { key: "Escape" });

    var self = dv('.dv-prose h2#md-2-drift a.d-self');
    check("a heading's own link says what it is on hover", self.getAttribute("title") === "link to this section");
    location.href = "http://127.0.0.1:4800/";
    var copiedBefore = DOM.copied.length;
    var hl = DOM.fire(self, "click");
    check("a click on a heading's link copies the address of that section, and the address moves there",
      hl.defaultPrevented && DOM.copied.length === copiedBefore + 1 &&
      DOM.copied[DOM.copied.length - 1] === "http://127.0.0.1:4800/#docs=docs/sensor-drift.md&h=md-2-drift" &&
      location.hash === "#docs=docs/sensor-drift.md&h=md-2-drift" && asked(DRIFT_URL) === 1, DOM.copied.slice(-1)[0]);
    DOM.fire(self, "click", { metaKey: true });
    check("a ⌘-click on it copies nothing", DOM.copied.length === copiedBefore + 1);
    location.hash = "#docs=" + DRIFT;

    DOM.fire(dv(".dv-tools [data-dvpin]"), "click");
    check("the star pins the file, kept under the kit's prefix",
      JSON.parse(localStorage.getItem("demo.docs.pinned"))[0] === DRIFT && dv(".dv-tools [data-dvpin]").classList.contains("on") &&
      dv(".dv-tools [data-dvpin]").getAttribute("aria-pressed") === "true");
    check("reading it puts it first in what was read last", JSON.parse(localStorage.getItem("demo.docs.recent"))[0] === DRIFT);
    key("[");
    check("[ folds the file list away, and the choice is kept", dv(".dv").classList.contains("dv-no-files") &&
      JSON.parse(localStorage.getItem("demo.docs.rails")).files === false);
    key("[");

    // ------------------------------------------------ a task's file: its chips, its dates, its dated entries
    await go("#docs=tasks/T3.md");
    var chips = dvAll(".dv-head .dv-chip").map(text);
    check("a task's file shows its kind and priority as chips and its opening day",
      chips.join("|") === "task|review|p1" && /opened 2026-03-04/.test(text(dv(".dv-dates"))), chips.join("|"));
    var entries = dvAll(".dv-side .dv-toc .dv-t.date");
    check("its dated entries sit in the rail under their heading", entries.length === 4 &&
      text(entries[0].querySelector(".dd")) === "03-04" && entries[0].classList.contains("d1") &&
      dvAll(".dv-side .dv-toc .dv-t")[5].getAttribute("data-id") === "md-log");
    check("its file details stay in the text, where the sheet draws them as chips", !!dv(".dv-prose .s-doc table.d-front"));
    var cites = dvAll(".dv-cites .dv-cite");
    check("the ideas that name the task are listed as citing it",
      cites.length === 1 && cites[0].getAttribute("data-path") === "ideas/sensor-height-bias.md");

    // ------------------------------------------------ the kit's file addresses
    var link = dv('.dv-prose a.d-ref[href^="#/doc/"]');
    await go("#docs=" + DRIFT);
    link = dv('.dv-prose a.d-ref[href^="#/doc/"]');
    var clicked = DOM.fire(link, "click");
    check("a file link in the text moves the view's own address to that file",
      clicked.defaultPrevented && location.hash === "#docs=reading/2026-03-07-low-cost-sensor-bias.md");
    DOM.fire("window", "hashchange");
    await DOM.settle();
    check("a file the server does not answer for says so in the sheet",
      /found nothing/.test(text(dv(".dv-sheet .dv-empty"))));
    el("tab-board").click();
    openDocPath(DRIFT, "md-4-sun-on-the-mount");
    await DOM.settle();
    check("openDocPath from another tab switches to Docs and opens the file at its heading",
      !el("view-docs").hidden && location.hash === "#docs=docs/sensor-drift.md&h=md-4-sun-on-the-mount" &&
      text(dv(".dv-title")) === "Drift, gaps and sun: the cleaning rules");
    openDocPath("../outside.md");
    openDocPath("docs/<b>.md");
    check("a path of the wrong shape opens nothing", location.hash === "#docs=docs/sensor-drift.md&h=md-4-sun-on-the-mount");

    // ------------------------------------------------ every kind of name in a file's text
    var EK = "docs/every-kind.md";
    DOM.routes["/api/doc?path=" + encodeURIComponent(EK)] = EVERY_KIND;
    await go("#docs=" + EK);
    var ek = dv(".dv-prose .s-doc");
    var codeLinks = ek ? ek.querySelectorAll("a.d-ref").filter(function (a) {
      return a.childNodes.length === 1 && a.firstChild.tagName === "CODE"; }) : [];
    var drawn = codeLinks.map(function (a) { return text(a) + "=" + a.getAttribute("href"); });
    check("each code span that names something the project holds is a link around its code, in the text's order",
      drawn.join(" ") === ["T3=#/task/T3", "A7=#/ask/A7", "canopy-threshold=#/idea/canopy-threshold",
        "urban-heat-review=#/doc/reading/2026-03-03-urban-heat-review.md", "tasks/T3.md=#/doc/tasks/T3.md",
        "handoffs/2026-03-09-t2-canopy-map.md=#/doc/handoffs/2026-03-09-t2-canopy-map.md",
        "first-fit.md#the-result=#/doc/docs/first-fit.md#md-the-result", "3f9a1c2e=#board=3f9a1c2e",
        "3f9a1c2e-5b7d-4e8f-9a0b-1c2d3e4f5a6b=#board=3f9a1c2e"].join(" "), drawn.join(" "));
    var bare = ek ? ek.querySelectorAll("code").filter(function (c) {
      return c.parentNode.tagName !== "A" && c.parentNode.tagName !== "PRE"; }).map(text) : [];
    check("a code span that names nothing stays code: no link and no broken mark",
      bare.length === 17 && ["T77", "A77", "no-such-idea", "CLAUDE.md", "tasks/T77.md", "0f3a9c21", "9f8e7d6c",
        "javascript:alert(1)", "../tasks/T3.md", "T3\""].every(function (t) { return bare.indexOf(t) >= 0; }) &&
      ek.querySelectorAll(".d-broken").every(function (b) { return !b.querySelector("code"); }), bare.join(" | "));
    check("fenced code holds no link", !!ek.querySelector("pre code") && ek.querySelector("pre a") === null);
    check("every link of the text goes to one of the kit's addresses or a session's card, with no handler attribute",
      ek.querySelectorAll("a").every(function (a) {
        return /^(?:#\/|#board=[0-9a-z]{8}(?:[0-9a-z]{4})?$)/.test(a.getAttribute("href") || "") &&
          !Object.keys(a.attributes).some(function (name) { return /^on/i.test(name); }); }));
    // a name in a file's text stays where it is: a task's id pins its card, a session's id is copied, a question's
    // id is only its name, and an idea's opens its file
    LANDED.length = 0;
    var tip = el("tip"), stay = location.hash;
    var onTask = DOM.fire(codeLinks[0], "click");
    check("a task's id in a file's text pins the task's card where it is, and the view stays on the file",
      onTask.defaultPrevented && tip.classList.contains("on") && text(tip.querySelector(".h")).indexOf("T3") === 0 &&
      LANDED.length === 0 && location.hash === stay && !el("view-docs").hidden, text(tip) + " | " + LANDED.join(", "));
    DOM.fire(dv(".dv-title"), "click");
    check("a click anywhere else takes the card away", !tip.classList.contains("on"));
    var onAsk = DOM.fire(codeLinks[1], "click");
    check("a question's id in a file's text is only its name: a click opens nothing and the view stays",
      onAsk.defaultPrevented && LANDED.length === 0 && !tip.classList.contains("on") && location.hash === stay);
    var copiedAt = DOM.copied.length;
    var card = DOM.fire(codeLinks[7], "click");
    await DOM.settle();
    check("a session's id in a file's text is copied, as a session's id is anywhere on the dashboard",
      card.defaultPrevented && DOM.copied.length === copiedAt + 1 && DOM.copied[copiedAt] === "3f9a1c2e" &&
      el("toast").textContent === "copied · 3f9a1c2e" && LANDED.length === 0 && location.hash === stay);
    var full = DOM.fire(codeLinks[8], "click");
    await DOM.settle();
    check("a full session id copies the same short id", full.defaultPrevented && DOM.copied[DOM.copied.length - 1] === "3f9a1c2e");
    var before = DOM.copied.length;
    var meta = [codeLinks[0], codeLinks[1], codeLinks[2], codeLinks[7]].map(function (a) { return DOM.fire(a, "click", { metaKey: true }); });
    await DOM.settle();
    check("a ⌘-click on a task's, a question's, an idea's or a session's name is left to the browser",
      meta.every(function (e) { return !e.defaultPrevented; }) && DOM.copied.length === before &&
      !tip.classList.contains("on") && LANDED.length === 0 && location.hash === stay);
    codeLinks[7].setAttribute("href", "#board=../3f9a1c2e");
    var odd = DOM.fire(codeLinks[7], "click");
    await DOM.settle();
    check("a session address of another shape copies nothing", !odd.defaultPrevented && DOM.copied.length === before);
    el("home-aside").innerHTML = '<a href="#board=3f9a1c2e">x</a><a href="#/task/T3">y</a>';
    DOM.fire(el("home-aside").firstChild, "click");
    DOM.fire(el("home-aside").lastChild, "click");
    await DOM.settle();
    check("outside a file's text these addresses open their thing as before",
      DOM.copied.length === before && LANDED.join(", ") === "task T3", LANDED.join(", "));
    LANDED.length = 0;
    var onIdea = DOM.fire(codeLinks[2], "click");
    await DOM.settle();
    check("an idea's name in a file's text opens the idea's file in the Docs view, as a file's link does",
      onIdea.defaultPrevented && LANDED.length === 0 && location.hash === "#docs=ideas/canopy-threshold.md" &&
      !el("view-docs").hidden && el("reader").hidden, location.hash + " | " + LANDED.join(", "));
    await go("#docs=" + EK);
    ek = dv(".dv-prose .s-doc");
    codeLinks = ek.querySelectorAll("a.d-ref").filter(function (a) {
      return a.childNodes.length === 1 && a.firstChild.tagName === "CODE"; });
    var fileLink = DOM.fire(codeLinks[4], "click");
    check("a path's link opens the file in the Docs view", fileLink.defaultPrevented && location.hash === "#docs=tasks/T3.md");
    await go("#docs=" + DRIFT);

    // ------------------------------------------------ a file read over the dashboard
    el("tab-board").click();
    el("home-aside").innerHTML = '<a href="#docs=docs/sensor-drift.md">sensor-drift.md</a>';
    var outer = DOM.fire(el("home-aside").firstChild, "click");
    await DOM.settle();
    check("a #docs= link on another tab opens the file in the panel over the dashboard and leaves the tab",
      outer.defaultPrevented && !el("reader").hidden && el("view-docs").hidden && text(el("reader-who")) === DRIFT &&
      !!el("reader-body").querySelector(".dv-prose .s-doc h2") &&
      el("reader-when").querySelector("a").getAttribute("href") === "#docs=docs/sensor-drift.md");
    var inner = el("reader-body").querySelector('a.d-ref[href^="#/doc/"]');
    DOM.fire(inner, "click");
    await DOM.settle();
    check("a file link inside the panel opens that file in the same panel",
      !el("reader").hidden && text(el("reader-who")) === "reading/2026-03-07-low-cost-sensor-bias.md" &&
      /found nothing/.test(text(el("reader-body").querySelector(".err"))));
    key("Escape");
    check("Esc closes the panel", el("reader").hidden);

    // ------------------------------------------------ what the answers can say about a file
    el("tab-docs").click();
    await DOM.settle();
    var big = clone(FIXTURES["doc.sensor-drift.json"]);
    big.doc.path = "docs/big.md";
    big.doc.html = "";
    big.doc.headings = [];
    big.doc.problem = "too-large";
    DOM.routes["/api/doc?path=" + encodeURIComponent("docs/big.md")] = big;
    await go("#docs=docs/big.md");
    check("a file too large to show says so, and draws no text", text(dv(".dv-sheet .dv-empty")).indexOf("too large") >= 0 &&
      !dv(".dv-prose"));
    var plain = clone(FIXTURES["doc.sensor-drift.json"]);
    plain.doc.path = "docs/plain.md";
    plain.doc.plain_text = true;
    DOM.routes["/api/doc?path=" + encodeURIComponent("docs/plain.md")] = plain;
    await go("#docs=docs/plain.md");
    check("a file the reader shows as plain text says so above it", /plain text/.test(text(dv(".dv-err"))) && !!dv(".dv-prose .s-doc"));

    // ------------------------------------------------ the landing page after reading
    DOM.fire(dv(".dv-tools [data-dvhome]"), "click");
    check("closing a file returns to the landing page, which leads with the listed file read last and shows the pinned one",
      text(dv(".dv-hs-lead .dv-kick")) === "Continue reading" && dv(".dv-lead").getAttribute("data-path") === DRIFT &&
      dvAll(".dv-pins .dv-hf").map(function (a) { return a.getAttribute("data-path"); }).join(" ") === DRIFT &&
      location.hash === "#docs=");

    // ------------------------------------------------ the week's changes, once the list carries them
    var dated = clone(FIXTURES["docs.json"]);
    var now = Date.now();
    dated.folders.forEach(function (f) { f.files.forEach(function (x) { x.changed = new Date(now - 30 * 86400e3).toISOString(); }); });
    dated.folders[4].files[2].changed = new Date(now - 2 * 3600e3).toISOString();
    dated.folders[0].files[2].changed = new Date(now - 3 * 86400e3).toISOString();
    DOM.routes["/api/docs"] = dated;
    await DocView.refresh();
    await DOM.settle();
    var cols = dvAll(".dv-week .dv-wk").map(function (c) { return text(c.querySelector(".dv-wk-h a")) + "=" + text(c.querySelector(".dv-wk-h .c")); });
    check("dated files give the head its count of the week's changes and a column per folder that changed",
      text(dv(".dv-mast-c")) === "27 files · 2 changed this week" && cols.join("|") === "Tasks=1|Docs=1" &&
      text(dv(".dv-week .dv-hf .w")) === "3d ago" && dvAll(".dv-kick").map(text).indexOf("This week2") >= 0, cols.join("|"));
    var driftChanged = dated.folders[4].files[2].changed;
    await go("#docs=" + DRIFT);
    check("a file's head says the day it was last edited, from the list, before its lines",
      text(dv(".dv-dates")) === "edited " + ymd(driftChanged) + "54 lines" &&
      dvAll(".dv-dates span").map(text).join("|") === "edited " + ymd(driftChanged) + "|54 lines", text(dv(".dv-dates")));
    DOM.fire(dv(".dv-tools [data-dvhome]"), "click");
    DOM.routes["/api/docs"] = FIXTURES["docs.json"];
    await DocView.refresh();

    // ------------------------------------------------ a folder's README, and a hand-off with no date
    var withAbout = clone(FIXTURES["docs.json"]);
    withAbout.folders[0].files.push({ path: "tasks/README.md", label: "How the tasks are kept", kind: "doc", dim: false, changed: null });
    withAbout.folders[1].files.splice(1, 0, { path: "handoffs/notes.md", label: "Notes", kind: "doc", dim: false, changed: null });
    withAbout.folders[4].files.splice(0, 0, { path: "docs/methods/README.md", label: "About the methods", kind: "doc", dim: false, changed: null });
    DOM.routes["/api/docs"] = withAbout;
    await DocView.refresh();
    check("a folder's README sits last, under about, by its path",
      body(0) === "[p1 3] T3 T2 T1 [p2 3] T6 T5 T4 [p3 1] T7 [retired 1] T8 [about 1] README" &&
      text(dv('.dv-f[data-path="tasks/README.md"] .dv-nm')) === "tasks/README.md" &&
      body(4) === "canopy-by-block first-fit sensor-drift sensor-inventory [about 1] README", body(0) + " / " + body(4));
    check("a hand-off with no date sits after the months, under undated",
      body(1) === "[2026-03 3] 2026-03-11-t1-sensor-download 2026-03-09-t3-drift-rules 2026-03-09-t2-canopy-map [undated 1] notes", body(1));
    var one = clone(FIXTURES["doc.sensor-drift.json"]);
    one.doc.path = "tasks/README.md";
    one.doc.lines = 1;
    DOM.routes["/api/doc?path=" + encodeURIComponent("tasks/README.md")] = one;
    await go("#docs=tasks/README.md");
    check("one line is said as one", text(dv(".dv-dates")) === "1 line", text(dv(".dv-dates")));
    var none = clone(one);
    none.doc.path = "tasks/none.md";
    delete none.doc.lines;
    DOM.routes["/api/doc?path=" + encodeURIComponent("tasks/none.md")] = none;
    await go("#docs=tasks/none.md");
    check("an answer with no line count draws no count", text(dv(".dv-dates")) === "" && !/NaN|undefined/.test(dv(".dv-head").innerHTML));
    DOM.fire(dv(".dv-tools [data-dvhome]"), "click");
    DOM.routes["/api/docs"] = FIXTURES["docs.json"];
    await DocView.refresh();

    // ------------------------------------------------ names the dashboard will not link, and what a folder's answer says
    var odd = clone(FIXTURES["docs.json"]);
    var docsDir = odd.folders[4];
    docsDir.files.push({ path: "docs/<img src=x onerror=1>.md", label: "x", kind: "doc", dim: false, changed: null });
    docsDir.files.push({ path: "docs/zqx\"dq.md", label: "x", kind: "doc", dim: false, changed: null });
    docsDir.files.push({ path: "docs/tab\there.md", label: "x", kind: "doc", dim: false, changed: null });
    docsDir.files.push({ path: "docs/\u202edm.exe.md", label: "\u202eflipped", kind: "doc", dim: false, changed: null });
    docsDir.left_out = 3;
    odd.folders[3].problem = "too-many";
    DOM.routes["/api/docs"] = odd;
    await DocView.refresh();
    var g = dvAll(".dv-groups .dv-g")[4];
    var unl = g.querySelectorAll(".dv-unl");
    check("a file whose name the dashboard will not link is listed as plain text, with a note, and counted",
      unl.map(function (u) { return text(u.querySelector(".dv-nm")); }).join("|") === "<img src=x onerror=1>.md|zqx\"dq.md|tab\ufffdhere.md" &&
      unl.every(function (u) { return u.querySelector("a") === null && !u.hasAttribute("data-path") &&
        /cannot be opened here/.test(text(u.querySelector(".t"))); }) && text(g.querySelector("summary .c")) === "8",
      unl.map(text).join("|") + " " + text(g.querySelector("summary .c")));
    var flipped = dv('.dv-f[data-path="docs/\u202edm.exe.md"]');
    check("a name's marks that reorder text are dropped where the name is drawn",
      !!flipped && text(flipped.querySelector(".dv-nm")) === "dm.exe.md" && flipped.getAttribute("title").indexOf("flipped") === 0);
    check("a folder's files left out and its problem are said in its group, as a note",
      text(g.querySelector(".dv-gnote")) === "3 more files are in this folder and not listed: the dashboard lists so many files and no more" &&
      text(dvAll(".dv-groups .dv-g")[3].querySelector(".dv-gnote")) === "this folder holds too many files to read them all");
    box = dv(".dv-filter");
    box.value = "onerror";
    DOM.fire(box, "input");
    check("the filter finds such a file by its name", dvAll(".dv-groups .dv-unl").length === 1);
    box.value = "";
    DOM.fire(box, "keydown", { key: "Escape" });
    DOM.routes["/api/docs"] = FIXTURES["docs.json"];
    await DocView.refresh();

    // ------------------------------------------------ a dashboard that cannot search the text
    delete DOM.routes["/api/docsearch?q=" + encodeURIComponent("drift rule")];
    box = dv(".dv-filter");
    box.value = "sensor";
    DOM.fire(box, "input");
    DOM.advance(250);
    await DOM.settle();
    check("when the address is unknown the box filters names only, says so, and shows no error",
      asked("/api/docsearch?q=sensor") === 1 && box.getAttribute("placeholder") === "filter by name  ( / )" &&
      text(dv(".dv-hits")) === "" && dvAll(".dv-groups .dv-f").length > 0 && DOM.errors.length === 0);
    box.value = "drift";
    DOM.fire(box, "input");
    DOM.advance(250);
    await DOM.settle();
    check("and it does not ask again", asked("/api/docsearch?q=drift") === 0);
    box.value = "";
    DOM.fire(box, "keydown", { key: "Escape" });
    DOM.fire(dv("[data-dvhome]"), "click");
    check("its keys then say the filter reads names", /by name and title/.test(text(dv(".dv-sidehome .dv-keys dd"))));

    // ------------------------------------------------ the landing page's title is the header's word
    var named = clone(FIXTURES["state.json"]);
    named.project.mark = "Heat <b>map</b>";
    DOM.routes["/api/state"] = named;
    await refresh(true);
    await DOM.settle();
    DOM.fire(dv("[data-dvhome]"), "click");
    check("the landing page's title is the project's header word, not the folder's name",
      text(dv(".dv-mast-t")) === "Heat <b>map</b>" && dv(".dv-mast-t b") === null, text(dv(".dv-mast-t")));
    named.project.mark = "  ";
    await refresh(true);
    await DOM.settle();
    DOM.fire(dv("[data-dvhome]"), "click");
    check("with no header word it is the folder's name", text(dv(".dv-mast-t")) === "street-trees", text(dv(".dv-mast-t")));
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    await refresh(true);
    await DOM.settle();

    // ------------------------------------------------ the hostile draw
    var keepPaths = function (path) { return /(^|\.)path$/.test(path) || /\.html$/.test(path); };
    DOM.routes["/api/state"] = HOSTILE.answer(FIXTURES["state.json"]);
    DOM.routes["/api/tasks"] = HOSTILE.answer(FIXTURES["tasks.json"], keepPaths);
    DOM.routes["/api/ideas"] = HOSTILE.answer(FIXTURES["ideas.json"], keepPaths);
    DOM.routes["/api/docs"] = HOSTILE.answer(FIXTURES["docs.json"], keepPaths);
    DOM.routes[DRIFT_URL] = HOSTILE.answer(FIXTURES["doc.sensor-drift.json"], keepPaths);
    localStorage.setItem("demo.docs.recent", JSON.stringify([DRIFT]));
    await refresh(true);
    await DOM.settle();
    var home = el("docview").innerHTML;
    var homeBad = HOSTILE.check(home);
    check("the tree and the landing page drawn from hostile answers keep their text out of the markup",
      homeBad.length === 0 && HOSTILE.shown(home) > 0 && dvAll(".dv-groups .dv-g .dv-f").length === 27, homeBad.join("; ") + " " + dvAll(".dv-groups .dv-g .dv-f").length);
    await go("#docs=" + DRIFT);
    var sheet = el("docview").innerHTML;
    var sheetBad = HOSTILE.check(sheet);
    check("a file drawn from a hostile answer keeps its text out of the markup, and its rail holds no hostile anchor",
      sheetBad.length === 0 && HOSTILE.shown(sheet) > 0 && dvAll(".dv-side .dv-toc .dv-t").length === 0, sheetBad.join("; "));
    var hostileHits = HOSTILE.answer(HITS, keepPaths);
    hostileHits.words = ["drift"];
    var adapted = docsAdaptHits(hostileHits);
    check("hostile search hits keep only checked anchors and plain text",
      adapted.hits.length === 2 && adapted.hits[0].snips[0].h === null && adapted.files === 2);
    el("tab-board").click();
    el("home-aside").innerHTML = '<a href="#docs=docs/sensor-drift.md">x</a>';
    DOM.fire(el("home-aside").firstChild, "click");
    await DOM.settle();
    var panel = el("reader").innerHTML;
    var panelBad = HOSTILE.check(panel);
    check("the panel drawn from a hostile answer keeps its text out of the markup", panelBad.length === 0, panelBad.join("; "));
    key("Escape");
    var odd = docsAdaptList({ folders: [{ dir: "x", files: [{ path: "/abs.md" }, { path: "a/../b.md" }, { path: "a/\"b\".md" },
      { path: "x/ok.txt" }, { path: "x/ok.md", kind: "constructor" }] }] }, {});
    check("a path of the wrong shape is left out of the list, and an unknown kind reads as a plain file",
      odd.groups[0].entries.length === 1 && odd.groups[0].entries[0].ent === "doc");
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
