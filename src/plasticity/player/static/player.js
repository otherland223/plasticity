import { clock, render, webLink } from "./answer.js";
import { boardIsOpen, closeBoard, describeBoard, inWords, showBoard } from "./board.js";
import { lastPicture, showChange, stepsInWords } from "./change.js";
import { clearDrawing, describe, draw } from "./drawing.js";
import { createJourney } from "./journey.js";
import { canRecord, onReading, playNext, prepareSound, record, stopReading } from "./sound.js";

const $ = (id) => document.getElementById(id);
const video = $("video"), log = $("log"), form = $("form"), question = $("question"), send = $("send");
const STARTERS = ["What am I looking at?", "Why is that true?", "Give me another example."];
const REVIEW = { passed: "Fact check by AI", changes_needed: "Fact check by AI: changes needed", open_findings: "Fact check by AI: open points" };
const history = []; // {role, text, t}
let running = null; // AbortController of the question being answered

const manifest = await (await fetch("bundle/manifest.json")).json();
const duration = manifest.video.duration;
document.title = $("title").textContent = manifest.title;
document.documentElement.lang = manifest.language;
document.documentElement.style.setProperty("--ratio", manifest.video.width / manifest.video.height);
video.src = `bundle/${manifest.video.path}`;
const track = video.appendChild(document.createElement("track"));
Object.assign(track, { kind: "captions", srclang: manifest.language, label: "Captions", src: `bundle/${manifest.captions}` });

function seek(t, play = true) { // play: true, false, or null for "go on as before"
  video.currentTime = t;
  if (play === null) return;
  if (play) video.play();
  video.scrollIntoView({ block: "nearest" });
}

// @relation(R-PLAY-1, scope=range_start)
const play = $("play"), position = $("position");
position.max = duration;
$("end").textContent = clock(duration);
const toggle = () => (video.paused ? video.play() : video.pause());
play.addEventListener("click", toggle);
video.addEventListener("click", toggle);
$("start").addEventListener("click", () => { toggle(); play.focus({ preventScroll: true }); }); // the big button disappears
for (const event of ["play", "seeking"]) video.addEventListener(event, () => { $("start").hidden = true; }, { once: true });
for (const event of ["play", "pause"]) {
  video.addEventListener(event, () => {
    play.setAttribute("aria-label", video.paused ? "Play" : "Pause");
    play.classList.toggle("active", !video.paused);
  });
}
position.addEventListener("keydown", (e) => { // five seconds, not a tenth of one
  const step = { ArrowRight: 5, ArrowUp: 5, ArrowLeft: -5, ArrowDown: -5 }[e.key];
  if (!step) return;
  e.preventDefault();
  video.currentTime = Math.min(Math.max(video.currentTime + step, 0), duration);
});
position.addEventListener("input", () => { video.currentTime = Number(position.value); });
$("mute").addEventListener("click", () => {
  video.muted = !video.muted;
  $("mute").setAttribute("aria-pressed", video.muted);
});
track.track.mode = "disabled"; // the picture has captions already; these can be larger and are read by the browser
$("cc").addEventListener("click", () => {
  const on = track.track.mode !== "showing";
  track.track.mode = on ? "showing" : "disabled";
  $("cc").setAttribute("aria-pressed", on);
});
const stage = document.querySelector(".stage");
$("full").addEventListener("click", () => {
  if (document.fullscreenElement) document.exitFullscreen();
  else if (stage.requestFullscreen) stage.requestFullscreen();
  else video.webkitEnterFullscreen(); // iPhone
});
document.addEventListener("fullscreenchange", () => $("full").setAttribute("aria-pressed", Boolean(document.fullscreenElement)));
// @relation(R-PLAY-1, scope=range_end)

const journey = createJourney(manifest, seek);

function link(text, path) {
  const a = $("links").appendChild(document.createElement("a"));
  Object.assign(a, { textContent: text, href: `bundle/${path}`, target: "_blank", rel: "noopener" });
  return a;
}
const { context } = manifest;
if (context.review && context.adjudication) {
  const review = await (await fetch(`bundle/${context.review}`)).json();
  link(REVIEW[review.status] ?? "Fact review", context.adjudication);
}
if (context.companion) link("Study guide", context.companion);

function showTime() {
  $("moment").textContent = $("now").textContent = clock(video.currentTime);
  position.value = video.currentTime;
  position.setAttribute("aria-valuetext", `${clock(video.currentTime)}, ${journey.show(video.currentTime)}`);
}
for (const event of ["timeupdate", "seeking", "loadedmetadata"]) video.addEventListener(event, showTime);
showTime();
addEventListener("resize", showTime);
video.addEventListener("play", () => { // smoother than timeupdate, which comes four times a second
  const step = () => { if (!video.paused) { showTime(); requestAnimationFrame(step); } };
  step();
});
for (const event of ["play", "seeking"]) video.addEventListener(event, () => { clearDrawing(); closeBoard(); });
video.addEventListener("play", stopReading);

