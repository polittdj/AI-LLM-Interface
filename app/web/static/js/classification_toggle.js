/* Schedule Forensics Tool — classification toggle wiring (M13 Block 4 Step B).
 *
 * Progressive enhancement on top of Step A's disabled-by-default
 * radios. On DOMContentLoaded this script removes the disabled
 * attributes (except for the unclassified radio when CUI safe-mode
 * is active per data-cui-safe-mode="true") and wires a double-confirm
 * modal that POSTs to the M12 /classification endpoint.
 *
 * UX contract:
 *   * to-unclassified flips require typing "UNCLASSIFIED" to enable
 *     the Confirm button (dangerous direction — opting INTO cloud).
 *   * to-cui flips show a single Confirm button (safer direction).
 *   * Cancel, Escape, or backdrop click close the modal and revert
 *     the radio to its prior server-aligned state.
 *
 * No browser storage. No external deps. Vanilla JS, ES5-style for
 * parity with ai_narrative.js (var, Promise chains, no async/await).
 *
 * Browser support: Chrome 90+, Edge 90+, Firefox 88+, Safari 14+.
 */

(function () {
  "use strict";

  /* Terminal-handler reporting.
   *
   * cui-compliance-constraints §2d permits logging error *classes*
   * and forbids logging field values, because console output reaches
   * enterprise observability stacks, screenshots, and retention
   * beyond the analyst's session. An Error's message and stack are
   * unbounded and can carry a filename or a response-body fragment,
   * so only error.name is emitted — never the Error itself.
   */
  function reportFailure(operation, afterSuccess, error) {
    console.error(
      "schedule-forensics: " +
        operation +
        (afterSuccess
          ? " — server completed the work, page failed to update"
          : " — server not reached"),
      error && error.name ? error.name : "UnknownError"
    );
  }

  // Defer-attribute note (M13 Block 4 Step C audit nit #3):
  // dashboard.html loads dashboard.js and ai_narrative.js without
  // `defer`, but this script with `defer`. The other two were wired
  // by Block 2 / Block 3 contracts that pre-date the defer convention
  // introduced in Block 4; their script tags stay frozen until a
  // later block reopens them. The DOMContentLoaded fallback in
  // onReady() makes this script tolerant either way, so the
  // inconsistency is documented rather than papered over.

  function onReady() {
    var section = document.getElementById("classification-toggle");
    if (!section) {
      return;
    }
    var radios = section.querySelectorAll(
      'input[name="classification"]'
    );
    if (radios.length !== 2) {
      return;
    }
    var cuiSafeMode = section.getAttribute("data-cui-safe-mode") === "true";

    // Step B progressive enhancement: HTML stays disabled-by-default
    // (Step A's Codex P2 fix). JS enables radios except when
    // CUI-safe-mode is active, in which case the unclassified radio
    // remains disabled — the operator must flip the env var first.
    var i;
    for (i = 0; i < radios.length; i++) {
      var radio = radios[i];
      if (cuiSafeMode && radio.value === "unclassified") {
        continue;
      }
      radio.removeAttribute("disabled");
      radio.removeAttribute("aria-disabled");
    }

    // Track the server-aligned classification so we can revert the
    // radio if the modal is dismissed without confirmation.
    var serverState = section.getAttribute("data-current-classification");

    function findRadio(value) {
      for (var j = 0; j < radios.length; j++) {
        if (radios[j].value === value) {
          return radios[j];
        }
      }
      return null;
    }

    function setCheckedTo(value) {
      var target = findRadio(value);
      var other = findRadio(value === "cui" ? "unclassified" : "cui");
      if (target) {
        target.checked = true;
      }
      if (other) {
        other.checked = false;
      }
    }

    function onRadioChange(event) {
      var clicked = event.target;
      if (!clicked || !clicked.checked) {
        return;
      }
      var newValue = clicked.value;
      if (newValue === serverState) {
        return;
      }
      // Immediately revert the DOM to the server-aligned state. The
      // modal will mutate it again iff the POST succeeds.
      setCheckedTo(serverState);
      var direction =
        newValue === "unclassified" ? "to-unclassified" : "to-cui";
      showModal(direction, newValue);
    }

    for (i = 0; i < radios.length; i++) {
      radios[i].addEventListener("change", onRadioChange);
    }
  }

  // ------------------------------------------------------------------
  // Modal logic
  // ------------------------------------------------------------------

  // Module-scoped state for the currently-open modal. Only one modal
  // can be open at a time, so a single state holder is sufficient.
  var modalState = null;

  function isAncestorHidden(el, root) {
    // Walk parentElement up to and including `root`. Treat the element
    // as hidden if any ancestor has the [hidden] attribute, computed
    // display:none, or computed visibility:hidden. Stop at `root`.
    var node = el.parentElement;
    while (node) {
      if (node.hasAttribute && node.hasAttribute("hidden")) {
        return true;
      }
      if (typeof window !== "undefined" && window.getComputedStyle) {
        var style = window.getComputedStyle(node);
        if (style && (style.display === "none" || style.visibility === "hidden")) {
          return true;
        }
      }
      if (node === root) {
        return false;
      }
      node = node.parentElement;
    }
    return false;
  }

  function getFocusableElementsIn(container) {
    var selector =
      'a[href], button:not([disabled]), input:not([disabled]),' +
      ' select:not([disabled]), textarea:not([disabled]),' +
      ' [tabindex]:not([tabindex="-1"])';
    var nodes = container.querySelectorAll(selector);
    var visible = [];
    for (var i = 0; i < nodes.length; i++) {
      var el = nodes[i];
      if (el.hasAttribute("hidden")) {
        continue;
      }
      if (isAncestorHidden(el, container)) {
        continue;
      }
      visible.push(el);
    }
    return visible;
  }

  function showModal(direction, targetValue) {
    var modal = document.getElementById("classification-confirm-modal");
    if (!modal) {
      return;
    }
    var panel = modal.querySelector(".classification-modal__panel");
    if (!panel) {
      return;
    }

    var previouslyFocused = document.activeElement;
    var controller = new AbortController();
    var typeToConfirmInput = document.getElementById(
      "classification-modal-confirm-input"
    );
    var statusDiv = document.getElementById("classification-modal-status");
    var cancelBtn = document.getElementById("classification-modal-cancel");
    var confirmBtn = document.getElementById(
      "classification-modal-confirm"
    );
    var directionSpans = modal.querySelectorAll(
      "[data-modal-direction]"
    );

    modal.setAttribute("data-direction", direction);

    // Direction-driven visibility for the description spans and the
    // type-to-confirm label. The modal element itself stops being
    // hidden below.
    var k;
    for (k = 0; k < directionSpans.length; k++) {
      var span = directionSpans[k];
      if (span.getAttribute("data-modal-direction") === direction) {
        span.removeAttribute("hidden");
      } else {
        span.setAttribute("hidden", "");
      }
    }

    if (direction === "to-unclassified") {
      if (typeToConfirmInput) {
        typeToConfirmInput.value = "";
      }
      confirmBtn.disabled = true;
      var onTypeToConfirmInput = function () {
        var matches =
          typeToConfirmInput &&
          typeToConfirmInput.value.trim().toUpperCase() === "UNCLASSIFIED";
        confirmBtn.disabled = !matches;
      };
      if (typeToConfirmInput) {
        typeToConfirmInput.addEventListener(
          "input",
          onTypeToConfirmInput,
          { signal: controller.signal }
        );
      }
    } else {
      // to-cui: single confirm. Confirm enabled immediately.
      confirmBtn.disabled = false;
    }

    if (statusDiv) {
      statusDiv.textContent = "";
    }

    modal.removeAttribute("hidden");

    // Focus management.
    var initialFocus;
    if (direction === "to-unclassified" && typeToConfirmInput) {
      initialFocus = typeToConfirmInput;
    } else {
      initialFocus = cancelBtn;
    }
    if (initialFocus && typeof initialFocus.focus === "function") {
      initialFocus.focus();
    }

    function trapFocus(event) {
      if (event.key !== "Tab") {
        return;
      }
      var focusable = getFocusableElementsIn(panel);
      if (focusable.length === 0) {
        event.preventDefault();
        return;
      }
      var first = focusable[0];
      var last = focusable[focusable.length - 1];
      if (event.shiftKey) {
        if (document.activeElement === first || !panel.contains(document.activeElement)) {
          event.preventDefault();
          last.focus();
        }
      } else {
        if (document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    }

    function onKeydown(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        closeModal({ success: false });
        return;
      }
      trapFocus(event);
    }

    modal.addEventListener("keydown", onKeydown, {
      signal: controller.signal,
    });

    // Backdrop and Cancel dismiss handlers.
    var dismissTargets = modal.querySelectorAll("[data-modal-dismiss]");
    for (k = 0; k < dismissTargets.length; k++) {
      dismissTargets[k].addEventListener(
        "click",
        function () {
          closeModal({ success: false });
        },
        { signal: controller.signal }
      );
    }

    // Confirm-click handler.
    confirmBtn.addEventListener(
      "click",
      function () {
        submitClassificationChange(targetValue);
      },
      { signal: controller.signal }
    );

    modalState = {
      modal: modal,
      controller: controller,
      previouslyFocused: previouslyFocused,
      targetValue: targetValue,
      typeToConfirmInput: typeToConfirmInput,
      statusDiv: statusDiv,
      confirmBtn: confirmBtn,
      directionSpans: directionSpans
    };
  }

  function closeModal(opts) {
    if (!modalState) {
      return;
    }
    var state = modalState;
    modalState = null;

    state.modal.setAttribute("hidden", "");
    state.modal.removeAttribute("data-direction");
    state.controller.abort();

    if (state.typeToConfirmInput) {
      state.typeToConfirmInput.value = "";
    }
    if (state.statusDiv) {
      state.statusDiv.textContent = "";
    }
    state.confirmBtn.disabled = true;

    if (
      !(opts && opts.success) &&
      state.previouslyFocused &&
      typeof state.previouslyFocused.focus === "function"
    ) {
      state.previouslyFocused.focus();
    }
  }

  function submitClassificationChange(targetValue) {
    if (!modalState) {
      return;
    }
    var state = modalState;
    // Set once the server has accepted the classification change.
    // Past that point the change is REAL, and a render fault must
    // never be reported as "the change did not happen" — in a CUI
    // tool that is the dangerous direction to be wrong in.
    var succeeded = false;
    state.confirmBtn.disabled = true;
    if (state.statusDiv) {
      state.statusDiv.textContent = "Updating classification…";
    }

    fetch("/classification", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ classification: targetValue })
    })
      .then(function (response) {
        if (response.status === 200) {
          succeeded = true;
          if (state.statusDiv) {
            state.statusDiv.textContent =
              "Classification updated. Reloading…";
          }
          window.setTimeout(function () {
            window.location.reload();
          }, 250);
          // Note: closeModal is intentionally NOT called — the page
          // reload supersedes any client-side teardown.
          return null;
        }
        if (response.status >= 400 && response.status < 500) {
          return response
            .json()
            .then(function (body) {
              var msg =
                body && body.message
                  ? body.message
                  : "Server rejected the change. Please try again.";
              if (state.statusDiv) {
                state.statusDiv.textContent = msg;
              }
              state.confirmBtn.disabled = false;
            })
            .catch(function () {
              if (state.statusDiv) {
                state.statusDiv.textContent =
                  "Server rejected the change. Please try again.";
              }
              state.confirmBtn.disabled = false;
            });
        }
        // 5xx / unexpected status. The server answered, so this is
        // not a network fault and must not be described as one.
        if (state.statusDiv) {
          state.statusDiv.textContent =
            "The server could not complete the change (status " +
            response.status +
            "). The classification was not changed. Please try again.";
        }
        state.confirmBtn.disabled = false;
        return null;
      })
      .catch(function (error) {
        if (state.statusDiv) {
          state.statusDiv.textContent = succeeded
            ? "The classification WAS changed on the server, but this " +
              "page could not be updated. Reload before continuing."
            : "Could not reach the server. The classification was not " +
              "changed. Please try again.";
        }
        state.confirmBtn.disabled = false;
        reportFailure("classificationChange", succeeded, error);
      });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", onReady);
  } else {
    onReady();
  }
})();
