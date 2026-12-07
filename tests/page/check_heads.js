// world: kit.js core.js reader.js dbview.js docview.js home.js tasks.js ideas.js docs.js lookup.js start.js
// A section's head in every view says its word and nothing before it: no number, no label id, no empty place for one.
// The header's mark opens the Board as it first shows.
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
  // the text of a head before its word
  function before(head) {
    var out = "", done = false;
    DOM.walk(head, function (n) {
      if (done) return;
      if (n.nodeType === 1 && n.classList.contains("label")) { done = true; return; }
      if (n.nodeType === 3) out += n.data;
    });
    return out.trim();
  }
  function heads(root) { return root.querySelectorAll(".ph").filter(function (h) { return !!h.querySelector(".label"); }); }
  var LABEL = /\d|\b[A-Z]\d/;

  async function run() {
    await DOM.settle();
    var seen = [];
    var views = [["tab-board", "view-board"], ["tab-tasks", "p-tasks"], ["tab-ideas", "p-ideas"], ["tab-docs", "view-docs"]];
    for (var i = 0; i < views.length; i++) {
      el(views[i][0]).click();
      await DOM.settle();
      heads(el(views[i][1])).forEach(function (h) { seen.push([views[i][1], text(h.querySelector(".label")), before(h), h]); });
    }
    var words = seen.map(function (s) { return s[1]; }).join("|");
    check("the views' section heads are found by their words", words === "Sessions|Needs you|Flags|Tasks|Ideas", words);
    var labelled = seen.filter(function (s) { return LABEL.test(s[2]); }).map(function (s) { return s[1] + " after " + s[2]; });
    check("no section head carries a number or a label id before its word", seen.length >= 5 && labelled.length === 0, labelled.join(" | "));
    var spans = document.querySelectorAll(".ph .n, .ph span.n");
    check("no section head keeps a place for a number", spans.length === 0, String(spans.length));
    check("no head of the served page carries a section number", !/<span class="n">\s*0\d\s*<\/span>/.test(PAGE_HTML));

    // ------------------------------------------------ the mark leads home: the Board as it first shows
    var mark = el("mark"), on = function () { return (document.querySelector('.tab[aria-selected="true"]') || {}).id; };
    el("tab-board").click();
    await DOM.settle();
    selectSession("3f9a1c2e");
    ASK_T.add("T3");
    saveAskT();
    el("tab-tasks").click();
    await DOM.settle();
    var plain = DOM.fire(mark, "click");
    await DOM.settle();
    check("a click on the mark, from another view, opens the Board with no session picked and nothing filtered",
      plain.defaultPrevented && on() === "tab-board" && !el("view-board").hidden && el("view-tasks").hidden &&
      HOME_SID === "" && ASK_T.size === 0 && location.hash === "#board", [on(), HOME_SID, ASK_T.size, location.hash].join(" "));
    selectSession("3f9a1c2e");
    var again = DOM.fire(mark, "click");
    await DOM.settle();
    check("and on the Board itself it puts the Board back to its first state", again.defaultPrevented && HOME_SID === "" && on() === "tab-board");
    el("tab-ideas").click();
    var meta = DOM.fire(mark, "click", { metaKey: true }), middle = DOM.fire(mark, "click", { button: 1 });
    check("a ⌘-click or a middle click is the browser's, which opens the Board in a new tab",
      !meta.defaultPrevented && !middle.defaultPrevented && on() === "tab-ideas" && mark.getAttribute("href") === "#board");
    el("tab-board").click();
    await DOM.settle();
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