function frame() {
  if (video.readyState < 2) return null; // the server cuts the frame out of the video instead
  const canvas = document.createElement("canvas");
  const scale = Math.min(1, 1280 / video.videoWidth);
  canvas.width = Math.round(video.videoWidth * scale);
  canvas.height = Math.round(video.videoHeight * scale);
  try {
    canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.85).split(",")[1];
  } catch {
    return null;
  }
}

async function* events(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    buffer += value;
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop();
    for (const block of blocks) {
      const [, name, data] = block.match(/^event: (.*)\ndata: (.*)$/);
      yield [name, JSON.parse(data)];
    }
  }
}

// @relation(R-PLAY-2, scope=range_start)
async function ask(text) {
  if (running) return;
  video.pause();
  stopReading();
  clearDrawing();
  const t = video.currentTime;
  const aloud = $("aloud").checked && !$("aloud-option").hidden;
  if (aloud) prepareSound();
  journey.mark(t, text);
  const entry = log.appendChild(document.createElement("article"));
  const head = entry.appendChild(document.createElement("p"));
  head.className = "ask";
  const at = head.appendChild(document.createElement("button"));
  Object.assign(at, { type: "button", className: "seek", textContent: clock(t), title: "Back to this moment" });
  at.addEventListener("click", () => seek(t, false));
  head.append(text);
  const answer = entry.appendChild(document.createElement("div"));
  answer.className = "answer waiting";
  $("status").textContent = "The answer is on its way.";
  entry.scrollIntoView({ block: matchMedia("(max-width: 60rem)").matches ? "start" : "nearest" });

  running = new AbortController();
  send.textContent = "Stop";
  send.classList.add("busy");
  const sources = new Map();
  let full = "", finished = false, shown = "";
  const show = () => {
    const atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
    answer.classList.toggle("waiting", !full);
    render(answer, full, { duration, seek, finished, sources });
    if (atEnd) log.scrollTop = log.scrollHeight;
  };
  const fail = (message) => {
    $("status").textContent = message;
    answer.classList.remove("waiting");
    const p = answer.appendChild(document.createElement("p"));
    p.className = "error";
    p.textContent = message;
  };
  try {
    const response = await fetch("api/ask", {
      method: "POST", headers: { "Content-Type": "application/json" }, signal: running.signal,
      body: JSON.stringify({ t, question: text, frame_b64: frame(), history, tts: aloud, search: $("search").checked }),
    });
    if (!response.ok) throw new Error((await response.json()).error);
    for await (const [name, data] of events(response)) {
      if (name === "text") { full += data.text; show(); }
      if (name === "overlay") showDrawing(entry, answer, t, data.shapes);
      if (name === "board") { shown = inWords(data.pictures); showMoments(entry, answer, t, data.pictures, aloud); }
      if (name === "change") { shown = stepsInWords(data); showSteps(entry, answer, t, data); }
      if (name === "citation") sources.set(data.url, data);
      if (name === "audio" && data.wav_b64) await playNext(data.wav_b64);
      if (name === "audio" && data.error) fail(`${data.error}. The answer is only written.`);
      if (name === "error") throw new Error(data.message);
      if (name === "done") { finished = true; show(); }
    }
    if (!finished) throw new Error("The answer stopped early.");
    if (sources.size) {
      const p = entry.appendChild(document.createElement("p"));
      p.className = "sources";
      p.append("From the web: ");
      [...sources.values()].forEach((s, i) => p.append(i ? ", " : "", webLink(s), ` (${new URL(s.url).hostname})`));
    }
    $("status").textContent = entry.innerText.slice(head.innerText.length);
    history.push({ role: "user", text, t }, { role: "assistant", text: full, shown });
  } catch (e) {
    if (e.name === "AbortError") { finished = true; show(); answer.classList.remove("waiting"); $("status").textContent = "Stopped."; }
    else fail(e instanceof TypeError && !full ? "The server does not answer. Is it still running?" : e.message);
  }
  running = null;
  send.textContent = "Ask";
  send.classList.remove("busy");
}
// @relation(R-PLAY-2, scope=range_end)

function showDrawing(entry, answer, t, shapes) {
  if (video.paused && Math.abs(video.currentTime - t) < 0.05) { closeBoard(); draw(shapes, video); }
  const button = document.createElement("button");
  Object.assign(button, { type: "button", className: "redraw", textContent: "Show the drawing again" });
  button.addEventListener("click", () => {
    goBack(t, () => { closeBoard(); draw(shapes, video); video.scrollIntoView({ block: "nearest" }); });
  });
  const words = document.createElement("p");
  Object.assign(words, { className: "unseen", textContent: describe(shapes) });
  answer.after(words, button);
}

/** Pause at a moment, then do something there. */
function goBack(t, then) {
  video.pause();
  if (Math.abs(video.currentTime - t) < 0.05) return then();
  video.addEventListener("seeked", then, { once: true });
  video.currentTime = t;
}

