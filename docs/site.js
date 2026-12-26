const byId = id => document.getElementById(id);
const reader = byId("reader");
const strip = byId("strip");
const card = byId("answer");
const query = byId("query");
const choices = document.querySelector(".choices");
const tabs = [...choices.querySelectorAll("button")];
const captions = document.querySelectorAll(".captions p");
let article, range, trigger, selected, sentence;

// Use inline text so a native selection can cross word and sentence boundaries.
for (const [id, reading] of Object.entries(readings)) {
  const heading = document.createElement("h3");
  heading.textContent = reading.title;
  const paragraph = document.createElement("p");
  for (const item of reading.sentences) {
    const line = document.createElement("span");
    line.className = "sentence";
    let rest = item.text;
    const words = item.words.slice().sort((a, b) => item.text.indexOf(a.text) - item.text.indexOf(b.text));
    for (const { text } of words) {
      const start = rest.indexOf(text);
      const word = document.createElement("span");
      word.className = "word";
      word.setAttribute("role", "button");
      word.tabIndex = 0;
      word.textContent = text;
      line.append(rest.slice(0, start), word);
      rest = rest.slice(start + text.length);
    }
    line.append(rest);
    if (paragraph.childNodes.length) paragraph.append(" ");
    paragraph.append(line);
  }
  byId(id).append(heading, paragraph);
}

function closeSample() {
  strip.hidden = card.hidden = true;
  trigger?.classList.remove("selected");
  CSS.highlights?.delete("sample");
  range = null;
}

function positionSample() {
  if (!range) return;
  const box = reader.getBoundingClientRect();
  const target = range.getBoundingClientRect();
  const popup = strip.hidden ? card : strip;
  const x = (target.left + target.right - popup.offsetWidth) / 2;
  const above = target.top - popup.offsetHeight - 8;
  const below = target.bottom + 8;
  const useTop = above >= 6 && (popup === strip || below + popup.offsetHeight > Math.min(innerHeight, box.bottom));
  popup.style.left = Math.max(4, Math.min(x - box.left, box.width - popup.offsetWidth - 4)) + "px";
  popup.style.top = (useTop ? above : below) - box.top + "px";
}

function selectSample(next, element) {
  closeSample();
  range = next;
  trigger = element;
  const root = range.commonAncestorContainer;
  sentence = (root.nodeType === Node.TEXT_NODE ? root.parentElement : root).closest(".sentence");
  selected = matchSample(readings[article.id], range.toString());
  if (CSS.highlights) CSS.highlights.set("sample", new Highlight(range));
  else trigger?.classList.add("selected");
  strip.hidden = false;
  positionSample();
}

function choose(element) {
  const next = document.createRange();
  next.selectNodeContents(element);
  selectSample(next, element);
}

function readSelection() {
  const current = window.getSelection();
  if (!current.rangeCount || !current.toString().trim()) return false;
  const next = current.getRangeAt(0);
  if (!article.querySelector("p").contains(next.commonAncestorContainer)) return false;
  selectSample(next.cloneRange(), null);
  return true;
}

const page = reader.querySelector(".page");
document.addEventListener("selectionchange", () => {
  if (article && article.contains(getSelection().anchorNode)) readSelection();
});
page.addEventListener("click", event => {
  if (event.detail && readSelection()) return;
  const target = event.target.closest(".word, .sentence");
  if (target) choose(target);
});
page.addEventListener("keydown", event => {
  if (event.target.matches(".word") && ["Enter", " "].includes(event.key)) {
    event.preventDefault();
    choose(event.target);
    byId("define").focus({ preventScroll: true });
  }
});

function changeExample(tab) {
  closeSample();
  tabs.forEach((item, i) => {
    const active = item === tab;
    item.setAttribute("aria-pressed", String(active));
    byId(item.getAttribute("aria-controls")).hidden = captions[i].hidden = !active;
  });
  article = byId(tab.getAttribute("aria-controls"));
  const initial = readings[article.id].sentences[0].words[0].text;
  choose(article.id === "explain"
    ? [...article.querySelectorAll(".word")].find(word => word.textContent === initial)
    : article.querySelector(".sentence"));
}

