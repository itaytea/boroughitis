// Boroughitis — daily NJ municipality guessing game
// State lives in localStorage keyed by date so a refresh restores the puzzle.

const MAX_GUESSES = 6;
const STORAGE_KEY = "boroughitis.v1";
const EPOCH = Date.UTC(2025, 0, 1); // puzzle #1 = Jan 1 2025 UTC

// ---------------------------------------------------------------- data load

let MUNIS = [];                  // array of muni records
let MUNI_BY_ID = new Map();      // id -> record
let MUNI_BY_DISPLAY = new Map(); // display string -> record
let MUNI_BY_NORM = new Map();    // normalized "name county" -> [records]
let MUNI_BY_NAME = new Map();    // normalized bare name -> [records]
let COUNTY_ADJ = {};             // county name -> [adjacent county names]
let SCHEDULE = null;             // { start_date, munis: [id...] } or null

class DataLoadError extends Error {}

async function fetchJsonOnce(url, timeoutMs) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const r = await fetch(url, { signal: ctrl.signal });
    if (!r.ok) throw new DataLoadError(`${url}: HTTP ${r.status}`);
    return await r.json();
  } finally {
    clearTimeout(timer);
  }
}

// Fetch JSON with a timeout; retry once after a short backoff.
async function fetchJson(url, { timeoutMs = 8000 } = {}) {
  try {
    return await fetchJsonOnce(url, timeoutMs);
  } catch (e) {
    await new Promise(res => setTimeout(res, 500));
    try {
      return await fetchJsonOnce(url, timeoutMs);
    } catch (e2) {
      if (e2 instanceof DataLoadError) throw e2;
      if (e2.name === "AbortError") throw new DataLoadError(`${url}: timed out`);
      if (e2 instanceof TypeError) throw new DataLoadError(`${url}: ${e2.message}`);
      throw e2; // e.g. malformed JSON
    }
  }
}

async function loadData() {
  const [m, c, s] = await Promise.all([
    fetchJson("data/municipalities.json"),
    fetchJson("data/counties.json"),
    fetch("data/schedule.json").then(r => r.ok ? r.json() : null).catch(() => null),
  ]);
  MUNIS = m;
  COUNTY_ADJ = c;
  SCHEDULE = s;

  // Build lookup tables. Display = "Name, County" unless that collides; then
  // fall back to "Name (Type), County".
  const nameCountyCounts = new Map();
  for (const muni of MUNIS) {
    const key = `${muni.name}|${muni.county}`;
    nameCountyCounts.set(key, (nameCountyCounts.get(key) || 0) + 1);
  }

  for (const muni of MUNIS) {
    MUNI_BY_ID.set(muni.id, muni);
    const ambiguous = nameCountyCounts.get(`${muni.name}|${muni.county}`) > 1;
    const display = ambiguous
      ? `${muni.name} (${muni.type}), ${muni.county}`
      : `${muni.name}, ${muni.county}`;
    muni.display = display;
    MUNI_BY_DISPLAY.set(display.toLowerCase(), muni);
    // Index both the display form and plain "Name, County" so either spelling
    // (with or without the type) finds the municipality.
    const nameKey = normalizeGuess(muni.name);
    if (!MUNI_BY_NAME.has(nameKey)) MUNI_BY_NAME.set(nameKey, []);
    MUNI_BY_NAME.get(nameKey).push(muni);
    for (const label of new Set([display, `${muni.name}, ${muni.county}`])) {
      const key = normalizeGuess(label);
      if (!MUNI_BY_NORM.has(key)) MUNI_BY_NORM.set(key, []);
      MUNI_BY_NORM.get(key).push(muni);
    }
  }
}