/** Puts moments of the video on the board and leaves a small picture of them in the conversation. */
function showMoments(entry, answer, t, pictures, muted) {
  const button = document.createElement("button"), views = document.createElement("span");
  Object.assign(button, { type: "button", className: "recall", title: "Show this again" });
  views.className = "views";
  button.append(views, pictures.map((p) => p.caption || clock(p.at)).join(" / "));
  const show = (options) => {
    showBoard(pictures, { seek, onPlay: stopReading, ...options });
    keepInView(options.muted === undefined ? null : entry);
  };
  button.addEventListener("click", () => goBack(t, () => { stopReading(); show({}); }));
  const words = document.createElement("p");
  Object.assign(words, { className: "unseen", textContent: describeBoard(pictures) });
  answer.after(words, button);
  const small = pictures.map(() => views.appendChild(document.createElement("canvas")));
  for (const canvas of small) Object.assign(canvas, { width: 240, height: Math.round(240 * manifest.video.height / manifest.video.width) });
  const onReady = (clip, i) => small[i].getContext("2d").drawImage(clip, 0, 0, small[i].width, small[i].height);
  if (video.paused && Math.abs(video.currentTime - t) < 0.05) show({ muted, onReady });
}

/** Plays the changed picture on the board and leaves a small picture of the result in the conversation. */
function showSteps(entry, answer, t, data) {
  const button = document.createElement("button"), views = document.createElement("span");
  Object.assign(button, { type: "button", className: "recall", title: "Show this again" });
  views.className = "views";
  views.append(lastPicture(data));
  button.append(views, data.steps.at(-1).say);
  button.addEventListener("click", () => goBack(t, () => { stopReading(); showChange(data); keepInView(null); }));
  const words = document.createElement("p");
  Object.assign(words, { className: "unseen", textContent: stepsInWords(data) });
  answer.after(words, button);
  if (video.paused && Math.abs(video.currentTime - t) < 0.05) { showChange(data); keepInView(entry); }
}

// @relation(R-PLAY-3, scope=range_start)
/** On a small screen the picture stays on top; the board can be higher than the video, so the text moves down. */
function keepInView(entry) {
  document.documentElement.style.setProperty("--stuck", `${document.querySelector(".player").offsetHeight}px`);
  if (!matchMedia("(max-width: 60rem)").matches) return;
  if (entry) entry.scrollIntoView({ block: "start" });
}
// @relation(R-PLAY-3, scope=range_end)

form.addEventListener("submit", (e) => {
  e.preventDefault();
  if (running) return running.abort();
  const text = question.value.trim();
  if (!text) return;
  question.value = "";
  ask(text);
});
send.addEventListener("click", (e) => {
  if (running) { e.preventDefault(); running.abort(); } // also when the field is empty
});
// @relation(R-PLAY-1, scope=range_start)
question.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!running) form.requestSubmit(); }
  if (e.key === "Escape" && !boardIsOpen()) { question.blur(); video.play(); }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && boardIsOpen()) { e.stopPropagation(); closeBoard(); }
  if (e.key === "/" && e.target !== question) {
    e.preventDefault();
    video.pause();
    if (document.fullscreenElement) document.exitFullscreen().then(() => question.focus()); // the field is outside
    else question.focus();
  }
});
// @relation(R-PLAY-1, scope=range_end)
for (const text of STARTERS) {
  const button = $("starters").appendChild(document.createElement("button"));
  button.type = "button";
  button.textContent = text;
  button.addEventListener("click", () => ask(text));
}
onReading((on) => { $("quiet").hidden = !on; });
$("quiet").addEventListener("click", stopReading);

let stopRecording = null, starting = false;
$("mic").addEventListener("click", async () => {
  const mic = $("mic");
  if (running || starting) return;
  if (!stopRecording) {
    video.pause();
    stopReading();
    starting = true;
    try {
      stopRecording = await record();
      mic.textContent = "Stop and ask";
      mic.classList.add("on");
    } catch {
      note("The browser did not allow the microphone.");
    }
    starting = false;
    return;
  }
  if ($("aloud").checked) prepareSound();
  const stop = stopRecording;
  stopRecording = null;
  mic.classList.remove("on");
  mic.disabled = true;
  mic.textContent = "Listening back…";
  try {
    const sound = await stop();
    const response = await fetch("api/transcribe", { method: "POST", headers: { "Content-Type": sound.type }, body: sound });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    if (data.text) ask(data.text);
    else note("I heard no words. Try again.");
  } catch (e) {
    note(e.message);
  }
  mic.disabled = false;
  mic.textContent = "Speak a question";
});

// @relation(R-PLAY-2, scope=range_start)
function note(message) {
  $("status").textContent = message;
  const p = log.appendChild(document.createElement("p"));
  p.className = "error";
  p.textContent = message;
  p.scrollIntoView({ block: "nearest" });
}
// @relation(R-PLAY-2, scope=range_end)

const info = await (await fetch("api/info")).json();
$("model").textContent = `Answers come from an AI (${info.model}) and can be wrong.`;
$("search-option").hidden = !info.search;
$("aloud-option").hidden = !info.speaks;
$("mic").hidden = !(info.listens && canRecord());
document.body.dataset.ready = "true";
