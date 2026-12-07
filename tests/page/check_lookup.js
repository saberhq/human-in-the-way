// world: kit.js core.js dbview.js tasks.js ideas.js lookup.js start.js
// The look-up bar: each kind of id it answers, what its answer opens, its keys, and the hostile draw.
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
  function asked(path) { return DOM.requests.filter(function (r) { return r.url === path; }).length; }
  function fact(name) {
    var found = "";
    el("lk-pop").querySelectorAll("dt").forEach(function (dt) {
      if (text(dt) === name) { var kids = dt.parentElement.children; found = text(kids[kids.indexOf(dt) + 1]); }
    });
    return found;
  }
  function group(label) {
    var g = el("lk-pop").querySelectorAll(".lk-g").filter(function (x) { return text(x.querySelector(".lk-gh")) === label; })[0];
    return g ? g.querySelectorAll(".lk-it") : [];
  }
  async function type(q) {
    el("lk-in").focus();
    el("lk-in").value = q;
    DOM.fire(el("lk-in"), "input");
    DOM.advance(400);
    await DOM.settle();
  }
  async function enter() {
    DOM.fire(el("lk-in"), "keydown", { key: "Enter" });
    DOM.advance(10);
    await DOM.settle();
  }
  function idOnly(path) { return /(^|\.)(id|slug|short|session|task|owner)$/.test(path) || /\.(asks|ideas|tasks|cites|cited_by)\[\d+\]$/.test(path); }

  async function run() {
    await DOM.settle();
    check("the bar asks nothing more until it is used", asked("/api/asks") === 0 && asked("/api/docs") === 0);

    // ------------------------------------------------ a task
    await type("T3");
    var res = el("lk-res");
    check("a task id is answered on the bar's own line: its kind, id, title and what it is tied to",
      el("lk").classList.contains("has-res") && text(res.querySelector(".lk-k")) === "task" && text(res.querySelector(".lk-id")) === "T3" &&
      /^Clean the sensor readings/.test(text(res.querySelector(".lk-t"))) &&
      res.querySelectorAll(".lk-s").map(text).join("|") === "P1|OPEN|owner 3f9a1c2e|questions A3 A7|idea [sensor-height-bias.md]|hand-off 2026-03-09-t3-drift-rules" ||
      res.querySelectorAll(".lk-s").map(text).join("|") === "p1|open|owner 3f9a1c2e|questions A3 A7|idea [sensor-height-bias.md]|hand-off 2026-03-09-t3-drift-rules",
      res.querySelectorAll(".lk-s").map(text).join("|"));
    check("the questions and the files are asked once, when the bar is first used", asked("/api/asks") === 1 && asked("/api/docs") === 1);
    await enter();
    check("Enter opens the whole answer under the bar", !el("lk-pop").hidden && el("lk-chev").textContent === "▴");
    var qs = group("questions open on it").map(text);
    check("the answer lists its questions, each with the start of its words, its ideas and hand-offs",
      qs.length === 2 && /^A3The drift rule flags/.test(qs[0]) && /…$/.test(qs[0]) && /^A7Nine sensors/.test(qs[1]) &&
      group("ideas").length === 1 && group("hand-offs").length === 1, qs.join("|"));
    check("a task's answer says its type and lists the sessions that claimed it, from its whole answer asked once",
      fact("type") === "review" && group("sessions").map(text).join("|") === "3f9a1c2ewaiting" && asked("/api/task?id=T3") === 1,
      fact("type") + " / " + group("sessions").map(text).join("|"));
    var open = group("open")[0], file = group("files")[0];
    check("it opens the task in the Tasks tab, and its file in Docs",
      open.getAttribute("href") === "#/task/T3" && file.getAttribute("href") === "#/doc/tasks/T3.md");
    var opened = [];
    var was = openTask;
    openTask = function (id) { opened.push(id); };
    DOM.fire(open, "click");
    check("a click on it goes through the dashboard's own address and shuts the answer", opened.join() === "T3" && el("lk-pop").hidden);
    openTask = was;
    await enter();
    DOM.fire(group("ideas")[0].querySelector("[data-lkgo]"), "click");
    await DOM.settle();
    check("an id inside the answer is a new look-up, and the answer stays open",
      el("lk-in").value === "sensor-height-bias" && text(el("lk-res").querySelector(".lk-k")) === "idea" && !el("lk-pop").hidden);
    check("the idea's answer says its status, who proposed it, its outcomes and its tasks",
      fact("status") === "kept" && fact("proposed by") === "agent" && fact("outcomes") === "2" && fact("tasks") === "T3" &&
      group("open")[0].getAttribute("href") === "#/idea/sensor-height-bias");
    DOM.fire("document", "keydown", { key: "Escape" });
    check("Esc in the bar shuts the answer first", el("lk-pop").hidden && el("lk-in").value === "sensor-height-bias");
    await type("T6");
    await enter();
    check("a task's answer names the task it sits under among the tasks around it",
      fact("parent") === "T5" && fact("children") === "" && group("tasks around it").map(text).join(" ") === "T5");
    await type("T5");
    await enter();
    check("and the task above names the tasks under it", fact("children") === "T6" && group("tasks around it").map(text).join(" ") === "T6" &&
      group("sessions").length === 0);

    // ------------------------------------------------ a question
    await type("A7");
    await enter();
    check("a question's answer says its kind, that it blocks, who asked and on which task",
      text(el("lk-res").querySelector(".lk-k")) === "question" && fact("type") === "decision" && fact("state") === "blocking" &&
      fact("from") === "3f9a1c2e" && fact("task") === "T3" && group("open")[0].getAttribute("href") === "#/ask/A7");
    await type("A6");
    await enter();
    check("an answered question reads answered from its own key, and says who gave the answer",
      fact("state") === "answered, not yet closed" && fact("answered by") === "the person, relayed by a session" && fact("why open") === "");
    await type("A1");
    await enter();
    check("a closed question is found among all the questions", fact("state") === "closed" && /^Drop the 61/.test(fact("answer")) && fact("answered by") === "the person, on the dashboard");
    var asks = JSON.parse(JSON.stringify(FIXTURES["asks.json"]));
    asks.asks[1].answers[0].foreign = true;
    asks.asks[1].answered = false;
    asks.asks[1].answers[0].by = "human";
    DOM.routes["/api/asks"] = asks;
    var live = JSON.parse(JSON.stringify(FIXTURES["state.json"]));
    live.needs_you.forEach(function (a) { if (a.id === "A6") { a.answers[0].foreign = true; a.answered = false; a.answers[0].by = "human"; } });
    DOM.routes["/api/state"] = live;
    await refresh(true);
    await type("A6");
    await enter();
    check("an answer not marked as the person's is said so, and a question with answers but not answered is open",
      fact("answered by") === "not written by the dashboard on this machine" && fact("state") === "open" &&
      fact("why open") === "open: its answers are material to read, not a reason to act", fact("state") + " / " + fact("answered by"));
    DOM.routes["/api/asks"] = FIXTURES["asks.json"];
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    await refresh(true);
    LK_MORE = null;

    // ------------------------------------------------ a session, by its short id or its name
    await type("3f9a");
    await enter();
    check("the first four characters of a session's id find it", text(el("lk-res").querySelector(".lk-k")) === "session" &&
      text(el("lk-res").querySelector(".lk-id")) === "3f9a1c2e" && fact("tasks") === "T3" && fact("questions") === "A3 A7" &&
      group("files")[0].getAttribute("href") === "#/doc/docs/sensor-drift.md");
    await type("the fit");
    check("a session's name finds it", text(el("lk-res").querySelector(".lk-id")) === "8b2d4f60");
    var naming = { v: 1, q: "3f9a1c2e", words: ["3f9a1c2e"], files: 2, lines: 2, more: false, hits: [
      { path: "handoffs/2026-03-09-t3-drift-rules.md", kind: "handoff", title: "2026-03-09 · T3 · drift-rules", n: 1, snips: [] },
      { path: "docs/sensor-drift.md", kind: "doc", title: "Sensor drift", n: 1, snips: [] }] };
    DOM.routes["/api/docsearch?q=3f9a1c2e"] = naming;
    DOM.routes["/api/state"] = FIXTURES["state.reads.json"];
    await refresh(true);
    LK_MORE = null;
    var searched = asked("/api/docsearch?q=3f9a1c2e");
    await type("3f9a1c2e");
    await enter();
    check("with the reading on, a session's answer carries its title, start, last activity, context and model, and the hand-offs that name it",
      text(el("lk-res").querySelector(".lk-t")) === "Sensor drift rules" && fact("title") === "Sensor drift rules" &&
      /^Mar 12 \d\d:\d\d$/.test(fact("started")) && /^Mar 12 \d\d:\d\d$/.test(fact("last active")) &&
      fact("context") === "41k tokens" && fact("model") === "claude-sonnet-4-5" && /41k ctx/.test(text(el("lk-res"))) &&
      group("hand-offs naming it").map(text).join("|") === "2026-03-09-t3-drift-rules2026-03-09 · T3 · drift-rules" &&
      asked("/api/docsearch?q=3f9a1c2e") === searched + 1, text(el("lk-pop")));
    await type("3f9a1c2e");
    check("the search for the hand-offs that name it is not asked again while the state stands still", asked("/api/docsearch?q=3f9a1c2e") === searched + 1);
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    await refresh(true);
    LK_MORE = null;
    await type("3f9a1c2e");
    await enter();
    var card = group("open")[0];
    check("a session found by the bar has an item that opens its card on the Board",
      !!card && card.getAttribute("href") === "#board=3f9a1c2e" && /on the Board/.test(text(card)));
    el("tab-tasks").click();
    var opened = DOM.fire(card, "click");
    check("a click on it switches to the Board and shuts the answer", opened.defaultPrevented &&
      !el("view-board").hidden && el("lk-pop").hidden);

    // ------------------------------------------------ the live state over the bar's own copy
    await type("A3");
    var askedBefore = asked("/api/asks");
    check("a question looked up reads as the state has it", /open/.test(text(el("lk-res"))) && !/closed/.test(text(el("lk-res"))));
    var moved = JSON.parse(JSON.stringify(FIXTURES["state.json"]));
    moved.needs_you = moved.needs_you.filter(function (a) { return a.id !== "A3"; });
    moved.closed = 2;
    var closedAsks = JSON.parse(JSON.stringify(FIXTURES["asks.json"]));
    closedAsks.asks.forEach(function (a) { if (a.id === "A3") { a.open = false; a.closed = { at: "2026-03-12T15:20:00+00:00", by: "session", text: "applied" }; } });
    DOM.routes["/api/state"] = moved;
    DOM.routes["/api/asks"] = closedAsks;
    await refresh(true);
    await type("A3");
    check("once the state has moved the bar asks its copy again, and a question closed since reads closed",
      asked("/api/asks") === askedBefore + 1 && /closed/.test(text(el("lk-res"))), text(el("lk-res")));
    await type("A3");
    check("while the state stands still the copy is not asked again", asked("/api/asks") === askedBefore + 1);
    var answered = JSON.parse(JSON.stringify(moved));
    answered.needs_you.forEach(function (a) { if (a.id === "A7") { a.answered = true;
      a.answers = [{ at: "2026-03-12T15:25:00+00:00", by: "human", session: null, relayed: false, text: "keep them", foreign: false, told: false }]; } });
    DOM.routes["/api/state"] = answered;
    DOM.routes["/api/asks"] = { refuse: "busy" };
    await refresh(true);
    await type("A7");
    await enter();
    check("when the copy cannot be read again, the live state still wins over it",
      fact("state") === "answered, not yet closed" && fact("answer") === "keep them", fact("state"));
    answered.closed = 3;
    DOM.routes["/api/asks"] = FIXTURES["asks.json"];
    await refresh(true);
    await type("A7");
    await enter();
    check("and when the copy read again still lags behind the state, the state wins",
      fact("state") === "answered, not yet closed" && fact("answer") === "keep them", fact("state"));
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    DOM.routes["/api/asks"] = FIXTURES["asks.json"];
    await refresh(true);
    LK_MORE = null;

    // ------------------------------------------------ an idea, a hand-off, a file
    await type("[[canopy-threshold]]");
    check("an idea's slug in brackets finds the idea", text(el("lk-res").querySelector(".lk-k")) === "idea" &&
      text(el("lk-res").querySelector(".lk-id")) === "[canopy-threshold.md]");
    await type("canopy-thr");
    check("the start of one slug finds that idea", text(el("lk-res").querySelector(".lk-id")) === "[canopy-threshold.md]");
    await type("t3-drift-rules");
    await enter();
    check("the end of a hand-off's name finds the hand-off, its task and its file",
      text(el("lk-res").querySelector(".lk-k")) === "hand-off" && fact("task") === "T3" && fact("written") === "2026-03-09" &&
      group("files")[0].getAttribute("href") === "#/doc/handoffs/2026-03-09-t3-drift-rules.md");
    await type("2026-03-03-urban-heat-review");
    await enter();
    check("a reading note is found by its name, with its folder and its file",
      text(el("lk-res").querySelector(".lk-k")) === "note" && !!el("lk-res").querySelector(".lk-id .tok.ent.ent-reading") &&
      text(el("lk-res").querySelector(".lk-t")) === "A review of urban heat and vegetation" && fact("kind") === "reading" &&
      group("files")[0].getAttribute("href") === "#/doc/reading/2026-03-03-urban-heat-review.md", text(el("lk-pop")));
    await type("reading/2026-03-07-low-cost-sensor-bias.md");
    check("and by its path", text(el("lk-res").querySelector(".lk-k")) === "note" && text(el("lk-res").querySelector(".lk-id")) === "2026-03-07-low-cost-sensor-bias");
    await type("heat-rev");
    var near = el("lk-pop").querySelectorAll(".lk-it .tok.ent-reading").map(text);
    check("part of its name lists it once among the closest names", near.join(" ") === "2026-03-03-urban-heat-review", near.join(" "));
    await type("docs/sensor-drift.md");
    await enter();
    check("a document's path finds the file", text(el("lk-res").querySelector(".lk-k")) === "file" &&
      fact("folder") === "docs" && group("files")[0].getAttribute("href") === "#/doc/docs/sensor-drift.md");
    await type("T3 · Clean the sensor readings");
    check("a pasted line is answered by the first id in it", text(el("lk-res").querySelector(".lk-id")) === "T3");

    // ------------------------------------------------ nothing, and more than one
    await type("drift");
    check("a word in several names lists the closest ones", !el("lk-pop").hidden &&
      /No exact match for “drift”/.test(text(el("lk-pop"))) && el("lk-pop").querySelectorAll(".lk-it").length >= 2);
    await type("zzq-nothing");
    check("a text that names nothing says so on the line", el("lk").classList.contains("has-none") &&
      /nothing is called “zzq-nothing”/.test(text(el("lk-res"))) && el("lk-pop").hidden);
    await enter();
    check("Enter then lists what the bar takes", !el("lk-pop").hidden &&
      el("lk-pop").querySelectorAll("dt").map(text).join(" ") === "task question session idea hand-off reading note file");
    DOM.fire(el("lk-x"), "click");
    check("the clear button empties the bar", el("lk-in").value === "" && !el("lk").classList.contains("has-text"));
    el("lk-in").blur();
    DOM.fire("document", "keydown", { key: "/" });
    check("/ puts the focus in the bar from anywhere", DOM.focused() === el("lk-in"));
    el("lk-in").blur();

    // ------------------------------------------------ the hostile draw
    DOM.routes["/api/state"] = HOSTILE.answer(FIXTURES["state.json"], idOnly);
    DOM.routes["/api/tasks"] = HOSTILE.answer(FIXTURES["tasks.json"], idOnly);
    DOM.routes["/api/ideas"] = HOSTILE.answer(FIXTURES["ideas.json"], idOnly);
    DOM.routes["/api/asks"] = HOSTILE.answer(FIXTURES["asks.json"], idOnly);
    DOM.routes["/api/docs"] = HOSTILE.answer(FIXTURES["docs.json"], function (p) { return /\.kind$/.test(p); });
    DOM.routes["/api/task?id=T3"] = HOSTILE.answer(FIXTURES["task.T3.json"], idOnly);
    var hostileNaming = HOSTILE.answer(naming, function (p) { return /\.kind$/.test(p); });
    hostileNaming.hits[0].path = "handoffs/" + HOSTILE.text(21) + ".md";
    DOM.routes["/api/docsearch?q=3f9a1c2e"] = hostileNaming;
    LK_MORE = null;
    await refresh(true);
    var bad = [], shown = 0;
    for (var q of ["T3", "A6", "A1", "3f9a", "3f9a1c2e", "sensor-height-bias", "zqx", "T5", "heat-rev"]) {
      await type(q);
      if (!el("lk-pop").hidden || true) { await enter(); }
      bad = bad.concat(HOSTILE.check(el("lk-res").innerHTML), HOSTILE.check(el("lk-pop").innerHTML));
      shown += HOSTILE.shown(el("lk-res").innerHTML) + HOSTILE.shown(el("lk-pop").innerHTML);
      DOM.fire("document", "keydown", { key: "Escape" });
    }
    check("answers drawn from hostile answers keep their text out of the bar's markup", bad.length === 0 && shown > 20,
      bad.slice(0, 3).join("; ") + " shown " + shown);
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    DOM.routes["/api/tasks"] = FIXTURES["tasks.json"];
    DOM.routes["/api/ideas"] = FIXTURES["ideas.json"];
    DOM.routes["/api/asks"] = FIXTURES["asks.json"];
    DOM.routes["/api/docs"] = FIXTURES["docs.json"];
    DOM.routes["/api/task?id=T3"] = FIXTURES["task.T3.json"];
    await refresh(true);
    check("no look-up wrote to the console", DOM.errors.length === 0, DOM.errors.join("; "));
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
