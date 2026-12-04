// A video under review (ADR 0037). The browser's own player plays it; this adds steps back
// and forward, a line with a numbered mark for every comment pinned to a moment, and, for a
// reviewer, "Comment at 1:23" with an optional end for a stretch. Plain JavaScript, no build.
// Without it the video still plays and a comment is about the whole video.
const STEP = 5; // seconds
const HINT =
  "To pin your comment to a moment, press “Comment at …” under the video. Otherwise it is " +
  "about the whole video.";

function make(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

function button(text, className) {
  const node = make("button", `btn btn-small btn-secondary ${className || ""}`.trim(), text);
  node.type = "button";
  return node;
}

function clock(seconds, tenths = false) {
  const whole = Math.floor(seconds);
  const h = Math.floor(whole / 3600);
  const m = Math.floor((whole % 3600) / 60);
  const s = String(whole % 60).padStart(2, "0");
  const tail = tenths ? "." + Math.floor((seconds - whole) * 10) : "";
  return (h ? `${h}:${String(m).padStart(2, "0")}` : String(m)) + `:${s}${tail}`;
}

function lengthOf(box, video) {
  if (Number.isFinite(video.duration) && video.duration > 0) return video.duration;
  return +box.dataset.seconds || 0;
}

function pinsOf(box) {
  const scope = box.closest("[data-pin-scope]") || document;
  const found = [];
  for (const item of scope.querySelectorAll("[data-pin]")) {
    try {
      const pin = JSON.parse(item.dataset.pin);
      if (pin.at !== undefined) found.push({ item, at: +pin.at, to: pin.to ? +pin.to : null });
    } catch {
      // not a pin this page can draw
    }
  }
  return found;
}

function field(form, name) {
  let input = form.querySelector(`input[name="${name}"]`);
  if (!input) {
    input = make("input");
    input.type = "hidden";
    input.name = name;
    form.prepend(input);
  }
  return input;
}

function go(video, seconds) {
  const end = Number.isFinite(video.duration) ? video.duration : Infinity;
  video.currentTime = Math.max(0, Math.min(seconds, end));
}

// -- the line of marks ---------------------------------------------------------------------

function drawMarks(box, video, line) {
  for (const old of line.querySelectorAll(".video-mark, .video-stretch")) old.remove();
  const length = lengthOf(box, video);
  if (!length) return;
  for (const { item, at, to } of pinsOf(box)) {
    const left = Math.min(at / length, 1) * 100;
    if (to !== null) {
      const stretch = make("span", "video-stretch");
      stretch.style.left = `${left}%`;
      stretch.style.width = `${Math.max((Math.min(to, length) - at) / length, 0) * 100}%`;
      line.append(stretch);
    }
    const label = item.dataset.pinLabel || "";
    const where = to === null ? clock(at) : `${clock(at)} to ${clock(to)}`;
    const mark = make("button", "video-mark pin-number", label);
    mark.type = "button";
    mark.style.left = `${left}%`;
    mark.title = `${where}: ${item.dataset.pinText || ""}`;
    mark.setAttribute("aria-label", `Comment ${label} at ${where}`);
    mark.addEventListener("click", (event) => {
      event.stopPropagation();
      video.pause();
      go(video, at);
      for (const lit of document.querySelectorAll(".pin-lit")) lit.classList.remove("pin-lit");
      item.classList.add("pin-lit");
      item.scrollIntoView({ block: "nearest", behavior: "smooth" });
    });
    line.append(mark);
  }
}

// -- a reviewer's comment at a moment ------------------------------------------------------

function unpick(form) {
  field(form, "at").value = "";
  form.querySelector(".video-to")?.remove();
  const said = document.getElementById("comment-selected");
  if (said) said.textContent = HINT;
  const unpin = document.getElementById("comment-unpin");
  if (unpin) unpin.hidden = true;
}

function pick(form, video) {
  video.pause();
  const at = video.currentTime;
  field(form, "at").value = at.toFixed(1);
  const said = document.getElementById("comment-selected");
  if (said) said.textContent = `Your comment is at ${clock(at)}.`;
  const unpin = document.getElementById("comment-unpin");
  if (unpin) {
    unpin.textContent = "About the whole video instead";
    unpin.hidden = false;
  }
  let row = form.querySelector(".video-to");
  if (!row) {
    row = make("p", "video-to");
    const label = make("label", "", "To ");
    const input = make("input");
    input.name = "to";
    input.size = 8;
    input.placeholder = "1:40";
    input.autocomplete = "off";
    input.setAttribute("aria-describedby", "video-to-hint");
    label.append(input);
    const now = button("Now", "video-to-now");
    now.title = "Where the video is now";
    now.addEventListener("click", () => {
      input.value = clock(video.currentTime, true);
    });
    const hint = make("small", "", "Only for a stretch: play on, then press Now.");
    hint.id = "video-to-hint";
    row.append(label, " ", now, " ", hint);
    form.querySelector("textarea").closest("label").before(row);
  }
  row.querySelector("input").value = "";
  form.querySelector("textarea").focus({ preventScroll: true });
  form.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

// -- one player ----------------------------------------------------------------------------

function setup(box) {
  const video = box.querySelector("video");
  if (!video || box.dataset.ready) return;
  box.dataset.ready = "1";

  const steps = make("div", "video-steps");
  const back = button(`Back ${STEP} s`);
  const play = button("Play", "video-play");
  const forward = button(`Forward ${STEP} s`);
  const now = make("span", "video-now");
  now.setAttribute("aria-live", "off");
  back.addEventListener("click", () => go(video, video.currentTime - STEP));
  forward.addEventListener("click", () => go(video, video.currentTime + STEP));
  play.addEventListener("click", () => (video.paused ? video.play() : video.pause()));
  steps.append(back, play, forward, now);

  const line = make("div", "video-line");
  line.title = "Press to go to that moment";
  const head = make("span", "video-head");
  line.append(head);
  line.addEventListener("click", (event) => {
    const length = lengthOf(box, video);
    const frame = line.getBoundingClientRect();
    if (length && frame.width) go(video, ((event.clientX - frame.left) / frame.width) * length);
  });

  const form = box.closest("[data-annotatable]") ? document.getElementById("comment-form") : null;
  let comment = null;
  if (form) {
    comment = button("Comment at 0:00", "video-comment");
    comment.classList.remove("btn-secondary");
    comment.addEventListener("click", () => pick(form, video));
    steps.append(comment);
    field(form, "at");
    const said = document.getElementById("comment-selected");
    if (said) {
      said.dataset.hint = HINT;
      said.textContent = HINT;
    }
  }

  function tell() {
    const length = lengthOf(box, video);
    now.textContent = length ? `${clock(video.currentTime)} / ${clock(length)}` : clock(video.currentTime);
    head.style.left = length ? `${Math.min(video.currentTime / length, 1) * 100}%` : "0";
    play.textContent = video.paused ? "Play" : "Pause";
    if (comment) comment.textContent = `Comment at ${clock(video.currentTime)}`;
  }
  for (const name of ["timeupdate", "seeked", "play", "pause", "loadedmetadata", "durationchange"]) {
    video.addEventListener(name, tell);
  }
  for (const name of ["loadedmetadata", "durationchange"]) {
    video.addEventListener(name, () => drawMarks(box, video, line));
  }
  video.after(steps, line);
  tell();
  drawMarks(box, video, line);
  fromAddress(video);
}

// `#t=83.4` in the address: where a comment is pinned. Go there, and stay still.
function fromAddress(video) {
  const found = /^#t=(\d+(?:\.\d+)?)$/.exec(location.hash);
  if (!found) return;
  const at = +found[1];
  const seek = () => {
    video.pause();
    go(video, at);
  };
  if (video.readyState >= 1) seek();
  else video.addEventListener("loadedmetadata", seek, { once: true });
  video.closest(".video-review").scrollIntoView({ block: "nearest" });
}

function setupAll() {
  for (const box of document.querySelectorAll("[data-video]")) setup(box);
}

document.addEventListener("click", (event) => {
  if (event.target.closest("#comment-unpin")) {
    const form = document.getElementById("comment-form");
    if (form && document.querySelector("[data-annotatable] [data-video]")) unpick(form);
    return;
  }
  // A comment's time in the list: the video goes there without leaving the page.
  const link = event.target.closest('a[href^="#t="]');
  const video = document.querySelector("[data-video] video");
  if (link && video) {
    event.preventDefault();
    history.replaceState(null, "", link.getAttribute("href"));
    fromAddress(video);
  }
});
window.addEventListener("hashchange", () => {
  const video = document.querySelector("[data-video] video");
  if (video) fromAddress(video);
});

// A choice that is only about one kind of file ("Reviewers may download the video") shows
// when the chosen file, or the one kept while its owner signed in, is of that kind.
function showChoices() {
  for (const choice of document.querySelectorAll("[data-for-files]")) {
    const input = choice.closest("form")?.querySelector('input[type="file"][name="file"]');
    const name = (input?.files?.[0]?.name || choice.dataset.keptName || "").toLowerCase();
    const endings = choice.dataset.forFiles.split(",").filter((ending) => ending.startsWith("."));
    choice.hidden = !endings.some((ending) => name.endsWith(ending));
  }
}
document.addEventListener("change", (event) => {
  if (event.target.matches?.('input[type="file"][name="file"]')) showChoices();
});

function start() {
  setupAll();
  showChoices();
}
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();
document.addEventListener("htmx:afterSettle", start);
document.addEventListener("toggle", setupAll, true); // "Show the comments on the video" opens
