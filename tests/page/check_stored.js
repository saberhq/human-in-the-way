// world: page/stored_hostile.js kit.js core.js reader.js dbview.js docview.js home.js tasks.js ideas.js docs.js lookup.js start.js
// What the dashboard reads back from the browser's storage is checked before use: every key holding a value of the
// wrong type or shape, hostile text, an object with a `length` or the name `__proto__`, and each tab still draws.
var PAGE_DONE = (function () {
  "use strict";

  var say = typeof print === "function" ? print : function () {};
  var results = [];

  function check(name, ok, detail) {
    results.push({ name: name, ok: !!ok });
    say((ok ? "pass  " : "FAIL  ") + name + (ok || detail === undefined ? "" : "  (" + detail + ")"));
  }

  function el(id) { return document.getElementById(id); }
  function text(node) { return node ? node.textContent : ""; }
  function clean(node) { return HOSTILE.check(node ? node.innerHTML : ""); }

  async function run() {
    await DOM.settle();
    DOM.advance(0);
    await DOM.settle();
    var theme = document.documentElement.getAttribute("data-theme");
    check("a stored theme that is neither word leaves the theme light or dark", theme === "light" || theme === "dark", theme);
    check("a stored pick of a session that is no session id never reaches the address", location.hash.indexOf(HOSTILE.MARK) < 0, location.hash);
    var board = clean(el("view-board"));
    check("the Board draws, and no stored text breaks out of its markup",
      el("asks-rows").children.length > 0 && board.length === 0 && DOM.errors.length === 0, board.concat(DOM.errors).join(" | "));
    check("a stored fold of the wrong type changes nothing: each panel stands as the dashboard starts it",
      !el("p-asks").classList.contains("shut") && el("p-flags").classList.contains("shut"));
    check("a stored chip of the wrong type is not a chip", Array.from(ASK_T).every(function (t) { return typeof t === "string"; }) &&
      !/\[object Object\]/.test(text(el("home-tids"))) &&
      clean(el("home-tids")).length === 0);

    el("tab-tasks").click();
    await DOM.settle();
    var tasks = clean(el("p-tasks"));
    check("the Tasks tab draws from a saved view of the wrong shape, grouped and sorted as it starts",
      el("p-tasks").querySelectorAll(".dbrow").length > 0 && tasks.length === 0 && DOM.errors.length === 0 &&
      !/\[object Object\]/.test(text(el("p-tasks"))), tasks.concat(DOM.errors).join(" | "));

    el("tab-ideas").click();
    await DOM.settle();
    var ideas = clean(el("p-ideas"));
    check("the Ideas tab draws from a saved view that is not JSON",
      el("p-ideas").querySelectorAll(".dbrow").length > 0 && ideas.length === 0 && DOM.errors.length === 0, ideas.concat(DOM.errors).join(" | "));

    el("tab-docs").click();
    await DOM.settle();
    DOM.advance(0);
    await DOM.settle();
    var docs = clean(el("docview"));
    var lead = el("docview").querySelector(".dv-lead");
    check("the Docs landing draws from recent files, places and pins of the wrong types",
      !!el("docview").querySelector(".dv-home") && docs.length === 0 && DOM.errors.length === 0, docs.concat(DOM.errors).join(" | "));
    check("the file read last leads, at its kept section, its text drawn as text",
      !!lead && lead.getAttribute("data-path") === "tasks/T3.md" && /at § /.test(text(lead)) &&
      HOSTILE.shown(lead.innerHTML) > 0, lead ? text(lead) : "no lead");
    var paths = el("docview").querySelectorAll("[data-path]").map(function (a) { return a.getAttribute("data-path"); });
    check("no row is drawn for `__proto__`, an object or a number, and no row lacks its path",
      paths.length > 0 && paths.every(function (p) { return /^[a-z]+\/[A-Za-z0-9._-]+\.md$/.test(p); }), paths.join(" "));
    check("no section is kept for a place whose text is not a string",
      !/\[object Object\]|undefined/.test(text(el("docview"))));
    check("a stored choice of open groups that is not true or false opens no group past the first",
      el("docview").querySelectorAll(".dv-groups .dv-g").map(function (g) { return g.hasAttribute("open") ? 1 : 0; }).join("") === "10000",
      el("docview").querySelectorAll(".dv-groups .dv-g").map(function (g) { return (g.hasAttribute("open") ? 1 : 0) + g.getAttribute("data-key"); }).join(" "));
    check("a rails choice of the wrong shape leaves both rails open",
      !el("docview").querySelector(".dv-no-files") && !el("docview").querySelector(".dv-no-side"));
    el("tab-board").click();
    await DOM.settle();
    check("no script error", DOM.errors.length === 0, DOM.errors.join(" | "));
    return results.filter(function (r) { return !r.ok; }).length;
  }

  return run().then(function (failed) { say(failed ? "failed " + failed : "ok " + results.length); return failed; });
})();