// Fold case, accents, punctuation and whitespace so "newark,  ESSEX" and
// "Newark, Essex" compare equal.
function normalizeGuess(text) {
  return String(text)
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/['\u2019.]/g, "")
    .replace(/[^a-z0-9]+/g, " ")
    .trim();
}

// ------------------------------------------------------ daily puzzle picker

function todayDay() {
  // Days since EPOCH using UTC, so the puzzle flips at 00:00 UTC for everyone.
  const now = new Date();
  const utc = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
  return Math.floor((utc - EPOCH) / 86400000);
}

function hashDay(day) {
  // Murmur-ish scramble so adjacent puzzles aren't alphabetically adjacent.
  let h = (day + 0x9e3779b9) | 0;
  h = Math.imul(h ^ (h >>> 16), 0x85ebca6b);
  h = Math.imul(h ^ (h >>> 13), 0xc2b2ae35);
  h = h ^ (h >>> 16);
  return h >>> 0;
}

function todaysMuni() {
  // If a schedule.json is present and we're inside its date range, use it.
  // After the schedule runs out, fall back to the hash-shuffled order while
  // keeping the day count continuous from the schedule's start_date.
  if (SCHEDULE && SCHEDULE.start_date) {
    const [yy, mm, dd] = SCHEDULE.start_date.split("-").map(Number);
    const startUTC = Date.UTC(yy, mm - 1, dd);
    const now = new Date();
    const todayUTC = Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate());
    const day = Math.floor((todayUTC - startUTC) / 86400000);
    if (day >= 0) {
      if (day < SCHEDULE.munis.length) {
        const m = MUNI_BY_ID.get(SCHEDULE.munis[day]);
        if (m) return { muni: m, day };
        console.warn("schedule muni id not found, falling back:", SCHEDULE.munis[day]);
      }
      console.warn("schedule exhausted at day " + day + "; falling back to hashed order. Run scripts/make_schedule.py.");
      return { muni: MUNIS[hashDay(day) % MUNIS.length], day };
    }
    // before start_date -- fall through to legacy EPOCH-based numbering
  }
  const day = todayDay();
  return { muni: MUNIS[hashDay(day) % MUNIS.length], day };
}

// ---------------------------------------------------------- state / storage

function loadState() {
  try {
    return JSON.parse(localStorage.getItem(STORAGE_KEY)) || {};
  } catch { return {}; }
}
function saveState(s) {
  // Storage can be unavailable (private mode, blocked site data) or full.
  // The game keeps working from the in-memory state either way.
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(s));
  } catch (err) {
    console.warn("could not save progress:", err);
  }
}

function getOrCreateToday(day, answer) {
  let s = loadState();
  if (!s || typeof s !== "object" || Array.isArray(s)) s = {};
  // Drop saved guesses whose ids are no longer in the data (e.g. after a
  // data rebuild), so rendering never sees an unknown municipality.
  if (Array.isArray(s.guesses)) {
    const before = s.guesses.length;
    s.guesses = s.guesses.filter((id) => MUNI_BY_ID.has(id));
    if (s.guesses.length !== before && s.currentDay === day) {
      // The old won/done flags described the old list; recompute them.
      s.won = !!answer && s.guesses.includes(answer.id);
      s.done = s.won || s.guesses.length >= MAX_GUESSES;
      saveState(s);
    }
  } else {
    s.guesses = [];
  }
  if (s.currentDay !== day) {
    s.currentDay = day;
    s.guesses = []; // array of muni ids
    s.done = false;
    s.won = false;
    saveState(s);
  }
  return s;
}

function recordResult(state, won) {
  // Update lifetime stats. Distribution[i-1] = wins on guess i.
  const stats = state.stats || {
    played: 0, wins: 0, streak: 0, maxStreak: 0,
    dist: [0, 0, 0, 0, 0, 0],
    lastWonDay: null,
  };
  stats.played++;
  if (won) {
    stats.wins++;
    const slot = state.guesses.length - 1;
    if (slot >= 0 && slot < stats.dist.length) stats.dist[slot]++;
    if (stats.lastWonDay === state.currentDay - 1 || stats.lastWonDay === null) {
      stats.streak = Math.max(1, stats.streak + 1);
    } else {
      stats.streak = 1;
    }
    stats.lastWonDay = state.currentDay;
    if (stats.streak > stats.maxStreak) stats.maxStreak = stats.streak;
  } else {
    stats.streak = 0;
  }
  state.stats = stats;
  saveState(state);
  return stats;
}

// -------------------------------------------------------- compare functions

function compare(guess, answer) {
  return {
    name: nameCmp(guess, answer),
    type: typeCmp(guess, answer),
    county: countyCmp(guess, answer),
    pop: popCmp(guess, answer),
    direction: dirCmp(guess, answer),
  };
}

function nameCmp(g, a) {
  if (g.id === a.id) return { color: "green", text: g.name };
  if (a.borders.includes(g.id)) return { color: "yellow", text: g.name };
  return { color: "gray", text: g.name };
}

function typeCmp(g, a) {
  if (g.type === a.type) return { color: "green", text: g.type };
  return { color: "gray", text: g.type };
}

