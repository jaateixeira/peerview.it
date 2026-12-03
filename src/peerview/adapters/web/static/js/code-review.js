// Code under review (ADR 0035). The server sends the list of files and one coloured file;
// this opens another file without leaving the page, shows each pinned comment under its
// lines, and lets a reviewer pick lines to comment on. Plain JavaScript, no build.
const HINT =
  "To pin your comment to a line, press its number. For several lines, press the first number, " +
  "then the last with Shift held, or set “through line”. Otherwise it is about the whole work.";
const picked = { browser: null, part: "", start: 0, end: 0 };

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function formOf(browser) {
  return browser.closest("[data-annotatable]") ? document.getElementById("comment-form") : null;
}

function pinsOf(browser) {
  const scope = browser.closest("[data-pin-scope]") || document;
  const found = [];
  for (const item of scope.querySelectorAll("[data-pin]")) {
    try {
      const pin = JSON.parse(item.dataset.pin);
      if (pin.file) found.push({ item, pin });
    } catch {
      // not a pin this page can draw
    }
  }
  return found;
}

function rowOf(browser, line) {
  return browser.querySelector(`.code-lines tr[data-line="${line}"]`);
}

// -- comments under their lines, and how many each file has -------------------------------

function note(item) {
  const box = make("div", "code-comment");
  const number = make("a", "pin-number", item.dataset.pinLabel || "");
  number.href = "#" + item.id;
  number.setAttribute("aria-label", `Comment ${item.dataset.pinLabel || ""} in the list`);
  box.append(number, " ", make("span", "", item.dataset.pinText || ""));
  return box;
}

function decorate(browser) {
  const file = browser.querySelector(".code-file");
  const part = file ? file.dataset.part : "";
  const pins = pinsOf(browser);
  for (const old of browser.querySelectorAll(".code-note, .pin-count, .code-file-note")) old.remove();
  for (const { item, pin } of pins) {
    if (pin.file !== part || !file) continue;
    const last = pin.end ? rowOf(browser, pin.end) : null;
    if (!last) {
      const about = note(item);
      about.classList.add("code-file-note");
      file.querySelector(".code-path").after(about);
      continue;
    }
    for (let n = +pin.start; n <= +pin.end; n++) rowOf(browser, n)?.classList.add("code-commented");
    const row = make("tr", "code-note");
    const cell = make("td");
    cell.colSpan = 2;
    cell.append(note(item));
    row.append(cell);
    let after = last;
    while (after.nextElementSibling?.classList.contains("code-note")) after = after.nextElementSibling;
    after.after(row);
  }
  for (const link of browser.querySelectorAll(".code-tree a[data-part]")) {
    const count = pins.filter(({ pin }) => pin.file === link.dataset.part).length;
    if (!count) continue;
    const badge = make("span", "pin-count", String(count));
    badge.setAttribute("aria-label", `${count} comment${count === 1 ? "" : "s"}`);
    link.append(" ", badge);
  }
  const form = formOf(browser);
  if (form && file && !file.querySelector(".code-file-comment")) {
    const whole = make("button", "btn btn-small btn-secondary code-file-comment", "Comment on this file");
    whole.type = "button";
    file.querySelector(".code-path").append(" ", whole);
    const said = document.getElementById("comment-selected");
    if (said && said.dataset.hint !== HINT) {
      said.dataset.hint = HINT;
      if (!picked.part) said.textContent = HINT;
    }
  }
}

// -- another file, without leaving the page ------------------------------------------------

async function open(browser, part, line) {
  if (browser.dataset.part !== part) {
    unpick();
    let piece;
    try {
      const reply = await fetch(`${browser.dataset.code}?part=${encodeURIComponent(part)}`, {
        credentials: "same-origin",
      });
      if (!reply.ok) throw new Error(String(reply.status));
      piece = await reply.text();
    } catch {
      window.location.href = `?part=${encodeURIComponent(part)}${line ? "#L" + line : ""}`;
      return;
    }
    browser.querySelector(".code-pane").innerHTML = piece;
    browser.dataset.part = part;
    for (const link of browser.querySelectorAll(".code-tree a[data-part]")) {
      if (link.dataset.part === part) link.setAttribute("aria-current", "true");
      else link.removeAttribute("aria-current");
    }
    if (!browser.closest("[data-pin-scope]")) {
      const address = `?part=${part.split("/").map(encodeURIComponent).join("/")}`;
      window.history.replaceState(null, "", address + (line ? "#L" + line : ""));
    }
    decorate(browser);
    const files = browser.querySelector(".code-files");
    if (files && window.matchMedia("(max-width: 899px)").matches) files.open = false;
  }
  const target = line ? rowOf(browser, line) : browser.querySelector(".code-file");
  if (!target) return;
  for (const row of browser.querySelectorAll(".code-shown")) row.classList.remove("code-shown");
  if (line) target.classList.add("code-shown");
  target.scrollIntoView({ block: line ? "center" : "nearest" });
}

// -- picking lines to comment on (reviewers) -----------------------------------------------

