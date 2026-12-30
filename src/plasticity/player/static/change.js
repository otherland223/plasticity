// @relation(R-ASK-9, scope=file)
// Plays the steps of a changed picture on the board. The server has checked them and calculated every place. This only
// draws the things of the picture and the movement from one step to the next.
import { clock } from "./answer.js";
import { occupyBoard } from "./board.js";

const $ = (id) => document.getElementById(id);
const SVG = "http://www.w3.org/2000/svg";
const MOVE = 900, BEFORE = 700, READ = 1500, WORD = 290; // milliseconds
const calm = matchMedia("(prefers-reduced-motion: reduce)");

function add(parent, name, attributes = {}) {
  const e = parent.appendChild(document.createElementNS(SVG, name));
  for (const [k, v] of Object.entries(attributes)) e.setAttribute(k, v);
  return e;
}
const mix = (a, b, f) => a + (b - a) * f;
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const between = (a, b, f) => (a === b ? a : `rgb(${rgb(a).map((v, i) => Math.round(mix(v, rgb(b)[i], f))).join(" ")})`);
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** One thing in the picture. `states[k]` is how it is after step k; 0 is the picture as it was. A copy lies on its original
    until step `copied` moves it away, and is not drawn there twice. */
function createLeaf(svg, leaf, states, copied) {
  const node = add(svg, "g"), { kind } = leaf;
  const outlines = leaf.pieces && add(node, "g");
  const pieces = (leaf.pieces ?? []).map(([d, fill, solid, stroke, strong, width]) => ({
    e: add(outlines, "path", { d, "stroke-width": width * 1000, "stroke-linejoin": "round" }), fill, solid, stroke, strong }));
  const straight = (kind === "line" || kind === "arrow") && add(node, "path", { "stroke-linecap": "round", fill: "none" });
  const width = pieces[0] ? leaf.pieces[0][5] : 0.05, own = pieces[0]?.stroke || pieces[0]?.fill || "#ffffff";
  let form = null;
  if (kind === "box") form = add(node, "rect", { rx: 0.12 });
  if (kind === "circle" || kind === "dot") form = add(node, "ellipse");
  if (kind === "curve") {
    form = add(node, "path", { fill: "none", "stroke-linejoin": "round", "stroke-linecap": "round",
      d: leaf.points.map(([x, y], i) => `${i ? "L" : "M"}${x} ${-y}`).join("") });
  }
  if (form) form.setAttribute("stroke-width", kind === "dot" ? 0 : 0.045);
  const words = new Map(); // every wording that this text has in one of the steps
  for (const s of states) {
    if (s.text === undefined || words.has(s.text)) continue;
    const t = add(node, "text", { class: `${leaf.mono ? "mono" : ""} ${leaf.left ? "left" : ""}` });
    s.text.split("\n").forEach((line, i, all) => {
      add(t, "tspan", { x: 0, y: `${(i - (all.length - 1) / 2) * 1.25 + 0.35}em` }).textContent = line;
    });
    words.set(s.text, t);
  }

  return (k, f) => { // from step k to the next one
    const a = states[k], b = states[k + 1] ?? a;
    const v = (key) => mix(a[key], b[key], f), strength = k === copied && !f ? 0 : mix(a.o, b.o, f);
    node.style.display = strength < 0.004 ? "none" : "";
    const color = (original) => between(a.color ?? original, b.color ?? original, f);
    const [x, y] = [v("x"), -v("y")];
    const drawn = straight && (leaf.new || !same(a.ends, states[0].ends) || !same(b.ends, states[0].ends));
    if (outlines) {
      outlines.setAttribute("transform", `translate(${x} ${y}) scale(${v("sx") / 1000} ${v("sy") / 1000})`);
      outlines.style.opacity = drawn ? 0 : mix(Number(a.text === undefined), Number(b.text === undefined), f);
      for (const { e, fill, solid, stroke, strong } of pieces) {
        const line = stroke && !(kind === "text" && fill); // a colour goes to the line of a shape, or to its area if it has none
        e.setAttribute("fill", fill ? (line ? fill : color(fill)) : "none");
        e.setAttribute("stroke", stroke ? (line ? color(stroke) : stroke) : "none");
        e.setAttribute("fill-opacity", Math.min(1, solid * strength));
        e.setAttribute("stroke-opacity", Math.min(1, strong * strength));
      }
    }
    if (straight) {
      straight.style.display = drawn ? "" : "none";
      const [[x1, y1], [x2, y2]] = a.ends.map((p, i) => [mix(p[0], b.ends[i][0], f), -mix(p[1], b.ends[i][1], f)]);
      let d = `M${x1} ${y1}L${x2} ${y2}`;
      if (kind === "arrow") {
        const angle = Math.atan2(y2 - y1, x2 - x1);
        for (const side of [2.7, -2.7]) d += `M${x2} ${y2}L${x2 + 0.2 * Math.cos(angle + side)} ${y2 + 0.2 * Math.sin(angle + side)}`;
      }
      for (const [key, value] of Object.entries({ d, stroke: color(own), "stroke-width": width, "stroke-opacity": Math.min(1, strength) })) straight.setAttribute(key, value);
    }
    if (form) {
      form.setAttribute("opacity", Math.min(1, strength));
      form.setAttribute("transform", `translate(${x} ${y}) scale(${kind === "curve" ? `${v("sx")} ${v("sy")}` : 1})`);
      if (kind === "box") for (const [key, value] of Object.entries({ x: -v("w") / 2, y: -v("h") / 2, width: v("w"), height: v("h") })) form.setAttribute(key, value);
      if (kind === "circle" || kind === "dot") { form.setAttribute("rx", v("w") / 2); form.setAttribute("ry", v("h") / 2); }
      if (kind !== "curve") form.setAttribute("fill", kind === "dot" ? color("#ffffff") : leaf.around ? "none" : "#14171f");
      form.setAttribute("stroke", color("#ffffff"));
    }
    for (const [text, t] of words) {
      const share = mix(Number(a.text === text), Number(b.text === text), f);
      t.style.display = share < 0.004 ? "none" : "";
      t.setAttribute("opacity", share * Math.min(1, strength * Math.max(...pieces.map((p) => Math.max(p.solid, p.strong)), pieces.length ? 0 : 1)));
      t.setAttribute("font-size", (b.text === text ? b.em : a.em) ?? 0.35);
      t.setAttribute("fill", color(pieces[0]?.fill || "#ffffff"));
      t.setAttribute("transform", `translate(${leaf.left ? x - (b.text === text ? b.w : a.w) / 2 : x} ${y})`);
    }
  };
}

