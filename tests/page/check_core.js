// world: kit.js core.js start.js
// The foundation's checks: the kit's glue and the shared part, drawn from the fixtures in a stand-in document.
var PAGE_DONE = (function () {
  "use strict";

  var say = typeof print === "function" ? print : function () {};
  var results = [];

  function check(name, ok, detail) {
    results.push({ name: name, ok: !!ok });
    say((ok ? "pass  " : "FAIL  ") + name + (ok || detail === undefined ? "" : "  (" + detail + ")"));
  }

  function el(id) { return document.getElementById(id); }
  function key(name) { return DOM.fire("document", "keydown", { key: name }); }
  function asked(path) { return DOM.requests.filter(function (r) { return r.url === path; }).length; }

  async function run() {
    var seen = [];
    Kit.adapt(function (s, raw) { seen.push(Object.keys(s).slice().sort().join(",")); s.later = !!s.repo; });
    await DOM.settle();

    // ------------------------------------------------ the first load
    var first = DOM.requests.slice(0, 3);
    check("the first load asks the three answers, each signed with the stored token under the stored header's name",
      first.map(function (r) { return r.url; }).join(" ") === "/api/state /api/tasks /api/ideas" &&
      first.every(function (r) { return r.method === "GET" && r.headers["X-Demo-Token"] === "token-of-the-checks"; }));
    check("the three answers are kept as they came",
      JSON.stringify(Kit.raw.state) === JSON.stringify(FIXTURES["state.json"]) &&
      JSON.stringify(Kit.raw.tasks) === JSON.stringify(FIXTURES["tasks.json"]) &&
      JSON.stringify(Kit.raw.ideas) === JSON.stringify(FIXTURES["ideas.json"]));
    await refresh(true);
    check("the adapters run in the order they registered, each on the state the one before left",
      seen.length >= 1 && Kit.state.later === true && seen.every(function (k) { return /foot/.test(k) && /repo/.test(k); }),
      seen.join("|"));
    check("the state before any adapter holds the time of the load, the project's title and the store",
      JSON.stringify(Object.keys(Kit.state).filter(function (k) { return ["generated", "title", "store"].indexOf(k) >= 0; })) ===
      JSON.stringify(["generated", "title", "store"]) && Kit.state.title === "street-trees" && Kit.state.store.state === "on");
    var given = FIXTURES["state.json"].project.mark || "";
    check("the project's title is the mark's hover, and the tab is named by the word and the dashboard, or by the dashboard alone",
      document.title === (given ? given + " · Dashboard" : "Dashboard") && el("mark").getAttribute("title") === "street-trees");
    var served = DOM.parse(PAGE_HTML.slice(PAGE_HTML.indexOf("<body>") + 6), false);
    var place = DOM.find(served[0] && served[0].parentNode ? served[0].parentNode : { childNodes: served }, function (n) {
      return n.getAttribute("id") === "mark-word"; })[0];
    check("the header's place for the word is empty until an answer gives a word, and holds no picture",
      !!place && place.childNodes.length === 0 && el("mark").querySelector("svg") === null);
    var marked = JSON.parse(JSON.stringify(FIXTURES["state.json"]));
    marked.project.mark = "  Street\n trees\u0007  ";
    DOM.routes["/api/state"] = marked;
    await refresh(true);
    check("the answer's word is set in the header as one line, the title is its hover, and the tab is named by it",
      el("mark-word").textContent === "Street trees" && el("mark").getAttribute("title") === "street-trees" &&
      document.title === "Street trees · Dashboard");
    marked.project.mark = "\uFF33treet\u200B \u2028trees\uE000\u202E";
    await refresh(true);
    check("the word is read in its compatible form, with no format, separator or private-use character",
      el("mark-word").textContent === "Street trees" && document.title === "Street trees · Dashboard",
      JSON.stringify(el("mark-word").textContent));
    marked.project.mark = "\u200B\u202E\u2028";
    await refresh(true);
    check("a word that cleans to nothing leaves the header's place empty and the tab named Dashboard",
      el("mark-word").textContent === "" && document.title === "Dashboard");
    // one face: the word is one run of text, whatever its breaks
    var whole = [];
    var words = ["street-trees", "street_trees and more", "Street trees", "streettrees", "-trees", "a-b c"];
    for (var wi = 0; wi < words.length; wi++) {
      marked.project.mark = words[wi];
      await refresh(true);
      var w = el("mark-word");
      whole.push(w.childNodes.length === 1 && w.firstChild.nodeType === 3 && w.textContent === words[wi] ? "ok" : w.outerHTML);
    }
    check("the word is set whole as one run of text, in one face, whatever its hyphens, spaces or underscores",
      whole.join("|") === words.map(function () { return "ok"; }).join("|") && el("mark-word").querySelectorAll("*").length === 0,
      whole.join("|"));
    marked.project.mark = "street-trees";
    await refresh(true);
    var setOnce = el("mark-word").firstChild;
    await refresh(true);
    check("the same word is not set again on a refresh", el("mark-word").firstChild === setOnce);
    marked.project.mark = HOSTILE.text(77) + "a long tail that runs on past forty characters";
    await refresh(true);
    check("a hostile word is text in the header, cut to forty characters, with no element at all",
      el("mark-word").children.length === 0 && el("mark-word").textContent.length === 40 &&
      el("mark-word").textContent.indexOf(HOSTILE.MARK) === 0 && document.title === el("mark-word").textContent + " · Dashboard" &&
      HOSTILE.check(el("mark").outerHTML).length === 0);

    // ------------------------------------------------ the accent, by the project's name for it
    var root = document.documentElement, accentSeen = [];
    Kit.adapt(function () { accentSeen.push(root.getAttribute("data-accent")); });
    var tinted = JSON.parse(JSON.stringify(FIXTURES["state.json"]));
    DOM.routes["/api/state"] = tinted;
    var accented = [];
    var names = ["teal", "carmine", "pink", "", null, "indigo", "<b>x</b>", "TEAL", "vermillion"];
    for (var ai = 0; ai < names.length; ai++) {
      if (names[ai] === null) delete tinted.project.accent; else tinted.project.accent = names[ai];
      await refresh(true);
      accented.push(root.getAttribute("data-accent"));
    }
    check("each load sets the project's accent on the page's root; a missing or unknown name leaves the attribute off, so the default shows",
      JSON.stringify(accented) === JSON.stringify(["teal", "carmine", null, null, null, "indigo", null, null, "vermillion"]),
      JSON.stringify(accented));
    check("the accent is in place before the views draw", accentSeen[accentSeen.length - 1] === "vermillion");
    check("the page knows the six accents in their order, carmine first",
      Kit.accents.join(" ") === "carmine vermillion ochre green teal indigo");
    delete tinted.project.accent;
    await refresh(true);
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    await refresh(true);

    // ------------------------------------------------ the footer and the clock
    var foot = el("foot-in");
    var cells = foot.querySelectorAll(".fc").map(function (c) {
      return c.querySelector(".fk").textContent + "=" + c.querySelector(".fv").textContent;
    });
    check("the footer names the project and counts its pieces, the sessions, the questions, the open tasks and the ideas, and ends with the kit's version",
      cells.join("|") === "street-trees=6 pieces on|sessions=5 · 2 need you|questions=6 · 2 blocking|tasks=7 open · 3 p1|ideas=10 · 2 testing|kit=v" + FIXTURES["state.json"].kit.version,
      cells.join("|"));
    check("the footer draws no cell of this machine's choices", foot.querySelectorAll(".fc").every(function (c) {
      return ["address", "sign-in", "session detail", "choices"].indexOf(c.querySelector(".fk").textContent) < 0; }) &&
      typeof choicesCell === "undefined" && typeof CHOICE_WHY === "undefined");
    check("while the records are on the footer has no records cell", foot.querySelectorAll(".fc").every(function (c) {
      return c.querySelector(".fk").textContent !== "records"; }));
    check("the clock shows the load's time and the light is off", /\d\d:\d\d/.test(el("gen-clock").textContent) &&
      el("lamp").className === "lamp");
    check("an open store says nothing", !el("store-note").classList.contains("on") && el("store-note").textContent === "");

    // ------------------------------------------------ the tabs, their keys and their addresses
    check("each tab shows its key", document.querySelectorAll(".tab .key").map(function (k) { return k.textContent; }).join("") === "BDTI");
    check("the tabs, their views and the addresses that name them follow one order: Board, Docs, Tasks, Ideas, then the settings",
      document.querySelectorAll(".tab").map(function (t) { return t.id; }).join(" ") === "tab-board tab-docs tab-tasks tab-ideas tab-settings" &&
      Object.keys(VIEWS).join(" ") === "tab-board tab-docs tab-tasks tab-ideas tab-settings" &&
      Object.keys(KIT_TABS).join(" ") === " docs tasks ideas settings");
    el("tab-tasks").click();
    check("a tab opens its view alone and puts its name in the address",
      !el("view-tasks").hidden && el("view-board").hidden && el("view-docs").hidden && el("view-ideas").hidden &&
      el("tab-tasks").getAttribute("aria-selected") === "true" && location.hash === "#tasks");
    key("i");
    check("a tab's key opens it", !el("view-ideas").hidden && location.hash === "#ideas");
    el("lk-in").focus();
    key("b");
    check("a key typed in a field opens no tab", !el("view-ideas").hidden);
    el("lk-in").blur();
    key("b");

    // ------------------------------------------------ the kit's addresses
    var opened = [];
    openTask = function (id) { opened.push("task " + id); };
    openAsk = function (id) { opened.push("ask " + id); };
    openIdea = function (slug) { opened.push("idea " + slug); };
    openDocPath = function (path, anchor) { opened.push("doc " + path + " " + anchor); };
    var routed = ["#/task/T3", "#/ask/A7", "#/idea/sensor-height-bias", "#/doc/docs/a%20b.md#md-x", "#/doc/docs/c.md",
      "#/task/T3x", "#/elsewhere"].map(kitRoute);
    check("each kit address opens its thing through the function of its kind",
      opened.join("|") === "task T3|ask A7|idea sensor-height-bias|doc docs/a b.md md-x|doc docs/c.md null" &&
      routed.join(",") === "true,true,true,true,true,false,false", opened.join("|"));
    el("home-aside").innerHTML = '<a href="#/idea/canopy-threshold">x</a><a href="#tasks">y</a>';
    var links = el("home-aside").querySelectorAll("a");
    var plain = DOM.fire(links[0], "click");
    var modified = DOM.fire(links[0], "click", { metaKey: true });
    var other = DOM.fire(links[1], "click");
    check("a plain click on a kit address opens it in place; a modified click and another address are left alone",
      plain.defaultPrevented && opened[opened.length - 1] === "idea canopy-threshold" && !modified.defaultPrevented &&
      !other.defaultPrevented && opened.length === 6);
    kitRoute("#/tasks");
    check("a kit address of a view opens its tab", !el("view-tasks").hidden);
    el("tab-board").click();

    // ------------------------------------------------ the theme and the folds, kept under the kit's prefix
    var before = document.documentElement.dataset.theme;
    el("theme").click();
    check("the switch flips the theme and keeps it under the kit's prefix",
      before === "light" && document.documentElement.dataset.theme === "dark" &&
      el("theme").getAttribute("aria-checked") === "true" && localStorage.getItem("demo.board.theme") === "dark");
    el("theme").click();
    var ph = document.querySelector("#p-asks>.ph");
    ph.click();
    check("a click on a panel's head shuts it and the choice is kept under the kit's prefix",
      el("p-asks").classList.contains("shut") && JSON.parse(localStorage.getItem("demo.board.fold")).asks === true &&
      ph.getAttribute("aria-expanded") === "false");
    DOM.fire(document.querySelector("#p-asks .foldall"), "click");
    check("a click on a control in the head is the control's", el("p-asks").classList.contains("shut"));
    ph.click();

    // ------------------------------------------------ the tooltip, the toast and copy
    render(Object.assign({}, Kit.state, { ledger: { tasks: { rows: [{ id: "T3", text: "Fit the cooling curve", flag: "open",
      section: "p1", plain: "First paragraph about T5.\n\nSecond." }] } } }));
    el("home-aside").innerHTML = tokT("T3") + " " + tokT("T9");
    var ids = el("home-aside").querySelectorAll(".tok.tid");
    check("a task id carries its title, or says there is no such task",
      ids[0].getAttribute("title") === "Fit the cooling curve" && ids[1].getAttribute("title") === "no task by this id");
    DOM.fire(ids[0], "click");
    var tip = el("tip");
    check("a click on a task id pins its card: the title, the plain words, a task id inside them as a token",
      tip.classList.contains("on") && tip.querySelector(".tt").textContent === "Fit the cooling curve" &&
      tip.querySelectorAll(".pw p").length === 2 && tip.querySelector(".pw .tok.tid").dataset.id === "T5");
    key("Escape");
    check("Esc puts the card away", !tip.classList.contains("on"));
    el("home-aside").innerHTML = '<span data-copy="3f9a1c2e">3f9a1c2e</span>';
    DOM.fire(el("home-aside").firstChild, "click");
    await Promise.all(DOM.pendingHandlers.splice(0));
    check("a click on a copyable value puts it on the clipboard and says so",
      DOM.copied[DOM.copied.length - 1] === "3f9a1c2e" && el("toast").classList.contains("on") &&
      el("toast").textContent === "copied · 3f9a1c2e");
    DOM.advance(1400);
    check("the toast goes after a moment", !el("toast").classList.contains("on"));

    // ------------------------------------------------ the refresh loop
    var n = asked("/api/state");
    DOM.advance(5000);
    await DOM.settle();
    check("the dashboard asks again every five seconds", asked("/api/state") === n + 1 && asked("/api/ideas") === n + 1);
    var box = document.createElement("input");
    el("asks-rows").appendChild(box);
    box.value = "half an answer";
    box.setAttribute("type", "checkbox");
    DOM.advance(5000);
    await DOM.settle();
    check("a box that does not hold the person's words never stops the timer, whatever its value",
      asked("/api/state") === n + 2, asked("/api/state") + " " + n);
    box.focus();
    DOM.advance(5000);
    await DOM.settle();
    check("nor does one that holds the focus", asked("/api/state") === n + 3);
    box.className = "ansin";
    box.value = "";
    DOM.advance(5000);
    await DOM.settle();
    check("an empty answer box that holds the focus does not stop the timer", asked("/api/state") === n + 4);
    box.value = "half an answer"; DOM.fire(box, "input");
    DOM.advance(5000);
    await DOM.settle();
    check("nor does one that holds words: only its own container waits for it", asked("/api/state") === n + 5);
    await refresh(true);
    check("a press of the refresh button refreshes", asked("/api/state") === n + 6);
    box.blur();
    box.remove();
    DOM.offline = true;
    await refresh(true);
    check("an unreachable server marks the dashboard as down and says so",
      document.body.classList.contains("is-down") && el("down").textContent === Kit.sentence("unreachable"));
    DOM.offline = false;
    await refresh(true);
    check("the next answer clears it", !document.body.classList.contains("is-down"));
    var paused = JSON.parse(JSON.stringify(FIXTURES["state.json"]));
    paused.store = { state: "paused", reason: null, skipped_lines: 2 };
    DOM.routes["/api/state"] = paused;
    await refresh(true);
    check("a paused store and skipped lines are said in the note under the header",
      el("store-note").classList.contains("on") && /paused/.test(el("store-note").textContent) &&
      /^.*2 lines of the records could not be read/.test(el("store-note").textContent.split(". ").slice(-1)[0]) &&
      document.querySelector("#foot-in .fv .warn").textContent === "paused");
    var cellOf = function () { return document.querySelectorAll("#foot-in .fc").filter(function (c) {
      return c.querySelector(".fk").textContent === "records"; })[0]; };
    check("paused records are one amber cell, `records paused`, whose hover says what to do with the tool's handle",
      cellOf().classList.contains("warn") && cellOf().textContent === "recordspaused" &&
      cellOf().getAttribute("title") === "git lists a record file, so nothing is saved until that is mended: run `demo doctor`");
    paused.store = { state: "off", reason: null, skipped_lines: 0 };
    await refresh(true);
    check("records that are off are one amber cell, `records off`, whose hover says to turn the kit on",
      cellOf().classList.contains("warn") && cellOf().textContent === "recordsoff" &&
      cellOf().getAttribute("title") === "the kit is not turned on in this folder: run `demo init` here");
    DOM.routes["/api/state"] = FIXTURES["state.json"];

    // ------------------------------------------------ the kit's version, last in the footer
    var REPO = "https://github.com/example/the-kit";
    var kitState = function (kit) {
      var st = JSON.parse(JSON.stringify(FIXTURES["state.json"]));
      st.kit = Object.assign({ version: "0.1.0", released: "2026-03-01", project_version: "0.1.0", behind: false, ahead: false,
        old: false, age_days: 11, sentences: [], release_url: REPO + "/releases/tag/v0.1.0", releases_url: REPO + "/releases" }, kit);
      return st;
    };
    var kitOf = function () { var c = document.querySelectorAll("#foot-in .fc"); return c[c.length - 1]; };
    var asked0 = DOM.requests.length;
    DOM.routes["/api/state"] = kitState({});
    await refresh(true);
    check("the last cell is the kit's installed version, and says only that when nothing is to be said",
      kitOf().querySelector(".fk").textContent === "kit" && kitOf().querySelector(".fv").textContent === "v0.1.0" &&
      kitOf().querySelectorAll("a").length === 0 && kitOf().getAttribute("title") === KIT_NOW);
    DOM.routes["/api/state"] = kitState({ project_version: "0.2.0", ahead: true, release_url: REPO + "/releases/tag/v0.2.0",
      sentences: ["This project was set up with the kit 0.2.0, newer than the installed kit, 0.1.0. To update the plugin, run two commands."] });
    await refresh(true);
    var newer = kitOf().querySelector("a.d-out");
    check("a project set up by a newer kit adds that version as a link to its release's page, its address held outside href",
      kitOf().querySelector(".fv").textContent === "v0.1.0 · v0.2.0 available" && !!newer &&
      newer.getAttribute("data-address") === REPO + "/releases/tag/v0.2.0" && !newer.hasAttribute("href") &&
      newer.getAttribute("target") === "_blank" && newer.getAttribute("rel") === "noopener noreferrer" &&
      newer.getAttribute("tabindex") === "0" && newer.getAttribute("role") === "link");
    check("its hover says the state's sentence and that the release's page lists what the update adds",
      kitOf().getAttribute("title") === "This project was set up with the kit 0.2.0, newer than the installed kit, 0.1.0. To update the plugin, run two commands.\n" + KIT_PAGE);
    DOM.fire(newer, "click");
    var lent = newer.getAttribute("href");
    DOM.advance(1);
    check("a click lends the link its address for the browser to follow, and takes it back after",
      lent === REPO + "/releases/tag/v0.2.0" && !newer.hasAttribute("href"));
    var enter = DOM.fire(newer, "keydown", { key: "Enter" });
    DOM.advance(1);
    check("Enter on the link follows it the same way", enter.defaultPrevented && !newer.hasAttribute("href"));
    DOM.routes["/api/state"] = kitState({ old: true, age_days: 400, sentences: ["The installed kit was released 13 months ago."] });
    await refresh(true);
    var older = kitOf().querySelector("a.d-out");
    check("an old kit adds `newer may exist` as a link to the list of releases",
      kitOf().querySelector(".fv").textContent === "v0.1.0 · newer may exist" && older.getAttribute("data-address") === REPO + "/releases" &&
      kitOf().getAttribute("title") === "The installed kit was released 13 months ago.\n" + KIT_PAGE);
    DOM.routes["/api/state"] = kitState({ project_version: "0.2.0", ahead: true, old: true, release_url: REPO + "/releases/tag/v0.2.0" });
    await refresh(true);
    check("a newer release known for sure is the one link", kitOf().querySelectorAll("a").length === 1 &&
      kitOf().querySelector("a").textContent === "v0.2.0 available");
    DOM.routes["/api/state"] = kitState({ project_version: "0.0.9", behind: true, sentences: ["This project was set up with an older kit: `/setup` in a session shows what it would bring up to date."] });
    await refresh(true);
    check("a project set up by an older kit adds `/setup`, and the hover says what it would bring up to date",
      kitOf().querySelector(".fv").textContent === "v0.1.0 · /setup" && kitOf().querySelectorAll("a").length === 0 &&
      /bring up to date/.test(kitOf().getAttribute("title")));
    var odd = [kitState({ ahead: true, project_version: "0.2.0", release_url: REPO + "/releases/tag/v0.3.0" }),
      kitState({ ahead: true, project_version: "0.2.0", release_url: "http://example.org/releases/tag/v0.2.0" }),
      kitState({ ahead: true, project_version: "0.2.0", release_url: "javascript:alert(1)//releases/tag/v0.2.0" }),
      kitState({ ahead: true, project_version: "0.2.0", release_url: "https://example.org/a b/releases/tag/v0.2.0" }),
      kitState({ ahead: true, project_version: "0.2.0\"><b>", release_url: REPO + "/releases/tag/v0.2.0\"><b>" }),
      kitState({ old: true, releases_url: REPO + "/releases?x=\"" }),
      kitState({ old: true, releases_url: 7 })];
    var linked = [];
    for (var oi = 0; oi < odd.length; oi++) {
      DOM.routes["/api/state"] = odd[oi];
      await refresh(true);
      linked.push(kitOf().querySelectorAll("a").length + ":" + kitOf().querySelector(".fv").textContent);
    }
    check("an address that is not the release's own page, or not a secure web address, draws no link",
      linked.every(function (x) { return x === "0:v0.1.0"; }), linked.join(" | "));
    DOM.routes["/api/state"] = kitState({ version: "dev" });
    await refresh(true);
    check("a version that is not three numbers draws no kit cell", kitOf().querySelector(".fk").textContent !== "kit");
    var hostileKit = kitState({ ahead: true, old: true, behind: true, project_version: "0.2.0", sentences: ["one", "two"] });
    hostileKit.kit = HOSTILE.answer(hostileKit.kit, function (path) { return path === "version" || path === "project_version"; });
    DOM.routes["/api/state"] = hostileKit;
    await refresh(true);
    var kitBad = HOSTILE.check(kitOf().outerHTML);
    check("the kit's cell drawn from hostile sentences and addresses keeps their text out of its markup and links nowhere",
      kitBad.length === 0 && kitOf().querySelectorAll("a").length === 0 && HOSTILE.shown(kitOf().outerHTML) > 0,
      kitBad.join("; "));
    check("nothing about a release is asked of any server: the kit's cell sent no request of its own",
      DOM.requests.slice(asked0).every(function (r) { return /^\/api\/(state|tasks|ideas|prefs)$/.test(r.url); }));
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    await refresh(true);

    // ------------------------------------------------ the footer is one row: which cells give way, and in what order
    // Widths as the footer's monospace sets them: 8.4 px a character of a value, 7.5 of a label, 36 of padding and rule.
    var widthOf = function (cellEl) {
      var k = cellEl.querySelector(".fk"), v = cellEl.querySelector(".fv");
      var wins = cellEl.querySelector(".win") ? 40 : 0;
      var sub = cellEl.querySelector(".fsubj");
      return 36 + wins + Math.max(k.textContent.length * 7.5, v.textContent.length * 8.4);
    };
    var full = JSON.parse(JSON.stringify(FIXTURES["state.json"]));
    full.choices = { "reads.claude_code": true };
    full.repo = { trees: { public: { branch: "main", ahead: 2, changed: 3, new: 1 } },
      commits: { "7d": { public: 11, private: 4 }, "1m": { public: 30, private: 9 } },
      last_commit: { time: "2026-03-12T14:40:00+00:00", sha: "4be1c07", subject: "Add the drift rule for the sensors on south walls", repo: "public" } };
    full.usage = { five_hour: { pct: 34 }, seven_day: { pct: 62 }, age_min: 3, as_of: "2026-03-12T15:27:00+00:00",
      extra: { used: 12, limit: 200, currency: "USD", pct: 6 } };
    DOM.routes["/api/state"] = full;
    await refresh(true);
    var row = Array.from(document.querySelectorAll("#foot-in .fr > .fc"));
    var measured = row.map(function (c) { return { key: footKey(c), w: widthOf(c) }; });
    var subjectW = (" " + document.querySelector("#foot-in .fsubj").textContent.trim()).length * 8.4;
    check("every cell of a full footer carries the key it gives way by, the kit's and the records' none that ever goes",
      measured.map(function (c) { return c.key; }).join(" ") === "project public last commits sessions questions tasks ideas usage extra kit",
      measured.map(function (c) { return c.key; }).join(" "));
    var fitAt = function (width) { return footGive(measured, Math.min(width, 1560) - 32 + 18, subjectW); };
    var at1280 = fitAt(1280), at1024 = fitAt(1024), at800 = fitAt(800), at390 = fitAt(390);
    var total = measured.reduce(function (a, c) { return a + c.w; }, 0);
    var left = function (out, width) {
      return measured.filter(function (c) { return out.indexOf(c.key) < 0; }).reduce(function (a, c) { return a + c.w; }, 0) -
        (out.indexOf("subject") >= 0 ? subjectW : Math.max(0, subjectW - FOOT_SUBJ_MIN)) <= Math.min(width, 1560) - 32 + 18;
    };
    var prefix = function (out) { return out.join(" ") === FOOT_GIVE.filter(function (k) { return k === "subject" || measured.some(function (c) { return c.key === k; }); }).slice(0, out.length).join(" "); };
    check("at 1280 px the footer is one row once the subject shortens and the kit's own three cells give way",
      at1280.join(" ") === "project questions sessions" && left(at1280, 1280) && prefix(at1280), at1280.join(" ") + " of " + Math.round(total));
    check("at 1024 px the extra usage and the usage go too",
      at1024.join(" ") === "project questions sessions extra usage" && left(at1024, 1024) && prefix(at1024), at1024.join(" "));
    check("at 800 px the ideas and the commits go too",
      at800.join(" ") === "project questions sessions extra usage ideas commits" && left(at800, 800) && prefix(at800), at800.join(" "));
    check("the subject shortens before any cell gives way",
      footGive(measured, total - subjectW + FOOT_SUBJ_MIN, subjectW).length === 0 && footGive(measured, total - subjectW + FOOT_SUBJ_MIN - 1, subjectW).length === 1);
    check("past the named seven and the subject, the open tasks and then the repository's cell give way, so a narrow row never wraps",
      at390.join(" ") === "project questions sessions extra usage ideas commits subject tasks public" && left(at390, 390) &&
      prefix(at390), at390.join(" "));
    check("a row as wide as its cells gives nothing away", footGive(measured, total, subjectW).length === 0);
    check("the rule drops whole cells only, and never one beyond what the row needs",
      [1280, 1024, 800, 390].every(function (wd) { var out = fitAt(wd); return !left(out.slice(0, -1), wd); }));
    check("the order the cells give way in is the one named", FOOT_GIVE.slice(0, 8).join(" ") === "project questions sessions extra usage ideas commits subject");
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    await refresh(true);

    // ------------------------------------------------ requests and refusals
    var answer = await Kit.api("/api/ask/answer", { id: "A7", text: "go" });
    var post = DOM.requests[DOM.requests.length - 1];
    check("a write is a POST with a JSON body and the token",
      post.method === "POST" && post.headers["Content-Type"] === "application/json" && JSON.parse(post.body).id === "A7" &&
      post.headers["X-Demo-Token"] === "token-of-the-checks" && answer.ok === true);
    var refused = [];
    DOM.routes["/api/x-paused"] = { refuse: "paused" };
    DOM.routes["/api/x-odd"] = { refuse: "not-a-code" };
    await Kit.api("/api/x-paused").catch(function (e) { refused.push(e.code + " " + e.status); });
    await Kit.api("/api/x-odd").catch(function (e) { refused.push(e.code); });
    await Kit.api("/elsewhere").catch(function (e) { refused.push(e.code); });
    check("a refusal gives its code, an unknown code reads as failed, and only /api/ is asked",
      refused.join("|") === "paused 409|failed|bad-request", refused.join("|"));

    // ------------------------------------------------ a container is written only when its markup changed
    await refresh(true);
    var foot0 = el("foot-in").firstChild;
    await refresh(true);
    check("a refresh that changes nothing writes no container again", el("foot-in").firstChild === foot0);
    check("esc escapes the five characters", esc("<a href=\"x\" title='y'>&</a>") ===
      "&lt;a href=&quot;x&quot; title=&#39;y&#39;&gt;&amp;&lt;/a&gt;");

    // ------------------------------------------------ the hostile draw, on the foundation's own draws
    DOM.routes["/api/state"] = HOSTILE.answer(FIXTURES["state.json"]);
    DOM.routes["/api/tasks"] = HOSTILE.answer(FIXTURES["tasks.json"]);
    DOM.routes["/api/ideas"] = HOSTILE.answer(FIXTURES["ideas.json"], function (path) { return /\.slug$/.test(path); });
    await refresh(true);
    var footBad = HOSTILE.check(el("foot-in").innerHTML);
    check("the footer drawn from hostile answers keeps their text out of its markup", footBad.length === 0 &&
      HOSTILE.shown(el("foot-in").innerHTML) > 0, footBad.join("; "));
    check("a hostile word reaches the tab's name as text, never alone", document.title.indexOf(HOSTILE.MARK) === 0 &&
      / · Dashboard$/.test(document.title) &&
      el("mark").getAttribute("title").indexOf(HOSTILE.MARK) === 0);
    var row = HOSTILE.answer({ text: "", flag: "", section: "", plain: "", lede: "", full: "" });
    render(Object.assign({}, Kit.state, { ledger: { tasks: { rows: [Object.assign(row, { id: "T3" })] } } }));
    el("home-aside").innerHTML = tokT("T3");
    DOM.fire(el("home-aside").querySelector(".tok.tid"), "click");
    var hostileTip = el("tip").innerHTML;
    var tipBad = HOSTILE.check(hostileTip);
    check("a task card drawn from a hostile row keeps its text out of the markup", tipBad.length === 0 &&
      HOSTILE.shown(hostileTip) >= 3, tipBad.join("; "));
    var h = HOSTILE.text(900);
    var pieces = [tok(h, "ask"), tok("A7", "ask", h, h), tokT("T3"), tokS(h), linkIds(esc(h)), replyMd(h), emptyEl(h, h)];
    var pieceBad = pieces.map(HOSTILE.check).filter(function (b) { return b.length; });
    check("the token, linking and short-text helpers escape a hostile string everywhere", pieceBad.length === 0,
      JSON.stringify(pieceBad));
    var naive = '<span title="' + h + '">' + h + "</span>";
    check("the helper itself catches text that was not escaped", HOSTILE.check(naive).length > 0);
    renderClock({ generated: h });
    check("a hostile time draws as no time", el("gen-clock").textContent === "—");
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    DOM.routes["/api/tasks"] = FIXTURES["tasks.json"];
    DOM.routes["/api/ideas"] = FIXTURES["ideas.json"];
    await refresh(true);
    check("no draw wrote to the console", DOM.errors.length === 0, DOM.errors.join("; "));

    // ------------------------------------------------ signing out, last: it stops everything
    DOM.routes["/api/x-out"] = { refuse: "not-signed-in" };
    await Kit.api("/api/x-out").catch(function () {});
    var after = DOM.requests.length;
    DOM.advance(20000);
    await DOM.settle();
    check("a refusal for not being signed in replaces the dashboard with one sentence and stops the refresh",
      /no longer signed in/.test(document.body.textContent) && document.body.children.length === 0 &&
      DOM.requests.length === after);
    window.navigator.serviceWorker.controller = {};
    check("a service worker in control is removed and said", Kit.refuseWorker() === true &&
      /service worker/.test(document.body.textContent));
    await DOM.settle();
    check("every worker is unregistered", window.navigator.serviceWorker.unregistered === 1);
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
