// The demo on the start page: real recorded answers, drawn by the same code as in the player.
import { render } from "./answer.js";
import { describe, draw } from "./drawing.js";

const $ = (id) => document.getElementById(id);
const still = $("still"), size = { videoWidth: 1280, videoHeight: 720 };
const answers = await (await fetch("answers.json")).json();
const phone = matchMedia("(max-width: 60rem)");
let latest = 0;

async function show(item, button) {
  const mine = ++latest;
  for (const b of $("questions").children) b.setAttribute("aria-pressed", b === button);
  const next = new Image();
  next.src = `stills/${item.still}.webp`;
  await next.decode();
  if (mine !== latest) return; // another question was faster
  still.src = next.src;
  still.alt = `${item.picture} ${describe(item.drawn)}`;
  draw(item.drawn, size);
  $("answer").replaceChildren();
  render($("answer"), item.answer, { duration: -1, finished: true }); // the times are only text here
}

answers.forEach((item) => {
  const button = $("questions").appendChild(document.createElement("button"));
  Object.assign(button, { type: "button", textContent: item.question });
  button.addEventListener("click", async () => {
    await show(item, button);
    if (phone.matches) $("answer").scrollIntoView(); // it is below the questions there, and the picture stays above it
  });
});
await document.fonts.ready; // the drawing measures its texts
await show(answers[0], $("questions").firstChild);
document.body.dataset.ready = "true";
