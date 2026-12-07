// world: page/stored_hostile.js page/stored_time.js kit.js core.js reader.js dbview.js docview.js home.js tasks.js ideas.js docs.js lookup.js start.js
// A kept place in a file is read back with its time between 0 and a day from now, or none, and its heading without
// the marks that reorder text: the Docs landing page draws from any of them.
var PAGE_DONE = (function () {
  "use strict";

  var say = typeof print === "function" ? print : function () {};
  var results = [];

  function check(name, ok, detail) {
    results.push({ name: name, ok: !!ok });
    say((ok ? "pass  " : "FAIL  ") + name + (ok || detail === undefined ? "" : "  (" + detail + ")"));
  }

  function el(id) { return document.getElementById(id); }
  function lead() { return el("docview").querySelector(".dv-lead"); }
  function keep(ts) {
    localStorage.setItem("demo.docs.pos", JSON.stringify({ "tasks/T3.md": { h: "md-goal", t: "goal of the fit", ts: ts } }));
    DOM.fire(el("docview").querySelector("[data-dvhome]"), "click");
  }

  async function run() {
    await DOM.settle();
    DOM.advance(0);
    await DOM.settle();
    el("tab-docs").click();
    await DOM.settle();
    DOM.advance(0);
    await DOM.settle();
    var l = lead();
    check("a kept time before 0 is dropped: the landing page leads with the file, at its section, and no time",
      !!l && l.getAttribute("data-path") === "tasks/T3.md" && !/read /.test(l.textContent) && DOM.errors.length === 0,
      (l ? l.textContent : "no lead") + " " + DOM.errors.join(" | "));
    check("the kept heading is drawn without the mark that reverses the text after it",
      !!l && /at § goal of the fit/.test(l.textContent) && l.textContent.indexOf("‮") < 0);
    keep(Date.now() / 1e3 + 2 * 86400);
    check("so is a kept time two days from now", !!lead() && !/read /.test(lead().textContent) && DOM.errors.length === 0,
      DOM.errors.join(" | "));
    keep(Date.now() / 1e3 - 2 * 3600);
    check("a kept time of two hours ago is shown", !!lead() && /read 2h ago/.test(lead().textContent), lead() ? lead().textContent : "");
    return results.filter(function (r) { return !r.ok; }).length;
  }

  return run().then(function (failed) { say(failed ? "failed " + failed : "ok " + results.length); return failed; },
    function (error) { say("FAIL  the checks ran to the end  (" + error + ")"); say("failed 1"); return 1; });
})();