/** The picture with all its steps. `show(k, f)` draws the way from step k to the next one, with f from 0 to 1. */
function createPicture({ view: [cx, cy, w, h], leaves, steps }) {
  const svg = document.createElementNS(SVG, "svg");
  svg.setAttribute("viewBox", `${cx - w / 2} ${-cy - h / 2} ${w} ${h}`);
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("class", "scene");
  const parts = leaves.map((leaf, i) => {
    const states = [leaf.new ? { ...leaf, o: 0 } : leaf];
    let here = !leaf.new, copied = -1;
    steps.forEach(({ changed }, k) => {
      if (changed[i] && !here) {
        here = true;
        if (leaf.pieces) copied = k;
        // a new thing appears at its place; a copy leaves from its original
        const start = leaf.pieces ? leaf : { ...changed[i], o: 0 };
        for (let j = 0; j <= k; j++) states[j] = { ...start, o: j === k && leaf.pieces ? leaf.o : 0 };
      }
      states.push(changed[i] ?? states[k]);
    });
    return createLeaf(svg, leaf, states, copied);
  });
  return { svg, show: (k, f) => { for (const part of parts) part(k, f); } };
}

// @relation(R-PLAY-2, scope=range_start)
/** The steps in words, for people who do not see them and for the next question. */
export function stepsInWords({ steps }) {
  return `The picture changes in ${steps.length} ${steps.length > 1 ? "steps" : "step"}: ${steps.map((s, i) => `${i + 1}. ${s.say}`).join(" ")}`;
}
// @relation(R-PLAY-2, scope=range_end)

/** A small still of the result. */
export function lastPicture(data) {
  const { svg, show } = createPicture(data);
  show(data.steps.length, 0);
  return svg;
}

export function showChange(data) {
  const { steps } = data, { svg, show } = createPicture(data);
  let run = 0, timer = 0, now = 0; // `run` ends an older movement when a new one starts
  const board = occupyBoard("change", () => { run++; clearTimeout(timer); });
  const figure = board.appendChild(document.createElement("figure"));
  const frame = figure.appendChild(document.createElement("div"));
  frame.className = "frame";
  frame.append(svg);
  const caption = figure.appendChild(document.createElement("figcaption"));
  const say = caption.appendChild(document.createElement("strong"));
  const row = caption.appendChild(document.createElement("span"));
  row.className = "actions";
  const button = (text, label, act) => {
    const b = row.appendChild(document.createElement("button"));
    Object.assign(b, { type: "button", textContent: text });
    if (label) b.setAttribute("aria-label", label);
    b.addEventListener("click", act);
    return b;
  };
  const dots = steps.map((s, i) => {
    const b = button(String(i + 1), `Step ${i + 1} of ${steps.length}: ${s.say}`, () => go(i + 1));
    b.classList.add("dot");
    return b;
  });
  const again = button("Play again", "", () => play());
  again.classList.add("again");
  const origin = row.appendChild(document.createElement("small"));
  origin.textContent = "Made for this question, not fact-checked";

  function mark(k) {
    now = k;
    say.textContent = k ? steps[k - 1].say : `The picture at ${clock(data.at)}`;
    dots.forEach((b, i) => b.setAttribute("aria-current", i + 1 === k ? "step" : "false"));
  }
  /** Go to a step: from the one before it with a movement, from elsewhere directly. */
  function go(k, then) {
    const mine = ++run, from = k - 1;
    clearTimeout(timer);
    delete svg.dataset.step;
    mark(k);
    const end = () => { show(k, 0); svg.dataset.step = k; if (then) then(); };
    if (calm.matches || !k) return end();
    const start = performance.now();
    const move = (t) => {
      if (mine !== run) return;
      const f = Math.min(1, Math.max(0, (t - start) / MOVE));
      if (f === 1) return end();
      show(from, f < 0.5 ? 4 * f ** 3 : 1 - (-2 * f + 2) ** 3 / 2);
      requestAnimationFrame(move);
    };
    requestAnimationFrame(move);
  }
  function play() {
    const next = () => {
      if (now === steps.length) return;
      const wait = now ? READ + WORD * steps[now - 1].say.split(" ").length : BEFORE;
      timer = setTimeout(() => go(now + 1, next), wait);
    };
    go(0, next);
  }
  if (calm.matches) go(1); // the viewer goes on, step by step
  else play();
}
$("board").addEventListener("keydown", (e) => { // left and right go through the steps
  const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key], dots = [...$("board").querySelectorAll(".dot")];
  const at = dots.findIndex((d) => d.getAttribute("aria-current") === "step");
  if (!step || !dots[at + step]) return;
  e.preventDefault();
  dots[at + step].focus();
  dots[at + step].click();
});
