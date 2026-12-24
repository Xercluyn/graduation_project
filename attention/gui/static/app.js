"use strict";
/* Presentation GUI: replay of saved lessons and live view. Only shares are shown, never video.
   All server text is inserted with textContent. */

const TEXT = {
  ja: {
    title: "授業の様子 [試作版]", views: "表示", replay: "リプレイ", live: "ライブ", fullscreen: "[F] 全画面",
    lesson: "授業", position: "再生位置", speed: "再生速度", play: "[Space] 再生", pause: "[Space] 一時停止", replayAgain: "[Space] 最初から",
    attentive: "前を向いている", head_down: "下を向いている", unknown: "判定不能", persons: "検出人数", people: "人",
    timeline: "授業の流れ", details: "グループと行動", summary: "授業のまとめ", showSeats: "座席別",
    seats: "座席別", seatsNote: "座席番号のみ。名前は表示しません。", absent: "検出なし",
    group: "グループ", participation: "参加", noGroups: "グループ別の記録はありません。", liveGroups: "グループ別の結果は、授業の終了後にリプレイで表示します。",
    writing: "書いている", laptop: "ノートPCを使用", peer: "隣の人と交流", chin_on_hand: "頬づえ", out_of_seat: "離席・立っている",
    average: "授業全体の平均", noSummary: "この授業のまとめはありません。", table: "数値の表", time: "時刻",
    windowNote: s => `${s}秒ごとの平均`, minutes: "分",
    phaseNow: s => `現在: ${s}`,
    start: "開始", stop: "終了", openLesson: "この授業をリプレイで開く",
    s_idle: "待機中", s_unconfigured: "カメラ未設定", s_starting: "準備中", s_running: "● 測定中", s_finishing: "集計中", s_error: "エラー", s_offline: "接続なし", s_connecting: "接続中",
    d_idle: "「開始」を押すと測定を始めます。", d_done: "授業の記録を保存しました。",
    d_unconfigured: "カメラを指定してプログラムを起動し直してください。リプレイはそのまま使えます。",
    d_starting: "カメラに接続し、検出モデルを読み込んでいます。", d_finishing: "授業全体の結果をまとめています。", d_error: "測定が止まりました。カメラを確認して、もう一度開始してください。",
    offline: "プログラムに接続できません。自動で再接続します。", loadFailed: "授業を読み込めませんでした。", noLessons: "保存された授業がありません。",
    actionFailed: "操作できませんでした。",
    aiMake: "AIで要約", aiRemake: "作り直す", aiBy: "AI作成（数値確認済み）", aiFallback: "定型文（AIの文章は確認で不合格）", fixedText: "定型文",
    aiRunning: "AIが要約を作成中です。数分かかることがあります。", aiRunningOther: "別の授業のAI要約を作成中です。",
    aiUnavailable: "このPCのAI（Ollama）を使えません。起動しているか確認してください。",
    aiBusy: "別の要約を作成中か、ライブ測定中です。終わってからもう一度押してください。", aiFailed: "AI要約を作成できませんでした。",
    note: "試作版：カメラ1台で机1列だけを測定しています。映像は表示しません。ライブの数値は暫定値で、授業終了後の集計で変わることがあります。",
  },
  en: {
    title: "Classroom atmosphere [prototype]", views: "View", replay: "Replay", live: "Live", fullscreen: "[F] Full screen",
    lesson: "Lesson", position: "Position", speed: "Speed", play: "[Space] Play", pause: "[Space] Pause", replayAgain: "[Space] Restart",
    attentive: "Facing front", head_down: "Head down", unknown: "Cannot judge", persons: "People detected", people: "",
    timeline: "Lesson timeline", details: "Groups and behaviours", summary: "Lesson summary", showSeats: "Show seats",
    seats: "By seat", seatsNote: "Seat numbers only, no names.", absent: "Not detected",
    group: "Group", participation: "Participation", noGroups: "No group results for this lesson.", liveGroups: "Group results appear in Replay after the lesson ends.",
    writing: "Writing", laptop: "Using a laptop", peer: "With a neighbour", chin_on_hand: "Chin on hand", out_of_seat: "Out of seat",
    average: "Whole-lesson average", noSummary: "No summary for this lesson.", table: "Table of values", time: "Time",
    windowNote: s => `Average per ${s} s`, minutes: "min",
    phaseNow: s => `Now: ${s}`,
    start: "Start", stop: "Stop", openLesson: "Open this lesson in Replay",
    s_idle: "Ready", s_unconfigured: "No camera set", s_starting: "Starting", s_running: "● Measuring", s_finishing: "Finishing", s_error: "Error", s_offline: "Disconnected", s_connecting: "Connecting",
    d_idle: "Press Start to begin measuring.", d_done: "The lesson was saved.",
    d_unconfigured: "Restart the program with a camera source. Replay still works.",
    d_starting: "Connecting to the camera and loading the detection model.", d_finishing: "Calculating the whole-lesson results.", d_error: "Measuring stopped. Check the camera, then start again.",
    offline: "Cannot reach the program. Reconnecting automatically.", loadFailed: "Could not load the lesson.", noLessons: "There are no saved lessons.",
    actionFailed: "That did not work.",
    aiMake: "AI summary", aiRemake: "Regenerate", aiBy: "AI-written, numbers checked", aiFallback: "Fixed text (the AI version failed the check)", fixedText: "Fixed text",
    aiRunning: "The AI is writing a summary. This can take minutes.", aiRunningOther: "The AI is summarising another lesson.",
    aiUnavailable: "The AI on this PC (Ollama) is not available. Check that it is running.",
    aiBusy: "Another summary is being made, or a live run is active. Try again when it ends.", aiFailed: "The AI summary could not be made.",
    note: "Prototype: one camera covering one row of tables. Video is never shown. Live values are provisional and may change once the lesson is processed.",
  },
};
const STATES = ["attentive", "head_down", "unknown"];
const GLYPH = { attentive: "█", head_down: "▓", unknown: "░" };  // state marks, so colour is never alone
const PALETTE = { ground: "#0c0c0c", text: "#cccccc", bright: "#f2f2f2", line: "#767676", grid: "#3a3a3a" };
const FILL = { attentive: "#61d6d6", head_down: "url(#dots)", unknown: "url(#checker)" };
const BEHAVIOURS = ["writing", "laptop", "peer", "chin_on_hand", "out_of_seat"];
const $ = id => document.getElementById(id);

