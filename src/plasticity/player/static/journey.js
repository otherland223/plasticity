// @relation(R-PLAY-4, scope=file)
// The map under the video: a beam that runs through the topic. Its width is what the video says it is, for example the
// numbers that are still possible. Where a chapter narrows, strands are cut off; where it widens, they fan out.

import { clock } from "./answer.js";

const $ = (id) => document.getElementById(id);
const TURN = 0.45; // share of a stop's width in which the beam takes its new width
const H = 200; // height of the drawing; its width is 1000
const EDGE = 6; // room above and below the beam

function plainStops(manifest) { // a video without its own map gets a plain beam
  return manifest.chapters.map((c) => ({ t: c.start, label: c.title, band: [0.3, 0.7] }));
}

export function createJourney(manifest, seek) {
  const { duration } = manifest.video;
  const stops = manifest.journey?.stops ?? plainStops(manifest);
  const strands = manifest.journey?.strands ?? 9;
  const n = stops.length;
  const chapterOf = (t) => manifest.chapters.findLastIndex((c) => c.start <= t + 0.05);
  // Every stop has the same width, so short steps stay visible. The first one of a chapter begins with the chapter.
  const from = stops.map((s, i) => (i === 0 ? 0
    : manifest.chapters.find((c) => c.start > stops[i - 1].t && c.start <= s.t)?.start ?? s.t));
  from.push(duration);

  const stopAt = (t) => Math.max(from.findLastIndex((f, i) => i < n && f <= t + 0.05), 0);
  function place(t) { // time to share of the width
    const i = stopAt(t);
    const inside = (t - from[i]) / Math.max(from[i + 1] - from[i], 0.001);
    return (i + Math.min(Math.max(inside, 0), 1)) / n;
  }
  function time(x) { // and back
    const i = Math.min(Math.max(Math.floor(x * n), 0), n - 1);
    return Math.min(Math.max(from[i] + (x * n - i) * (from[i + 1] - from[i]), 0), duration);
  }
  function band(x) { // lower and upper edge at this place, 0 is the bottom
    const i = Math.min(Math.floor(x * n), n - 1), before = stops[Math.max(i - 1, 0)].band;
    const p = Math.min((x * n - i) / TURN, 1), s = p * p * (3 - 2 * p);
    return stops[i].band.map((to, k) => before[k] + (to - before[k]) * s);
  }
  const y = (v) => EDGE + (H - 2 * EDGE) * (1 - v);

  const width = (s) => s.band[1] - s.band[0];
  const opens = manifest.chapters.map((_, c) => {
    const mine = stops.filter((s) => chapterOf(s.t) === c);
    return mine.length > 0 && width(mine.at(-1)) > width(mine[0]);
  });

  const steps = Math.max(320, n * 24);
  const xs = Array.from({ length: steps + 1 }, (_, i) => i / steps);
  const trace = (points) => points.map(([a, b], i) => `${i ? "L" : "M"}${(1000 * a).toFixed(1)} ${b.toFixed(2)}`).join("");
  const outline = trace([...xs.map((x) => [x, y(band(x)[1])]), ...xs.toReversed().map((x) => [x, y(band(x)[0])])]) + "Z";
  let lines = "";
  for (let k = 0; k < strands; k++) {
    const own = (k + 0.5) / strands;
    let points = [];
    const end = () => { if (points.length > 1) lines += trace(points); points = []; };
    for (const x of xs) {
      const [low, high] = band(x);
      if (opens[Math.max(chapterOf(time(x)), 0)]) points.push([x, y(low + own * (high - low))]);
      else if (own >= low - 0.001 && own <= high + 0.001) points.push([x, y(own)]);
      else end();
    }
    end();
  }
  for (const p of document.querySelectorAll("#path .beam")) p.setAttribute("d", outline);
  for (const p of document.querySelectorAll("#path .strands")) p.setAttribute("d", lines);

  const cards = stops.map((s, i) => {
    if (!s.card) return null;
    const card = $("stops").appendChild(document.createElement("span"));
    card.className = s.hit ? "card hit" : "card";
    card.textContent = s.card;
    const x = (i + (opens[chapterOf(s.t)] ? 0.4 : 0.24)) / n;
    card.style.setProperty("--x", `${100 * x}%`);
    card.style.top = `${100 * y(s.at ?? (s.band[0] + s.band[1]) / 2) / H}%`;
    return { card, x };
  });
  const fit = () => { // half the width of each card, so that the style sheet keeps it on the map
    for (const c of cards) c?.card.style.setProperty("--half", `${c.card.offsetWidth / 2}px`);
  };
  new ResizeObserver(fit).observe($("map"));
  document.fonts.ready.then(fit);

  const chapters = manifest.chapters.map((c) => {
    const item = $("chapters").appendChild(document.createElement("li"));
    item.style.left = `${100 * place(c.start)}%`;
    item.style.width = `${100 * (place(c.start + c.duration - 0.1) - place(c.start))}%`;
    const button = item.appendChild(document.createElement("button"));
    button.type = "button";
    button.title = `${c.title}, ${clock(c.start)}`;
    button.append(c.title);
    button.appendChild(document.createElement("small")).textContent = clock(c.start);
    button.addEventListener("click", () => seek(c.start));
    return { start: c.start, button };
  });

  // The slider itself counts in seconds, for the keyboard and screen readers. The pointer works on the map.
  const map = $("map"), peek = $("peek");
  let small = null; // a second, silent copy of the video that shows the moment under the mouse
  const pointed = (e) => {
    const box = map.getBoundingClientRect();
    return Math.min(Math.max((e.clientX - box.left) / box.width, 0), 1);
  };
  function look(x) {
    const t = time(x);
    if (!small) {
      small = document.createElement("video");
      Object.assign(small, { muted: true, preload: "auto", src: $("video").currentSrc });
      small.addEventListener("seeked", () => { // only the newest place counts while the mouse moves
        if (Math.abs(small.currentTime - small.wanted) > 0.1) small.currentTime = small.wanted;
      });
      small.addEventListener("loadedmetadata", () => { small.currentTime = small.wanted; });
      peek.prepend(small);
    }
    small.wanted = t;
    if (small.readyState && !small.seeking) small.currentTime = t;
    $("peek-text").textContent = stops[stopAt(t)].label;
    $("peek-time").textContent = clock(t);
    peek.hidden = false;
    const half = peek.offsetWidth / 2, room = map.clientWidth;
    peek.style.left = `${Math.min(Math.max(x * room, half), room - half)}px`;
  }
  map.addEventListener("pointerdown", (e) => {
    if (e.button || e.target.closest("button")) return;
    map.setPointerCapture(e.pointerId);
    seek(time(pointed(e)), null);
  });
  map.addEventListener("pointermove", (e) => {
    if (map.hasPointerCapture(e.pointerId)) seek(time(pointed(e)), null);
    if (e.pointerType === "mouse") look(pointed(e));
  });
  map.addEventListener("pointerleave", () => { peek.hidden = true; });

  return {
    show(t) {
      const x = place(t), [low, high] = band(x);
      $("travelled").setAttribute("width", 1000 * x);
      $("traveller").style.left = `${100 * x}%`;
      $("traveller").style.top = `${100 * y((low + high) / 2) / H}%`;
      for (const c of cards) c?.card.classList.toggle("been", c.x <= x);
      const now = chapters.findLast((c) => c.start <= t + 0.05);
      for (const c of chapters) c.button.setAttribute("aria-current", c === now);
      return stops[stopAt(t)].label;
    },
    mark(t, question) { // where the viewer asked something
      const pin = $("asked").appendChild(document.createElement("button"));
      Object.assign(pin, { type: "button", textContent: "?", title: `${clock(t)} ${question}` });
      pin.setAttribute("aria-label", `Your question at ${clock(t)}: ${question}`);
      pin.style.left = `${100 * place(t)}%`;
      pin.addEventListener("click", () => seek(t, false));
    },
  };
}
