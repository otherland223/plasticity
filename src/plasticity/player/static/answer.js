// @relation(R-ASK-3, R-SAFE-2, scope=file)
// Turns the text of an answer into elements. Text goes in only as text nodes, so nothing in an answer can become markup.

const INLINE = /\*\*([^*\n]+)\*\*|`([^`\n]+)`|\[([^\]\n]{1,60})\]\(t=(\d+(?:\.\d+)?)\)|\[([^\]\n]{1,300})\]\((https?:\/\/(?:[^\s()]|\([^\s()]*\))+)\)/g;
// a link, bold or code that is not complete yet; it is held back while the answer is still arriving
const UNFINISHED = /(\[[^\]\n]*(\](\((?:[^\s()]|\([^\s()]*\)?)*)?)?|\*\*[^*\n]*\*?|\*|`[^`\n]*)$/;

export function clock(t) {
  return `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
}

export function webLink({ url, title }) {
  const a = document.createElement("a");
  Object.assign(a, { href: url, textContent: title, target: "_blank", rel: "noopener noreferrer", title: url });
  return a;
}

// `sources` has the addresses that a search really returned; any other address stays plain text
function inline(parent, text, options) {
  const { duration, seek, sources } = options;
  let last = 0;
  for (const m of text.matchAll(INLINE)) {
    parent.append(text.slice(last, m.index));
    last = m.index + m[0].length;
    const [, bold, code, label, time, title, url] = m;
    if (bold !== undefined) {
      inline(parent.appendChild(document.createElement("strong")), bold, options);
    } else if (code !== undefined) {
      parent.appendChild(document.createElement("code")).textContent = code;
    } else if (url !== undefined) {
      parent.append(sources?.has(url) ? webLink({ url, title }) : title);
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

export function render(target, text, options) {
  if (!options.finished) text = text.replace(UNFINISHED, "");
  const out = document.createDocumentFragment();
  let list = null, paragraph = null;
  for (const line of text.split("\n")) {
    const item = line.match(/^\s*(?:([-*•])|\d+[.)])\s+(.*)$/);
    if (item) {
      const tag = item[1] ? "UL" : "OL";
      if (list?.tagName !== tag) list = out.appendChild(document.createElement(tag));
      paragraph = null;
      inline(list.appendChild(document.createElement("li")), item[2], options);
    } else if (!line.trim()) {
      paragraph = null; // a list goes on after an empty line
    } else {
      list = null;
      if (paragraph) paragraph.append(document.createElement("br"));
      else paragraph = out.appendChild(document.createElement("p"));
      inline(paragraph, line.replace(/^#+\s+/, ""), options);
    }
  }
  // keep what did not change, so that a button in it keeps the focus while the answer goes on
  const fresh = [...out.childNodes];
  fresh.forEach((node, i) => {
    const old = target.childNodes[i];
    if (!old) target.append(node);
    else if (!old.isEqualNode(node)) old.replaceWith(node);
  });
  while (target.childNodes.length > fresh.length) target.lastChild.remove();
}
