/* Schedule Forensics Tool — upload landing page progressive enhancement.
 *
 * Vanilla JS, no external dependencies, no build step. Wraps the
 * whole module in an IIFE to avoid leaking globals. No localStorage,
 * sessionStorage, IndexedDB, or document.cookie writes — all state
 * lives in the Flask session via the JSON API.
 *
 * Browser support: Chrome 90+, Edge 90+, Firefox 88+, Safari 14+.
 * No top-level await, no nullish coalescing without fallback.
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

  var STATUS_CLEAR_MS = 3000;

  function onReady() {
    document.body.classList.remove("no-js");
    document.body.classList.add("js-enabled");

    wireUploadForm();
    wireDropzone();
    wireFileInput();
    wireEndSessionForm();
    wireExistingRowRemoveButtons();
  }

  function getStatusEl() {
    return document.getElementById("upload-status");
  }

  function getFileListEmptyEl() {
    return document.getElementById("file-list-empty");
  }

  function getFileListTableEl() {
    return document.getElementById("file-list");
  }

  function setStatus(text) {
    var el = getStatusEl();
    if (el) {
      el.textContent = text;
    }
  }

  function setStatusTransient(text) {
    setStatus(text);
    window.setTimeout(function () {
      var el = getStatusEl();
      if (el && el.textContent === text) {
        el.textContent = "";
      }
    }, STATUS_CLEAR_MS);
  }

  function wireUploadForm() {
    var form = document.getElementById("upload-form");
    if (!form) {
      return;
    }
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var input = document.getElementById("file-input");
      if (input && input.files && input.files.length > 0) {
        uploadFile(input.files[0]);
        input.value = "";
      }
    });
  }

  function wireDropzone() {
    var dropzone = document.getElementById("dropzone");
    if (!dropzone) {
      return;
    }
    dropzone.addEventListener("dragenter", function (event) {
      event.preventDefault();
      dropzone.classList.add("dragging");
    });
    dropzone.addEventListener("dragover", function (event) {
      event.preventDefault();
      dropzone.classList.add("dragging");
    });
    dropzone.addEventListener("dragleave", function () {
      dropzone.classList.remove("dragging");
    });
    dropzone.addEventListener("drop", function (event) {
      event.preventDefault();
      dropzone.classList.remove("dragging");
      if (!event.dataTransfer || !event.dataTransfer.files) {
        return;
      }
      var files = event.dataTransfer.files;
      for (var i = 0; i < files.length; i += 1) {
        uploadFile(files[i]);
      }
    });
  }

  function wireFileInput() {
    var input = document.getElementById("file-input");
    if (!input) {
      return;
    }
    input.addEventListener("change", function () {
      if (input.files && input.files.length > 0) {
        uploadFile(input.files[0]);
        input.value = "";
      }
    });
  }

  function wireEndSessionForm() {
    var form = document.getElementById("end-session-form");
    if (!form) {
      return;
    }
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      endSession();
    });
  }

  function wireExistingRowRemoveButtons() {
    var forms = document.querySelectorAll(".row-action-noscript");
    for (var i = 0; i < forms.length; i += 1) {
      attachRowRemoveHandler(forms[i]);
    }
  }

  function attachRowRemoveHandler(form) {
    form.addEventListener("submit", function (event) {
      event.preventDefault();
      var fileId = form.getAttribute("data-file-id");
      var row = form.closest("tr");
      if (fileId && row) {
        removeFile(fileId, row);
      }
    });
  }

  function uploadFile(file) {
    // Set once the server has confirmed the work is done. Everything
    // after that point is presentation, so the terminal handler can
    // tell "we never reached the server" from "the server did it and
    // the page failed to redraw". Declared per call: two concurrent
    // uploads must not share a phase flag.
    var succeeded = false;
    var formData = new FormData();
    formData.append("file", file);
    setStatus("Uploading " + file.name + "...");
    fetch("/upload", {
      method: "POST",
      body: formData
    })
      .then(function (response) {
        return response
          .json()
          .catch(function () {
            return null;
          })
          .then(function (body) {
            return { status: response.status, body: body };
          });
      })
      .then(function (result) {
        if (result.status === 201 && result.body) {
          // The file is on the server from here on.
          succeeded = true;
          appendFileRow(result.body);
          setStatusTransient("Uploaded " + result.body.original_filename);
        } else if (result.body && result.body.error) {
          setStatus(result.body.error);
        } else {
          setStatus("Upload failed (status " + result.status + ")");
        }
      })
      .catch(function (error) {
        if (succeeded) {
          setStatus(
            "Upload completed on the server, but this page could not be " +
              "updated. Reload to see the current file list."
          );
        } else {
          setStatus(
            "Upload failed — could not reach the server. Please try again."
          );
        }
        reportFailure("upload", succeeded, error);
      });
  }

  function removeFile(fileId, rowEl) {
    var succeeded = false;
    fetch("/session/files/" + fileId, { method: "DELETE" })
      .then(function (response) {
        if (response.status === 204) {
          // 204 means the server has already deleted it.
          succeeded = true;
          if (rowEl && rowEl.parentNode) {
            rowEl.parentNode.removeChild(rowEl);
          }
          updateEmptyStateIfNeeded();
          setStatusTransient("Removed file");
          return null;
        }
        return response
          .json()
          .catch(function () {
            return null;
          })
          .then(function (body) {
            if (body && body.error) {
              setStatus(body.error);
            } else {
              setStatus("Remove failed (status " + response.status + ")");
            }
          });
      })
      .catch(function (error) {
        if (succeeded) {
          setStatus(
            "The file was removed on the server, but this page could not " +
              "be updated. Reload to see the current file list."
          );
        } else {
          setStatus(
            "Remove failed — could not reach the server. Please try again."
          );
        }
        reportFailure("removeFile", succeeded, error);
      });
  }

  function endSession() {
    var succeeded = false;
    fetch("/session", { method: "DELETE" })
      .then(function (response) {
        if (response.status === 200) {
          succeeded = true;
          window.location.reload();
          return null;
        }
        return response
          .json()
          .catch(function () {
            return null;
          })
          .then(function (body) {
            if (body && body.error) {
              setStatus(body.error);
            } else {
              setStatus("End session failed (status " + response.status + ")");
            }
          });
      })
      .catch(function (error) {
        if (succeeded) {
          setStatus(
            "The session was ended on the server, but this page could not " +
              "be updated. Reload to continue."
          );
        } else {
          setStatus(
            "End session failed — could not reach the server. Please try again."
          );
        }
        reportFailure("endSession", succeeded, error);
      });
  }

  function appendFileRow(record) {
    var emptyEl = getFileListEmptyEl();
    if (emptyEl && emptyEl.parentNode) {
      emptyEl.parentNode.removeChild(emptyEl);
    }
    var table = getFileListTableEl();
    if (!table) {
      table = buildFileListTable();
    }
    var tbody = table.querySelector("tbody");
    if (!tbody) {
      return;
    }
    tbody.appendChild(buildFileRow(record));
  }

  function buildFileListTable() {
    var section = document.querySelector(
      "section[aria-labelledby='file-list-heading']"
    );
    if (!section) {
      return null;
    }
    var table = document.createElement("table");
    table.className = "file-list";
    table.id = "file-list";

    var caption = document.createElement("caption");
    caption.className = "visually-hidden";
    caption.textContent = "Files uploaded in this session";
    table.appendChild(caption);

    var thead = document.createElement("thead");
    var headerRow = document.createElement("tr");
    var headers = ["Filename", "Size", "Uploaded", "Analyze", ""];
    for (var i = 0; i < headers.length; i += 1) {
      var th = document.createElement("th");
      th.scope = "col";
      if (headers[i] === "") {
        var hidden = document.createElement("span");
        hidden.className = "visually-hidden";
        hidden.textContent = "Actions";
        th.appendChild(hidden);
      } else {
        th.textContent = headers[i];
      }
      headerRow.appendChild(th);
    }
    thead.appendChild(headerRow);
    table.appendChild(thead);

    var tbody = document.createElement("tbody");
    table.appendChild(tbody);

    section.appendChild(table);
    return table;
  }

  function buildFileRow(record) {
    var row = document.createElement("tr");
    row.setAttribute("data-file-id", record.file_id);

    var nameTd = document.createElement("td");
    nameTd.textContent = record.original_filename;
    row.appendChild(nameTd);

    var sizeTd = document.createElement("td");
    sizeTd.textContent = String(record.size_bytes) + " bytes";
    row.appendChild(sizeTd);

    var timestampTd = document.createElement("td");
    timestampTd.textContent = record.upload_timestamp;
    row.appendChild(timestampTd);

    var analyzeTd = document.createElement("td");
    var analyzeLink = document.createElement("a");
    analyzeLink.className = "btn-secondary";
    analyzeLink.href = "/dashboard/" + record.file_id;
    analyzeLink.setAttribute(
      "aria-label",
      "Analyze " + record.original_filename
    );
    analyzeLink.textContent = "Analyze";
    analyzeTd.appendChild(analyzeLink);
    row.appendChild(analyzeTd);

    var actionTd = document.createElement("td");
    var form = document.createElement("form");
    form.method = "post";
    form.action = "/session/files/" + record.file_id + "/remove";
    form.className = "row-action-noscript";
    form.setAttribute("data-file-id", record.file_id);
    form.style.display = "inline-block";

    var btn = document.createElement("button");
    btn.type = "submit";
    btn.className = "btn-danger-small";
    btn.setAttribute("aria-label", "Remove " + record.original_filename);
    btn.textContent = "Remove";
    form.appendChild(btn);

    attachRowRemoveHandler(form);
    actionTd.appendChild(form);
    row.appendChild(actionTd);
    return row;
  }

  function updateEmptyStateIfNeeded() {
    var table = getFileListTableEl();
    if (!table) {
      return;
    }
    var tbody = table.querySelector("tbody");
    if (tbody && tbody.children.length === 0) {
      var section = table.parentNode;
      if (section && section.removeChild) {
        section.removeChild(table);
      }
      var empty = document.createElement("p");
      empty.id = "file-list-empty";
      empty.textContent = "No files uploaded yet.";
      if (section) {
        section.appendChild(empty);
      }
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", onReady);
  } else {
    onReady();
  }
})();
