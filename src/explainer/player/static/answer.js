// Turns the text of an answer into elements. Text goes in only as text nodes, so nothing in an answer can become markup.

const INLINE = /\*\*([^*\n]+)\*\*|`([^`\n]+)`|\[([^\]\n]{1,60})\]\(t=(\d+(?:\.\d+)?)\)/g;
// a link, bold or code that is not complete yet; it is held back while the answer is still arriving
const UNFINISHED = /(\[[^\]\n]*(\](\((t(=[\d.]*)?)?)?)?|\*\*[^*\n]*\*?|\*|`[^`\n]*)$/;

export function clock(t) {
  return `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
}

function inline(parent, text, duration, seek) {
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    parent.append(text.slice(last, m.index));
    last = m.index + m[0].length;
    const [, bold, code, label, time] = m;
    if (bold !== undefined) {
      inline(parent.appendChild(document.createElement("strong")), bold, duration, seek);
    } else if (code !== undefined) {
      parent.appendChild(document.createElement("code")).textContent = code;
    } else if (Number(time) <= duration) {
      const button = parent.appendChild(document.createElement("button"));
      button.type = "button";
      button.className = "seek";
      button.textContent = label;
      button.title = `Play from ${clock(Number(time))}`;
      button.addEventListener("click", () => seek(Number(time)));
    } else {
      parent.append(label); // a time that does not exist is no link
    }
  }
  parent.append(text.slice(last));
}

export function render(target, text, { duration, seek, finished }) {
  if (!finished) text = text.replace(UNFINISHED, "");
  const out = document.createDocumentFragment();
  let list = null, paragraph = null;
  for (const line of text.split("\n")) {
    const item = line.match(/^\s*(?:([-*•])|\d+[.)])\s+(.*)$/);
    if (item) {
      const tag = item[1] ? "UL" : "OL";
      if (list?.tagName !== tag) list = out.appendChild(document.createElement(tag));
      paragraph = null;
      inline(list.appendChild(document.createElement("li")), item[2], duration, seek);
    } else if (!line.trim()) {
      paragraph = null; // a list goes on after an empty line
    } else {
      list = null;
      if (paragraph) paragraph.append(document.createElement("br"));
      else paragraph = out.appendChild(document.createElement("p"));
      inline(paragraph, line.replace(/^#+\s+/, ""), duration, seek);
    }
  }
  target.replaceChildren(out);
}
