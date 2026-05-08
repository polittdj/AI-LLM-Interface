/* Schedule Forensics Tool — Executive Dashboard progressive enhancement.
 *
 * Vanilla JS, no external dependencies, no build step. The dashboard
 * is mostly server-rendered SVG + HTML. JavaScript is only used to
 * mark the page as JS-enabled (mirrors upload.js); native <details>
 * elements are used for tooltip disclosure so the browser handles
 * expand/collapse without a custom widget.
 *
 * No localStorage, sessionStorage, IndexedDB, or document.cookie
 * writes — page state lives in the URL and the Flask session.
 *
 * Browser support: Chrome 90+, Edge 90+, Firefox 88+, Safari 14+.
 */

(function () {
  "use strict";

  function onReady() {
    document.body.classList.remove("no-js");
    document.body.classList.add("js-enabled");
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", onReady);
  } else {
    onReady();
  }
})();
