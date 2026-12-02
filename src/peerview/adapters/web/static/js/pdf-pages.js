// Draws the pages of a PDF with PDF.js wherever a page shows one ([data-pdf]), with the
// comments pinned to them, and lets a reviewer mark an area of a page to pin a comment to
// (ADR 0032). PDF.js is loaded only when a PDF is on the page. Plain JavaScript, no build.
const VENDOR = new URL("../vendor/pdfjs/", import.meta.url).href;
const HINT =
  "To pin your comment to a place, drag a box over part of a page, or press Comment on page N. " +
  "Otherwise it is about the whole work.";
const FIELDS = ["page", "x", "y", "w", "h"];
let library = null;

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function loadLibrary() {
  library ??= import(VENDOR + "pdf.min.mjs").then((pdfjs) => {
    pdfjs.GlobalWorkerOptions.workerSrc = VENDOR + "pdf.worker.min.mjs";
    return pdfjs;
  });
  return library;
}

function scan(scope) {
  for (const root of scope.querySelectorAll("[data-pdf]")) show(root);
}

async function show(root) {
  const details = root.closest("details");
  if (details && !details.open) {
    details.addEventListener("toggle", () => show(root), { once: true });
    return;
  }
  if (root.dataset.started) return;
  root.dataset.started = "1";
  root.setAttribute("aria-busy", "true");
  let doc;
  try {
    const pdfjs = await loadLibrary();
    doc = await pdfjs.getDocument({
      url: root.dataset.pdf,
      cMapUrl: VENDOR + "cmaps/",
      cMapPacked: true,
      standardFontDataUrl: VENDOR + "standard_fonts/",
      wasmUrl: VENDOR + "wasm/",
      iccUrl: VENDOR + "iccs/",
      enableXfa: false,
    }).promise;
  } catch {
    root.replaceChildren(make("p", "notice", "peerview.it cannot show this PDF here. Open it with the link below."));
    root.removeAttribute("aria-busy");
    return;
  }
  const form = root.closest("[data-annotatable]") ? document.getElementById("comment-form") : null;
  if (form) offerMarking(form);
  const scope = root.closest("[data-pin-scope]") || document;
  const pins = [...scope.querySelectorAll("[data-pin]")];
  const drawer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        drawer.unobserve(entry.target);
        drawPage(entry.target);
      }
    },
    { rootMargin: "800px 0px" },
  );
  for (let n = 1; n <= doc.numPages; n++) {
    const page = await doc.getPage(n);
    const size = page.getViewport({ scale: 1 });
    const figure = make("figure", "pdf-page");
    figure.dataset.page = String(n);
    figure.pdfPage = page;
    const sheet = make("div", "pdf-sheet");
    sheet.style.aspectRatio = `${size.width} / ${size.height}`;
    const layer = make("div", "pdf-pins");
    sheet.append(make("canvas"), layer);
    const caption = make("figcaption", "", `Page ${n} of ${doc.numPages}`);
    if (form) {
      const whole = make("button", "btn btn-small btn-secondary", `Comment on page ${n}`);
      whole.type = "button";
      whole.addEventListener("click", () => {
        clearPending();
        const box = make("div", "pdf-pin pdf-pin-page pdf-pending");
        layer.append(box);
        place(box, { x: 0, y: 0, w: 1, h: 1 });
        pinTo(form, n, { x: 0, y: 0, w: 1, h: 1 }, `Page ${n}`);
      });
      caption.append(" ", whole);
      mark(layer, n, form);
    }
    figure.append(sheet, caption);
    root.append(figure);
    for (const item of pins) drawPin(layer, item, n);
    drawer.observe(figure);
  }
  root.removeAttribute("aria-busy");
  root.dataset.pages = String(doc.numPages);
}