function showCard(asking) {
  strip.hidden = true;
  card.hidden = false;
  byId("term").textContent = range.toString().trim().replace(/\s+/g, " ");
  byId("prompt").hidden = !asking || !selected;
  byId("toolbar").hidden = asking || !selected;
  byId("expand").hidden = !sentence || !!selected?.words;
  byId("expand").onclick = () => {
    const question = asking && selected ? query.value : "";
    getSelection().removeAllRanges();
    choose(sentence);
    if (asking) {
      ask();
      query.value = question;
    } else explain();
  };
  byId("reply").textContent = selected ? "" : "This demo covers the underlined words and full sentences.";
  if (!selected) focusCard(byId("dismiss"));
  return !!selected;
}

function focusCard(control) {
  positionSample();
  control.focus({ preventScroll: true });
  card.scrollIntoView({ block: "nearest" });
}

function reply(text, source) {
  showCard(false);
  byId("reply").textContent = text;
  byId("source").textContent = source;
  focusCard(byId("dismiss"));
}

function explain() {
  if (!selected) return showCard(false);
  const dictionary = article.id !== "translate" && selected.question && !selected.words;
  reply(selected.meaning, dictionary ? "Dictionary example" : "Local AI example");
}

function ask() {
  if (!showCard(true)) return;
  query.value = "";
  byId("guidance").textContent = "Sample questions";
  const options = sampleQuestions(selected, article.id);
  byId("suggestions").replaceChildren(...options.map(([question, answer]) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = question;
    button.onclick = () => reply(answer, "Local AI example");
    return button;
  }));
  focusCard(query);
}

byId("prompt").onsubmit = event => {
  event.preventDefault();
  const match = sampleQuestions(selected, article.id).find(([q]) => normalizeSample(q) === normalizeSample(query.value));
  if (match) reply(match[1], "Local AI example");
  else {
    byId("guidance").textContent = byId("expand").hidden
      ? "This demo has answers for the questions below."
      : "For context, select the full sentence. For this word, choose a question below.";
    positionSample();
  }
};

byId("copy").onclick = async () => {
  try {
    await navigator.clipboard.writeText(byId("reply").textContent);
    byId("source").textContent = "Copied";
  } catch {
    byId("source").textContent = "Select the answer to copy it";
  }
};
byId("define").onclick = explain;
byId("question").onclick = byId("again").onclick = ask;
function dismiss() {
  const focus = trigger?.matches(".word") ? trigger : (sentence || article).querySelector(".word");
  if (article.contains(getSelection().anchorNode)) getSelection().removeAllRanges();
  closeSample();
  focus.focus({ preventScroll: true });
}
byId("dismiss").onclick = dismiss;
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && range && !document.querySelector("dialog[open]")) dismiss();
});
document.addEventListener("pointerdown", event => {
  if (!card.contains(event.target) && !strip.contains(event.target)) closeSample();
});
tabs.forEach(tab => tab.onclick = () => changeExample(tab));
reader.hidden = choices.hidden = false;
changeExample(tabs[0]);
new ResizeObserver(positionSample).observe(reader);
window.addEventListener("resize", positionSample);
document.fonts.ready.then(positionSample);

// The ordinary link also works without JavaScript. Fetch the film only on demand.
const watch = document.querySelector(".watch");
const dialog = document.querySelector("dialog");
const film = dialog.querySelector("video");

if (dialog.showModal && film.canPlayType("video/mp4")) {
  watch.addEventListener("click", (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (!film.src) film.src = watch.href;
    dialog.showModal();
    film.play().catch(() => {
      // Native controls remain available if autoplay is blocked.
    });
  });
  dialog.addEventListener("click", (event) => {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener("close", () => {
    film.pause();
    film.currentTime = 0;
  });
}
