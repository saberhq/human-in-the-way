// world: kit.js reader.js
// The reader's container's checks, in their own stand-in document: one line per check, then "ok N" or "failed N".
var PAGE_DONE = (function () {
  "use strict";

  var say = typeof print === "function" ? print : console.log;
  var results = [];
  var HTML = FIXTURES["task.T3.json"].task.html;
  var PATH = "tasks/T3.md";

  function check(name, ok, detail) {
    results.push({ name: name, ok: !!ok });
    say((ok ? "pass  " : "FAIL  ") + name + (ok || detail === undefined ? "" : "  (" + detail + ")"));
  }

  function byId(root, id) {
    return DOM.find(root, function (n) { return n.getAttribute("id") === id; })[0] || null;
  }

  function linkTo(root, href) {
    return DOM.find(root, function (n) { return n.tagName === "A" && n.getAttribute("href") === href; })[0] || null;
  }

  async function run() {
    var place = document.createElement("div");
    document.body.appendChild(place);

    // ------------------------------------------------ the one insertion
    var before = DOM.html.length;
    var box = App.reader(place, HTML, { path: PATH });
    check("the container takes the file's HTML through the counted setter, once",
      DOM.html.length === before + 1 && DOM.html[DOM.html.length - 1] === HTML);
    check("the file sits in one div whose class starts with s-, alone in its place",
      place.children.length === 1 && place.children[0] === box && box.tagName === "DIV" && /^s-/.test(box.className));
    var second = App.reader(place, HTML, { path: PATH });
    check("each call inserts once more and replaces what was there",
      DOM.html.length === before + 2 && place.children.length === 1 && place.children[0] === second && second !== box);

    // ------------------------------------------------ an anchor from the options
    box = App.reader(place, HTML, { path: PATH, anchor: "md-goal" });
    check("an anchor from the options is scrolled to once the text is in", byId(box, "md-goal").scrolled === 1);
    box = App.reader(place, HTML + "<p id=\"plain-id\">x</p>", { anchor: "plain-id" });
    check("an anchor that does not carry the files' prefix is not scrolled to", byId(box, "plain-id").scrolled === 0);
    var stray = document.createElement("p");
    stray.setAttribute("id", "md-elsewhere");
    document.body.appendChild(stray);
    App.reader(place, HTML, { anchor: "md-elsewhere" });
    check("an anchor outside the container is not scrolled to", stray.scrolled === 0);
    var twin = document.createElement("div");
    document.body.insertBefore(twin, place);
    App.reader(twin, HTML, { path: PATH });
    box = App.reader(place, HTML, { path: PATH, anchor: "md-where" });
    check("with the same file open in another place, the anchor scrolls in this container",
      byId(box, "md-where").scrolled === 1 && byId(twin, "md-where").scrolled === 0);
    App.reader(twin, "");

    // ------------------------------------------------ clicks
    box = App.reader(place, "<p><a href=\"#md-goal\">Goal</a></p><h2 id=\"md-goal\">Goal</h2>", {});
    window.location.hash = "#/task/T3";
    var click = DOM.fire(linkTo(box, "#md-goal"), "click");
    check("a plain click on a #md- link scrolls to it and does not change the route",
      click.defaultPrevented && byId(box, "md-goal").scrolled === 1 && window.location.hash === "#/task/T3");

    box = App.reader(place, HTML, { path: PATH });
    click = DOM.fire(linkTo(box, "#/doc/tasks/T3.md#md-context"), "click");
    check("a plain click on the open file's own heading link scrolls in place",
      click.defaultPrevented && byId(box, "md-context").scrolled === 1);
    check("a plain click on a link to another page is left to the router",
      !DOM.fire(linkTo(box, "#/doc/docs/sensor-drift.md"), "click").defaultPrevented &&
      !DOM.fire(linkTo(box, "#/task/T5"), "click").defaultPrevented &&
      !DOM.fire(linkTo(box, "#/ask/A7"), "click").defaultPrevented);
    var self = linkTo(box, "#/doc/tasks/T3.md#md-where");
    var modified = [{ metaKey: true }, { ctrlKey: true }, { shiftKey: true }, { button: 1 }].map(function (extra) {
      return DOM.fire(self, "click", extra).defaultPrevented;
    });
    check("a modified click (Cmd, Ctrl, Shift, middle button) is left to the browser",
      modified.every(function (prevented) { return !prevented; }) && byId(box, "md-where").scrolled === 0);

    box = App.reader(place, HTML, {});
    check("without the file's path, its own heading link is left to the router",
      !DOM.fire(linkTo(box, "#/doc/tasks/T3.md#md-context"), "click").defaultPrevented);

    var outside = "<p><a class=\"d-out\" href=\"https://example.org/#md-goal\" target=\"_blank\" " +
      "rel=\"noopener noreferrer\">a site</a></p><h2 id=\"md-goal\">Goal</h2>";
    box = App.reader(place, outside, { path: PATH });
    var out = DOM.find(box, function (n) { return n.getAttribute("data-address") === "https://example.org/#md-goal"; })[0];
    check("an outside link holds no address in href until it is followed, and is still a link a key reaches",
      out && !out.hasAttribute("href") && out.getAttribute("tabindex") === "0" && out.getAttribute("role") === "link" &&
      out.getAttribute("title") === "https://example.org/#md-goal");
    var during = [];
    var watch = function (event) { during.push(event.type + " " + out.getAttribute("href")); };
    ["click", "auxclick", "contextmenu", "pointerdown"].forEach(function (type) { place.addEventListener(type, watch); });
    DOM.fire(out, "pointerdown");
    click = DOM.fire(out, "click");
    check("an outside link is left to the browser, its target and rel untouched",
      !click.defaultPrevented && byId(box, "md-goal").scrolled === 0 && out.getAttribute("target") === "_blank" &&
      out.getAttribute("rel") === "noopener noreferrer");
    check("pressing it lends no address; a click lends it for the browser's own handling, and it is taken back after",
      during.join("|") === "pointerdown null|click https://example.org/#md-goal" && out.getAttribute("href") !== null &&
      (DOM.advance(0), !out.hasAttribute("href")), during.join("|"));
    during.length = 0;
    DOM.fire(out, "auxclick", { button: 1 });
    DOM.fire(out, "contextmenu", { button: 2 });
    DOM.advance(0);
    var key = DOM.fire(out, "keydown", { key: "Enter" });
    check("a middle click, the context menu and Enter on the link each lend the address, Enter as a click",
      during.join("|") === "auxclick https://example.org/#md-goal|contextmenu https://example.org/#md-goal|" +
      "click https://example.org/#md-goal" && key.defaultPrevented && (DOM.advance(0), !out.hasAttribute("href")),
      during.join("|"));
    var titled = App.reader(place, "<p><a class=\"d-out\" href=\"https://example.org/\" title=\"the help\">x</a></p>", {});
    check("a title the file gave is kept", DOM.find(titled, function (n) { return n.tagName === "A"; })[0].getAttribute("title") === "the help");

    // ------------------------------------------------ nothing to show
    before = DOM.html.length;
    var none = App.reader(place, "", { path: PATH });
    check("an empty html empties the place and inserts nothing",
      none === null && DOM.html.length === before && place.childNodes.length === 0);
    App.reader(place, HTML, { path: PATH });
    App.reader(place, null);
    App.reader(place, 5);
    App.reader(place, { html: HTML });
    check("html that is not a string empties the place and inserts nothing",
      DOM.html.length === before + 1 && place.childNodes.length === 0);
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
