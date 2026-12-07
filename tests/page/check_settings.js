// world: kit.js core.js home.js settings.js start.js
// The settings view: opened by the gear, three groups; the title saved on Enter and the accent on a press, each judged
// as the dashboard's other writes; this machine's choices and the kit shown with the command that changes each.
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
  function copy(value) { return JSON.parse(JSON.stringify(value)); }
  function posts() {
    return DOM.requests.filter(function (r) { return r.url === "/api/settings" && r.method === "POST"; })
      .map(function (r) { return JSON.parse(r.body); });
  }
  function states() { return DOM.requests.filter(function (r) { return r.url === "/api/state"; }).length; }
  // the rows of one group, as `label: text`
  function rows(id) {
    var dl = el(id), out = [], dts = dl ? dl.querySelectorAll("dt") : [];
    dts.forEach(function (dt) { out.push(text(dt) + ": " + text(dt.nextSibling)); });
    return out;
  }
  function box() { return document.querySelector("[data-setmark]"); }
  function swatch(name) { return document.querySelector('[data-setaccent="' + name + '"]'); }
  async function tick() { DOM.advance(0); await DOM.settle(); DOM.advance(0); await DOM.settle(); }
  async function again() { await refresh(true); await tick(); }
  function enter(node) { DOM.fire(node, "keydown", { key: "Enter" }); }
  function press(node) {
    DOM.fire(node, "pointerdown", { isPrimary: true, pointerType: "mouse" });
    DOM.fire(node, "pointerup", { isPrimary: true, pointerType: "mouse" });
    node.click();
  }
  function chips(label) {
    var dt = el("set-project").querySelectorAll("dt").filter(function (d) { return text(d) === label; })[0];
    return dt ? dt.nextSibling.querySelectorAll(".chip").map(text).join(" ") + " · " + text(dt.nextSibling.querySelector(".dim")) : "";
  }
  var STATE = FIXTURES["state.json"];

  async function run() {
    await DOM.settle();
    await tick();
    el("tab-settings").click();
    await tick();
    check("the gear opens the settings view and names it in the address, every other view hidden",
      DOM.visible(el("p-settings")) && !DOM.visible(el("view-board")) && location.hash === "#settings" &&
      el("tab-settings").getAttribute("aria-selected") === "true", location.hash);
    var heads = el("p-settings").querySelectorAll(".set-grp > .sh").map(function (h) { return text(h.firstChild); });
    check("three groups in the command's order: this project, this machine, the kit",
      heads.join("|") === "this project|this machine|the kit" && text(el("p-settings").querySelector(".ph .label")) === "Settings",
      heads.join("|"));

    var i = box();
    check("the title's box holds the header's word, the folder's name as its placeholder, 40 characters at most",
      i && i.value === STATE.project.mark && i.getAttribute("placeholder") === STATE.project.title &&
      i.getAttribute("maxlength") === "40", i && i.value);
    var names = document.querySelectorAll("[data-setaccent]").map(function (b) { return b.getAttribute("data-accent"); });
    check("one swatch per accent, in the kit's order, each carrying its own name to colour it",
      names.join(" ") === "carmine vermillion ochre green teal indigo" &&
      document.querySelectorAll("[data-setaccent]").every(function (b) { return b.getAttribute("data-setaccent") === b.getAttribute("data-accent"); }),
      names.join(" "));
    var on = document.querySelectorAll(".set-sw.on").map(function (b) { return b.getAttribute("data-accent"); });
    check("the chosen accent is marked and pressed, the others not",
      on.join() === "carmine" && swatch("carmine").getAttribute("aria-pressed") === "true" &&
      swatch("teal").getAttribute("aria-pressed") === "false", on.join());
    var types = chips("task types"), pieces = chips("pieces");
    check("the task types and the pieces are text, each with the step that changes them",
      types === STATE.task_types.join(" ") + " · " + SET_TYPES_WHY &&
      pieces === "rules tasks ideas reporting dashboard roles · " + SET_PIECES_WHY.replace("%h", "demo") &&
      el("set-project").querySelectorAll("button:not([data-setaccent]), input").length === 0, types + " | " + pieces);

    var machine = rows("set-machine");
    check("this machine: the address, the sign-in, the session detail and the service, each with its value",
      machine.map(function (r) { return r.split(":")[0]; }).join("|") === "address|sign-in|session detail|service" &&
      machine[0].indexOf("address: new each start") === 0 && machine[1].indexOf("sign-in: until it stops") === 0 &&
      machine[2].indexOf("session detail: off") === 0 && machine[3].indexOf("service: not installed") === 0, machine.join(" | "));
    var copies = el("set-machine").querySelectorAll("[data-copy]").map(function (b) { return b.getAttribute("data-copy"); });
    check("each row says the command that changes it, with a button that copies it",
      copies.join(" | ") === "demo settings set dashboard.port=pick | demo settings set dashboard.port=pick dashboard.remember=yes" +
      " | demo settings set reads.claude_code=yes | demo dashboard service install" &&
      el("set-machine").querySelectorAll("code.set-cmd").length === 4, copies.join(" | "));
    check("the page changes none of them: no box, no swatch, no write control in this group",
      el("set-machine").querySelectorAll("input, [data-setaccent], [data-setmark]").length === 0);
    copies[0] && el("set-machine").querySelector("[data-copy]").click();
    await tick();
    check("a copy button puts its command on the clipboard", DOM.copied[DOM.copied.length - 1] === copies[0]);

    var kit = rows("set-kit");
    check("the kit: the installed version and its date, the version the project was set up with, the state's sentence",
      kit[0] === "installed: v" + STATE.kit.version + " · released " + STATE.kit.released + " · installed on this machine" &&
      kit[1].indexOf("set up with: v" + STATE.kit.project_version) === 0 && kit[2] === "state: " + SET_KIT_QUIET, kit.join(" | "));
    var links = el("set-kit").querySelectorAll("a.d-out");
    check("and a link to the release's page and to every release, their addresses held off the link",
      links.length === 2 && links[0].getAttribute("data-address") === STATE.kit.release_url &&
      links[1].getAttribute("data-address") === STATE.kit.releases_url &&
      links.every(function (a) { return !a.hasAttribute("href"); }), links.map(function (a) { return a.getAttribute("data-address"); }).join());

    // this machine's choices turned on
    var reads = FIXTURES["state.reads.json"];
    DOM.routes["/api/state"] = reads;
    await again();
    machine = rows("set-machine");
    var port = reads.choices["dashboard.port"];
    check("a fixed port, a remembered sign-in and the reading on are shown as such",
      machine[0].indexOf("address: fixed · port " + port) === 0 && machine[1].indexOf("sign-in: kept 30 days") === 0 &&
      machine[2].indexOf("session detail: on") === 0, machine.join(" | "));
    var withService = copy(reads);
    withService.choices.service = true;
    DOM.routes["/api/state"] = withService;
    await again();
    machine = rows("set-machine");
    check("with the login service, the address is always on and the service row says how to remove it",
      machine[0].indexOf("address: always on · port " + port) === 0 && machine[3].indexOf("service: installed") === 0 &&
      machine[3].indexOf("demo dashboard service remove") >= 0, machine.join(" | "));
    var said = copy(STATE);
    said.kit.sentences = ["This project was set up with the kit 0.2.0, newer than the installed kit, 0.1.0."];
    DOM.routes["/api/state"] = said;
    await again();
    check("a sentence of the release's state is shown in place of the quiet one",
      rows("set-kit")[2] === "state: " + said.kit.sentences[0], rows("set-kit")[2]);
    DOM.routes["/api/state"] = STATE;
    await again();

    // the title: Enter saves, an unchanged word sends nothing, one too long is refused here
    i = box();
    var sent = posts().length, asked = states();
    i.focus();
    enter(i);
    await tick();
    check("Enter on an unchanged title sends nothing", posts().length === sent);
    i.value = new Array(42).join("x");
    DOM.fire(i, "input");
    enter(i);
    await tick();
    check("a title over 40 characters is refused before it is sent, and says why",
      posts().length === sent && i.classList.contains("bad") && el("toast").textContent === SET_TITLE_LONG, el("toast").textContent);
    i.value = "  Field notes ";
    DOM.fire(i, "input");
    var asking = states();
    enter(i);
    await tick();
    var last = posts()[posts().length - 1];
    check("Enter sends the title, trimmed, as the one setting named mark",
      posts().length === sent + 1 && last.name === "mark" && last.value === "Field notes" && Object.keys(last).length === 2,
      JSON.stringify(last));
    check("and the state is asked again at once, so the header shows it without a reload", states() > asking);
    check("the box is on again and no longer marked bad", !box().disabled && !box().classList.contains("bad"));
    i = box();
    i.value = "";
    DOM.fire(i, "input");
    enter(i);
    await tick();
    last = posts()[posts().length - 1];
    check("an empty box sends an empty title, which shows the folder's name", last.name === "mark" && last.value === "");

    // the title's box is not drawn again while it holds the focus or words not saved
    i = box();
    i.focus();
    i.value = "half typed";
    DOM.fire(i, "input");
    var changed = copy(STATE);
    changed.project.mark = "another word";
    DOM.routes["/api/state"] = changed;
    await again();
    check("a refresh leaves the box being typed into as it is", box() === i && i.value === "half typed");
    i.blur();
    await again();
    check("and still while it holds words not saved", box() === i && i.value === "half typed");
    DOM.fire(i, "keydown", { key: "Escape" });
    check("Escape puts the saved word back", i.value === "another word", i.value);
    await again();
    check("then the box is drawn again from the state", box().getAttribute("value") === "another word");
    DOM.routes["/api/state"] = STATE;
    await again();

    // the accent: a press saves it, judged as the dashboard's other writes
    DOM.advance(2000);
    sent = posts().length;
    asking = states();
    press(swatch("teal"));
    await tick();
    last = posts()[posts().length - 1];
    check("a press on a swatch sends that accent by name", posts().length === sent + 1 && last.name === "accent" &&
      last.value === "teal", JSON.stringify(last));
    check("and asks the state again, so the colour changes at once", states() > asking);
    var teal = copy(STATE);
    teal.project.accent = "teal";
    DOM.routes["/api/state"] = teal;
    await again();
    check("the new accent is marked once the state names it", document.querySelectorAll(".set-sw.on").length === 1 &&
      swatch("teal").classList.contains("on"));
    sent = posts().length;
    press(swatch("ochre"));
    await tick();
    check("a press within 600 ms of the swatches being drawn sends nothing and says why",
      posts().length === sent && el("toast").textContent === MOVED, el("toast").textContent);
    DOM.advance(2000);
    press(swatch("teal"));
    await tick();
    check("a press on the accent in force sends nothing", posts().length === sent);
    var green = copy(STATE);
    green.project.accent = "green";
    DOM.routes["/api/state"] = green;
    await again();
    swatch("indigo").click();
    await tick();
    check("a click with no press of its own, just after a draw, sends nothing", posts().length === sent);
    DOM.advance(2000);
    DOM.fire(swatch("indigo"), "pointerdown", { isPrimary: true, pointerType: "mouse" });
    var held = swatch("indigo");
    DOM.fire(held, "pointerup", { isPrimary: true, pointerType: "mouse" });
    DOM.routes["/api/state"] = STATE;
    await again();
    held.click();
    await tick();
    check("a press whose swatch was drawn again before the click sends nothing", posts().length === sent);

    // a refusal: said in the toast, the control on again
    DOM.advance(2000);
    DOM.routes["/api/settings"] = { refuse: "bad-request" };
    press(swatch("green"));
    await tick();
    check("a refused write says the dashboard's sentence and leaves the swatch on",
      el("toast").textContent === Kit.sentence("bad-request") && !swatch("green").disabled, el("toast").textContent);
    DOM.routes["/api/settings"] = FIXTURES["writes.json"]["/api/settings"].answer;

    // the hostile draw
    var hostile = HOSTILE.answer(STATE, function (path) { return path === "v" || path === "now"; });
    DOM.routes["/api/state"] = hostile;
    await again();
    var markup = el("p-settings").innerHTML;
    var found = HOSTILE.check(markup);
    check("every string of the state made hostile draws no tag, attribute or address of its own",
      found.length === 0, found.slice(0, 3).join(" | "));
    check("and the hostile text reached the draw, as text", HOSTILE.shown(markup) > 0);
    check("a hostile accent is no class, no swatch and no name: carmine is marked",
      document.querySelectorAll(".set-sw.on").map(function (b) { return b.getAttribute("data-accent"); }).join() === "carmine");
    check("a hostile release address draws no link", el("set-kit").querySelectorAll("a").length === 0);
    DOM.routes["/api/state"] = STATE;
    await again();
    check("no draw wrote to the console", DOM.errors.length === 0, DOM.errors.join(" | "));
    return results.filter(function (r) { return !r.ok; }).length;
  }

  return run().then(function (failed) { say(failed ? "failed " + failed : "ok " + results.length); return failed; },
    function (error) {
      check("the checks ran to the end", false, error && error.stack ? error.stack : String(error));
      say("failed 1");
      return 1;
    });
})();
