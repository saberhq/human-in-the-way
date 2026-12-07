// The kit's glue: every request, the three answers made into one state, the views' adapters, safe styles, the names.
var Kit = (function () {
  "use strict";

  var TOKEN_KEY = "dashboard-token";
  var HEADER_KEY = "dashboard-header";
  var LOADS = { state: "/api/state", tasks: "/api/tasks", ideas: "/api/ideas" };

  var CODES = ["not-signed-in", "bad-host", "bad-origin", "not-found", "bad-method", "too-large", "bad-request",
    "unknown-id", "not-allowed", "paused", "off", "busy", "failed", "bad-pref", "prefs-full", "has-open-question"];
  var UNREACHABLE = "unreachable";
  var SENTENCES = {
    "not-signed-in": "This tab is not signed in.",
    "bad-host": "The dashboard refused the address this tab used.",
    "bad-origin": "The dashboard refused a request from this tab's address.",
    "not-found": "The dashboard found nothing at that address.",
    "bad-method": "The dashboard refused that kind of request.",
    "too-large": "That is too long to send.",
    "bad-request": "The dashboard could not read that request.",
    "unknown-id": "The records do not know that id.",
    "not-allowed": "That is not allowed for this item.",
    "paused": "The records are paused, so nothing can be saved.",
    "off": "The kit is not turned on in this folder, so nothing can be saved.",
    "busy": "The records are busy; try again in a moment.",
    "failed": "The dashboard failed to do that; try again.",
    "has-open-question": "This session holds a question that waits for you: answer it or close it first.",
    "unreachable": "The dashboard does not answer; it may have stopped."
  };
  var SIGNED_OUT = "This tab is no longer signed in: start the dashboard again from the terminal.";
  var WORKER = "A service worker had taken over this address, so the dashboard will not run here. " +
    "It has been removed: start the dashboard again.";
  var STORE_OFF = "The kit is not turned on in this folder, so nothing is recorded.";
  var STORE_PAUSED = "The records are paused: nothing is saved until the tool's doctor command finds no problem.";
  var SKIPPED_ONE = "One line of the records could not be read and was skipped.";
  var SKIPPED_MANY = " lines of the records could not be read and were skipped.";
  var UNTITLED = "Dashboard";
  var TITLE_JOIN = " · ";
  var UNSENT = "Words typed here and not sent:";
  var NOT_SAVED = "not saved";
  var MARK_MAX = 40;
  // The accents the dashboard's sheets name, in config.py's order; the first is the one shown when none is named.
  var ACCENTS = ["carmine", "vermillion", "ochre", "green", "teal", "indigo"];

  // What the server keeps of this tab's own keys: a name, a value, and the limits of each.
  var PREFS = "/api/prefs";
  var PREF_NAME = /^[a-z][a-z0-9._-]{0,63}$/;
  var PREF_VALUE_MAX = 8192;
  // half of a surrogate pair standing alone
  var LONE = /[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?:^|[^\uD800-\uDBFF])[\uDC00-\uDFFF]/;

  var adapters = [];
  var signedOut = false;
  var stops = [];
  var unsentFns = [];

  // ---------------------------------------------------------------- what the browser keeps

  function storage(name) {
    try {
      return window[name] || null;
    } catch (refused) {
      return null;
    }
  }

  // The sign-in keeps the token in the origin's storage under a key that names the port: every launch has its own.
  function session(key) {
    var store = storage("localStorage");
    if (!store) return "";
    try {
      return store.getItem(key + "-" + ((window.location && window.location.port) || "")) || "";
    } catch (refused) {
      return "";
    }
  }

  // The handle, read from the name of the header the sign-in stored: `X-<Handle>-Token`.
  function handle() {
    var m = /^X-([A-Za-z][A-Za-z0-9]*)-Token$/.exec(session(HEADER_KEY));
    return m ? m[1].toLowerCase() : "";
  }

  // ---------------------------------------------------------------- the server

  function sentence(code) {
    return Object.prototype.hasOwnProperty.call(SENTENCES, code) ? SENTENCES[code] : SENTENCES.failed;
  }

  function call(method, path, body, keep) {
    if (signedOut) return Promise.reject({ code: "not-signed-in", status: 401 });
    if (typeof path !== "string" || path.indexOf("/api/") !== 0) return Promise.reject({ code: "bad-request", status: 0 });
    var token = session(TOKEN_KEY);
    var header = session(HEADER_KEY);
    if (!token || !header) {
      signOut();
      return Promise.reject({ code: "not-signed-in", status: 401 });
    }
    var headers = {};
    headers[header] = token;
    var init = { method: method, headers: headers, credentials: "same-origin", cache: "no-store" };
    if (keep) init.keepalive = true;
    if (method === "POST") {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body === undefined ? {} : body);
    }
    var sent;
    try {
      sent = window.fetch(path, init);
    } catch (broken) {
      return Promise.reject({ code: UNREACHABLE, status: 0 });
    }
    return sent.then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        try { data = JSON.parse(text); } catch (notJson) { data = null; }
        if (res.ok && data !== null && typeof data === "object" && data.ok !== false) return data;
        var code = data && typeof data.error === "string" && CODES.indexOf(data.error) >= 0 ? data.error : "failed";
        if (code === "not-signed-in") signOut();
        throw { code: code, status: res.status };
      });
    }, function () {
      throw { code: UNREACHABLE, status: 0 };
    });
  }

  // A read when `body` is left out, a write with it.
  function api(path, body) {
    return arguments.length < 2 ? call("GET", path) : call("POST", path, body);
  }

  function say(text) {
    if (document.body) document.body.textContent = text;
    sayUnsent();
  }

  // Under the one sentence: the words typed and not sent, each with what it was for, as plain text.
  function sayUnsent() {
    var lines = [];
    unsentFns.forEach(function (fn) {
      try { (fn() || []).forEach(function (x) { if (x && x[1]) lines.push(String(x[0]) + " · " + NOT_SAVED + ": " + String(x[1])); }); }
      catch (ignored) { /* the rest still show */ }
    });
    if (!lines.length || !document.body) return;
    [UNSENT].concat(lines).forEach(function (line) {
      var p = document.createElement("p");
      p.textContent = line;
      document.body.appendChild(p);
    });
  }

  function signOut() {
    if (signedOut) return;
    signedOut = true;
    stops.forEach(function (fn) { try { fn(); } catch (ignored) { /* the rest still stop */ } });
    say(SIGNED_OUT);
  }

  // A service worker that controls the page could read and send anything: remove every one and stop.
  function refuseWorker() {
    var workers = window.navigator && window.navigator.serviceWorker;
    if (!workers || !workers.controller) return false;
    workers.getRegistrations().then(function (all) {
      all.forEach(function (one) { one.unregister(); });
    });
    signedOut = true;
    stops.forEach(function (fn) { try { fn(); } catch (ignored) { /* the rest still stop */ } });
    say(WORKER);
    return true;
  }

  // ---------------------------------------------------------------- the state

  function storeSentence(store) {
    if (!store || typeof store !== "object") return "";
    var parts = [];
    if (store.state === "off") parts.push(STORE_OFF);
    if (store.state === "paused") parts.push(STORE_PAUSED);
    var skipped = store.skipped_lines;
    if (typeof skipped === "number" && skipped === 1) parts.push(SKIPPED_ONE);
    if (typeof skipped === "number" && skipped > 1) parts.push(skipped + SKIPPED_MANY);
    return parts.join(" ");
  }

  function note(id, text) {
    var el = document.getElementById(id);
    if (!el) return;
    el.textContent = text;
    el.classList.toggle("on", !!text);
  }

  function title(state) {
    var project = state && state.project;
    return project && typeof project.title === "string" ? project.title : "";
  }

  // The header's word: NFKC, no control, format, surrogate, private-use or separator character, single spaces,
  // 40 characters at most; empty until an answer gives one.
  function markOf(state) {
    var project = state && state.project;
    var word = project && typeof project.mark === "string" ? project.mark : "";
    word = word.normalize("NFKC").replace(/[\p{Cc}\p{Cf}\p{Cs}\p{Co}\p{Zl}\p{Zp}]/gu, "").replace(/\s+/g, " ").trim();
    return Array.from(word).slice(0, MARK_MAX).join("");
  }

  // The project's accent as the state names it, on the document's root element; with no name the sheets hold, the first.
  function setAccent(state) {
    var project = state && state.project;
    var name = project && typeof project.accent === "string" ? project.accent : "";
    var root = document.documentElement;
    if (!root) return;
    if (ACCENTS.indexOf(name) >= 0) {
      if (root.getAttribute("data-accent") !== name) root.setAttribute("data-accent", name);
    } else if (root.hasAttribute("data-accent")) {
      root.removeAttribute("data-accent");
    }
  }

  // The records' times are read against the server's clock, so that a pinned clock (a demo, a test) shows true ages.
  var skew = 0;
  function now() { return Date.now() + skew; }

  function base(raw) {
    var named = title(raw.state);
    var served = raw.state && typeof raw.state.now === "string" ? Date.parse(raw.state.now) : NaN;
    skew = isFinite(served) && Math.abs(served - Date.now()) > 5000 ? served - Date.now() : 0;
    return { generated: new Date().toISOString(), title: named, store: raw.state ? raw.state.store || null : null };
  }

  function adapt(fn) {
    if (typeof fn !== "function") throw new Error("an adapter is a function");
    adapters.push(fn);
  }

  // Asks the three answers, keeps them in `Kit.raw`, and builds the state every view's adapter adds to, in order.
  function load() {
    if (signedOut) return Promise.reject({ code: "not-signed-in", status: 401 });
    var names = Object.keys(LOADS);
    return Promise.all(names.map(function (name) { return call("GET", LOADS[name]); })).then(function (answers) {
      var raw = {};
      names.forEach(function (name, i) { raw[name] = answers[i]; });
      Kit.raw = raw;
      setAccent(raw.state);
      var state = base(raw);
      adapters.forEach(function (fn) {
        var made = fn(state, raw);
        if (made && typeof made === "object") state = made;
      });
      Kit.state = state;
      var named = title(raw.state), word = markOf(raw.state);
      document.title = word ? word + TITLE_JOIN + UNTITLED : UNTITLED;
      var mark = document.getElementById("mark");
      if (mark) mark.setAttribute("title", named);
      var wm = document.getElementById("mark-word");
      if (wm && wm.textContent !== word) wm.textContent = word;
      note("store-note", storeSentence(raw.state && raw.state.store));
      note("down", "");
      setTimeout(mirror, 0);
      return state;
    }, function (err) {
      var down = document.getElementById("down");
      if (down && err && err.code !== "not-signed-in") down.textContent = sentence(err.code);
      throw err;
    });
  }

  // ---------------------------------------------------------------- the server's copy of this tab's keys

  var held = null;      // what the server last held, name → value; null until it has answered once
  var tried = {};       // the value last sent for a name that the server refused: not sent again until it changes
  var asked = false;
  var pushing = false;

  function prefix() { return (handle() || "kit") + "."; }
  function own(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }

  // This tab's own keys and their values, the prefix taken off; null when the browser keeps nothing.
  function mine() {
    var store = storage("localStorage"), out = {}, pre = prefix();
    if (!store) return null;
    try {
      for (var i = 0; i < store.length; i++) {
        var key = store.key(i);
        if (typeof key === "string" && key.indexOf(pre) === 0) out[key.slice(pre.length)] = String(store.getItem(key));
      }
    } catch (refused) {
      return null;
    }
    return out;
  }

  // The server's answer, as text: the names and values inside the limits, and nothing else.
  function cleanPrefs(answer) {
    var prefs = answer && typeof answer.prefs === "object" && answer.prefs && !Array.isArray(answer.prefs) ? answer.prefs : {};
    var out = {};
    Object.keys(prefs).forEach(function (name) {
      var value = prefs[name];
      if (PREF_NAME.test(name) && typeof value === "string" && value.length <= PREF_VALUE_MAX && !LONE.test(value)) out[name] = value;
    });
    return out;
  }

  // Sends, one at a time, each own key whose value is not what the server holds; an empty value for one that is gone.
  function push(keep) {
    if (signedOut || held === null || pushing) return;
    var now = mine();
    if (!now) return;
    var names = Object.keys(now).concat(Object.keys(held).filter(function (n) { return !own(now, n); }));
    var todo = [];
    names.forEach(function (name) {
      var value = own(now, name) ? now[name] : "";
      if (!PREF_NAME.test(name) || value.length > PREF_VALUE_MAX || LONE.test(value)) return;
      if (value === (own(held, name) ? held[name] : "")) { delete tried[name]; return; }
      if (own(tried, name) && tried[name] === value) return;
      todo.push([name, value]);
    });
    if (!todo.length) return;
    pushing = true;
    todo.reduce(function (done, one) {
      return done.then(function () {
        if (signedOut) return null;
        return call("POST", PREFS, { name: one[0], value: one[1] }, keep).then(function () {
          if (one[1] === "") delete held[one[0]]; else held[one[0]] = one[1];
          delete tried[one[0]];
        }, function () { tried[one[0]] = one[1]; });
      });
    }, Promise.resolve()).then(function () { pushing = false; }, function () { pushing = false; });
  }

  // After a draw: asks the server once what it holds, then sends what changed.
  function mirror() {
    if (signedOut) return;
    if (held !== null) { push(false); return; }
    if (asked) return;
    asked = true;
    call("GET", PREFS).then(function (answer) { held = cleanPrefs(answer); push(false); }, function () { /* never asked again */ });
  }

  if (typeof window.addEventListener === "function") window.addEventListener("pagehide", function () { push(true); });
  if (document && typeof document.addEventListener === "function") {
    document.addEventListener("visibilitychange", function () { if (document.visibilityState === "hidden") push(true); });
  }

  // ---------------------------------------------------------------- the reader's tools

  function h(tag, props, children) {
    var el = document.createElement(tag);
    var keys = props ? Object.keys(props) : [];
    for (var i = 0; i < keys.length; i++) {
      var key = keys[i];
      var value = props[key];
      if (value === null || value === undefined || value === false) continue;
      if (/^on./i.test(key) || key === "style" || /html$/i.test(key)) throw new Error("refused property " + key);
      if (key === "class") el.className = String(value);
      else if (key === "text") el.textContent = String(value);
      else el.setAttribute(key, value === true ? "" : String(value));
    }
    if (children !== undefined && children !== null) put(el, children, true);
    return el;
  }

  function put(el, children, keep) {
    if (!keep) el.textContent = "";
    (Array.isArray(children) ? children : [children]).forEach(function (child) {
      if (child === null || child === undefined || child === false) return;
      el.appendChild(typeof child === "object" ? child : document.createTextNode(String(child)));
    });
    return el;
  }

  function encodePath(path) {
    return encodeURIComponent(String(path)).replace(/%2F/gi, "/");
  }

  var href = {
    task: function (id) { return "#/task/" + id; },
    ask: function (id) { return "#/ask/" + id; },
    idea: function (slug) { return "#/idea/" + encodeURIComponent(String(slug)); },
    doc: function (path, anchor) { return "#/doc/" + encodePath(path) + (anchor ? "#" + anchor : ""); }
  };

  return {
    api: api,
    load: load,
    adapt: adapt,
    sentence: sentence,
    raw: null,
    state: null,
    handle: handle,
    accents: ACCENTS.slice(),
    prefix: prefix,
    unsent: function (fn) { if (typeof fn === "function") unsentFns.push(fn); },
    now: now,
    signedIn: function () { return !signedOut && !!session(TOKEN_KEY) && !!session(HEADER_KEY); },
    refuseWorker: refuseWorker,
    signOut: signOut,
    onStop: function (fn) { if (typeof fn === "function") stops.push(fn); },
    href: href,
    h: h,
    put: put
  };
})();

// The reader's three tools, under the name it calls them by.
var App = { h: Kit.h, put: Kit.put, href: Kit.href };
