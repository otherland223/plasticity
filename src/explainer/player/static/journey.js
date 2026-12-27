// The map under the video: a path through the topic. x is the time, the height comes from the stops of the video.

import { clock } from "./answer.js";

const $ = (id) => document.getElementById(id);
const CLIMB = 0.025; // share of the video in which the path goes from one level to the next

function plainStops(manifest) {
  // a video without its own stops gets a gentle path through its chapters
  return manifest.chapters.map((c, i) => ({ t: c.start, label: "", level: i % 2 ? 0.55 : 0.35 }));
}

export function createJourney(manifest, seek) {
  const duration = manifest.video.duration;
  const stops = manifest.journey?.stops ?? plainStops(manifest);
  const measures = manifest.journey?.measures ?? {};
  const share = (t) => Math.min(Math.max(t / duration, 0), 1);

  function top(x) { // 0 is the top of the picture of the path, 1 its bottom
    const i = stops.findLastIndex((s) => share(s.t) <= x);
    const to = stops[Math.max(i, 0)].level;
    const from = stops[Math.max(i - 1, 0)].level;
    const p = i > 0 ? Math.min((x - share(stops[i].t)) / CLIMB, 1) : 1;
    return 0.75 - 0.7 * (from + (to - from) * p * p * (3 - 2 * p));
  }
  const line = Array.from({ length: 401 }, (_, i) => `${i * 2.5} ${(top(i / 400) * 100).toFixed(2)}`).join("L");
  for (const p of document.querySelectorAll("#path .line")) p.setAttribute("d", `M${line}`);
  for (const p of document.querySelectorAll("#path .ground")) p.setAttribute("d", `M${line}L1000 100L0 100Z`);

  const labels = stops.map((s) => {
    const x = share(s.t);
    const label = $("stops").appendChild(document.createElement("span"));
    label.className = x > 0.8 ? "stop left" : "stop";
    label.textContent = s.label;
    // where the step has ended, so that the path does not cross the text
    label.style.left = `${100 * Math.min(x + (x > 0.8 ? CLIMB * 4 : CLIMB * 1.2), 1)}%`;
    label.style.top = `${100 * top(Math.min(x + CLIMB, 1))}%`;
    return label;
  });

  const chapters = manifest.chapters.map((c) => {
    const item = $("chapters").appendChild(document.createElement("li"));
    item.style.left = `${100 * share(c.start)}%`;
    item.style.width = `${100 * share(c.duration)}%`;
    const button = item.appendChild(document.createElement("button"));
    button.type = "button";
    button.title = `${c.title}, ${clock(c.start)}`;
    button.append(c.title);
    button.appendChild(document.createElement("small")).textContent =
      clock(c.start) + (measures[c.scene] ? ` · height: ${measures[c.scene]}` : "");
    button.addEventListener("click", () => seek(c.start));
    return { start: c.start, button };
  });

  return {
    show(t) {
      const x = share(t);
      $("travelled").setAttribute("width", 1000 * x);
      const path = $("path");
      $("traveller").style.left = `${100 * x}%`;
      const box = path.getBoundingClientRect(), outer = $("journey").getBoundingClientRect();
      $("traveller").style.top = `${box.top - outer.top + box.height * top(x)}px`;
      const here = stops.findLastIndex((s) => s.t <= t + 0.05);
      labels.forEach((l, i) => { l.classList.toggle("been", i < here); l.classList.toggle("here", i === here); });
      const now = chapters.findLast((c) => c.start <= t + 0.05);
      for (const c of chapters) c.button.setAttribute("aria-current", c === now);
    },
    mark(t, question) { // where the viewer asked something
      const pin = $("asked").appendChild(document.createElement("button"));
      Object.assign(pin, { type: "button", textContent: "?", title: `${clock(t)} ${question}` });
      pin.setAttribute("aria-label", `Your question at ${clock(t)}: ${question}`);
      pin.style.left = `${100 * share(t)}%`;
      pin.addEventListener("click", () => seek(t, false));
    },
  };
}
