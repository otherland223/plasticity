import { clock, render, webLink } from "./answer.js";
import { clearDrawing, draw } from "./drawing.js";
import { createJourney } from "./journey.js";
import { canRecord, onReading, playNext, prepareSound, record, stopReading } from "./sound.js";

const $ = (id) => document.getElementById(id);
const video = $("video"), log = $("log"), form = $("form"), question = $("question"), send = $("send");
const STARTERS = ["What am I looking at?", "Why is that true?", "Give me another example."];
const REVIEW = { passed: "Facts reviewed", changes_needed: "Fact review: changes needed", open_findings: "Fact review: open points" };
const history = []; // {role, text, t}
let running = null; // AbortController of the question being answered

const manifest = await (await fetch("bundle/manifest.json")).json();
const duration = manifest.video.duration;
document.title = $("title").textContent = manifest.title;
document.documentElement.lang = manifest.language;
video.src = `bundle/${manifest.video.path}`;
const track = video.appendChild(document.createElement("track"));
Object.assign(track, { kind: "captions", srclang: manifest.language, label: "Captions", src: `bundle/${manifest.captions}` });

function seek(t, play = true) {
  video.currentTime = t;
  if (play) video.play();
  video.scrollIntoView({ block: "nearest" });
}

const play = $("play"), position = $("position");
position.max = duration;
$("end").textContent = clock(duration);
const toggle = () => (video.paused ? video.play() : video.pause());
play.addEventListener("click", toggle);
video.addEventListener("click", toggle);
for (const event of ["play", "pause"]) video.addEventListener(event, () => { play.textContent = video.paused ? "Play" : "Pause"; });
position.addEventListener("input", () => { video.currentTime = Number(position.value); });
$("mute").addEventListener("click", () => {
  video.muted = !video.muted;
  $("mute").setAttribute("aria-pressed", video.muted);
});
$("full").addEventListener("click", () => (video.requestFullscreen ? $("screen").requestFullscreen() : video.webkitEnterFullscreen()));

const journey = createJourney(manifest, seek);

function link(text, path) {
  const a = $("links").appendChild(document.createElement("a"));
  Object.assign(a, { textContent: text, href: `bundle/${path}`, target: "_blank", rel: "noopener" });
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
  position.setAttribute("aria-valuetext", clock(video.currentTime));
  journey.show(video.currentTime);
}
for (const event of ["timeupdate", "seeking", "loadedmetadata"]) video.addEventListener(event, showTime);
showTime();
addEventListener("resize", showTime);
video.addEventListener("play", () => { // smoother than timeupdate, which comes four times a second
  const step = () => { if (!video.paused) { showTime(); requestAnimationFrame(step); } };
  step();
});
for (const event of ["play", "seeking"]) video.addEventListener(event, clearDrawing);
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
  entry.scrollIntoView({ block: "nearest" });

  running = new AbortController();
  send.textContent = "Stop";
  send.classList.add("busy");
  const sources = new Map();
  let full = "", finished = false;
  const show = () => {
    const atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
    answer.classList.toggle("waiting", !full);
    render(answer, full, { duration, seek, finished, sources });
    if (atEnd) log.scrollTop = log.scrollHeight;
  };
  const fail = (message) => {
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
    history.push({ role: "user", text, t }, { role: "assistant", text: full });
  } catch (e) {
    if (e.name === "AbortError") { finished = true; show(); answer.classList.remove("waiting"); }
    else fail(e instanceof TypeError ? "The server does not answer. Is it still running?" : e.message);
  }
  running = null;
  send.textContent = "Ask";
  send.classList.remove("busy");
}

function showDrawing(entry, answer, t, shapes) {
  if (video.paused && Math.abs(video.currentTime - t) < 0.05) draw(shapes, video);
  const button = document.createElement("button");
  Object.assign(button, { type: "button", className: "redraw", textContent: "Show the drawing again" });
  button.addEventListener("click", () => {
    const again = () => { draw(shapes, video); video.scrollIntoView({ block: "nearest" }); };
    video.pause();
    if (Math.abs(video.currentTime - t) < 0.05) return again();
    video.addEventListener("seeked", again, { once: true });
    video.currentTime = t;
  });
  answer.after(button);
}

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
question.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!running) form.requestSubmit(); }
  if (e.key === "Escape") { question.blur(); video.play(); }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "/" && !/^(TEXTAREA|INPUT)$/.test(e.target.tagName)) { e.preventDefault(); video.pause(); question.focus(); }
});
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

function note(message) {
  const p = log.appendChild(document.createElement("p"));
  p.className = "error";
  p.textContent = message;
  p.scrollIntoView({ block: "nearest" });
}

const info = await (await fetch("api/info")).json();
$("model").textContent = `Answers come from an AI (${info.model}) and can be wrong.`;
$("search-option").hidden = !info.search;
$("aloud-option").hidden = !info.speaks;
$("mic").hidden = !(info.listens && canRecord());
document.body.dataset.ready = "true";