const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
};
let lang = store.get("gui.lang") === "en" ? "en" : "ja";
let view = "replay", panel = "details", showSeats = false;
let lessons = null, lesson = null, loadToken = 0, replayError = "";
let t = 0, playing = false, speed = 30, lastFrame = 0;
let live = null, offline = false, liveError = "", pollTimer = 0, pollSeq = 0, busy = false;

const tr = k => TEXT[lang][k];

/* ---------- helpers ---------- */
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}
function svg(tag, attrs, text) {
  const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text !== undefined) e.textContent = text;
  return e;
}
const isNum = v => typeof v === "number" && Number.isFinite(v);
const pct = v => isNum(v) ? `${Math.round(v * 100)}%` : "–";
function clock(s) {
  s = Math.max(0, Math.floor(s || 0));
  const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, p = n => String(n).padStart(2, "0");
  return h ? `${h}:${p(m)}:${p(s % 60)}` : `${m}:${p(s % 60)}`;
}
/* A window in which nobody was detected has no shares: that is "not measured", not 0 %. */
const measured = w => !!w && w.persons > 0 && STATES.some(k => w[k] > 0);
function behaviour(w, key) {
  if (!measured(w)) return null;
  if (key !== "laptop") return w[key];
  return isNum(w.laptop_active) || isNum(w.laptop_passive) ? (w.laptop_active || 0) + (w.laptop_passive || 0) : null;
}
function at(rows, time) {  // the row whose window contains `time` (the last window includes its end)
  const end = lesson ? lesson.duration_s : 0;
  return rows.filter(r => r.start <= time && (time < r.end || (time >= end && r.end >= end)));
}
function average(rows, get) {
  let sum = 0, weight = 0;
  for (const r of rows) {
    const v = measured(r) ? get(r) : null, d = r.end - r.start;
    if (isNum(v) && d > 0) { sum += v * d; weight += d; }
  }
  return weight ? sum / weight : null;
}
async function api(path, options) {
  const abort = new AbortController(), timer = setTimeout(() => abort.abort(), 8000);
  try {
    const r = await fetch(path, { cache: "no-store", signal: abort.signal, ...options });
    const body = await r.json().catch(() => null);
    if (!r.ok || !body) { const e = new Error(body && body.error || `HTTP ${r.status}`); e.answered = true; e.status = r.status; throw e; }
    return body;
  } finally { clearTimeout(timer); }
}

