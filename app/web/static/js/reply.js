/* Shows a model's reply the way it was meant: tables as tables, lists as
 * lists, bold as bold.
 *
 * Every piece of text goes in as a text node. A reply is an untrusted
 * string, and nothing in it can become an element that this file did not
 * make: no link, no picture, no script. A picture's address or a link is
 * shown as it was written, because following one would tell its owner
 * something, and this page says what leaves the workstation.
 *
 * **Nothing is dropped.** What is not understood is shown as it was
 * written, marks and all. A row with more cells than its table has columns
 * keeps them. A numbered list keeps the numbers it was given: the browser's
 * own count would have made 3, 7, 9 into 1, 2, 3. A dash before a line stays a
 * dash, because "- 5 days" can be meant as a figure, and so does ">". For the
 * same reason `_` is never a mark here (task names have it), and a star is
 * one only where it cannot be a wildcard, a footnote or a multiplication.
 */

(() => {
  "use strict";

  const FENCE = /^ {0,3}(```+|~~~+)(.*)$/;
  // "# of tasks: 12" is a count.
  const HEADING = /^ {0,3}(#{1,6})\s+(?!of\b)(\S.*)$/;
  const ITEM = /^(\s*)([-*]|\d{1,9}[.)])(\s+)(\S.*)$/;

  // Code, bold, italic. Code first: marks inside it are not marks. Each ends
  // on its own line and within 600 characters, or a text full of openings
  // would be searched to its end for every one of them.
  const OPENS = "(?<![^\\s([{\"'“‘/—–])";
  const CLOSES = "(?![^\\s)\\]}\"'”’/—–.,;:!?-])";
  const MARKS = new RegExp(
    [
      "(?<!`)(`{1,4})(?!`)([^\\n]{0,600}?[^`\\n])\\1(?!`)",
      `${OPENS}\\*\\*(?=[^\\s*)\\]}.,;:!?])([^\\n]{0,600}?[^\\s*([{])\\*\\*${CLOSES}`,
      `${OPENS}\\*(?=[\\p{L}\\p{N}"'“‘])([^*\\n]{0,600}?[\\p{L}\\p{N}.!?)%"'”’])\\*${CLOSES}`,
    ].join("|"),
    "gu"
  );

  /* Lists in lists, and marks in marks, beyond which text stays text. A reply
   * of two thousand dashes took the page down with it. */
  const DEEPEST = 12;

  function make(tag, ...children) {
    const node = document.createElement(tag);
    node.append(...children); // a string becomes a text node
    return node;
  }

  function inline(parent, text, depth = 0) {
    if (depth > DEEPEST) {
      parent.append(text);
      return parent;
    }
    let from = 0;
    for (const found of text.matchAll(MARKS)) {
      const [all, , code, strong, emphasis] = found;
      parent.append(text.slice(from, found.index));
      if (code !== undefined) parent.append(make("code", code));
      else parent.append(inline(make(strong ? "strong" : "em"), strong || emphasis, depth + 1));
      from = found.index + all.length;
    }
    parent.append(text.slice(from));
    return parent;
  }

  function cellsOf(line) {
    const inner = line.trim().replace(/^\|/, "").replace(/(?<!\\)\|$/, "");
    return inner.split(/(?<!\\)\|/).map((cell) => cell.trim().replaceAll("\\|", "|"));
  }

  function isTable(lines, at) {
    const divider = lines[at + 1];
    if (!lines[at].includes("|") || !divider || !divider.includes("|")) return false;
    const sides = cellsOf(divider);
    return (
      sides.every((cell) => /^:?-+:?$/.test(cell)) && sides.length === cellsOf(lines[at]).length
    );
  }

  function isRule(line) {
    return /^(-{3,}|\*{3,}|_{3,})$/.test(line.replace(/\s/g, ""));
  }

  function row(tag, cells, sides) {
    const tr = make("tr");
    // A short row stays short: filled up, a small reply can be made to need
    // millions of cells.
    cells.forEach((text, at) => {
      const cell = make(tag);
      // A cell is one line in the text, so a line break in it is written out.
      text.split(/<br\s*\/?>/i).forEach((part, index) => {
        if (index) cell.append(make("br"));
        inline(cell, part);
      });
      if (sides[at]) cell.style.textAlign = sides[at];
      tr.append(cell);
    });
    return tr;
  }

  function table(lines, at) {
    const sides = cellsOf(lines[at + 1]).map((cell) => {
      if (!cell.endsWith(":")) return "";
      return cell.startsWith(":") ? "center" : "right";
    });
    const body = make("tbody");
    const whole = make("table", make("thead", row("th", cellsOf(lines[at]), sides)), body);
    let next = at + 2;
    while (next < lines.length && lines[next].includes("|")) {
      body.append(row("td", cellsOf(lines[next]), sides));
      next += 1;
    }
    const frame = make("div", whole);
    frame.className = "table";
    return [frame, next];
  }

  function fence(lines, at) {
    const [, mark, language] = lines[at].match(FENCE);
    let end = at + 1;
    const closing = (line) => line.trim().startsWith(mark) && !line.trim().replaceAll(mark[0], "");
    while (end < lines.length && !closing(lines[end])) end += 1;
    const pre = make("pre", make("code", lines.slice(at + 1, end).join("\n")));
    if (!language.trim()) return [pre, end + 1];
    const label = make("div", language.trim());
    label.className = "language";
    return [make("div", label, pre), end + 1];
  }

  /* One list, with whatever is indented under its items. */
  function list(lines, at, depth) {
    const numbered = (mark) => /\d/.test(mark);
    const [, indent, first] = lines[at].match(ITEM);
    const whole = make(numbered(first) ? "ol" : "ul");
    if (first === "-") whole.className = "dashed";
    const next_ = nextText(lines);
    let next = at;
    while (next < lines.length) {
      const found = lines[next].match(ITEM);
      if (!found || found[1].length !== indent.length) break;
      const [, , mark, gap, text] = found;
      if (numbered(mark) ? !numbered(first) : mark !== first) break;
      if (isRule(lines[next])) break;

      const own = [text];
      const column = indent.length + mark.length + gap.length;
      next += 1;
      while (next < lines.length) {
        const line = lines[next];
        const margin = line.length - line.trimStart().length;
        const text = lines[next_[next]] || "";
        if (text.length - text.trimStart().length <= indent.length) break;
        own.push(line.slice(Math.min(margin, column)));
        next += 1;
      }
      const item = make("li");
      if (numbered(mark)) item.value = parseInt(mark, 10);
      blocks(item, own, depth + 1);
      whole.append(item);

      // An empty line between two items does not end their list.
      const after = next_[next];
      const following = after < lines.length && lines[after].match(ITEM);
      if (following && following[1].length === indent.length) next = after;
    }
    return [whole, next];
  }

  /* For each line, which one is the next that is not empty: itself, mostly. */
  function nextText(lines) {
    const next = new Array(lines.length + 1).fill(lines.length);
    for (let at = lines.length - 1; at >= 0; at -= 1) {
      next[at] = lines[at].trim() ? at : next[at + 1];
    }
    return next;
  }

  function blocks(parent, lines, depth = 0) {
    if (depth > DEEPEST) {
      parent.append(make("p", lines.join("\n")));
      return parent;
    }
    let at = 0;
    let paragraph = [];
    const flush = () => {
      if (paragraph.length) parent.append(inline(make("p"), paragraph.join("\n")));
      paragraph = [];
    };
    const place = ([node, next]) => {
      flush();
      parent.append(node);
      at = next;
    };

    while (at < lines.length) {
      const line = lines[at];
      if (!line.trim()) {
        flush();
        at += 1;
      } else if (FENCE.test(line) && !line.match(FENCE)[2].includes("`")) {
        place(fence(lines, at));
      } else if (isTable(lines, at)) {
        place(table(lines, at));
      } else if (isRule(line)) {
        place([make("hr"), at + 1]);
      } else if (HEADING.test(line)) {
        const [, marks, text] = line.match(HEADING);
        // The page has an h1 and an h2 of its own.
        place([inline(make(`h${Math.min(marks.length + 2, 6)}`), text), at + 1]);
      } else if (ITEM.test(line)) {
        place(list(lines, at, depth));
      } else {
        paragraph.push(line);
        at += 1;
      }
    }
    flush();
    return parent;
  }

  /* Puts `text` into `parent` in place of what is there. */
  function draw(parent, text) {
    const drawn = document.createDocumentFragment();
    blocks(drawn, text.split(/\r?\n/));
    parent.replaceChildren(drawn);
  }

  /* The text of an element, with its line breaks. */
  function textOf(node) {
    if (node.nodeName === "BR") return "\n";
    return node.childNodes.length ? [...node.childNodes].map(textOf).join("") : node.textContent;
  }

  /* Something that Excel would take for a formula. A name in a schedule can be
   * written to be one, and it would run where the reply is pasted. Each line
   * counts: pasted, it can become a cell of its own. */
  function hasFormula(parent) {
    const places = parent.querySelectorAll("th, td, p, li, h3, h4, h5, h6, pre");
    return [...places].some((place) =>
      textOf(place)
        .split("\n")
        .map((line) => line.trim())
        .some(
          (line) =>
            /^[=+@-]/.test(line) &&
            !/^[+-]?[\d.,]+\s*[%a-z]*$/i.test(line) &&
            !/^-+$/.test(line)
        )
    );
  }

  /* Copies the reply twice over: as it was written, and with its tables, so
   * that Word and Excel get cells. Resolves to false when only the first
   * could be given. `note` is what is missing from the reply. */
  async function copy(parent, text, note) {
    const whole = note ? `${text}\n\n[${note}]` : text;
    if (!parent.querySelector("table") || hasFormula(parent) || !window.ClipboardItem) {
      await navigator.clipboard.writeText(whole);
      return !parent.querySelector("table");
    }
    const markup = [...parent.childNodes, ...(note ? [make("p", `[${note}]`)] : [])]
      .map((node) => new XMLSerializer().serializeToString(node))
      .join("");
    await navigator.clipboard.write([
      new ClipboardItem({
        "text/plain": new Blob([whole], { type: "text/plain" }),
        "text/html": new Blob([markup], { type: "text/html" }),
      }),
    ]);
    return true;
  }

  window.Reply = { draw, copy };
})();
