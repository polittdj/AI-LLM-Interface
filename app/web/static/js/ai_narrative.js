/* Schedule Forensics Tool — AI narrative wiring (M13 Block 3).
 *
 * Connects the Executive Dashboard's "Generate AI narrative" button
 * to POST /ai-analyze (M12). On success the hardcoded executive
 * summary paragraph is replaced with the AI-generated narrative.
 * Any failure leaves the hardcoded summary in place so the page
 * remains analyst-readable. No browser storage is used; refreshing
 * the page restores the canonical summary.
 *
 * Browser support: Chrome 90+, Edge 90+, Firefox 88+, Safari 14+.
 * Vanilla JS — no module loader, no external dependency.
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

  var REQUEST_TIMEOUT_MS = 60000;

  function onReady() {
    var button = document.getElementById("ai-narrative-button");
    if (!button) {
      return;
    }
    button.addEventListener("click", function () {
      runAiNarrative(button);
    });
  }

  function readPayload() {
    var metricsEl = document.getElementById("ai-narrative-payload");
    var sensEl = document.getElementById("ai-narrative-sensitive");
    if (!metricsEl || !sensEl) {
      return null;
    }
    try {
      return {
        metrics: JSON.parse(metricsEl.textContent),
        sensitive_strings: JSON.parse(sensEl.textContent)
      };
    } catch (e) {
      return null;
    }
  }

  function setStatus(text, isError) {
    var status = document.getElementById("ai-narrative-status");
    if (!status) {
      return;
    }
    status.textContent = text;
    status.classList.toggle("ai-narrative-error", Boolean(isError));
  }

  function showSpinner() {
    var status = document.getElementById("ai-narrative-status");
    if (!status) {
      return;
    }
    status.textContent = "";
    status.classList.remove("ai-narrative-error");
    var spinner = document.createElement("span");
    spinner.className = "ai-narrative-spinner";
    spinner.setAttribute("aria-hidden", "true");
    var label = document.createElement("span");
    label.textContent = "Analyzing schedule with local AI...";
    status.appendChild(spinner);
    status.appendChild(label);
  }

  function clearStatus() {
    var status = document.getElementById("ai-narrative-status");
    if (status) {
      status.textContent = "";
      status.classList.remove("ai-narrative-error");
    }
  }

  function runAiNarrative(button) {
    // Set once the narrative is in hand. A throw in applyNarrative()
    // after a 200 is a render fault, not a failed request.
    var succeeded = false;
    var payload = readPayload();
    if (!payload) {
      setStatus("AI narrative payload missing or malformed.", true);
      return;
    }
    button.disabled = true;
    showSpinner();

    var controller = new AbortController();
    var timeoutId = window.setTimeout(function () {
      controller.abort();
    }, REQUEST_TIMEOUT_MS);

    fetch("/ai-analyze", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(payload),
      signal: controller.signal
    })
      .then(function (response) {
        window.clearTimeout(timeoutId);
        var contentType = response.headers.get("Content-Type") || "";
        if (
          response.status === 200 &&
          contentType.indexOf("application/json") !== -1
        ) {
          return response
            .json()
            .catch(function () {
              // A 200 whose body will not parse is a bad response, not
              // a render fault. Keep it out of the post-success class.
              return null;
            })
            .then(function (body) {
              if (body === null) {
                setStatus(
                  "AI narrative response could not be read. Please try again.",
                  true
                );
                button.disabled = false;
                return;
              }
              succeeded = true;
              applyNarrative(body, button);
            });
        }
        if (response.status === 503) {
          return response.text().then(function () {
            setStatus(
              "AI backend unavailable. Showing canonical analysis below.",
              true
            );
            button.disabled = false;
          });
        }
        return response
          .json()
          .then(function (body) {
            var msg =
              body && body.message
                ? body.message
                : "AI narrative request failed (status " +
                  response.status +
                  ").";
            setStatus(msg, true);
            button.disabled = false;
          })
          .catch(function () {
            setStatus(
              "AI narrative request failed (status " +
                response.status +
                ").",
              true
            );
            button.disabled = false;
          });
      })
      .catch(function (error) {
        window.clearTimeout(timeoutId);
        if (error && error.name === "AbortError") {
          setStatus(
            "AI narrative request timed out. Please try again.",
            true
          );
        } else if (succeeded) {
          setStatus(
            "The AI narrative was generated, but this page could not " +
              "display it. Reload to try again.",
            true
          );
        } else {
          setStatus(
            "AI narrative request failed — could not reach the server. " +
              "Please try again.",
            true
          );
        }
        button.disabled = false;
        reportFailure("aiNarrative", succeeded, error);
      });
  }

  function applyNarrative(body, button) {
    var paragraph = document.getElementById("exec-summary-paragraph");
    if (paragraph && typeof body.narrative === "string") {
      paragraph.textContent = body.narrative;
    }
    var footnote = document.getElementById("ai-narrative-footnote");
    if (footnote) {
      var when = new Date().toLocaleString();
      var backend = body.backend || "unknown";
      footnote.textContent =
        "AI-generated narrative · Backend: " +
        backend +
        " · Generated " +
        when;
      footnote.classList.remove("visually-hidden");
      footnote.removeAttribute("aria-hidden");
    }
    button.style.display = "none";
    button.setAttribute("aria-hidden", "true");
    clearStatus();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", onReady);
  } else {
    onReady();
  }
})();