function countyCmp(g, a) {
  if (g.county === a.county) return { color: "green", text: g.county };
  const adj = COUNTY_ADJ[a.county] || [];
  if (adj.includes(g.county)) return { color: "yellow", text: g.county };
  return { color: "gray", text: g.county };
}

function popCmp(g, a) {
  const arrow = a.population > g.population ? "↑"
              : a.population < g.population ? "↓"
              : "✓";
  return {
    color: arrow === "✓" ? "green" : "gray",
    text: `${formatPop(g.population)} ${arrow}`,
    arrow,
  };
}

function formatPop(n) {
  if (n >= 100000) return (n / 1000).toFixed(0) + "k";
  if (n >= 10000) return (n / 1000).toFixed(0) + "k";
  if (n >= 1000) return (n / 1000).toFixed(1) + "k";
  return String(n);
}

function bearing(from, to) {
  const [lat1, lon1] = from.map(d => d * Math.PI / 180);
  const [lat2, lon2] = to.map(d => d * Math.PI / 180);
  const dLon = lon2 - lon1;
  const y = Math.sin(dLon) * Math.cos(lat2);
  const x = Math.cos(lat1) * Math.sin(lat2) -
            Math.sin(lat1) * Math.cos(lat2) * Math.cos(dLon);
  return (Math.atan2(y, x) * 180 / Math.PI + 360) % 360;
}

function dirCmp(g, a) {
  if (g.id === a.id) return { color: "green", arrow: "✓", deg: 0 };
  const b = bearing(g.centroid, a.centroid);
  return { color: "gray", arrow: "↑", deg: b };
}

// ------------------------------------------------------------------ render

const COMPASS = ["north","northeast","east","southeast","south","southwest","west","northwest"];

function compassWord(deg) {
  return COMPASS[Math.round(deg / 45) % 8];
}

function matchWord(color, yellowText) {
  return color === "green" ? "match" : color === "yellow" ? yellowText : "no match";
}

// Plain-text description of one guess row, for screen readers.
function describeGuess(cmp) {
  const name = cmp.name.text;
  const nameRes = cmp.name.color === "green" ? "correct"
                : cmp.name.color === "yellow" ? "borders the answer" : "not the answer";
  const pop = cmp.pop.arrow === "↑" ? "the answer is more populous"
            : cmp.pop.arrow === "↓" ? "answer is less populous" : "population matches";
  const dir = cmp.direction.arrow === "✓" ? "Direction matches"
            : `The answer is to the ${compassWord(cmp.direction.deg)}`;
  return `${name}: ${nameRes}. Type ${cmp.type.text}, ${matchWord(cmp.type.color)}. ` +
         `County ${cmp.county.text}, ${matchWord(cmp.county.color, "adjacent county")}. ` +
         `Population ${cmp.pop.text.replace(/\s*[↑↓✓]$/, "")}, ${pop}. ${dir}.`;
}

function announce(text) {
  const el = document.getElementById("sr-status");
  if (!el) return;
  el.textContent = "";
  // Re-set on the next tick so identical consecutive messages are re-announced.
  setTimeout(() => { el.textContent = text; }, 50);
}

function renderGrid(state, answer) {
  const grid = document.getElementById("guess-grid");
  grid.innerHTML = "";
  for (let i = 0; i < MAX_GUESSES; i++) {
    const guessId = state.guesses[i];
    if (guessId) {
      const guess = MUNI_BY_ID.get(guessId);
      grid.appendChild(guess ? renderRow(compare(guess, answer)) : renderEmptyRow());
    } else {
      grid.appendChild(renderEmptyRow());
    }
  }
}

function renderRow(cmp) {
  const row = document.createElement("div");
  row.className = "row";
  row.setAttribute("role", "listitem");
  row.setAttribute("aria-label", describeGuess(cmp));

  row.appendChild(cell("name " + cmp.name.color, cmp.name.text));
  row.appendChild(cell(cmp.type.color, cmp.type.text));
  row.appendChild(cell(cmp.county.color, cmp.county.text));
  row.appendChild(cell(cmp.pop.color, cmp.pop.text));

  const dirCell = document.createElement("div");
  dirCell.className = "cell " + cmp.direction.color;
  if (cmp.direction.arrow === "✓") {
    dirCell.textContent = "✓";
  } else {
    const a = document.createElement("span");
    a.className = "dir-arrow";
    a.textContent = "↑";
    a.setAttribute("aria-hidden", "true");
    a.style.transform = `rotate(${cmp.direction.deg}deg)`;
    dirCell.appendChild(a);
  }
  row.appendChild(dirCell);

  return row;
}