/* ---------- shared drawing ---------- */
function mark(state) {
  const m = el("span", "mark", GLYPH[state]);
  m.setAttribute("aria-hidden", "true");
  return m;
}
function drawCommand(text) {  // decoration: the command that would give the current screen
  if ($("command").textContent !== text) $("command").textContent = text;
}
function figure(id, value, unit) {
  const n = $(id);
  n.replaceChildren(document.createTextNode(value));
  if (value !== "–" && unit) n.append(el("small", "", unit));
}
function drawNow(shares, persons) {
  for (const k of STATES) figure(`f-${k}`, shares && isNum(shares[k]) ? String(Math.round(shares[k] * 100)) : "–", "%");
  figure("f-persons", isNum(persons) ? String(Math.round(persons)) : "–", tr("people"));
}
function drawBehaviours(w) {
  $("behaviours").replaceChildren(...BEHAVIOURS.map(k => {
    const d = el("div");
    d.append(el("dt", "", tr(k)), el("dd", "num", pct(behaviour(w, k))));
    return d;
  }));
}
function drawGroups(rows) {
  if (!rows.length) {
    $("groups").replaceChildren(el("p", "muted", view === "live" ? tr("liveGroups") : tr("noGroups")));
    return;
  }
  const table = el("table"), head = table.insertRow();
  for (const k of ["group", ...STATES, "participation"]) {
    const th = el("th", k, tr(k));
    th.scope = "col";
    head.append(th);
  }
  for (const g of rows) {
    const row = table.insertRow(), seen = STATES.some(k => g[k] > 0);
    row.append(el("td", "", g.group));
    for (const k of STATES) row.append(el("td", k, pct(seen ? g[k] : null)));
    row.append(el("td", "", pct(g.participation)));
  }
  $("groups").replaceChildren(table);
}
function drawSeats(states) {  // [[seat, state or "absent"]]
  $("seats").replaceChildren(...states.map(([id, s]) => {
    const known = STATES.includes(s), tile = el("div", `seat ${known ? s : "absent"}`), line = el("span");
    if (known) line.append(mark(s), " ");
    line.append(tr(known ? s : "absent"));
    tile.append(el("b", "num", id), line);
    return tile;
  }));
}
function seatState(r) {
  if (!r.present) return "absent";
  return STATES.reduce((a, b) => r[b] > r[a] ? b : a, "unknown");
}

