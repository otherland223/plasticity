import { clock, render } from "./answer.js";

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
$("full").addEventListener("click", () => (video.requestFullscreen ?? video.webkitEnterFullscreen).call(video));

const chapters = manifest.chapters.map((c) => {
  const button = $("chapters").appendChild(document.createElement("li")).appendChild(document.createElement("button"));
  const image = button.appendChild(document.createElement("img"));
  image.src = `bundle/${c.keyframe.path}`;
  image.alt = "";
  const label = button.appendChild(document.createElement("span"));
  label.append(c.title);
  label.appendChild(document.createElement("time")).textContent = clock(c.start);
  button.addEventListener("click", () => seek(c.start));
  return { start: c.start, button };
});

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
  const now = chapters.findLast((c) => c.start <= video.currentTime + 0.05);
  for (const c of chapters) c.button.setAttribute("aria-current", c === now);
}
for (const event of ["timeupdate", "seeking", "loadedmetadata"]) video.addEventListener(event, showTime);
showTime();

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
  const t = video.currentTime;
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
  let full = "", finished = false;
  const show = () => {
    const atEnd = log.scrollHeight - log.scrollTop - log.clientHeight < 60;
    answer.classList.toggle("waiting", !full);
    render(answer, full, { duration, seek, finished });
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
      body: JSON.stringify({ t, question: text, frame_b64: frame(), history }),
    });
    if (!response.ok) throw new Error((await response.json()).error);
    for await (const [name, data] of events(response)) {
      if (name === "text") { full += data.text; show(); }
      if (name === "error") throw new Error(data.message);
      if (name === "done") { finished = true; show(); }
    }
    if (!finished) throw new Error("The answer stopped early.");
    history.push({ role: "user", text, t }, { role: "assistant", text: full });
  } catch (e) {
    if (e.name === "AbortError") { finished = true; show(); answer.classList.remove("waiting"); }
    else fail(e instanceof TypeError ? "The server does not answer. Is it still running?" : e.message);
  }
  running = null;
  send.textContent = "Ask";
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
const info = await (await fetch("api/info")).json();
$("model").textContent = `Answers come from an AI (${info.model}) and can be wrong.`;
document.body.dataset.ready = "true";
