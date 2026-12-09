// world: kit.js core.js home.js start.js
// What the server read of Claude Code's own records: a card's context and spend, the open card's model, title, first and
// last turn, working on, helpers and files, the log pane, the footer's repository, usage and choices cells; each drawn
// only where the answer carries it, and the hostile draw through every one of them.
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
  function copy(x) { return JSON.parse(JSON.stringify(x)); }
  function card(sid) { return document.querySelector('#sessions-cards .card[data-sess="' + sid + '"]'); }
  function asked(path) { return DOM.requests.filter(function (r) { return r.url.indexOf(path) === 0; }).length; }
  function cells() {
    return el("foot-in").querySelectorAll(".fc").map(function (c) {
      return text(c.querySelector(".fk")) + "=" + text(c.querySelector(".fv"));
    });
  }
  function cellOf(label) {
    return el("foot-in").querySelectorAll(".fc").filter(function (c) { return text(c.querySelector(".fk")).indexOf(label) === 0; })[0] || null;
  }
  function logPane() { return document.querySelector("#p-one .onelog"); }
  // what the new pieces drew: the rail, the pane's head and log, the footer
  function drawn() {
    return [el("sessions-cards"), el("one-head"), el("one-acts"), el("log-head"), el("log-feed"), el("log-aside"), el("foot-in")]
      .map(function (n) { return n.innerHTML; }).join("\n");
  }
  var NEVER = /undefined|NaN|\bnull\b|\[object|>0<span class="u">ctx/;
  async function settle() { await DOM.settle(); await DOM.settle(); }

  var LOG8 = "/api/session/log?session=8b2d4f60", FILES8 = "/api/session/files?session=8b2d4f60";

  // The made-up hostile text, carrying the marker so that a check can see it reached the draw: an address that runs
  // script, control characters, marks that turn text right to left, markup with a script, a handler and a style, a
  // path that climbs out of the project, and 100 kB of one word.
  var N = 0, WORD = new Array(100001).join("w");
  function hostileText() {
    N += 1;
    return "javascript:" + HOSTILE.MARK + N + "\u0000\u0007\u001b[31m\u0085\u2028\u200f\u202e" + HOSTILE.text(N) + "\u2066../../x.md " + WORD;
  }
  // Every string of an answer made hostile, but for the paths `keep` names.
  function hostile(value, keep, path) {
    path = path || "";
    if (typeof value === "string") return keep(path) ? value : hostileText();
    if (Array.isArray(value)) return value.map(function (v, i) { return hostile(v, keep, path + "[]"); });
    if (value && typeof value === "object") {
      var out = {};
      Object.keys(value).forEach(function (k) { out[k] = hostile(value[k], keep, path ? path + "." + k : k); });
      return out;
    }
    return value;
  }
  // In the state, the strings the read added are made hostile (a card's title, model and helpers; the repository; the
  // usage), all but the times that say when; the rest of the state is the Board's own and keeps its words. In the log
  // and files answers every string is hostile but the kinds that say what an entry is.
  var READ_STATE = /^(?:sessions\[\]\.(?:title|model|children\[\]\.(?!state$|end$|opened$).*)|repo\.(?!last_commit\.time$|last_commit\.repo$).*|usage\.(?!as_of$|.*\.resets$).*)$/;
  var KEEP_LOG = /^(?:session|entries\[\]\.(?:kind|t|state|end|trigger))$/;
  var KEEP_FILES = /^(?:session|files\[\]\.kind)$/;

  // the bar's widths are set through the element's style once the markup is in place
  function widths(root) {
    return root.querySelectorAll("[data-w]").map(function (n) { return n.style.width || ""; });
  }

  async function run() {
    await settle();
    await refresh(true);

    // ------------------------------------------------ the choice off: nothing read is drawn
    check("with the choice off no card draws a context or a spend cell, and the rail holds no empty cell",
      all("#sessions-cards .tk").length === 0 && !NEVER.test(el("sessions-cards").innerHTML));
    selectSession("8b2d4f60");
    await settle();
    var off = document.querySelector("#sessions-cards .card.open");
    check("with the choice off the open card has no model, title, first turn, helper or files tier, and says nothing of VS Code",
      all("#sessions-cards .card.open .mdl").length === 0 && all("#sessions-cards .card.open .ttl").length === 0 &&
      !/vs code|helper agents|read or changed/.test(text(off)) && /started\s*— · last spoke/.test(text(off)) &&
      all("#sessions-cards .card.open .tier.log").length === 0, text(off));
    var offLine = off.querySelector(".row.qtask:not(.qhd)");
    check("with the choice off, in flight counts the helpers under its task from the kit's own records, with no row to open",
      !!offLine && text(offLine.querySelector(".task")) === "T5 measure" && text(offLine.querySelector(".under")) === "1 agent running · 1 finished" &&
      offLine.querySelectorAll(".blk .tok.ask").map(text).join(" ") === "A6" && offLine.querySelector(".tg.none") !== null,
      text(offLine));
    check("with the choice off, working on still names the file of its last report",
      /^working on/.test(text(off.querySelectorAll(".tier")[1])) && off.querySelector(".files2 a.tok.ent").getAttribute("href") === "#/doc/docs/first-fit.md");
    check("with the choice off the log pane stays hidden and nothing asks for a session's log or files",
      logPane().hidden === true && asked("/api/session/") === 0);
    check("with the choice off the footer has no repository or usage cell, and no cell of this machine's choices",
      cells().join("|").indexOf("repo") < 0 && cellOf("usage") === null && cellOf("session detail") === null &&
      !NEVER.test(el("foot-in").innerHTML));
    selectSession("");

    // ------------------------------------------------ the choice on: the card's face
    DOM.routes["/api/state"] = FIXTURES["state.reads.json"];
    DOM.routes[LOG8] = FIXTURES["session.log.json"];
    DOM.routes[FILES8] = FIXTURES["session.files.json"];
    await refresh(true);
    var c1 = card("3f9a1c2e"), c2 = card("8b2d4f60");
    check("a card that was read shows its context at the end of its first line, the number on its hover",
      text(c1.querySelector(".hd .tk")) === "41kctx" && /^41230 tokens in the window, 14430 spent$/.test(c1.querySelector(".hd .tk").getAttribute("title")) &&
      text(c2.querySelector(".hd .tk")) === "88kctx");
    check("and its spend on its second line, before the archive box, a helper's spend counted in it",
      text(c1.querySelector(".acts .tk.sp")) === "14kspent" && text(c2.querySelector(".acts .tk.sp")) === "28kspent" &&
      /1 helper inside/.test(c2.querySelector(".acts .tk.sp").getAttribute("title")) &&
      c2.querySelector(".acts").innerHTML.indexOf("tk sp") < c2.querySelector(".acts").innerHTML.indexOf("carch"));
    check("a card nobody's record was read for draws neither cell, and nothing on the rail reads undefined, NaN or null",
      card("e05b7d92").querySelectorAll(".tk").length === 0 && card("c47e9a13").querySelectorAll(".tk").length === 0 &&
      !NEVER.test(el("sessions-cards").innerHTML));

    // ------------------------------------------------ the open card
    var before = asked(LOG8);
    selectSession("8b2d4f60");
    await settle();
    var open = document.querySelector("#sessions-cards .card.open");
    check("picking a card that was read asks for its log and its files once",
      asked(LOG8) === before + 1 && asked(FILES8) === 1, asked(LOG8) + " " + asked(FILES8));
    check("the open card puts the model after the id, its full name on the hover",
      text(open.querySelector(".kv .mdl")) === "O4.1" && /claude-opus-4-1/.test(open.querySelector(".kv .mdl").getAttribute("title")));
    check("the names row is the nickname box, then the title in VS Code beside it, never put into it",
      text(open.querySelector(".names")) === "vs code Fit the cooling model" && text(open.querySelector(".names .ttl")) === "Fit the cooling model" &&
      open.querySelector(".nickin").value === "the fit" && open.querySelector(".nickin").getAttribute("placeholder") === "nickname",
      text(open.querySelector(".names")));
    var started = open.querySelectorAll(".kv dd").filter(function (d) { return /^started /.test(d.getAttribute("title") || ""); })[0];
    check("its first turn and how long ago it last spoke make one row",
      open.querySelectorAll(".kv dt").map(text).indexOf("started") >= 0 && !!started && /^\d\d:\d\d · last spoke \d+ min ago$/.test(text(started)) &&
      open.querySelectorAll(".kv dt").map(text).indexOf("since") < 0,
      started && text(started));
    check("a card's face names the session by its nickname, else by its title in VS Code",
      text(card("8b2d4f60").querySelector(".hd .sd")) === "• the fit" && text(card("3f9a1c2e").querySelector(".hd .sd")) === "• Sensor drift rules" &&
      /VS Code: “Sensor drift rules”/.test(card("3f9a1c2e").querySelector(".hd .tok.sess").getAttribute("title")));
    check("where we are is the newest reply's own section, its time above it, once the log has come",
      text(open.querySelector(".where .rfsrc")) === "where we are · its reply of " + hm("2026-03-12T13:31:10+00:00") &&
      text(open.querySelector(".where .rf")) === FIXTURES["session.log.json"].where.text.replace(/\s+/g, " ") &&
      open.querySelector(".where .rf").classList.contains("open") === false, text(open.querySelector(".where")));
    var line = open.querySelector(".row.qtask:not(.qhd)");
    check("in flight counts the helpers under its task from its records, and its line opens onto one row each",
      !!line && text(line.querySelector(".under")) === "1 agent running · 1 finished" && line.querySelector(".tg.none") === null &&
      line.querySelectorAll(".qitem").length === 2, text(line));
    DOM.fire(line, "click");
    var items = open.querySelector(".row.qtask.open").querySelectorAll(".qitem");
    check("each row under the line: its kind, how it ended, its id, its time and its spend, and when",
      /^generalfinisheda41c09d2e7b85f36a · 13m 04s · 6\.0k tokens\d\d:\d\d$/.test(text(items[0])) && items[0].querySelector(".qs.finished") !== null &&
      /^explorerrunningb7e2f0a914c36d58b\d\d:\d\d$/.test(text(items[1])) && items[1].querySelector(".qs.running") !== null,
      items.map(text).join(" / "));
    check("working on names the file it pointed at, under its kind, as a link into Docs, and the pointer row gives way to it",
      /working on/.test(text(open)) && open.querySelector(".files2 a.tok").getAttribute("href") === "#/doc/docs/first-fit.md" &&
      open.querySelectorAll(".kv dt").filter(function (d) { return text(d) === "pointer"; }).length === 0);
    var fold = open.querySelector("button.sh.fold");
    check("the helpers are one line until opened: how many, and how many still run",
      text(fold) === "▸ helper agents21 running" && open.querySelectorAll(".kid").length === 0);
    DOM.fire(fold, "click");
    open = document.querySelector("#sessions-cards .card.open");
    var kids = open.querySelectorAll(".kv dd.kids .kid");
    check("opened, it lists one row per helper, newest last, with its kind, its model and how it ended",
      kids.length === 2 && text(kids[0].querySelector(".mix")) === "1 general" && text(kids[0].querySelector(".mdl")) === "S4.5" &&
      text(kids[0].querySelector(".st")) === "done" && text(kids[1].querySelector(".st")) === "1 running" &&
      kids[1].classList.contains("run") && text(kids[1].querySelector(".mix")) === "1 explorer",
      kids.map(text).join(" / "));
    check("a helper's numbers are on its row's hover: its time, its spend, its calls and the failed ones",
      /13m 04s · 6\.0k tokens · 14 tool calls, 1 failed/.test(kids[0].getAttribute("title")), kids[0].getAttribute("title"));

    // ------------------------------------------------ the files it read and changed
    var fd = open.querySelector("#one-files");
    check("the files tier counts the files and lists the documents by kind, the code behind one fold",
      /files3read or changed/.test(text(fd.querySelector(".sh"))) &&
      fd.querySelectorAll(".fgh").map(text).join(" ") === "tasks1 docs1" && text(fd.querySelector("[data-fdfold]")) === "▸ 1 code",
      text(fd));
    var t5 = fd.querySelectorAll(".fr").filter(function (r) { return /T5\.md/.test(text(r)); })[0];
    check("a file says how often it was read and how much, and how it changed; a document opens in Docs",
      !!t5 && text(t5.querySelectorAll(".fc")[0]) === "2× all 52" && text(t5.querySelectorAll(".fc")[1]) === "edited +2 −1" &&
      t5.querySelector("a.fp").getAttribute("href") === "#/doc/tasks/T5.md");
    DOM.fire(fd.querySelector("[data-fdfold]"), "click");
    fd = document.querySelector("#sessions-cards .card.open #one-files");
    var fit = fd.querySelectorAll(".fr").filter(function (r) { return /fit\.py/.test(text(r)); })[0];
    check("opened, the fold shows the code, a file Docs does not list as text and not as a link",
      !!fit && fit.querySelectorAll("a").length === 0 && text(fit.querySelectorAll(".fc")[1]) === "edited +12 −3");

    // ------------------------------------------------ the log
    var feed = el("log-feed");
    check("the log pane shows under the session's questions, a line per entry, newest last",
      logPane().hidden === false && feed.querySelectorAll(".le").length === 10 &&
      /^10 of 10 entries · last 1 day · as of \d\d:\d\d$/.test(text(el("log-aside"))), text(el("log-aside")));
    check("the person's prompts are theirs, the replies keep their bold, and the legend says which is which",
      text(feed.querySelectorAll(".le.prompt")[0].querySelector(".lx")).indexOf("you › Fit the cooling model") === 0 &&
      feed.querySelectorAll(".le.prose")[1].querySelector(".lx b").textContent === "Wind" &&
      text(el("log-head")) === "agentyou ›▸ tool calls▸ its helpers▸ compacted", text(el("log-head")));
    var run1 = feed.querySelectorAll(".le.tools")[0];
    check("a run of calls is one line that names the documents it read, and opens onto one row per call",
      text(run1.querySelector(".lsum")) === "▸ 4 tool calls" && text(run1.querySelector(".keys")) === "· docs/sensor-drift.md all" &&
      run1.querySelectorAll(".tc").length === 4, text(run1.querySelector(".lx")));
    DOM.fire(run1.querySelector(".lsum"), "click");
    check("a click on its line opens it", run1.classList.contains("open"));
    var run2 = feed.querySelectorAll(".le.tools")[1], second = run2.querySelectorAll(".tc")[1];
    check("a read of part of a file says which lines, and its bar takes its width and place from the numbers",
      text(second.querySelector(".how")) === "lines 30–52 of 52" &&
      second.querySelector(".cov i").style.width === "44%" && second.querySelector(".cov i").style.marginLeft === "56%");
    var child = feed.querySelectorAll(".le.child");
    check("a helper is one line where it started, its calls counted, the failed named, and how it stands",
      child.length === 2 && /general-purpose a41c09d2e7b85f36a · 14 tool calls · 1 failed · finished/.test(text(child[0])) &&
      child[1].querySelector(".qs").classList.contains("running"), child.map(text).join(" / "));
    var compact = feed.querySelector(".le.compact");
    check("a compaction is one folded line that says how and how much, its summary under it",
      text(compact.querySelector(".lsum")) === "▸compactedautomatic, the window was full · 160k → 21k tokens" &&
      text(compact.querySelector(".lcbody")) === text({ textContent: FIXTURES["session.log.json"].entries[4].text }), text(compact.querySelector(".lsum")));
    DOM.fire(compact.querySelector("[data-logcopy]"), "click");
    await settle();
    check("its copy button copies the whole summary", DOM.copied[DOM.copied.length - 1] === FIXTURES["session.log.json"].entries[4].text);

    // the log is asked for again only once the session has moved
    var n0 = asked(LOG8);
    await refresh(true);
    await settle();
    check("a refresh with nothing moved in the session asks for its log no more", asked(LOG8) === n0, asked(LOG8) - n0);
    var moved = copy(FIXTURES["state.reads.json"]);
    moved.sessions[1].last_active = "2026-03-12T15:29:00+00:00";
    DOM.routes["/api/state"] = moved;
    await refresh(true);
    await settle();
    check("once the session has spoken again, the next refresh asks for its newest page", asked(LOG8) === n0 + 1);

    // a page further back
    var paged = copy(FIXTURES["session.log.json"]);
    paged.more = true; paged.before = 2048; paged.total = 11;
    DOM.routes[LOG8] = paged;
    DOM.routes[LOG8 + "&before=2048"] = { session: "8b2d4f60", as_of: paged.as_of, more: false, before: null,
      entries: [{ t: "2026-03-12T13:20:00+00:00", kind: "prompt", text: "Start with the cleaned readings.", more: false }] };
    moved = copy(moved); moved.sessions[1].last_active = "2026-03-12T15:29:30+00:00";
    DOM.routes["/api/state"] = moved;
    await refresh(true);
    await settle();
    var more = el("log-feed").querySelector("[data-logmore]");
    check("a log with more before it offers the page before, and says how many lie before it",
      !!more && text(more) === "↑ 1 earlier" && text(more.parentElement) === "↑ 1 earlier 1 more before this" &&
      /^10 of 11 entries · /.test(text(el("log-aside"))), text(el("log-aside")));
    DOM.fire(more, "click");
    await settle();
    check("which comes before what is drawn, asked for by where the page began",
      asked(LOG8 + "&before=2048") === 1 && el("log-feed").querySelectorAll(".le").length === 11 &&
      /Start with the cleaned readings/.test(text(el("log-feed").querySelectorAll(".le")[0])) &&
      el("log-feed").querySelectorAll("[data-logmore]").length === 0);
    check("the page before leaves where we are as the newest page gave it",
      /^where we are · its reply of /.test(text(document.querySelector("#sessions-cards .card.open .where .rfsrc"))));
    var n1 = asked(LOG8);
    moved = copy(moved); moved.sessions[1].last_active = "2026-03-12T15:29:50+00:00";
    DOM.routes["/api/state"] = moved;
    await refresh(true);
    await settle();
    check("paged back, the log stays as it is while the session moves", asked(LOG8) === n1);
    DOM.routes[LOG8] = FIXTURES["session.log.json"];
    DOM.routes["/api/state"] = FIXTURES["state.reads.json"];

    // a page whose answer has no total says only that there is more, and offers the next page in plain words
    var untold = copy(FIXTURES["session.log.json"]);
    untold.more = true; untold.before = 4096; untold.total = null;
    renderLog(logOf("8b2d4f60", untold, FIXTURES["session.files.json"], null), false);
    more = el("log-feed").querySelector("[data-logmore]");
    check("a page with no count of what lies before it says only that there is more",
      text(more.parentElement) === "↑ earlier more before this" && /^10 entries · more before them · /.test(text(el("log-aside"))),
      text(el("log-aside")));
    var many = copy(FIXTURES["session.log.json"]);
    many.more = true; many.before = 4096; many.total = 222;
    renderLog(logOf("8b2d4f60", many, FIXTURES["session.files.json"], null), false);
    check("a page asks for at most forty at a time and counts all that lie before it",
      text(el("log-feed").querySelector(".logmore")) === "↑ 40 earlier 212 more before this" &&
      /^10 of 222 entries · /.test(text(el("log-aside"))));

    // an agent's prose: its ids and the files it names as tokens, a file's token opening it in the panel
    var said = copy(FIXTURES["session.log.json"]);
    said.entries = [{ t: "2026-03-12T15:00:00+00:00", kind: "prose", more: false,
      text: "Read `notes/drift.md` and tasks/T3.md for T3; A7 waits. **Wind** stays bold; ../up.md, /abs/x.md and AT3 stay text." }];
    renderLog(logOf("8b2d4f60", said, FIXTURES["session.files.json"], null), false);
    var lx = el("log-feed").querySelector(".le.prose .lx");
    var toks = lx.querySelectorAll(".tok").map(function (t) { return t.getAttribute("class") + "=" + text(t); });
    check("an agent's prose links its task and question ids and the files it names, and keeps the rest as text",
      toks.join(" | ") === "tok ent ent-doc=notes/drift.md | tok ent ent-doc=tasks/T3.md | tok tid=T3 | tok ask=A7" &&
      lx.querySelector('a.tok.ent[data-path="notes/drift.md"]').getAttribute("href") === Kit.href.doc("notes/drift.md") &&
      lx.querySelector(".refs.wrap .txt b").textContent === "Wind" && /\.\.\/up\.md, \/abs\/x\.md and AT3 stay text\./.test(text(lx)),
      toks.join(" | "));
    renderLog(logOf("8b2d4f60", FIXTURES["session.log.json"], FIXTURES["session.files.json"], null), false);

    // a card nobody's record was read for: no log pane, no request
    var e0 = asked("/api/session/log?session=e05b7d92");
    selectSession("e05b7d92");
    await settle();
    check("a session whose record was not read gets no log pane and no tier, and asks nothing",
      logPane().hidden === true && asked("/api/session/log?session=e05b7d92") === e0 &&
      document.querySelectorAll("#sessions-cards .card.open .tier.log").length === 0);
    check("with the reading on, a session with nothing read says it has no title in VS Code",
      text(document.querySelector("#sessions-cards .card.open .names")) === "vs code no title");

    // a refused log says so in its place, and leaves no `loading…`
    DOM.routes["/api/session/log?session=3f9a1c2e"] = { refuse: "not-allowed" };
    DOM.routes["/api/session/files?session=3f9a1c2e"] = { session: "3f9a1c2e", files: [], more: false };
    selectSession("3f9a1c2e");
    await settle();
    check("a log the server refuses is said in the log's place, with nothing left loading",
      /^The log could not be read\. That is not allowed for this item\.$/.test(text(el("log-feed"))), text(el("log-feed")));

    // a session that never wrote a "Where we are": its task's plain words stand in, and the line says so
    DOM.routes["/api/session/log?session=3f9a1c2e"] = { session: "3f9a1c2e", as_of: FIXTURES["session.log.json"].as_of,
      entries: [], more: false, before: null, where: null };
    var stirred = copy(FIXTURES["state.reads.json"]);
    stirred.sessions[0].last_active = "2026-03-12T15:29:00+00:00";
    DOM.routes["/api/state"] = stirred;
    await refresh(true);
    await settle();
    check("a session that wrote no “where we are” shows its task's plain words, and the line above says so",
      text(document.querySelector("#sessions-cards .card.open .where .rfsrc")) === "T3 in plain words · from the task file; this session has written no “where we are” yet",
      text(document.querySelector("#sessions-cards .card.open .where .rfsrc")));
    DOM.routes["/api/state"] = FIXTURES["state.reads.json"];

    // ------------------------------------------------ the footer
    check("the footer draws the repository's cells and the usage, in that order among the kit's own, and the kit's version last",
      cells().join("|") === "street-trees=6 pieces on|repo main=2 to push · 4 changed|last commit=" +
        text(cellOf("last commit").querySelector(".fv")) + "|commits=52|sessions=5 · 2 need you|questions=6 · 2 blocking|" +
        "tasks=7 open · 3 p1|ideas=10 · 2 testing|usage=5h34%7d62%|kit=v" + FIXTURES["state.reads.json"].kit.version,
      cells().join("|"));
    check("the last commit cell gives its time, short id and subject, the whole of it on the hover",
      /4be1c07 Add the drift rule for sun-struck mounts$/.test(text(cellOf("last commit").querySelector(".fv"))) &&
      /4be1c07\nAdd the drift rule for sun-struck mounts$/.test(cellOf("last commit").getAttribute("title")));
    var win = el("foot-in").querySelectorAll("[data-win]");
    check("the commits cell counts over the repository's whole life until another window is picked",
      win.map(text).join(" ") === "7d 1m life" && win[2].classList.contains("on") && text(cellOf("commits")).indexOf("52") >= 0);
    DOM.fire(win[1], "click");
    check("the commits cell counts over the window picked, 7 days, 30 days or its whole life, and remembers it",
      text(cellOf("commits")).indexOf("37") >= 0 && localStorage.getItem(KIT_KEY + "board.commitwin") === "1m");
    var noLife = copy(FIXTURES["state.reads.json"]);
    delete noLife.repo.commits.life;
    DOM.routes["/api/state"] = noLife;
    DOM.fire(el("foot-in").querySelectorAll("[data-win]")[2], "click");
    await refresh(true);
    check("an answer with no count for the window picked counts 7 days and says so on its buttons",
      text(cellOf("commits")).indexOf("11") >= 0 && el("foot-in").querySelectorAll("[data-win]")[0].classList.contains("on") &&
      !el("foot-in").querySelectorAll("[data-win]")[2].classList.contains("on"));
    DOM.routes["/api/state"] = FIXTURES["state.reads.json"];
    await refresh(true);
    var usage = cellOf("usage");
    check("the usage cell draws each window as a bar whose width is its share, and its age as the answer gives it",
      widths(usage).join(" ") === "34% 61.5%" && /read Mar 12 .* \(28 min ago\)/.test(usage.getAttribute("title")) &&
      /weekly, Opus: 22% used/.test(usage.getAttribute("title")), usage.getAttribute("title"));
    check("the footer shows none of this machine's choices, with the choice on too",
      cellOf("address") === null && cellOf("sign-in") === null && cellOf("session detail") === null && /^kit/.test(text(cellOf("kit"))));
    var old = copy(FIXTURES["state.reads.json"]);
    old.repo = { trees: {}, commits: {}, last_commit: null, left_out: "old-git", git: "2.39.0" };
    old.usage = { as_of: null, age_min: null, five_hour: null, seven_day: { pct: 40, resets: null }, scoped: [], extra: null, surfaces: [] };
    DOM.routes["/api/state"] = old;
    await refresh(true);
    check("a repository left out says why in one cell, with the version of git found",
      text(cellOf("repo")) === "repoleft out" && /^git 2\.39\.0 is older than 2\.45/.test(cellOf("repo").getAttribute("title")));
    check("a usage stored without its time is shown without an age", /^read \?: /.test(cellOf("usage").getAttribute("title").split("\n").pop()) &&
      !/ago/.test(cellOf("usage").getAttribute("title")));
    var unread = copy(FIXTURES["state.reads.json"]);
    unread.usage = null;
    DOM.routes["/api/state"] = unread;
    await refresh(true);
    var noReading = cellOf("usage");
    DOM.routes["/api/state"] = FIXTURES["state.json"];
    await refresh(true);
    check("with the reading on and no usage stored the usage cell says so; with the reading off there is no cell",
      !!noReading && text(noReading) === "usageno reading" && /no usage reading/.test(noReading.getAttribute("title")) &&
      noReading.classList.contains("fg-usage") && cellOf("usage") === null, noReading ? text(noReading) : "no cell");
    var odd = copy(FIXTURES["state.reads.json"]);
    odd.repo = { left_out: "constructor", trees: "x", commits: { "7d": "x" }, last_commit: { time: "yesterday" } };
    odd.usage = { five_hour: { pct: "34" }, seven_day: null };
    odd.choices["dashboard.port"] = "24817";
    odd.sessions[0].tokens = { context: "41230", total: -1 };
    odd.sessions[0].children = "x";
    DOM.routes["/api/state"] = odd;
    await refresh(true);
    check("answers of another shape draw no cell rather than a broken one",
      cellOf("repo") === null && cellOf("last commit") === null && cellOf("commits") === null && cellOf("usage") === null &&
      cellOf("address") === null && card("3f9a1c2e").querySelectorAll(".tk").length === 0 &&
      !NEVER.test(drawn()));
    DOM.routes["/api/state"] = FIXTURES["state.reads.json"];
    await refresh(true);

    // ------------------------------------------------ the hostile draw, in both themes
    var bad = hostile(FIXTURES["state.reads.json"], function (p) { return !READ_STATE.test(p); });
    var badLog = hostile(FIXTURES["session.log.json"], function (p) { return KEEP_LOG.test(p); });
    var badFiles = hostile(FIXTURES["session.files.json"], function (p) { return KEEP_FILES.test(p); });
    // a file whose place in Docs is its hostile path, one that climbs out of the project, one that is a script's address
    badFiles.files[0].doc = badFiles.files[0].path;
    badFiles.files[1].path = badFiles.files[1].doc = "../../" + HOSTILE.MARK + "/x.md";
    badFiles.files[2].path = badFiles.files[2].doc = "javascript:" + HOSTILE.MARK;
    // and a file's name that is markup after its last slash, read and changed, in the files tier and in a call
    var named = "docs/" + HOSTILE.MARK + "<img src=x onerror=\"" + HOSTILE.MARK + "\"><b onclick='" + HOSTILE.MARK + "'>" + HOSTILE.MARK;
    ["task", "doc", "code"].forEach(function (kind) {
      badFiles.files.push({ path: named + kind, kind: kind, doc: named + kind, reads: 1, covered: 3, total: 9, img: false, edits: 1, writes: 0,
        plus: 1, minus: 0, shell: 0, last: "2026-03-12T15:00:00+00:00" });
    });
    badLog.entries[2].calls.push({ name: "Read", path: named + "task", note: named, lines: 3, start: 2, total: 9 });
    DOM.routes["/api/state"] = bad;
    DOM.routes[LOG8] = badLog;
    DOM.routes[FILES8] = badFiles;
    for (var pass = 0; pass < 2; pass += 1) {
      document.documentElement.dataset.theme = pass ? "dark" : "light";
      selectSession("");
      await refresh(true);
      selectSession("8b2d4f60");
      await settle();
      OPEN.add("kids:8b2d4f60"); OPEN.add("fdrest:8b2d4f60"); OPEN.add("wk:8b2d4f60"); OPEN.add("q:8b2d4f60:T5"); OPEN.add("rf:8b2d4f60");
      renderSessions(CURRENT);
      el("log-feed").querySelectorAll(".le").forEach(function (n) { n.classList.add("open"); });
      var markup = drawn();
      var theme = pass ? "dark" : "light";
      check("hostile answers (" + theme + "): no tag, handler, style or address of theirs in what the new pieces draw",
        HOSTILE.check(markup).length === 0, HOSTILE.check(markup).slice(0, 3).join(" / "));
      check("hostile answers (" + theme + "): their words were drawn, as text, on the card, in the log, its files and the footer",
        HOSTILE.shown(el("sessions-cards").innerHTML) > 5 && HOSTILE.shown(el("log-feed").innerHTML) > 10 &&
        HOSTILE.shown(el("foot-in").innerHTML) > 2 && el("log-feed").querySelectorAll(".le").length >= 8,
        [HOSTILE.shown(el("sessions-cards").innerHTML), HOSTILE.shown(el("log-feed").innerHTML), HOSTILE.shown(el("foot-in").innerHTML)].join(" "));
      var links = document.querySelectorAll("#sessions-cards a[href], #log-feed a[href], #foot-in a[href], #one-head a[href]");
      check("hostile answers (" + theme + "): no text of theirs became a link; every link is one the dashboard built to a place of its own",
        links.every(function (a) { var h = a.getAttribute("href"); return /^#\//.test(h) && h.indexOf(HOSTILE.MARK) < 0 && !/javascript:|\.\./i.test(h); }),
        links.map(function (a) { return a.getAttribute("href"); }).filter(function (h) { return !/^#\//.test(h) || h.indexOf(HOSTILE.MARK) >= 0; }).join(" "));
      // the new pieces: the context and spend cells, the model, the title, the helpers, working on, the files, the log, and
      // the footer's repository, usage and choices cells
      var wh = document.querySelector("#sessions-cards .card.open .where");
      check("hostile answers (" + theme + "): where we are is drawn as text, capped, under a line that shows no time it cannot read",
        !!wh && HOSTILE.shown(wh.querySelector(".rf").innerHTML) > 0 && wh.querySelector(".rf").textContent.length <= 4000 &&
        text(wh.querySelector(".rfsrc")) === "where we are · its reply of —" &&
        document.querySelectorAll("#sessions-cards .card.open .row.qtask.open .qitem").length === 2,
        wh && text(wh.querySelector(".rfsrc")));
      var texts = [], roots = all("#sessions-cards .tk, #one-head .tk, #one-acts .tk, #sessions-cards .mdl, #sessions-cards .ttl, #sessions-cards .kid, " +
        "#sessions-cards .files2, #sessions-cards #one-files, #sessions-cards .where, #sessions-cards .row.qtask, #sessions-cards .hd .sd")
        .concat([el("log-feed"), el("log-head"), el("log-aside")])
        .concat(el("foot-in").querySelectorAll(".fc").filter(function (c) { return /^(?:repo|private|last commit|commits|usage|extra|address|sign-in|session detail)/.test(text(c.querySelector(".fk"))); }));
      roots.forEach(function (root) {
        DOM.walk(root, function (n) { if (n.nodeType === 3) texts.push(n.data); if (n.nodeType === 1) Object.keys(n.attributes).forEach(function (k) { texts.push(n.attributes[k]); }); });
      });
      check("hostile answers (" + theme + "): no control character or mark that turns text around reaches the document from a new piece",
        roots.length > 10 && texts.every(function (t) { return !/[\u0000-\u0008\u000b-\u001f\u007f-\u009f\u200e\u200f\u2028-\u202e\u2066-\u2069]/.test(t); }));
      var ttl = document.querySelector("#sessions-cards .card.open .names .ttl");
      check("hostile answers (" + theme + "): a title of 100 kB is cut to one line of 120 characters; a log entry to its cap",
        !!ttl && ttl.textContent.length <= 120 &&
        el("log-feed").querySelectorAll(".lx").every(function (n) { return n.textContent.length <= 60200; }) &&
        el("foot-in").querySelectorAll(".fv").every(function (n) { return n.textContent.length <= 400; }));
      check("hostile answers (" + theme + "): nothing reads undefined, NaN or null, and nothing threw", !NEVER.test(drawn()) && DOM.errors.length === 0,
        DOM.errors.slice(0, 2).join(" / "));
    }
    document.documentElement.dataset.theme = "light";

    // a hostile id never reaches a request: the log is asked for only by an id the state holds in the shape of one
    var reqs = DOM.requests.filter(function (r) { return r.url.indexOf("/api/session/") === 0; });
    check("every request for a log or files names a session id the dashboard checked, and nothing else",
      reqs.length > 0 && reqs.every(function (r) { return /^\/api\/session\/(?:log|files)\?session=[0-9a-z]{8}(?:&before=\d+)?$/.test(r.url); }),
      reqs.map(function (r) { return r.url; }).filter(function (u) { return !/^\/api\/session\/(?:log|files)\?session=[0-9a-z]{8}(?:&before=\d+)?$/.test(u); }).join(" "));

    var failed = results.filter(function (r) { return !r.ok; }).length;
    say((failed ? "failed " : "ok ") + (failed || results.length));
    return failed;
  }

  return run();
})();