function cell(cls, text) {
  const c = document.createElement("div");
  c.className = "cell " + cls;
  c.textContent = text;
  return c;
}

function renderEmptyRow() {
  const row = document.createElement("div");
  row.className = "row empty";
  row.setAttribute("role", "listitem");
  row.setAttribute("aria-label", "Empty guess slot");
  for (let i = 0; i < 5; i++) {
    const c = document.createElement("div");
    c.className = "cell";
    c.textContent = "·";
    row.appendChild(c);
  }
  return row;
}

function parseSafeSvg(text) {
  const doc = new DOMParser().parseFromString(text, "image/svg+xml");
  const root = doc.documentElement;
  if (!root || root.localName !== "svg" || doc.querySelector("parsererror")) return null;
  root.querySelectorAll("script, foreignObject").forEach(el => el.remove());
  const all = [root, ...root.querySelectorAll("*")];
  for (const el of all) {
    for (const attr of Array.from(el.attributes)) {
      if (/^on/i.test(attr.name)) el.removeAttribute(attr.name);
    }
  }
  return document.importNode(root, true);
}

async function renderOutline(muni) {
  const box = document.getElementById("outline-box");
  box.innerHTML = '<span class="outline-placeholder">…</span>';
  try {
    const resp = await fetch(`data/outlines/${muni.id}.svg`);
    if (!resp.ok) throw new Error(`outline fetch failed: ${resp.status}`);
    const svg = await resp.text();
    const node = parseSafeSvg(svg);
    if (!node) throw new Error("outline is not valid SVG");
    box.replaceChildren(node);
  } catch (e) {
    box.innerHTML = '<span class="outline-placeholder">outline missing</span>';
  }
}

function renderDatalist() {
  const dl = document.getElementById("muni-options");
  dl.innerHTML = "";
  const sorted = [...MUNIS].sort((a, b) => a.display.localeCompare(b.display));
  for (const m of sorted) {
    const opt = document.createElement("option");
    opt.value = m.display;
    dl.appendChild(opt);
  }
}

function setNote(text) {
  document.getElementById("note").textContent = text || "";
}

function showEndState(state, answer) {
  const end = document.getElementById("end-state");
  const msg = document.getElementById("end-message");
  end.classList.remove("hidden");
  if (state.won) {
    msg.textContent = `Got it in ${state.guesses.length}! It was ${answer.name}, ${answer.county}.`;
  } else {
    msg.textContent = `The answer was ${answer.name}, ${answer.county}.`;
  }
  document.getElementById("guess-input").disabled = true;
  document.getElementById("guess-btn").disabled = true;
}

// ---------------------------------------------------------- submit handling

function setupForm(state, answer) {
  const form = document.getElementById("guess-form");
  const input = document.getElementById("guess-input");

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    if (state.done) return;
    const raw = input.value.trim();
    const key = normalizeGuess(raw);
    let matches = MUNI_BY_NORM.get(key) || [];
    // A bare name ("Newark") works when only one municipality has it.
    if (matches.length === 0) matches = MUNI_BY_NAME.get(key) || [];
    if (matches.length > 1) {
      const shown = matches.slice(0, 8).map((m) => m.display).join("; ");
      const more = matches.length > 8 ? `; and ${matches.length - 8} more` : "";
      setNote(`More than one match. Try one of: ${shown}${more}.`);
      return;
    }
    const muni = matches[0];
    if (!muni) {
      setNote(`Not a NJ municipality I know. Try "Newark, Essex".`);
      return;
    }
    if (state.guesses.includes(muni.id)) {
      setNote("Already guessed that one.");
      return;
    }
    state.guesses.push(muni.id);
    input.value = "";
    setNote("");

    const won = muni.id === answer.id;
    if (won || state.guesses.length >= MAX_GUESSES) {
      state.done = true;
      state.won = won;
      recordResult(state, won);
    } else {
      saveState(state);
    }
    renderGrid(state, answer);
    let msg = `Guess ${state.guesses.length} of ${MAX_GUESSES}. ` +
      describeGuess(compare(muni, answer));
    if (state.done) {
      msg += state.won
        ? ` You won in ${state.guesses.length} ${state.guesses.length === 1 ? "guess" : "guesses"}. It was ${answer.name}, ${answer.county}.`
        : ` Game over. The answer was ${answer.name}, ${answer.county}.`;
    }
    announce(msg);
    if (state.done) showEndState(state, answer);
  });
}

