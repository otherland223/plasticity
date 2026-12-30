// @relation(R-ASK-8, scope=file)
// The board: moments of the video in the large picture area, with notes in the free space around them. The viewer's own
// paused picture waits in the corner. The server has checked the moments and chosen where the lines run.
import { clock } from "./answer.js";
import { clearDrawing, describe, draw } from "./drawing.js";

const $ = (id) => document.getElementById(id);
const SVG = "http://www.w3.org/2000/svg";
const video = $("video"), screen = $("screen"), board = $("board"), back = $("back");
let open = null; // {stop} of what is on the board

function element(parent, tag, className, text) {
  const e = parent.appendChild(document.createElement(tag));
  if (className) e.className = className;
  if (text) e.textContent = text;
  return e;
}

// @relation(R-PLAY-2, scope=range_start)
/** What is on the board in words, for people who do not see it and for the next question. */
export function inWords(pictures) {
  return pictures.map((p) => [`${p.from === undefined ? "" : `${clock(p.from)} to `}${clock(p.at)}`, p.caption,
    ...p.notes.map((n) => n.text)].filter(Boolean).join(". ")).join(" / ");
}
// @relation(R-PLAY-2, scope=range_end)

export function closeBoard() {
  if (!open) return;
  const inside = board.contains(document.activeElement) || document.activeElement === back;
  open.stop();
  open = null;
  board.hidden = back.hidden = true;
  board.replaceChildren();
  screen.classList.remove("staged");
  if (inside) $("play").focus({ preventScroll: true });
}

export const boardIsOpen = () => Boolean(open);

/** Empties the board for something new and puts the viewer's picture into the corner. Returns the board. */
export function occupyBoard(kind, stop) {
  closeBoard();
  clearDrawing();
  board.className = kind;
  back.textContent = `Back to ${clock(video.currentTime)}`;
  board.hidden = back.hidden = false;
  screen.classList.add("staged");
  open = { stop };
  return board;
}

/** One moment: the picture, what is drawn on it, and its notes. `ready` is called when it stands still for the first time. */
function moment(picture, { muted, onReady }) {
  const { at, from, shapes, notes } = picture;
  const clip = document.createElement("video"), figure = document.createElement("figure");
  const frame = element(figure, "div", "frame");
  Object.assign(clip, { playsInline: true, preload: "auto", src: video.currentSrc || video.src, muted });
  clip.setAttribute("aria-hidden", "true");
  frame.append(clip);
  const drawing = frame.appendChild(document.createElementNS(SVG, "svg"));
  drawing.setAttribute("class", "drawing");
  drawing.setAttribute("aria-hidden", "true");
  let playing = false, seen = false;
  const marked = (box) => shapes.some((s) => ["box", "circle"].includes(s.shape) // no second line around the same thing
    && s.box.every((v, i) => Math.abs(v - box[i]) < 0.03));

  const settle = () => { // only now do the drawing and the notes fit to the picture
    if (playing || clip.seeking || Math.abs(clip.currentTime - at) > 0.05) return;
    draw([...shapes, ...notes.filter((n) => !marked(n.box)).map((n) => ({ shape: "box", box: n.box }))], clip, drawing);
    notes.forEach((n, i) => { // on a small screen numbers take the place of the lines
      const number = element(frame, "span", "number", String(i + 1));
      number.style.left = `${100 * n.box[0]}%`;
      number.style.top = `${100 * n.box[1]}%`;
    });
    figure.dispatchEvent(new CustomEvent("still", { bubbles: true }));
    if (!seen) { seen = true; onReady(clip); }
  };
  const hold = () => { playing = false; clip.pause(); clip.currentTime = at; };
  const watch = () => {
    if (!playing) return;
    if (clip.currentTime >= at || clip.ended) hold();
    else requestAnimationFrame(watch);
  };
  clip.addEventListener("seeked", settle);
  clip.addEventListener("loadedmetadata", () => { if (!playing) clip.currentTime = at; }, { once: true });

  function play() {
    clearDrawing(drawing);
    for (const n of frame.querySelectorAll(".number")) n.remove();
    figure.dispatchEvent(new CustomEvent("moving", { bubbles: true }));
    playing = true;
    clip.currentTime = from;
    clip.play().then(watch, () => { if (playing) hold(); }); // a browser may refuse to start by itself
  }
  const stop = () => { playing = false; clip.pause(); clip.removeAttribute("src"); clip.load(); };
  return { figure, clip, play, hold, stop, isPlaying: () => playing };
}

