// The CEOL Multiverse page: the theme control and the lookup. No requests leave this site.

const STORAGE_KEY = "ceol-multiverse-theme";
const root = document.documentElement;

// Theme: follow the system, light, or dark. The choice is kept in this browser; the snippet in
// the page's head applies it before the first paint.
function initTheme() {
  const control = document.querySelector("[data-theme-control]");
  if (!control) return;
  const buttons = [...control.querySelectorAll("[data-theme-choice]")];
  const current = () => root.dataset.theme || "system";
  const show = () => {
    for (const b of buttons) {
      const on = b.dataset.themeChoice === current();
      b.setAttribute("aria-checked", String(on));
      b.tabIndex = on ? 0 : -1;
    }
  };
  const choose = (theme) => {
    if (theme === "system") delete root.dataset.theme;
    else root.dataset.theme = theme;
    try {
      if (theme === "system") localStorage.removeItem(STORAGE_KEY);
      else localStorage.setItem(STORAGE_KEY, theme);
    } catch {
      // Storage refused: the choice lasts for this visit.
    }
    show();
  };
  control.addEventListener("click", (e) => {
    const b = e.target.closest("[data-theme-choice]");
    if (b) choose(b.dataset.themeChoice);
  });
  control.addEventListener("keydown", (e) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const i = buttons.findIndex((b) => b.dataset.themeChoice === current());
    const next = buttons[(i + step + buttons.length) % buttons.length];
    choose(next.dataset.themeChoice);
    next.focus();
  });
  control.hidden = false;
  show();
}

// Lookup: the index holds the first string of each shard; the shard that could hold the query
// is the last one whose first string is not greater than it. The list holds only characters of
// the Basic Multilingual Plane, so JavaScript's string order is the file's code point order.
let indexPromise = null;
const shards = new Map();

function loadIndex() {
  indexPromise ??= fetch("lookup.json").then((r) => {
    if (!r.ok) throw new Error(`index ${r.status}`);
    return r.json();
  });
  return indexPromise;
}

function loadShard(version, i) {
  const key = `${version}/${i}`;
  if (!shards.has(key)) {
    const name = String(i).padStart(4, "0");
    shards.set(key, fetch(`lookup/${version}/${name}.txt`).then((r) => {
      if (!r.ok) throw new Error(`shard ${r.status}`);
      return r.text();
    }).then((text) => text.split("\n").slice(0, -1)));
  }
  return shards.get(key);
}

// The last position whose item is <= q (or -1).
function floor(items, q) {
  let lo = 0, hi = items.length - 1, at = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (items[mid] <= q) { at = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return at;
}

export function normalize(text) {
  return text.normalize("NFC").toLowerCase().replace(/[‘’ʼ]/g, "'")
    .replace(/[‐‑]/g, "-").replace(/\s+/g, " ").trim();
}

async function lookup(q) {
  const index = await loadIndex();
  const i = Math.max(0, floor(index.first, q));
  const words = await loadShard(index.version, i);
  const at = floor(words, q);
  const found = at >= 0 && words[at] === q;
  const start = Math.max(0, (found ? at : at + 1) - 3);
  const nearby = words.slice(start, start + (found ? 7 : 6));
  return { found, nearby, count: index.count };
}

function render(box, q, result) {
  box.replaceChildren();
  const verdict = document.createElement("p");
  verdict.className = "verdict";
  const word = document.createElement("b");
  word.textContent = `“${q}”`;
  const state = document.createElement("span");
  state.className = result.found ? "yes" : "no";
  state.textContent = result.found ? "is on the list." : "isn’t on the list.";
  verdict.append(word, " ", state);
  box.append(verdict);
  if (!result.nearby.length) return;
  const label = document.createElement("p");
  label.className = "nearby-label";
  label.textContent = result.found ? "Beside it on the list:" : "Where it would be on the list:";
  const list = document.createElement("ul");
  list.className = "nearby";
  for (const w of result.nearby) {
    const li = document.createElement("li");
    li.textContent = w;
    if (w === q) li.className = "here";
    list.append(li);
  }
  box.append(label, list);
}

function initLookup() {
  const form = document.querySelector("[data-lookup]");
  const box = document.querySelector("[data-lookup-result]");
  if (!form || !box) return;
  const input = form.querySelector("input");
  input.addEventListener("focus", () => loadIndex().catch(() => {}), { once: true });
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const q = normalize(input.value);
    if (!q) return;
    box.textContent = "Looking…";
    try {
      render(box, q, await lookup(q));
    } catch {
      indexPromise = null;
      box.textContent = "The lookup couldn’t load its part of the list. Try again in a moment.";
    }
  });
}

initTheme();
initLookup();