// --------------------------------------------------------- share grid + UI

function shareGrid(state, answer, puzzleNum) {
  const lines = [`Boroughitis #${puzzleNum} ${state.won ? state.guesses.length : "X"}/${MAX_GUESSES}`];
  for (const id of state.guesses) {
    const g = MUNI_BY_ID.get(id);
    if (!g) continue;
    const c = compare(g, answer);
    const row = [
      colorEmoji(c.name.color),
      colorEmoji(c.type.color),
      colorEmoji(c.county.color),
      c.pop.arrow,
      g.id === answer.id ? "✅" : dirEmoji(c.direction.deg),
    ].join("");
    lines.push(row);
  }
  return lines.join("\n");
}

function colorEmoji(c) {
  return c === "green" ? "🟩" : c === "yellow" ? "🟨" : "⬜";
}

function dirEmoji(deg) {
  // Round to nearest of 8 cardinal directions.
  const dirs = ["⬆️","↗️","➡️","↘️","⬇️","↙️","⬅️","↖️"];
  const i = Math.round(deg / 45) % 8;
  return dirs[i];
}

function setupShare(state, answer, puzzleNum) {
  document.getElementById("share-btn").addEventListener("click", async () => {
    const text = shareGrid(state, answer, puzzleNum);
    if (navigator.share) {
      try {
        await navigator.share({ text, url: location.href });
        return;
      } catch (err) {
        if (err && err.name === "AbortError") return; // user dismissed the sheet
        // otherwise fall through to the clipboard
      }
    }
    try {
      await navigator.clipboard.writeText(text);
      setNote("Copied to clipboard!");
    } catch {
      setNote(text);
    }
  });
}

// --------------------------------------------------------- stats + how-to

function openDialog(id) { document.getElementById(id).showModal(); }

function setupDialogs(state) {
  document.getElementById("howto-btn").addEventListener("click", () => openDialog("howto-dialog"));
  document.getElementById("stats-btn").addEventListener("click", () => {
    renderStats(state);
    openDialog("stats-dialog");
  });
}

function renderStats(state) {
  const s = state.stats || { played: 0, wins: 0, streak: 0, maxStreak: 0, dist: [0,0,0,0,0,0] };
  document.getElementById("stat-played").textContent = s.played;
  document.getElementById("stat-winpct").textContent = s.played ? Math.round(100 * s.wins / s.played) + "%" : "0%";
  document.getElementById("stat-streak").textContent = s.streak;
  document.getElementById("stat-max").textContent = s.maxStreak;
  const dist = document.getElementById("stat-dist");
  dist.innerHTML = "";
  const max = Math.max(1, ...s.dist);
  s.dist.forEach((count, i) => {
    const row = document.createElement("div");
    row.className = "bar";
    row.innerHTML = `<span class="label">${i + 1}</span><div class="fill" style="width:${(count / max) * 100}%">${count}</div>`;
    dist.appendChild(row);
  });
}

// ------------------------------------------------------------------- init

async function init() {
  setNote("");
  try {
    await loadData();
  } catch (e) {
    console.error(e);
    if (e instanceof DataLoadError) {
      const note = document.getElementById("note");
      note.textContent = "Couldn't load the puzzle data (network or server problem). ";
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = "Retry";
      btn.addEventListener("click", () => init());
      note.appendChild(btn);
    } else {
      setNote("Data not loaded. Run scripts/build_data.py first.");
    }
    return;
  }
  if (MUNIS.length === 0) {
    setNote("No municipalities found in data/municipalities.json.");
    return;
  }

  const { muni: answer, day } = todaysMuni();
  const state = getOrCreateToday(day, answer);

  // Header meta
  document.getElementById("puzzle-num").textContent = `#${String(day + 1).padStart(3, "0")}`;
  document.getElementById("puzzle-date").textContent = new Date().toLocaleDateString(
    undefined, { month: "short", day: "numeric", year: "numeric" }
  );

  renderDatalist();
  renderOutline(answer);
  renderGrid(state, answer);
  setupForm(state, answer);
  setupShare(state, answer, day + 1);
  setupDialogs(state);

  if (state.done) showEndState(state, answer);

  // First-time visit: pop the how-to dialog.
  if (!state.stats || state.stats.played === 0) {
    if (state.guesses.length === 0) openDialog("howto-dialog");
  }
}

init();
