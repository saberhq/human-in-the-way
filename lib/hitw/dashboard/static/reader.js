// The reader's container: the one place the page inserts HTML (a file the server already rendered), and its clicks.
(function () {
  "use strict";

  var CONTAINER = "s-doc";
  var FILE_IDS = "md-";
  var OUTSIDE = "d-out";
  var ADDRESS = "data-address";

  function plainClick(event) {
    return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
  }

  // An element of this file: its id starts with the files' prefix and it sits inside this container.
  function fileElement(container, id) {
    if (typeof id !== "string" || id.indexOf(FILE_IDS) !== 0) return null;
    var found = document.getElementById(id);
    if (found && found !== container && container.contains(found)) return found;
    var stack = Array.prototype.slice.call(container.childNodes);
    while (stack.length) {
      var node = stack.pop();
      if (node.nodeType !== 1) continue;
      if (node.getAttribute("id") === id) return node;
      for (var i = 0; i < node.childNodes.length; i++) stack.push(node.childNodes[i]);
    }
    return null;
  }

  function scrollTo(element) {
    if (element && typeof element.scrollIntoView === "function") element.scrollIntoView({ block: "start" });
    return !!element;
  }

  // The id a link points at inside this file: "#<id>", or this file's own address followed by "#<id>".
  function inFile(href, self) {
    var mark = href.lastIndexOf("#");
    if (mark < 0) return null;
    var base = href.slice(0, mark);
    return base === "" || base === self ? href.slice(mark + 1) : null;
  }

  // An outside link holds its address outside `href` until it is followed, so pressing it starts no early lookup.
  function hold(container) {
    var stack = Array.prototype.slice.call(container.childNodes);
    while (stack.length) {
      var node = stack.pop();
      if (node.nodeType !== 1) continue;
      if (node.tagName === "A" && node.classList.contains(OUTSIDE) && node.hasAttribute("href")) {
        node.setAttribute(ADDRESS, node.getAttribute("href"));
        node.removeAttribute("href");
        node.setAttribute("tabindex", "0");
        node.setAttribute("role", "link");
        if (!node.getAttribute("title")) node.setAttribute("title", node.getAttribute(ADDRESS));
      }
      for (var i = 0; i < node.childNodes.length; i++) stack.push(node.childNodes[i]);
    }
  }

  function outsideLink(container, target) {
    for (var n = target; n && n !== container; n = n.parentNode) {
      if (n.nodeType === 1 && n.tagName === "A") return n.hasAttribute(ADDRESS) ? n : null;
    }
    return null;
  }

  // Gives the link its address for the browser's own handling of this event, and takes it back once it is done.
  function lend(link) {
    link.setAttribute("href", link.getAttribute(ADDRESS));
    window.setTimeout(function () { link.removeAttribute("href"); }, 0);
  }

  function onFollow(container, event) {
    var link = outsideLink(container, event.target);
    if (!link) return;
    if (event.type === "keydown") {
      if (event.key !== "Enter") return;
      event.preventDefault();
      lend(link);
      link.click();
      return;
    }
    if (event.type === "auxclick" && event.button !== 1) return;
    lend(link);
  }

  function onClick(container, self, event) {
    if (event.defaultPrevented || !plainClick(event)) return;
    var link = null;
    for (var n = event.target; n && n !== container; n = n.parentNode) {
      if (n.nodeType === 1 && n.tagName === "A") { link = n; break; }
    }
    var href = link ? link.getAttribute("href") || "" : "";
    if (!href || href.charAt(0) !== "#") return;
    if (scrollTo(fileElement(container, inFile(href, self)))) event.preventDefault();
  }

  // Shows `html` in `place`; `options.path` is the file's path, `options.anchor` an id to scroll to once it is in.
  App.reader = function (place, html, options) {
    var opts = options || {};
    App.put(place, null);
    if (typeof html !== "string" || html === "") return null;
    var container = App.h("div", { class: CONTAINER });
    container.innerHTML = html;
    hold(container);
    place.appendChild(container);
    var self = typeof opts.path === "string" && opts.path ? App.href.doc(opts.path) : null;
    ["click", "auxclick", "contextmenu", "keydown"].forEach(function (type) {
      container.addEventListener(type, function (event) { onFollow(container, event); });
    });
    container.addEventListener("click", function (event) { onClick(container, self, event); });
    if (opts.anchor) scrollTo(fileElement(container, opts.anchor));
    return container;
  };
})();
