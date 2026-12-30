// Draws the shapes of an answer over the paused picture. The server has already checked them and chosen the places.

const LINE = 55, LETTER = 24; // as in overlay.py, per 1000 of the height
const paused = document.getElementById("drawing"); // the drawing over the viewer's own picture

function add(name, attributes, parent) {
  const e = parent.appendChild(document.createElementNS("http://www.w3.org/2000/svg", name));
  for (const [k, v] of Object.entries(attributes)) e.setAttribute(k, v);
  return e;
}

// @relation(R-PLAY-2, scope=range_start)
/** The drawing in words, for people who do not see it. */
export function describe(shapes) {
  const names = { box: "a box", circle: "a circle", arrow: "an arrow", label: "a label" };
  return `Drawn on the picture: ${shapes.map((s) => names[s.shape] + (s.text ? `, “${s.text}”` : "")).join("; ")}.`;
}
// @relation(R-PLAY-2, scope=range_end)

export function clearDrawing(svg = paused) {
  svg.replaceChildren();
}

// @relation(R-ASK-2, scope=range_start)
export function draw(shapes, video, svg = paused) {
  clearDrawing(svg);
  const put = (name, attributes) => add(name, attributes, svg);
  const height = 1000, width = height * video.videoWidth / video.videoHeight;
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  const X = (x) => x * width, Y = (y) => y * height;
  for (const { shape, box, tail, tip } of shapes) {
    if (shape === "arrow") {
      const [x1, y1, x2, y2] = [X(tail[0]), Y(tail[1]), X(tip[0]), Y(tip[1])];
      const angle = Math.atan2(y2 - y1, x2 - x1), head = 28;
      const wing = (side) => `L${x2 - head * Math.cos(angle + side)} ${y2 - head * Math.sin(angle + side)}`;
      put("path", { class: "mark", "data-shape": shape, "data-tip": tip.join(" "),
        d: `M${x1} ${y1}L${x2} ${y2}M${x2} ${y2}${wing(0.5)}M${x2} ${y2}${wing(-0.5)}` });
    } else if (shape !== "label") {
      const [l, t, r, b] = [X(box[0]), Y(box[1]), X(box[2]), Y(box[3])];
      if (shape === "box") put("rect", { class: "mark", "data-shape": shape, x: l, y: t, width: r - l, height: b - t, rx: 8 });
      else put("ellipse", { class: "mark", "data-shape": shape, cx: (l + r) / 2, cy: (t + b) / 2,
        rx: (r - l) * 0.6, ry: (b - t) * 0.6 });
    }
  }
  for (const { at, text } of shapes) { // texts last, so that no line crosses them
    if (!text) continue;
    const plate = put("rect", { class: "plate", rx: 8 });
    const t = put("text", { x: X(at[0]), y: Y(at[1]) });
    t.textContent = text;
    const w = (t.getComputedTextLength() || text.length * LETTER) + 24;
    for (const [k, v] of Object.entries({ x: X(at[0]) - w / 2, y: Y(at[1]) - LINE / 2, width: w, height: LINE })) plate.setAttribute(k, v);
  }
}
// @relation(R-ASK-2, scope=range_end)