/* Timeline. `upto` = time revealed so far, `span` = the whole axis. */
const chart = { rows: [], span: 1, left: 0, width: 1, playhead: null, key: "" };
function drawChart(rows, span, upto, events) {
  const box = $("chart"), W = box.clientWidth, H = box.clientHeight;
  if (!W || !H) return;
  const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
  const left = 3 * rem, bottom = 1.3 * rem, top = 4, w = W - left - 2, h = H - bottom - top;
  const shown = rows.filter(r => r.start <= upto);
  const x = s => left + s / span * w;
  const key = [W, H, span, shown.length, shown.length && shown[shown.length - 1].end, lang, view, lesson && lesson.id].join("|");
  Object.assign(chart, { rows: shown, span, left, width: w });
  if (key !== chart.key) {
    chart.key = key;
    const s = svg("svg", { role: "img", "aria-label": tr("timeline") });
    for (const v of [0, .5, 1]) {
      const y = top + h * (1 - v);
      s.append(svg("line", { x1: left, x2: left + w, y1: y, y2: y, stroke: v ? PALETTE.grid : PALETTE.line }),
        svg("text", { x: left - 6, y: y + (v === 1 ? .6 : v ? .3 : 0) * rem, "text-anchor": "end" }, `${v * 100}%`));
    }
    const step = [30, 60, 120, 300, 600, 900, 1800, 3600].find(q => span / q <= 9) || 7200;
    for (let q = 0; q <= span; q += step) {
      const tail = x(q) > left + w - 3 * rem;
      s.append(svg("text", { x: x(q), y: H - 3, "text-anchor": tail ? "end" : q ? "middle" : "start" },
        step < 60 ? clock(q) : `${q / 60}${q ? " " + tr("minutes") : ""}`));
    }
    for (const r of shown) {
      if (!measured(r)) continue;
      const raw = x(r.end) - x(r.start), gap = raw > 6 ? 1.5 : raw > 3 ? .5 : 0;
      let y = top + h;
      for (const k of STATES) {
        const full = (r[k] || 0) * h;
        if (full <= 0) continue;
        y -= full;
        s.append(svg("rect", {
          x: x(r.start), y, width: Math.max(raw - gap, .5), height: Math.max(full - (full > 4 ? 1.5 : 0), .5),
          fill: FILL[k],
        }));
      }
    }
    /* Lines cross both the black ground and bright bars, so each is light with a black edge. */
    for (const e of events) if (e.t <= span) {
      const p = { x1: x(e.t), x2: x(e.t), y1: 0, y2: top + h };
      s.append(svg("line", { ...p, stroke: PALETTE.ground, "stroke-width": 4 }),
        svg("line", { ...p, stroke: PALETTE.bright, "stroke-width": 1.5, "stroke-dasharray": "5 4" }));
    }
    chart.playhead = [[8, PALETTE.ground], [3, "#ffffff"]].map(([width, stroke]) =>
      svg("line", { y1: 0, y2: top + h, stroke, "stroke-width": width }));
    s.append(...chart.playhead);
    box.replaceChildren(s);
    $("events").replaceChildren(...events.filter(e => e.t < span).map((e, i, all) => {
      const next = i + 1 < all.length ? all[i + 1].t : span, n = el("span", "", e.label);
      n.style.left = `${e.t / span * 100}%`;
      n.style.width = `${Math.max(0, (next - e.t) / span * 100 - .3)}%`;
      n.dataset.t = e.t;
      n.title = e.label;
      return n;
    }));
  }
  for (const line of chart.playhead) for (const end of ["x1", "x2"]) line.setAttribute(end, x(Math.min(upto, span)));
  for (const n of $("events").children) n.classList.toggle("future", Number(n.dataset.t) > upto);
}
function chartTime(ev) {
  const r = $("chart").getBoundingClientRect();
  return Math.min(1, Math.max(0, (ev.clientX - r.left - chart.left) / chart.width)) * chart.span;
}
function hover(ev) {
  const time = chartTime(ev), r = chart.rows.find(q => q.start <= time && time < q.end), tip = $("tip");
  tip.hidden = !r;
  if (!r) return;
  const seen = measured(r);
  tip.textContent = [`${clock(r.start)}–${clock(r.end)}`, ...STATES.map(k => `${tr(k)}  ${pct(seen ? r[k] : null)}`)].join("\n");
  const card = tip.parentElement.getBoundingClientRect(), px = ev.clientX - card.left;
  tip.style.left = `${px + 14 + tip.offsetWidth > card.width ? px - 14 - tip.offsetWidth : px + 14}px`;
  tip.style.top = `${$("chart").offsetTop + 8}px`;
}
const windowNote = rows => rows.length ? tr("windowNote")(Math.round(rows[0].end - rows[0].start)) : "";