function field(form, name) {
  let input = form.querySelector(`input[name="${name}"]`);
  if (!input) {
    input = make("input");
    input.type = "hidden";
    input.name = name;
    form.append(input);
  }
  return input;
}

function unpick() {
  const form = document.getElementById("comment-form");
  const home = document.getElementById("comment-form-home");
  if (picked.browser) {
    for (const row of picked.browser.querySelectorAll(".code-picked")) row.classList.remove("code-picked");
  }
  if (form) {
    for (const name of ["file", "start", "end", "quote"]) field(form, name).value = "";
    form.querySelector(".code-through")?.remove();
    if (home) home.after(form);
  }
  for (const row of document.querySelectorAll(".code-form-row")) row.remove();
  const said = document.getElementById("comment-selected");
  if (said && picked.part) said.textContent = said.dataset.hint || HINT;
  const unpin = document.getElementById("comment-unpin");
  if (unpin) unpin.hidden = true;
  Object.assign(picked, { browser: null, part: "", start: 0, end: 0 });
}

function through(form, browser) {
  let label = form.querySelector(".code-through");
  if (!label) {
    label = make("label", "field code-through", "Through line ");
    const input = make("input");
    input.type = "number";
    input.addEventListener("change", () => {
      const lines = +browser.querySelector(".code-file").dataset.lines;
      picked.end = Math.min(Math.max(+input.value || picked.start, picked.start), lines);
      show(form, browser, false);
    });
    label.append(input);
    form.querySelector("textarea").closest("label").before(label);
  }
  const input = label.querySelector("input");
  input.min = String(picked.start);
  input.max = browser.querySelector(".code-file").dataset.lines;
  input.value = String(picked.end);
}

function show(form, browser, focus = true) {
  const { part, start, end } = picked;
  field(form, "file").value = part;
  field(form, "start").value = start ? String(start) : "";
  field(form, "end").value = end ? String(end) : "";
  field(form, "quote").value = "";
  for (const row of browser.querySelectorAll(".code-picked")) row.classList.remove("code-picked");
  for (let n = start; start && n <= end; n++) rowOf(browser, n)?.classList.add("code-picked");
  const where = !start ? part : start === end ? `${part}, line ${start}` : `${part}, lines ${start} to ${end}`;
  const said = document.getElementById("comment-selected");
  if (said) said.textContent = where;
  const unpin = document.getElementById("comment-unpin");
  if (unpin) unpin.hidden = false;
  if (!document.getElementById("comment-form-home")) {
    const home = make("span");
    home.id = "comment-form-home";
    home.hidden = true;
    form.before(home);
  }
  if (start) {
    let row = form.closest(".code-form-row");
    if (!row) {
      row = make("tr", "code-form-row");
      const cell = make("td");
      cell.colSpan = 2;
      cell.append(form);
      row.append(cell);
    }
    let after = rowOf(browser, end);
    while (after.nextElementSibling?.classList.contains("code-note")) after = after.nextElementSibling;
    after.after(row);
    through(form, browser);
  } else {
    form.querySelector(".code-through")?.remove();
    browser.querySelector(".code-path").after(form);
  }
  for (const row of document.querySelectorAll(".code-form-row")) if (!row.contains(form)) row.remove();
  if (focus) form.querySelector("textarea")?.focus({ preventScroll: false });
}

function pick(browser, line, extend) {
  const form = formOf(browser);
  if (!form) return;
  const part = browser.dataset.part;
  if (picked.browser && picked.browser !== browser) unpick();
  if (line && extend && picked.part === part && picked.start) {
    const low = Math.min(picked.start, line);
    const high = Math.max(picked.end, line);
    Object.assign(picked, { start: low, end: high });
  } else {
    Object.assign(picked, { part, start: line, end: line });
  }
  picked.browser = browser;
  show(form, browser);
}

document.addEventListener("click", (event) => {
  if (event.target.closest("#comment-unpin")) return unpick();
  const browser = event.target.closest(".code-browser");
  if (!browser) {
    const jump = event.target.closest('#comments a[href^="?part="]');
    const first = jump && document.querySelector("#artifact .code-browser");
    if (!first) return;
    event.preventDefault();
    const address = new URL(jump.href);
    return open(first, address.searchParams.get("part"), +address.hash.replace("#L", "") || 0);
  }
  const file = event.target.closest(".code-tree a[data-part]");
  if (file) {
    event.preventDefault();
    return open(browser, file.dataset.part, 0);
  }
  if (event.target.closest(".code-file-comment")) return pick(browser, 0, false);
  const number = event.target.closest(".code-lines th a");
  if (number && formOf(browser)) {
    event.preventDefault();
    pick(browser, +number.closest("tr").dataset.line, event.shiftKey);
  }
});

function scan(scope) {
  const narrow = window.matchMedia("(max-width: 899px)").matches;
  for (const browser of scope.querySelectorAll(".code-browser")) {
    decorate(browser);
    // on a phone, coming back to a file: the list of files folds away
    const files = browser.querySelector(".code-files");
    if (files && narrow && window.location.search.includes("part=")) files.open = false;
  }
}

document.addEventListener("htmx:load", (event) => scan(event.detail.elt));
scan(document);
