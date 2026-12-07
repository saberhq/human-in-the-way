// A stand-in for the browser, just enough for the dashboard's scripts: elements built from markup, selectors, events
// with capture and bubble, storage, timers, and a fetch that answers from the fixtures. FIXTURES and PAGE_HTML are set
// before this file runs. HOSTILE, at the end, is the hostile draw's helper.
var DOM = (function () {
  "use strict";

  var requests = [];
  var timers = [];
  var nextTimer = 1;
  var focused = null;
  var inserted = [];
  var errors = [];
  var copied = [];

  var VOID = /^(area|base|br|col|embed|hr|img|input|link|meta|source|track|wbr)$/;
  var REFUSED_TAGS = /^(script|style|iframe|object|embed|frame|frameset|base|form)$/;

  function Listeners() {
    this.map = {};
  }
  Listeners.prototype.add = function (type, fn, capture) {
    (this.map[type] = this.map[type] || []).push({ fn: fn, capture: !!(capture === true || (capture && capture.capture)) });
  };
  Listeners.prototype.remove = function (type, fn) {
    this.map[type] = (this.map[type] || []).filter(function (one) { return one.fn !== fn; });
  };
  Listeners.prototype.fire = function (target, event, capture) {
    (this.map[event.type] || []).slice().forEach(function (one) {
      if (one.capture === capture) {
        event.currentTarget = target;
        var made = one.fn.call(target, event);
        if (made && typeof made.then === "function") DOM.pendingHandlers.push(made);
      }
    });
  };

  function Event(type, extra) {
    this.type = type;
    this.defaultPrevented = false;
    this.button = 0;
    this.key = "";
    this.repeat = false;
    this.metaKey = this.ctrlKey = this.shiftKey = this.altKey = false;
    var self = this;
    Object.keys(extra || {}).forEach(function (k) { self[k] = extra[k]; });
  }
  Event.prototype.preventDefault = function () { this.defaultPrevented = true; };
  Event.prototype.stopPropagation = function () { this.stopped = true; };

  // ------------------------------------------------------------------ nodes

  function Node() {}
  Node.prototype.childIndex = function () {
    return this.parentNode ? this.parentNode.childNodes.indexOf(this) : -1;
  };
  Object.defineProperty(Node.prototype, "nextSibling", { get: function () {
    var at = this.childIndex();
    return at < 0 ? null : this.parentNode.childNodes[at + 1] || null;
  } });
  Object.defineProperty(Node.prototype, "previousSibling", { get: function () {
    var at = this.childIndex();
    return at <= 0 ? null : this.parentNode.childNodes[at - 1];
  } });
  Object.defineProperty(Node.prototype, "parentElement", { get: function () {
    return this.parentNode && this.parentNode.nodeType === 1 ? this.parentNode : null;
  } });

  function Text(data) {
    this.nodeType = 3;
    this.data = String(data);
    this.parentNode = null;
    this.childNodes = [];
  }
  Text.prototype = Object.create(Node.prototype);
  Object.defineProperty(Text.prototype, "textContent", {
    get: function () { return this.data; },
    set: function (v) { this.data = String(v); }
  });
  Object.defineProperty(Text.prototype, "nodeValue", {
    get: function () { return this.data; },
    set: function (v) { this.data = String(v); }
  });

  function ClassList(el) {
    this.el = el;
  }
  ClassList.prototype.items = function () {
    return (this.el.getAttribute("class") || "").split(/\s+/).filter(Boolean);
  };
  ClassList.prototype.contains = function (c) { return this.items().indexOf(c) >= 0; };
  ClassList.prototype.add = function () {
    var items = this.items();
    Array.prototype.forEach.call(arguments, function (c) { if (items.indexOf(c) < 0) items.push(c); });
    this.el.setAttribute("class", items.join(" "));
  };
  ClassList.prototype.remove = function () {
    var gone = Array.prototype.slice.call(arguments);
    this.el.setAttribute("class", this.items().filter(function (x) { return gone.indexOf(x) < 0; }).join(" "));
  };
  ClassList.prototype.toggle = function (c, force) {
    var on = force === undefined ? !this.contains(c) : !!force;
    if (on) this.add(c); else this.remove(c);
    return on;
  };

  // The style object: properties set through it are kept; a `style` attribute is refused, as the policy drops it.
  function Style() {}
  Style.prototype.setProperty = function (name, value) { this[name] = String(value); };
  Style.prototype.getPropertyValue = function (name) { return this[name] || ""; };
  Object.defineProperty(Style.prototype, "cssText", { get: function () { return ""; }, set: function () {} });

  function dash(name) {
    return name.replace(/[A-Z]/g, function (c) { return "-" + c.toLowerCase(); });
  }

  function Element(tag) {
    this.nodeType = 1;
    this.tagName = String(tag).toUpperCase();
    this.childNodes = [];
    this.parentNode = null;
    this.attributes = {};
    this.listeners = new Listeners();
    this.classList = new ClassList(this);
    this.style = new Style();
    this.value = "";
    this.disabled = false;
    this.scrolled = 0;
    this.scrollTop = 0;
    var self = this;
    this.dataset = new Proxy({}, {
      get: function (t, k) {
        if (typeof k !== "string") return undefined;
        var v = self.getAttribute("data-" + dash(k));
        return v === null ? undefined : v;
      },
      set: function (t, k, v) { self.setAttribute("data-" + dash(k), v); return true; },
      has: function (t, k) { return self.hasAttribute("data-" + dash(k)); }
    });
  }
  Element.prototype = Object.create(Node.prototype);
  Element.prototype.setAttribute = function (name, value) {
    name = String(name).toLowerCase();
    if (/^on/.test(name) || name === "style") throw new Error("the stand-in refuses attribute " + name);
    this.attributes[name] = String(value);
  };
  Element.prototype.getAttribute = function (name) {
    name = String(name).toLowerCase();
    return Object.prototype.hasOwnProperty.call(this.attributes, name) ? this.attributes[name] : null;
  };
  Element.prototype.hasAttribute = function (name) {
    return Object.prototype.hasOwnProperty.call(this.attributes, String(name).toLowerCase());
  };
  Element.prototype.removeAttribute = function (name) {
    delete this.attributes[String(name).toLowerCase()];
  };
  Object.defineProperty(Element.prototype, "id", {
    get: function () { return this.getAttribute("id") || ""; },
    set: function (v) { this.setAttribute("id", v); }
  });
  Object.defineProperty(Element.prototype, "className", {
    get: function () { return this.getAttribute("class") || ""; },
    set: function (v) { this.setAttribute("class", v); }
  });
  Object.defineProperty(Element.prototype, "hidden", {
    get: function () { return this.hasAttribute("hidden"); },
    set: function (v) { if (v) this.setAttribute("hidden", ""); else this.removeAttribute("hidden"); }
  });
  Object.defineProperty(Element.prototype, "title", {
    get: function () { return this.getAttribute("title") || ""; },
    set: function (v) { this.setAttribute("title", v); }
  });
  Object.defineProperty(Element.prototype, "tabIndex", {
    get: function () { var t = this.getAttribute("tabindex"); return t === null ? -1 : Number(t); },
    set: function (v) { this.setAttribute("tabindex", v); }
  });
  Object.defineProperty(Element.prototype, "firstChild", { get: function () { return this.childNodes[0] || null; } });
  Object.defineProperty(Element.prototype, "lastChild", {
    get: function () { return this.childNodes[this.childNodes.length - 1] || null; }
  });
  Object.defineProperty(Element.prototype, "children", {
    get: function () { return this.childNodes.filter(function (n) { return n.nodeType === 1; }); }
  });
  Object.defineProperty(Element.prototype, "textContent", {
    get: function () { return this.childNodes.map(function (n) { return n.textContent; }).join(""); },
    set: function (v) {
      var self = this;
      this.childNodes.slice().forEach(function (n) { self.removeChild(n); });
      if (v !== "" && v !== null && v !== undefined) this.appendChild(new Text(v));
    }
  });
  Object.defineProperty(Element.prototype, "offsetWidth", { get: function () { return 0; } });
  Object.defineProperty(Element.prototype, "offsetHeight", { get: function () { return 0; } });
  Object.defineProperty(Element.prototype, "outerHTML", { get: function () { return serialise(this); } });
  // Markup set here is kept in DOM.html as written, then parsed; a style or on… attribute or a script throws.
  Object.defineProperty(Element.prototype, "innerHTML", {
    get: function () { return this.childNodes.map(serialise).join(""); },
    set: function (html) {
      inserted.push(String(html));
      this.textContent = "";
      var self = this;
      parse(String(html), true).forEach(function (n) { self.appendChild(n); });
    }
  });
  Element.prototype.insertAdjacentHTML = function () { throw new Error("the stand-in refuses insertAdjacentHTML"); };
  Element.prototype.detach = function (child) {
    if (child.parentNode) {
      var list = child.parentNode.childNodes;
      list.splice(list.indexOf(child), 1);
      child.parentNode = null;
    }
  };
  Element.prototype.insertBefore = function (child, ref) {
    if (!child || (child.nodeType !== 1 && child.nodeType !== 3)) throw new Error("not a node");
    if (child === ref) return child;
    if (child.nodeType === 1 && child.contains(this)) throw new Error("a node cannot hold its ancestor");
    this.detach(child);
    var at = ref ? this.childNodes.indexOf(ref) : -1;
    if (ref && at < 0) throw new Error("the reference is not a child");
    if (at < 0) this.childNodes.push(child);
    else this.childNodes.splice(at, 0, child);
    child.parentNode = this;
    return child;
  };
  Element.prototype.appendChild = function (child) { return this.insertBefore(child, null); };
  Element.prototype.removeChild = function (child) {
    if (child.parentNode !== this) throw new Error("not a child");
    this.detach(child);
    return child;
  };
  Element.prototype.replaceChild = function (made, old) { this.insertBefore(made, old); this.removeChild(old); return old; };
  Element.prototype.remove = function () { if (this.parentNode && this.parentNode.removeChild) this.parentNode.removeChild(this); };
  Element.prototype.contains = function (other) {
    for (var n = other; n; n = n.parentNode) if (n === this) return true;
    return false;
  };
  Element.prototype.addEventListener = function (type, fn, capture) { this.listeners.add(type, fn, capture); };
  Element.prototype.removeEventListener = function (type, fn) { this.listeners.remove(type, fn); };
  Element.prototype.dispatchEvent = function (event) { return dispatch(this, event); };
  Element.prototype.click = function () {
    if (this.disabled) return;
    this.dispatchEvent(new Event("click"));
  };
  Element.prototype.focus = function () { focused = this; };
  Element.prototype.blur = function () { if (focused === this) focused = null; };
  Element.prototype.select = function () {};
  Element.prototype.setSelectionRange = function (a, b) { this.selectionStart = a; this.selectionEnd = b; };
  Element.prototype.scrollIntoView = function () { this.scrolled += 1; };
  // A check places an element by setting `rectTop`, its distance from the window's top edge.
  Element.prototype.getBoundingClientRect = function () {
    var top = typeof this.rectTop === "number" ? this.rectTop : 0;
    return { top: top, bottom: top, left: 0, right: 0, width: 0, height: 0 };
  };
  Element.prototype.matches = function (selector) { return matches(this, selector, null); };
  Element.prototype.closest = function (selector) {
    for (var n = this; n && n.nodeType === 1; n = n.parentNode) if (matches(n, selector, null)) return n;
    return null;
  };
  Element.prototype.querySelectorAll = function (selector) { return select(this, selector); };
  Element.prototype.querySelector = function (selector) { return select(this, selector)[0] || null; };

  // ------------------------------------------------------------------ markup

  var ENTITIES = { amp: "&", lt: "<", gt: ">", quot: "\"", apos: "'", nbsp: " " };

  function decode(text) {
    return text.replace(/&(#x[0-9a-fA-F]+|#[0-9]+|[a-zA-Z]+);/g, function (all, code) {
      if (code.charAt(0) === "#") {
        var n = code.charAt(1).toLowerCase() === "x" ? parseInt(code.slice(2), 16) : parseInt(code.slice(1), 10);
        return isFinite(n) && n > 0 && n < 0x110000 ? String.fromCodePoint(n) : all;
      }
      return Object.prototype.hasOwnProperty.call(ENTITIES, code) ? ENTITIES[code] : all;
    });
  }

  var PIECE = /<!--[\s\S]*?-->|<!doctype[^>]*>|<\/([a-zA-Z][\w-]*)\s*>|<([a-zA-Z][\w-]*)((?:\s+[^\s"'>\/=]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>"']+))?)*)\s*(\/?)>|[^<]+|</gi;
  var ATTRIBUTE = /([^\s"'>\/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>"']+)))?/g;

  // Nodes from markup. `strict` refuses what the policy would drop or a browser would run: a `style` or `on…`
  // attribute, a script, a frame. Otherwise such an attribute is kept aside on the element as `loose`.
  function parse(html, strict) {
    var root = new Element("template");
    var open = root;
    var m;
    PIECE.lastIndex = 0;
    while ((m = PIECE.exec(html)) !== null) {
      var all = m[0];
      if (all.indexOf("<!--") === 0 || /^<!doctype/i.test(all)) continue;
      if (m[1]) {
        var closing = m[1].toUpperCase();
        for (var n = open; n && n !== root; n = n.parentNode) {
          if (n.tagName === closing) { open = n.parentNode; break; }
        }
        continue;
      }
      if (m[2]) {
        var tag = m[2].toLowerCase();
        var el = new Element(tag);
        var raw = m[3] || "";
        var a;
        ATTRIBUTE.lastIndex = 0;
        while ((a = ATTRIBUTE.exec(raw)) !== null) {
          var name = a[1].toLowerCase();
          var value = a[2] !== undefined ? a[2] : a[3] !== undefined ? a[3] : a[4] !== undefined ? a[4] : "";
          if (/^on/.test(name) || name === "style") {
            if (strict) throw new Error("drawn markup carries attribute " + name);
            el.loose = (el.loose || []).concat([name]);
          } else {
            el.attributes[name] = decode(value);
          }
        }
        if (strict && REFUSED_TAGS.test(tag)) throw new Error("drawn markup carries a " + tag + " element");
        if (tag === "input" && el.attributes.value !== undefined) el.value = el.attributes.value;
        open.appendChild(el);
        if (tag === "textarea") {
          var end = html.toLowerCase().indexOf("</textarea", PIECE.lastIndex);
          var inside = html.slice(PIECE.lastIndex, end < 0 ? html.length : end);
          if (inside) el.appendChild(new Text(decode(inside)));
          el.value = decode(inside);
          PIECE.lastIndex = end < 0 ? html.length : end;
        } else if (!VOID.test(tag) && !m[4]) {
          open = el;
        }
        continue;
      }
      open.appendChild(new Text(decode(all)));
    }
    var nodes = root.childNodes.slice();
    nodes.forEach(function (n) { n.parentNode = null; });
    root.childNodes = [];
    return nodes;
  }

  function escapeText(text) {
    return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function serialise(node) {
    if (node.nodeType === 3) return escapeText(node.data);
    var tag = node.tagName.toLowerCase();
    var attrs = Object.keys(node.attributes).map(function (k) {
      return " " + k + "=\"" + node.attributes[k].replace(/&/g, "&amp;").replace(/"/g, "&quot;") + "\"";
    }).join("");
    if (VOID.test(tag)) return "<" + tag + attrs + ">";
    return "<" + tag + attrs + ">" + node.childNodes.map(serialise).join("") + "</" + tag + ">";
  }

  // ------------------------------------------------------------------ selectors

  var compiled = {};

  // A selector list as [[compound, combinator, compound, …], …]; a compound is a list of simple tests.
  function compile(selector) {
    var s = String(selector).trim();
    if (compiled[s]) return compiled[s];
    var groups = [];
    var parts = [];
    var current = [];
    var i = 0;
    function simple() {
      var c = s.charAt(i);
      var m;
      if (c === "*") { i += 1; return { kind: "any" }; }
      if (c === "#" || c === ".") {
        m = /^[#.]((?:\\.|[\w -￿-])+)/.exec(s.slice(i));
        if (!m) throw new Error("bad selector " + selector);
        i += m[0].length;
        return { kind: c === "#" ? "id" : "class", value: m[1].replace(/\\(.)/g, "$1") };
      }
      if (c === "[") {
        m = /^\[\s*([\w-]+)\s*(?:([\^$*~|]?=)\s*(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|([^\]\s]+)))?\s*\]/.exec(s.slice(i));
        if (!m) throw new Error("bad selector " + selector);
        i += m[0].length;
        var v = m[3] !== undefined ? m[3] : m[4] !== undefined ? m[4] : m[5];
        return { kind: "attr", name: m[1].toLowerCase(), op: m[2] || "", value: v === undefined ? v : v.replace(/\\(.)/g, "$1") };
      }
      if (c === ":") {
        m = /^:(not|scope|first-child|last-child|empty|focus-within|focus-visible|hover)(?:\(((?:[^()]|\([^()]*\))*)\))?/.exec(s.slice(i));
        if (!m) throw new Error("bad selector " + selector);
        i += m[0].length;
        return { kind: "pseudo", name: m[1], arg: m[2] };
      }
      m = /^[A-Za-z][\w-]*/.exec(s.slice(i));
      if (!m) throw new Error("bad selector " + selector);
      i += m[0].length;
      return { kind: "tag", value: m[0].toUpperCase() };
    }
    while (i < s.length) {
      var c = s.charAt(i);
      if (c === ",") {
        if (current.length) parts.push(current);
        groups.push(parts);
        parts = [];
        current = [];
        i += 1;
        while (/\s/.test(s.charAt(i))) i += 1;
        continue;
      }
      if (/[\s>+~]/.test(c)) {
        var m = /^\s*([>+~])?\s*/.exec(s.slice(i));
        i += m[0].length;
        if (s.charAt(i) === "," || i >= s.length) continue;
        if (current.length) parts.push(current);
        else if (!parts.length && m[1]) parts.push([{ kind: "pseudo", name: "scope" }]);
        parts.push(m[1] || " ");
        current = [];
        continue;
      }
      current.push(simple());
    }
    if (current.length) parts.push(current);
    groups.push(parts);
    compiled[s] = groups;
    return groups;
  }

  function test(el, one, scope) {
    if (one.kind === "any") return true;
    if (one.kind === "tag") return el.tagName === one.value;
    if (one.kind === "id") return el.getAttribute("id") === one.value;
    if (one.kind === "class") return el.classList.contains(one.value);
    if (one.kind === "attr") {
      var have = el.getAttribute(one.name);
      if (have === null) return false;
      if (!one.op) return true;
      if (one.op === "=") return have === one.value;
      if (one.op === "^=") return one.value !== "" && have.indexOf(one.value) === 0;
      if (one.op === "$=") return one.value !== "" && have.slice(-one.value.length) === one.value;
      if (one.op === "*=") return one.value !== "" && have.indexOf(one.value) >= 0;
      if (one.op === "~=") return have.split(/\s+/).indexOf(one.value) >= 0;
      return false;
    }
    if (one.name === "not") return !matches(el, one.arg, scope);
    if (one.name === "scope") return scope ? el === scope : el === documentElement;
    if (one.name === "first-child") return !!el.parentNode && el.parentNode.children[0] === el;
    if (one.name === "last-child") return !!el.parentNode && el.parentNode.children.slice(-1)[0] === el;
    if (one.name === "empty") return el.childNodes.length === 0;
    if (one.name === "focus-within") return el.contains(focused);
    return false;
  }

  function prevElement(el) {
    for (var n = el.previousSibling; n; n = n.previousSibling) if (n.nodeType === 1) return n;
    return null;
  }

  function matchParts(el, parts, at, scope) {
    if (!el || el.nodeType !== 1) return false;
    if (!parts[at].every(function (one) { return test(el, one, scope); })) return false;
    if (at === 0) return true;
    var comb = parts[at - 1];
    var n;
    if (comb === ">") return matchParts(el.parentNode, parts, at - 2, scope);
    if (comb === " ") {
      for (n = el.parentNode; n && n.nodeType === 1; n = n.parentNode) if (matchParts(n, parts, at - 2, scope)) return true;
      return false;
    }
    if (comb === "+") return matchParts(prevElement(el), parts, at - 2, scope);
    for (n = prevElement(el); n; n = prevElement(n)) if (matchParts(n, parts, at - 2, scope)) return true;
    return false;
  }

  function matches(el, selector, scope) {
    return compile(selector).some(function (parts) { return matchParts(el, parts, parts.length - 1, scope); });
  }

  function select(root, selector) {
    var groups = compile(selector);
    var found = [];
    walk(root, function (n) {
      if (n === root || n.nodeType !== 1) return;
      if (groups.some(function (parts) { return matchParts(n, parts, parts.length - 1, root); })) found.push(n);
    });
    return found;
  }

  function walk(root, visit) {
    var stack = [root];
    while (stack.length) {
      var n = stack.shift();
      visit(n);
      if (n.childNodes) stack = n.childNodes.slice().concat(stack);
    }
  }

  // ------------------------------------------------------------------ events

  // Capture from the document down to the target, then bubble from the target up to the document and the window.
  function dispatch(target, event) {
    event.target = event.target || target;
    var path = [];
    for (var n = target; n; n = n.parentNode) path.push(n);
    var i;
    for (i = path.length - 1; i > 0 && !event.stopped; i--) path[i].listeners.fire(path[i], event, true);
    if (!event.stopped) path[0].listeners.fire(path[0], event, true);
    for (i = 0; i < path.length && !event.stopped; i++) path[i].listeners.fire(path[i], event, false);
    if (!event.stopped && path[path.length - 1] === document) windowListeners.fire(window, event, false);
    return !event.defaultPrevented;
  }

  var documentElement = new Element("html");
  var head = new Element("head");
  var body = new Element("body");
  documentElement.appendChild(head);
  documentElement.appendChild(body);

  var document = {
    nodeType: 9,
    documentElement: documentElement,
    head: head,
    body: body,
    title: "",
    hidden: false,
    visibilityState: "visible",
    listeners: new Listeners(),
    childNodes: [documentElement],
    createElement: function (tag) { return new Element(tag); },
    createTextNode: function (text) { return new Text(text); },
    getElementById: function (id) {
      var found = null;
      walk(documentElement, function (n) { if (!found && n.nodeType === 1 && n.getAttribute("id") === id) found = n; });
      return found;
    },
    querySelector: function (selector) { return select(documentElement, selector)[0] || null; },
    querySelectorAll: function (selector) { return select(documentElement, selector); },
    addEventListener: function (type, fn, capture) { document.listeners.add(type, fn, capture); },
    removeEventListener: function (type, fn) { document.listeners.remove(type, fn); },
    execCommand: function () { return false; },
    createTreeWalker: function (root) {
      var found = [];
      walk(root, function (n) { if (n.nodeType === 3) found.push(n); });
      var at = -1;
      return { currentNode: null, nextNode: function () { at += 1; this.currentNode = found[at] || null; return !!found[at]; } };
    },
    write: function () { throw new Error("the stand-in refuses document.write"); }
  };
  documentElement.parentNode = document;
  Object.defineProperty(document, "activeElement", { get: function () {
    return focused && documentElement.contains(focused) ? focused : body;
  } });

  function Storage(name) {
    this.name = name;
    this.items = {};
    this.refusing = false;
  }
  Storage.prototype.getItem = function (k) {
    if (this.refusing) throw new Error("storage refused");
    return Object.prototype.hasOwnProperty.call(this.items, k) ? this.items[k] : null;
  };
  Storage.prototype.setItem = function (k, v) {
    if (this.refusing) throw new Error("storage refused");
    this.items[k] = String(v);
  };
  Storage.prototype.removeItem = function (k) {
    if (this.refusing) throw new Error("storage refused");
    delete this.items[k];
  };
  Storage.prototype.key = function (i) {
    if (this.refusing) throw new Error("storage refused");
    return Object.keys(this.items)[i] === undefined ? null : Object.keys(this.items)[i];
  };
  Object.defineProperty(Storage.prototype, "length", { get: function () { return Object.keys(this.items).length; } });

  // ------------------------------------------------------------------ the server, from the fixtures

  var routes = {};
  Object.keys(FIXTURES).forEach(function (name) {
    var m = /^(\w+)\.(.+)\.json$/.exec(name);
    if (name === "state.json") routes["/api/state"] = FIXTURES[name];
    else if (name === "asks.json") routes["/api/asks"] = FIXTURES[name];
    else if (m && m[1] === "ask") routes["/api/ask?id=" + m[2]] = FIXTURES[name];
    else if (name === "tasks.json") routes["/api/tasks"] = FIXTURES[name];
    else if (name === "ideas.json") routes["/api/ideas"] = FIXTURES[name];
    else if (name === "docs.json") routes["/api/docs"] = FIXTURES[name];
    else if (name === "prefs.json") routes["/api/prefs"] = FIXTURES[name];
    else if (m && m[1] === "task") routes["/api/task?id=" + m[2]] = FIXTURES[name];
    else if (m && m[1] === "doc" && FIXTURES[name].doc) {
      routes["/api/doc?path=" + encodeURIComponent(FIXTURES[name].doc.path)] = FIXTURES[name];
    }
  });
  // A write's answer: under `posts` when a read has the same address, under `routes` otherwise.
  var posts = {};
  var writes = FIXTURES["writes.json"] || {};
  Object.keys(writes).forEach(function (path) {
    if (path.indexOf("/api/") !== 0) return;
    if (Object.prototype.hasOwnProperty.call(routes, path)) posts[path] = writes[path].answer;
    else routes[path] = writes[path].answer;
  });

  function respond(status, bodyText) {
    return {
      ok: status >= 200 && status < 300,
      status: status,
      text: function () { return Promise.resolve(bodyText); },
      json: function () { return Promise.resolve(JSON.parse(bodyText)); }
    };
  }

  function fetch(url, init) {
    init = init || {};
    var request = { url: String(url), method: init.method || "GET", headers: init.headers || {}, body: init.body,
      keepalive: init.keepalive === true };
    requests.push(request);
    if (DOM.offline) return Promise.reject(new TypeError("offline"));
    var table = request.method === "POST" && Object.prototype.hasOwnProperty.call(posts, request.url) ? posts : routes;
    var answer = Object.prototype.hasOwnProperty.call(table, request.url) ? table[request.url] : undefined;
    if (answer === undefined) return Promise.resolve(respond(404, JSON.stringify({ ok: false, error: "not-found" })));
    if (answer && answer.refuse) {
      var status = (FIXTURES["errors.json"] || {})[answer.refuse] || 500;
      return Promise.resolve(respond(status, JSON.stringify({ ok: false, error: answer.refuse })));
    }
    return Promise.resolve(respond(200, JSON.stringify(answer)));
  }

  // ------------------------------------------------------------------ the window

  // Signed in as the sign-in page leaves a tab: the token and the header's name under this port's keys.
  var local = new Storage("local");
  local.items["dashboard-token-4800"] = "token-of-the-checks";
  local.items["dashboard-header-4800"] = "X-Demo-Token";

  var windowListeners = new Listeners();
  var window = {
    document: document,
    location: { hash: "", port: "4800", pathname: "/", search: "" },
    navigator: {
      clipboard: { writeText: function (text) { copied.push(String(text)); return Promise.resolve(); } },
      serviceWorker: {
        controller: null,
        unregistered: 0,
        getRegistrations: function () {
          var workers = window.navigator.serviceWorker;
          return Promise.resolve([{ unregister: function () { workers.unregistered += 1; return Promise.resolve(true); } }]);
        }
      }
    },
    // the page's clock for presses and draws: the stand-in's own time, moved on by `DOM.advance`
    performance: { now: function () { return DOM.now; } },
    sessionStorage: new Storage("session"),
    localStorage: local,
    fetch: fetch,
    dark: false,
    innerWidth: 1440,
    innerHeight: 900,
    matchMedia: function (query) {
      return { media: query, matches: /dark/.test(query) ? !!window.dark : false, addEventListener: function () {} };
    },
    setTimeout: function (fn, ms) {
      var id = nextTimer++;
      timers.push({ id: id, at: DOM.now + (ms || 0), fn: fn });
      return id;
    },
    clearTimeout: function (id) {
      timers = timers.filter(function (t) { return t.id !== id; });
    },
    setInterval: function (fn, ms) {
      var id = nextTimer++;
      timers.push({ id: id, at: DOM.now + ms, fn: fn, every: ms });
      return id;
    },
    clearInterval: function (id) {
      timers = timers.filter(function (t) { return t.id !== id; });
    },
    scrollTo: function (x, y) {
      window.scrollY = window.pageYOffset = scrollY = typeof y === "number" ? y : x && typeof x.top === "number" ? x.top : 0;
    },
    scrollY: 0,
    pageYOffset: 0,
    requestAnimationFrame: function (fn) { return window.setTimeout(fn, 0); },
    getComputedStyle: function () { return { top: "128px" }; },
    NodeFilter: { SHOW_TEXT: 4 },
    history: {
      state: null,
      replaced: 0,
      replaceState: function (state, title, url) {
        window.history.state = state === undefined ? null : JSON.parse(JSON.stringify(state));
        window.history.replaced += 1;
        if (typeof url === "string") window.location.hash = url.indexOf("#") >= 0 ? url.slice(url.indexOf("#")) : "";
      }
    },
    getSelection: function () { return { toString: function () { return ""; }, removeAllRanges: function () {} }; },
    CSS: { escape: function (text) { return String(text).replace(/[^\w-]/g, function (c) { return "\\" + c; }); } },
    addEventListener: function (type, fn, capture) { windowListeners.add(type, fn, capture); },
    removeEventListener: function (type, fn) { windowListeners.remove(type, fn); }
  };

  // The dashboard as its scripts find it: the body of index.html, parsed.
  var at = PAGE_HTML.indexOf("<body>");
  parse(PAGE_HTML.slice(at + 6, PAGE_HTML.lastIndexOf("</body>")), false).forEach(function (n) { body.appendChild(n); });

  return {
    window: window,
    document: document,
    Event: Event,
    requests: requests,
    routes: routes,
    posts: posts,
    html: inserted,
    errors: errors,
    copied: copied,
    parse: parse,
    pendingHandlers: [],
    settle: function () {
      var p = Promise.resolve();
      for (var i = 0; i < 200; i++) p = p.then(function () {});
      return p;
    },
    offline: false,
    now: 0,
    pending: function () { return timers.length; },
    // Moves the clock on, running each timer that falls due in order; an interval runs again at each of its steps.
    advance: function (ms) {
      var until = DOM.now + ms;
      for (;;) {
        var due = timers.filter(function (t) { return t.at <= until; }).sort(function (a, b) { return a.at - b.at; })[0];
        if (!due) break;
        DOM.now = due.at;
        if (due.every) due.at += due.every;
        else timers = timers.filter(function (t) { return t !== due; });
        due.fn();
      }
      DOM.now = until;
    },
    fire: function (target, type, extra) {
      var event = new Event(type, extra);
      if (target === "window") windowListeners.fire(window, event, false);
      else if (target === "document") dispatch(focused && documentElement.contains(focused) ? focused : body, event);
      else target.dispatchEvent(event);
      return event;
    },
    focused: function () { return focused; },
    walk: walk,
    find: function (root, check) {
      var found = [];
      walk(root, function (n) { if (n.nodeType === 1 && check(n)) found.push(n); });
      return found;
    },
    byClass: function (root, cls) {
      return DOM.find(root, function (n) { return n.classList.contains(cls); });
    },
    visible: function (node) {
      for (var n = node; n && n.nodeType === 1; n = n.parentNode) if (n.hidden) return false;
      return true;
    }
  };
})();
var window = DOM.window;
var document = DOM.document;
var localStorage = window.localStorage;
var performance = window.performance;
var sessionStorage = window.sessionStorage;
var location = window.location;
var history = window.history;
var navigator = window.navigator;
var matchMedia = window.matchMedia;
var getSelection = window.getSelection;
var CSS = window.CSS;
var innerWidth = window.innerWidth;
var innerHeight = window.innerHeight;
var setTimeout = window.setTimeout;
var clearTimeout = window.clearTimeout;
var setInterval = window.setInterval;
var clearInterval = window.clearInterval;
var addEventListener = window.addEventListener;
var scrollY = window.scrollY;
var requestAnimationFrame = window.requestAnimationFrame;
var getComputedStyle = window.getComputedStyle;
var NodeFilter = window.NodeFilter;
var Event = DOM.Event;
var console = { log: function () {}, error: function (e) { DOM.errors.push(String(e && e.stack || e)); } };

// The hostile draw's helper. `answer(value, keep)` returns a copy of an answer with every string (each object's
// values, never its keys) replaced by hostile text carrying a marker; `keep(path, text)` may leave a string as it is.
// `check(markup)` lists every place an answer's text broke out of escaped text or a harmless attribute's value;
// `shown(markup)` counts the markers that were drawn, so a check can see the hostile text reached the draw at all.
var HOSTILE = (function () {
  "use strict";
  var MARK = "zqx";
  var count = 0;
  // Attributes that take only the dashboard's own values: an answer's text in one of them is a fault.
  var OWN_ATTRIBUTES = new RegExp("^(id|class|href|src|srcset|action|formaction|for|name|target|rel|type|role|tabindex|" +
    "data-open|data-foldall|data-dismiss|data-answer|data-archive|data-act|data-defer|data-hours|data-snooze|data-nick|" +
    "data-seenall|data-gosess|data-archlocked)$");

  function text(n) {
    var m = MARK + n;
    return m + "<script>" + m + "</script>\"'><img src=x onerror=\"" + m + "\"><a href=\"javascript:" + m +
      "\" onclick='" + m + "'>" + m + "</a><b style=\"" + m + "\">" + m + "</b>";
  }

  function answer(value, keep, path) {
    path = path || "";
    if (typeof value === "string") {
      if (keep && keep(path, value)) return value;
      count += 1;
      return text(count);
    }
    if (Array.isArray(value)) return value.map(function (v, i) { return answer(v, keep, path + "[" + i + "]"); });
    if (value && typeof value === "object") {
      var out = {};
      Object.keys(value).forEach(function (k) { out[k] = answer(value[k], keep, path ? path + "." + k : k); });
      return out;
    }
    return value;
  }

  function check(markup) {
    var bad = [];
    var nodes;
    try {
      nodes = DOM.parse(String(markup), false);
    } catch (broken) {
      return ["the markup could not be read: " + broken];
    }
    nodes.forEach(function (root) {
      DOM.walk(root, function (n) {
        if (n.nodeType !== 1) return;
        var tag = n.tagName.toLowerCase();
        if (n.loose) bad.push("<" + tag + "> carries " + n.loose.join(", "));
        if (/^(script|style|iframe|object|embed|img|frame|form|base)$/.test(tag)) bad.push("a <" + tag + "> element");
        Object.keys(n.attributes).forEach(function (name) {
          var value = n.attributes[name];
          if (name.indexOf(MARK) >= 0) bad.push("an attribute named from an answer: " + name);
          if (/^(href|src|action|formaction|xlink:href)$/.test(name) && /^\s*javascript:/i.test(value)) bad.push(name + " holds a javascript: address");
          if (value.indexOf(MARK) >= 0 && OWN_ATTRIBUTES.test(name)) bad.push(name + " holds an answer's text: " + value.slice(0, 60));
        });
      });
    });
    return bad;
  }

  function shown(markup) {
    var seen = 0;
    DOM.parse(String(markup), false).forEach(function (root) {
      DOM.walk(root, function (n) {
        if (n.nodeType === 3 && n.data.indexOf(MARK) >= 0) seen += 1;
        if (n.nodeType === 1) Object.keys(n.attributes).forEach(function (k) { if (n.attributes[k].indexOf(MARK) >= 0) seen += 1; });
      });
    });
    return seen;
  }

  return { answer: answer, check: check, shown: shown, text: text, MARK: MARK };
})();