/** `muted`: the answer is being read aloud. `seek` leaves the board and plays the video from a time. */
export function showBoard(pictures, { muted = false, seek, onPlay, onReady = () => {} }) {
  const alone = pictures.length === 1;
  occupyBoard(alone ? "one" : "two", () => { size.disconnect(); for (const m of moments) m.stop(); });
  const moments = pictures.map((p, i) => moment(p, { muted: muted || video.muted, onReady: (clip) => onReady(clip, i) }));
  const lines = document.createElementNS(SVG, "svg");
  lines.setAttribute("class", "lines");
  lines.setAttribute("aria-hidden", "true");

  pictures.forEach((p, i) => {
    const { figure } = moments[i];
    board.append(figure);
    const text = element(figure, "figcaption");
    element(text, "strong", "", p.caption || (alone ? "Another moment" : `Moment ${i + 1}`));
    const actions = element(text, "span", "actions");
    if (p.from !== undefined) {
      const again = element(actions, "button", "again", "Play this again");
      again.type = "button";
      again.addEventListener("click", () => {
        if (moments[i].isPlaying()) return moments[i].hold();
        onPlay();
        moments[i].clip.muted = video.muted;
        moments[i].play();
      });
      figure.addEventListener("moving", () => { again.textContent = "Skip to the end"; });
      figure.addEventListener("still", () => { again.textContent = "Play this again"; });
    }
    const go = element(actions, "button", "go", `Watch from ${clock(p.from ?? p.at)}`);
    go.type = "button";
    go.addEventListener("click", () => seek(p.from ?? p.at));
    if (p.notes.length) {
      const list = element(figure, "ol", "notes");
      for (const n of p.notes) {
        const item = element(list, "li", "", n.text);
        item.style.setProperty("--lane", n.lane);
        if (n.side) item.classList.add(n.side);
      }
    }
  });
  board.append(lines);

  function connect() {
    lines.replaceChildren();
    const area = board.getBoundingClientRect();
    lines.setAttribute("viewBox", `0 0 ${area.width} ${area.height}`);
    pictures.forEach((p, i) => {
      if (!moments[i].figure.classList.contains("still")) return;
      const frame = moments[i].figure.querySelector(".frame").getBoundingClientRect();
      const X = (x) => frame.left - area.left + x * frame.width, Y = (y) => frame.top - area.top + y * frame.height;
      moments[i].figure.querySelectorAll(".notes li").forEach((item, k) => {
        const { box, lane, side } = p.notes[k], note = item.getBoundingClientRect(), middle = X((box[0] + box[2]) / 2);
        // up or down to the free height, then to the side; below two pictures the notes are further down there
        const y = Y(lane), left = side === "left", edge = lane < box[1] ? Y(box[1]) : lane > box[3] ? Y(box[3]) : null;
        const end = alone ? note.left - area.left - 4 : X(left ? 0.01 : 0.99);
        let d = edge === null ? `M${X(left ? box[0] : box[2])} ${y}H${end}` : `M${middle} ${edge}V${y}H${end}`;
        if (!alone) d += `V${note.top - area.top - 4}`;
        lines.appendChild(document.createElementNS(SVG, "path")).setAttribute("d", d);
      });
    });
  }
  for (const { figure } of moments) {
    figure.addEventListener("still", () => { figure.classList.add("still"); connect(); });
    figure.addEventListener("moving", () => { figure.classList.remove("still"); connect(); });
  }
  const size = new ResizeObserver(connect);
  size.observe(board);

  if (alone && pictures[0].from !== undefined && !matchMedia("(prefers-reduced-motion: reduce)").matches) moments[0].play();
  document.fonts.ready.then(() => { if (open) connect(); });
}

// @relation(R-PLAY-2, scope=range_start)
/** Everything on the board as one sentence for a screen reader. */
export function describeBoard(pictures) {
  return `Shown on the board: ${inWords(pictures)}. ${pictures.filter((p) => p.shapes.length).map((p) => describe(p.shapes)).join(" ")}`;
}
// @relation(R-PLAY-2, scope=range_end)
back.addEventListener("click", closeBoard);