/* ---------- replay ---------- */
function drawReplay() {
  const has = !!lesson, end = has ? lesson.duration_s : 0, rows = has ? lesson.windows : [];
  $("play").disabled = $("scrub").disabled = !has || !rows.length;
  $("play").textContent = playing ? tr("pause") : has && end && t >= end ? tr("replayAgain") : tr("play");
  $("scrub").max = Math.max(end, 1);
  $("scrub").value = t;
  $("scrub").style.setProperty("--done", `${end ? t / end * 100 : 0}%`);
  drawCommand(`replay${has ? ` ${lesson.title}` : ""} /speed:${speed}`);
  $("scrub").setAttribute("aria-valuetext", clock(t));
  $("clock").textContent = `${clock(t)} / ${clock(end)}`;
  const w = has ? at(rows, t)[0] : null;
  drawNow(measured(w) ? w : null, w ? w.persons : null);
  drawBehaviours(w);
  drawGroups(has ? at(lesson.groups, t) : []);
  if (showSeats) drawSeats(has ? at(lesson.seats, t).map(r => [r.seat, seatState(r)]) : []);
  const events = has ? lesson.events : [], past = events.filter(e => e.t <= t);
  $("phase").textContent = past.length ? tr("phaseNow")(past[past.length - 1].label) : "";
  $("window-note").textContent = windowNote(rows);
  drawChart(rows, Math.max(end, 1), t, events);
}
function drawSummary() {
  const box = $("panel-summary");
  if (!lesson) { box.replaceChildren(); return; }
  const left = el("div", "report"), s = lesson.summary;
  const column = el("div", "column");
  column.append(aiBox);
  drawAi();
  left.tabIndex = 0;  // long summaries scroll inside this box
  if (s) {
    left.append(el("h3", "", s.headline), el("p", "body", s.body));
    /* The reliability warning comes last in the text, so it is repeated above the scrolling box. */
    const warning = /[^。\n]*信頼性[^。\n]*。/.exec(s.body || "");
    const head = el("div", "fixed-head");
    head.append(el("p", "origin", tr("fixedText")));
    if (warning) head.append(el("p", "warning", warning[0]));
    column.append(head);
  }
  else left.append(el("p", "muted", tr("noSummary")));
  const avg = el("table", "averages");
  avg.append(el("caption", "", tr("average")));
  for (const k of [...STATES, ...BEHAVIOURS]) {
    const row = avg.insertRow();
    row.append(el("td", "", tr(k)), el("td", "num", pct(average(lesson.windows, w => behaviour(w, k)))));
  }
  const det = el("details"), wrap = el("div", "table-wrap"), table = el("table");
  det.append(el("summary", "", tr("table")));
  const head = table.insertRow();
  for (const h of ["time", "persons", ...STATES, ...BEHAVIOURS]) head.append(el("th", "", tr(h)));
  for (const w of lesson.windows) {
    const row = table.insertRow();
    row.append(el("td", "num", `${clock(w.start)}–${clock(w.end)}`), el("td", "num", isNum(w.persons) ? w.persons.toFixed(1) : "–"));
    for (const k of [...STATES, ...BEHAVIOURS]) row.append(el("td", "num", pct(behaviour(w, k))));
  }
  wrap.append(table); det.append(wrap);
  column.append(left);
  box.replaceChildren(column, avg, det);
}
/* AI summary: made by the server in the background, for one lesson at a time. */
const aiBox = el("div", "ai");  // kept across redraws, so progress updates leave the rest of the panel alone
let ai = null, aiProblem = null, aiTimer = 0, aiSeq = 0, aiPosting = false;  // ai = null: server has no such API
function drawAi() {
  const made = lesson && lesson.ai_summary, button = $("ai-make"), status = $("ai-status");
  button.hidden = !ai || !lesson;
  button.textContent = tr(made ? "aiRemake" : "aiMake");
  const running = !!ai && ai.state === "running", here = !!lesson && !!ai && ai.lesson_id === lesson.id;
  button.disabled = !ai || running || aiPosting || !ai.available;
  let text = "", bad = false;
  if (!ai || !lesson) text = "";
  else if (running) text = `${tr(here ? "aiRunning" : "aiRunningOther")} ${clock(ai.elapsed_s)}`;
  else if (aiProblem && aiProblem.id === lesson.id) { text = `${tr(aiProblem.key)} ${aiProblem.detail}`.trim(); bad = true; }
  else if (!ai.available) text = tr("aiUnavailable");
  else if (ai.state === "error" && here) { text = `${tr("aiFailed")} ${ai.error || ""}`.trim(); bad = true; }
  status.textContent = text;
  status.classList.toggle("warning", bad);
  aiBox.hidden = !made;
  if (!made) return aiBox.replaceChildren();
  const origin = made.source === "ai" ? [tr("aiBy"), made.model].filter(Boolean).join(" · ") : tr("aiFallback");
  const words = el("p", "short", made.text);
  words.lang = "ja";
  aiBox.replaceChildren(el("p", "origin", origin), words);
}
async function checkAi() {
  clearTimeout(aiTimer);
  const seq = ++aiSeq;
  let again = !!ai && ai.state === "running";  // keep asking through a lost connection
  try {
    const was = ai, now = await api("/api/ai");
    if (seq !== aiSeq) return;
    ai = now;
    again = ai.state === "running";
    const mine = lesson && ai.lesson_id === lesson.id;
    if (ai.state === "done" && mine && (!lesson.ai_summary || was && was.state === "running")) await refreshAi(ai.lesson_id);
  } catch (e) {
    if (seq !== aiSeq) return;
    if (e.status === 404) { ai = null; again = false; }
  }
  if (seq !== aiSeq) return;
  drawAi();
  if (again) aiTimer = setTimeout(checkAi, 1500);
}
async function refreshAi(id) {  // takes only the new text: position, panel and playback stay as they are
  const l = await api(`/api/lessons/${encodeURIComponent(id)}`);
  if (lesson && lesson.id === id) lesson.ai_summary = l.ai_summary || null;
}
async function makeAi() {
  if (!lesson) return;
  const id = lesson.id;
  clearTimeout(aiTimer); aiSeq++;
  aiProblem = null; aiPosting = true;
  drawAi();
  try {
    ai = await api(`/api/lessons/${encodeURIComponent(id)}/ai-summary`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
  } catch (e) {
    aiProblem = { id, key: e.status === 409 ? "aiBusy" : e.answered ? "aiFailed" : "offline", detail: e.answered && e.status !== 409 ? e.message : "" };
  }
  aiPosting = false;
  drawAi();
  aiTimer = setTimeout(checkAi, 1000);
}
function seek(v) {
  if (!lesson) return;
  t = Math.min(lesson.duration_s, Math.max(0, v));
  if (t >= lesson.duration_s) { playing = false; panel = "summary"; drawPanel(); }
  drawReplay();
}
function setPlaying(on) {
  if (!lesson || !lesson.windows.length) return;
  if (on && t >= lesson.duration_s) t = 0;
  if (on && panel === "summary") { panel = "details"; drawPanel(); }
  playing = on;
  lastFrame = 0;
  drawReplay();
  if (on) requestAnimationFrame(tick);
}
function tick(now) {
  if (!playing) return;
  if (lastFrame) seek(t + Math.min(now - lastFrame, 250) / 1000 * speed);
  lastFrame = now;
  if (playing) requestAnimationFrame(tick);
}
function drawLessonList() {
  const box = $("lesson");
  box.disabled = !lessons || !lessons.length;
  if (box.disabled) { box.replaceChildren(el("option", "", lessons ? tr("noLessons") : "…")); return; }
  box.replaceChildren(...lessons.map(l => {
    const o = el("option", "", [l.date, l.title, clock(l.duration_s)].filter(Boolean).join("  "));
    o.value = l.id;
    return o;
  }));
  if (lesson) box.value = lesson.id;
}
async function loadLesson(id) {
  const token = ++loadToken;
  playing = false;
  try {
    const l = await api(`/api/lessons/${encodeURIComponent(id)}`);
    if (token !== loadToken) return;
    for (const k of ["windows", "groups", "seats", "events"]) l[k] = l[k] || [];
    lesson = l; t = 0; replayError = ""; panel = "details";
  } catch (e) {
    if (token !== loadToken) return;
    lesson = null; t = 0;
    replayError = e.answered ? `loadFailed|${e.message}` : "offline";
  }
  draw();
  $("lesson").value = id;
  checkAi();
}
async function loadLessons(openId) {
  try {
    lessons = (await api("/api/lessons")).lessons;
    replayError = "";
    drawLessonList();
    const id = openId || lesson && lesson.id || lessons.length && lessons[0].id;
    if (id && !(lesson && lesson.id === id)) return loadLesson(id);
  } catch (e) {
    replayError = e.answered ? `loadFailed|${e.message}` : "offline";
    if (!e.answered) setTimeout(() => { if (!lessons) loadLessons(openId); }, 2000);
  }
  draw();
}

/* ---------- live ---------- */
function drawLive() {
  const s = offline ? "offline" : !live ? "connecting" : live.state === "idle" && !live.configured ? "unconfigured" : live.state;
  const active = ["starting", "running", "finishing"].includes(s);
  $("live-state").dataset.state = s;
  drawCommand(`live${{ starting: " /start", running: " /start", finishing: " /stop", error: " /start", offline: " /reconnect" }[s] || ""}`);
  if ($("live-state").textContent !== tr(`s_${s}`)) $("live-state").textContent = tr(`s_${s}`);
  const done = live && live.lesson_id && (s === "idle" || s === "error");
  $("live-detail").textContent = s === "running" ? live.source_label || "" : s === "error" ? live.error || tr("d_error")
    : s === "idle" && done ? tr("d_done") : tr(`d_${s}`) || "";
  $("elapsed").textContent = live && isNum(live.elapsed_s) && (active || done || s === "offline") ? clock(live.elapsed_s) : "";
  $("open-lesson").hidden = !done;
  $("start").hidden = s === "running" || s === "finishing" || s === "starting";
  $("stop").hidden = !$("start").hidden;
  $("start").disabled = busy || !live || !live.configured || offline;
  $("stop").disabled = busy || s === "finishing";
  document.body.classList.toggle("is-running", !!live && live.state === "running" && !offline);

  const rows = live && live.windows || [], last = rows[rows.length - 1];
  drawNow(live && live.persons !== 0 ? live.shares : null, live ? live.persons : null);
  $("now").classList.toggle("stale", offline);
  drawBehaviours(last);
  drawGroups([]);
  if (showSeats) drawSeats(Object.entries(live && live.seats || {}).sort(([a], [b]) => a.localeCompare(b, "en", { numeric: true })));
  $("phase").textContent = "";
  $("window-note").textContent = windowNote(rows);
  const upto = Math.max(live && live.elapsed_s || 0, last ? last.end : 0);
  drawChart(rows, Math.max(300, Math.ceil(upto / 300) * 300), upto, []);
}
function setLive(l) { live = l; offline = false; }
async function poll() {
  clearTimeout(pollTimer);
  const seq = ++pollSeq;
  try {
    const l = await api("/api/live");
    if (seq !== pollSeq) return;  // a newer poll or a start/stop answered meanwhile
    setLive(l);
  } catch {
    if (seq !== pollSeq) return;
    offline = true;
  }
  if (view !== "live") return;
  draw();
  pollTimer = setTimeout(poll, 1000);
}
async function command(name) {
  busy = true; liveError = "";
  clearTimeout(pollTimer); pollSeq++;
  draw();
  try {
    setLive(await api(`/api/live/${name}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }));
  } catch (e) {
    if (e.answered) liveError = e.message; else offline = true;
  }
  busy = false;
  draw();
  if (view === "live") pollTimer = setTimeout(poll, 500);
}

/* ---------- page ---------- */
function drawPanel() {
  const summary = view === "replay" && panel === "summary";
  $("p-details").hidden = $("p-summary").hidden = view === "live";
  $("p-details").setAttribute("aria-pressed", !summary);
  $("p-summary").setAttribute("aria-pressed", summary);
  $("panel-details").hidden = summary;
  $("panel-summary-wrap").hidden = !summary;
  if (summary) drawSummary();
}
function draw() {
  $("bar-replay").hidden = $("run-replay").hidden = view !== "replay";
  $("bar-live").hidden = $("run-live").hidden = view !== "live";
  $("tab-replay").setAttribute("aria-pressed", view === "replay");
  $("tab-live").setAttribute("aria-pressed", view === "live");
  $("seats-card").hidden = !showSeats;
  for (const b of $("speeds").children) b.setAttribute("aria-pressed", Number(b.dataset.speed) === speed);
  let msg = "";
  if (view === "replay" && replayError) {
    const [k, detail] = replayError.split(/\|(.*)/s);
    msg = tr(k) + (detail ? ` ${detail}` : "");
  } else if (view === "live") msg = offline ? tr("offline") : liveError ? `${tr("actionFailed")} ${liveError}` : "";
  $("notice").hidden = !msg;
  if ($("notice").textContent !== msg) $("notice").textContent = msg;
  drawPanel();
  if (view === "replay") { $("now").classList.remove("stale"); drawReplay(); } else drawLive();
}
function setLang(l) {
  lang = l;
  store.set("gui.lang", l);
  document.documentElement.lang = l;
  document.title = tr("title");
  for (const n of document.querySelectorAll("[data-i18n]")) n.textContent = tr(n.dataset.i18n);
  for (const n of document.querySelectorAll("[data-i18n-label]")) n.setAttribute("aria-label", tr(n.dataset.i18nLabel));
  $("lang").textContent = l === "ja" ? "English" : "日本語";
  drawLessonList();
  draw();
}
function setView(v) {
  view = v;
  playing = false;
  $("tip").hidden = true;
  clearTimeout(pollTimer); pollSeq++;
  draw();
  if (v === "live") poll();
  else loadLessons();
}
function fullscreen() {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen().catch(() => {});
}

$("tab-replay").onclick = () => setView("replay");
$("tab-live").onclick = () => setView("live");
$("lang").onclick = () => setLang(lang === "ja" ? "en" : "ja");
$("full").onclick = fullscreen;
$("seats-toggle").checked = false;  // browsers restore checkboxes on reload; seats always start hidden
$("seats-toggle").onchange = e => { showSeats = e.target.checked; draw(); if (showSeats) $("seats-card").scrollIntoView({ block: "nearest" }); };
$("lesson").onchange = e => { e.target.blur(); loadLesson(e.target.value); };
$("play").onclick = () => setPlaying(!playing);
$("scrub").oninput = e => seek(Number(e.target.value));
$("speeds").onclick = e => { if (e.target.dataset.speed) { speed = Number(e.target.dataset.speed); draw(); } };
$("p-details").onclick = () => { panel = "details"; draw(); };
$("p-summary").onclick = () => { panel = "summary"; draw(); checkAi(); };
$("ai-make").onclick = makeAi;
$("start").onclick = () => command("start");
$("stop").onclick = () => command("stop");
$("open-lesson").onclick = () => {
  const id = live.lesson_id;
  view = "replay"; clearTimeout(pollTimer); pollSeq++;
  loadLessons(id);
};
$("chart").onclick = e => { if (view === "replay") seek(chartTime(e)); };
$("chart").onpointermove = hover;
$("chart").onpointerleave = () => { $("tip").hidden = true; };

/* In Replay, space always means play/pause, even right after a button was clicked (Enter still
   presses buttons); its keyup is swallowed too so the focused button does not fire. */
const typing = e => e.target.closest && e.target.closest("select, summary");
document.addEventListener("keydown", e => {
  if (e.ctrlKey || e.altKey || e.metaKey || typing(e)) return;
  if (e.key === "f" || e.key === "F") { if (!e.repeat) fullscreen(); return; }
  if (view !== "replay") return;
  if (e.key === " ") { e.preventDefault(); if (!e.repeat) setPlaying(!playing); }
  else if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
    e.preventDefault();
    const w = lesson && lesson.windows[0], step = w ? w.end - w.start : 10;
    seek(t + (e.key === "ArrowRight" ? step : -step));
  }
});
document.addEventListener("keyup", e => { if (e.key === " " && view === "replay" && !typing(e)) e.preventDefault(); });
new ResizeObserver(() => draw()).observe($("chart"));

setLang(lang);
loadLessons();