async function drawPage(figure) {
  const page = figure.pdfPage;
  const canvas = figure.querySelector("canvas");
  const width = figure.querySelector(".pdf-sheet").clientWidth || 600;
  const scale = (width / page.getViewport({ scale: 1 }).width) * (window.devicePixelRatio || 1);
  const viewport = page.getViewport({ scale });
  canvas.width = Math.floor(viewport.width);
  canvas.height = Math.floor(viewport.height);
  await page.render({ canvas, viewport }).promise;
  figure.dataset.drawn = "1";
}

function place(box, area) {
  box.style.left = `${area.x * 100}%`;
  box.style.top = `${area.y * 100}%`;
  box.style.width = `${area.w * 100}%`;
  box.style.height = `${area.h * 100}%`;
}

function drawPin(layer, item, n) {
  let pin;
  try {
    pin = JSON.parse(item.dataset.pin);
  } catch {
    return;
  }
  if (Number(pin.page) !== n) return;
  const label = item.dataset.pinLabel || "";
  const area = { x: +pin.x, y: +pin.y, w: +pin.w, h: +pin.h };
  const box = make("a", area.w >= 1 && area.h >= 1 ? "pdf-pin pdf-pin-page" : "pdf-pin");
  box.append(make("span", "pin-number", label));
  box.href = "#" + item.id;
  box.setAttribute("aria-label", `Comment ${label}`);
  place(box, area);
  layer.append(box);
}

// -- marking an area (reviewers) -----------------------------------------------------------

function offerMarking(form) {
  const said = document.getElementById("comment-selected");
  if (said && !said.dataset.hint) {
    said.dataset.hint = HINT;
    said.textContent = HINT;
  }
  for (const name of FIELDS) {
    if (form.querySelector(`input[name="${name}"]`)) continue;
    const input = make("input");
    input.type = "hidden";
    input.name = name;
    input.dataset.pinField = "";
    form.append(input);
  }
}

function clearPending() {
  for (const box of document.querySelectorAll(".pdf-pending")) box.remove();
}

function pinTo(form, n, area, label) {
  const values = { page: n, ...area };
  for (const name of FIELDS) form.querySelector(`input[name="${name}"]`).value = String(values[name]);
  const said = document.getElementById("comment-selected");
  if (said) said.textContent = label;
  const unpin = document.getElementById("comment-unpin");
  if (unpin) unpin.hidden = false;
  form.querySelector("textarea")?.focus();
}

function mark(layer, n, form) {
  layer.classList.add("pdf-markable");
  let start = null;
  let box = null;
  const point = (event) => {
    const r = layer.getBoundingClientRect();
    const clamp = (v) => Math.min(1, Math.max(0, v));
    return { x: clamp((event.clientX - r.left) / r.width), y: clamp((event.clientY - r.top) / r.height) };
  };
  const between = (a, b) => ({
    x: Math.min(a.x, b.x),
    y: Math.min(a.y, b.y),
    w: Math.abs(a.x - b.x),
    h: Math.abs(a.y - b.y),
  });
  layer.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || event.target.closest("a")) return;
    event.preventDefault();
    clearPending();
    start = point(event);
    box = make("div", "pdf-pin pdf-pending");
    layer.append(box);
    place(box, { ...start, w: 0, h: 0 });
    layer.setPointerCapture(event.pointerId);
  });
  layer.addEventListener("pointermove", (event) => {
    if (start) place(box, between(start, point(event)));
  });
  layer.addEventListener("pointerup", (event) => {
    if (!start) return;
    const area = between(start, point(event));
    start = null;
    if (area.w < 0.01 || area.h < 0.01) {
      box.remove(); // a click, not a box
      return;
    }
    place(box, area);
    pinTo(form, n, area, `Page ${n}, the marked area`);
  });
}

document.addEventListener("click", (event) => {
  if (!event.target.closest("#comment-unpin")) return;
  clearPending();
  for (const input of document.querySelectorAll("#comment-form [data-pin-field]")) input.value = "";
});

document.addEventListener("htmx:load", (event) => scan(event.detail.elt));
scan(document);
