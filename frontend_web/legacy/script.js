const STORAGE_KEY = "tipi_j_system_v1";

// color は style.css の .trait-E 〜 .trait-O と同じ色（説明カードと結果画面で揃える）
const TRAITS = [
  { key: "E", label: "外向性", reverse: false, color: "#c2410c" },
  { key: "A", label: "協調性", reverse: true, color: "#237a35" },
  { key: "C", label: "勤勉性", reverse: false, color: "#1971c2" },
  { key: "N", label: "神経症傾向", reverse: true, color: "#c2255c" },
  { key: "O", label: "開放性", reverse: false, color: "#7048e8" },
];

const GROUP_SIZE_MIN = 2;
const GROUP_SIZE_MAX = 10;

// TIPI-J 10項目（偶数番目は逆転項目）
const TIPI_QUESTIONS = [
  { id: 1, text: "活発で、外向的だと思う", trait: "E", reverse: false },
  { id: 2, text: "他人に不満を持ちやすく、もめごとを起こしやすいと思う", trait: "A", reverse: true },
  { id: 3, text: "しっかりしていて、頼りになると思う", trait: "C", reverse: false },
  { id: 4, text: "心配性で、うろたえやすいと思う", trait: "N", reverse: false },
  { id: 5, text: "新しい物事が好きで、変わった考えを持つと思う", trait: "O", reverse: false },
  { id: 6, text: "ひかえめで、おとなしいと思う", trait: "E", reverse: true },
  { id: 7, text: "思いやりがあり、温かみがあると思う", trait: "A", reverse: false },
  { id: 8, text: "だらしなく、不注意だと思う", trait: "C", reverse: true },
  { id: 9, text: "落ち着いていて、感情が安定していると思う", trait: "N", reverse: true },
  { id: 10, text: "発想力に乏しく、興味関心が狭いと思う", trait: "O", reverse: true },
];

const SCALE_LABELS = [
  "全くそう思わない",
  "かなりそう思わない",
  "あまりそう思わない",
  "どちらともいえない",
  "少しそう思う",
  "かなりそう思う",
  "強くそう思う",
];

const SAMPLE_NAMES = [
  "佐藤 陽向", "鈴木 結衣", "高橋 蓮", "田中 芽依", "伊藤 湊",
  "渡辺 葵", "山本 朔", "中村 凛", "小林 悠真", "加藤 陽菜",
  "吉田 颯太", "山田 澪", "佐々木 陸", "山口 心春", "松本 朝陽",
  "井上 莉子", "木村 律", "林 栞", "斎藤 晴", "清水 杏",
  "山崎 瑛太", "森 紬", "池田 碧", "橋本 結菜", "阿部 樹",
  "石川 彩花", "山下 昊", "中島 美咲", "前田 蒼", "藤田 優奈",
  "後藤 暖", "岡田 詩", "長谷川 奏太", "村上 琴音", "近藤 煌",
  "坂本 穂乃香", "遠藤 壮真", "青木 乃愛", "藤井 蒼空", "西村 千尋",
];

function createDefaultState() {
  const students = [];
  for (let i = 0; i < 40; i++) {
    const id = String(251001 + i);
    const isSeedRegistered = i < 16;
    students.push({
      id,
      name: SAMPLE_NAMES[i] || `生徒 ${id}`,
      registered: isSeedRegistered,
      scores: isSeedRegistered
        ? {
            E: Number((2.5 + ((i * 1.3) % 4.5)).toFixed(1)),
            A: Number((3.0 + ((i * 1.7) % 4.0)).toFixed(1)),
            C: Number((2.5 + ((i * 1.1) % 4.5)).toFixed(1)),
            N: Number((2.0 + ((i * 1.9) % 4.5)).toFixed(1)),
            O: Number((3.0 + ((i * 1.5) % 4.0)).toFixed(1)),
          }
        : null,
    });
  }

  return {
    groupSize: 5,
    students,
    history: [
      {
        id: "hist-init-1",
        createdAt: "2026/12/01 14:30",
        groupSize: 5,
        memberCount: 15,
        groups: [
          {
            name: "第1グループ",
            members: [
              { id: "251001", name: "佐藤 陽向", scores: { E: 2.5, A: 3.0, C: 2.5, N: 2.0, O: 3.0 } },
              { id: "251002", name: "鈴木 結衣", scores: { E: 3.8, A: 4.7, C: 3.6, N: 3.9, O: 4.5 } },
              { id: "251003", name: "高橋 蓮", scores: { E: 5.1, A: 6.4, C: 4.7, N: 5.8, O: 6.0 } },
              { id: "251004", name: "田中 芽依", scores: { E: 6.4, A: 3.1, C: 5.8, N: 3.2, O: 3.5 } },
              { id: "251005", name: "伊藤 湊", scores: { E: 3.2, A: 4.8, C: 6.9, N: 5.1, O: 5.0 } },
            ],
          },
          {
            name: "第2グループ",
            members: [
              { id: "251006", name: "渡辺 葵", scores: { E: 4.5, A: 6.5, C: 3.5, N: 2.5, O: 6.5 } },
              { id: "251007", name: "山本 朔", scores: { E: 5.8, A: 3.2, C: 4.6, N: 4.4, O: 4.0 } },
              { id: "251008", name: "中村 凛", scores: { E: 2.6, A: 4.9, C: 5.7, N: 6.3, O: 5.5 } },
              { id: "251009", name: "小林 悠真", scores: { E: 3.9, A: 6.6, C: 6.8, N: 3.7, O: 3.0 } },
              { id: "251010", name: "加藤 陽菜", scores: { E: 5.2, A: 3.3, C: 3.4, N: 5.6, O: 4.5 } },
            ],
          },
          {
            name: "第3グループ",
            members: [
              { id: "251011", name: "吉田 颯太", scores: { E: 6.5, A: 5.0, C: 4.5, N: 3.0, O: 6.0 } },
              { id: "251012", name: "山田 澪", scores: { E: 3.3, A: 6.7, C: 5.6, N: 4.9, O: 3.5 } },
              { id: "251013", name: "佐々木 陸", scores: { E: 4.6, A: 3.4, C: 6.7, N: 2.3, O: 5.0 } },
              { id: "251014", name: "山口 心春", scores: { E: 5.9, A: 5.1, C: 3.3, N: 4.2, O: 6.5 } },
              { id: "251015", name: "松本 朝陽", scores: { E: 2.7, A: 6.8, C: 4.4, N: 6.1, O: 4.0 } },
            ],
          },
        ],
      },
    ],
  };
}

let state = loadState();
let currentFilter = "all";
let currentSearch = "";
let diagIndex = 0;
let diagAnswers = Array(10).fill(null);
let latestCalculatedScores = null;

function loadState() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return createDefaultState();
    const parsed = JSON.parse(raw);
    return { ...createDefaultState(), ...parsed };
  } catch {
    return createDefaultState();
  }
}

function saveState() {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
}

function showToast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 2400);
}

// ナビゲーション切り替え
function navigateTo(pageName) {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.page === pageName);
  });
  document.querySelectorAll(".page").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `page-${pageName}`);
  });
  if (pageName === "home") renderHome();
  if (pageName === "students") renderStudents();
  if (pageName === "diagnosis") renderDiagnosisTargetSelect();
  if (pageName === "history") renderHistory();
}

// ホーム描画
function renderHome() {
  const registeredStudents = state.students.filter((s) => s.registered && s.scores);
  document.getElementById("registeredCount").textContent = registeredStudents.length;
  document.getElementById("totalStudentHint").textContent = `全${state.students.length}名中（未登録${state.students.length - registeredStudents.length}名）`;

  const sizeInput = document.getElementById("groupSizeInput");
  if (document.activeElement !== sizeInput) sizeInput.value = state.groupSize;
  updateGroupSizeHint(registeredStudents.length);
}

// 入力値を 2〜10 の整数として読む（不正なら null）
function parseGroupSize(raw) {
  const n = Number(raw);
  if (!Number.isInteger(n) || n < GROUP_SIZE_MIN || n > GROUP_SIZE_MAX) return null;
  return n;
}

function updateGroupSizeHint(registeredCount) {
  const hint = document.getElementById("groupSizeHint");
  const size = parseGroupSize(document.getElementById("groupSizeInput").value);
  if (size === null) {
    hint.textContent = `${GROUP_SIZE_MIN}〜${GROUP_SIZE_MAX}人の整数で入力してください`;
    hint.classList.add("invalid");
    return;
  }
  hint.classList.remove("invalid");
  hint.textContent = registeredCount > 0
    ? `登録済み${registeredCount}名 → 約${Math.ceil(registeredCount / size)}グループ`
    : `${GROUP_SIZE_MIN}〜${GROUP_SIZE_MAX}人で入力`;
}

function registeredCountNow() {
  return state.students.filter((s) => s.registered && s.scores).length;
}

// グループ分け（5因子平均を均等化するグリーディ割り当て）
function buildBalancedGroups(members, groupSize) {
  const shuffled = [...members].sort(() => Math.random() - 0.5);
  const groupCount = Math.max(1, Math.ceil(shuffled.length / groupSize));
  const groups = Array.from({ length: groupCount }, (_, idx) => ({
    name: `第${idx + 1}グループ`,
    members: [],
    sums: { E: 0, A: 0, C: 0, N: 0, O: 0 },
  }));

  shuffled.forEach((person) => {
    const candidates = groups.filter((g) => g.members.length < groupSize);
    const pool = candidates.length > 0 ? candidates : groups;
    pool.sort((a, b) => a.members.length - b.members.length);

    let bestGroup = pool[0];
    let bestScore = Infinity;

    for (const g of pool) {
      const nextCount = g.members.length + 1;
      let varianceCost = 0;
      for (const t of TRAITS) {
        const avg = (g.sums[t.key] + (person.scores[t.key] ?? 4)) / nextCount;
        varianceCost += Math.pow(avg - 4.0, 2);
      }
      const sizePenalty = g.members.length * 0.25;
      if (varianceCost + sizePenalty < bestScore) {
        bestScore = varianceCost + sizePenalty;
        bestGroup = g;
      }
    }

    bestGroup.members.push(person);
    for (const t of TRAITS) {
      bestGroup.sums[t.key] += person.scores[t.key] ?? 4;
    }
  });

  return groups.map(({ name, members: m }) => ({ name, members: m }));
}

function renderGroupsGrid(containerEl, groups) {
  containerEl.innerHTML = groups
    .map(
      (g) => `
      <div class="group-box">
        <div class="group-box-head">
          <span class="group-name">${g.name}</span>
          <span>${g.members.length}人</span>
        </div>
        ${g.members
          .map(
            (m) => `
          <div class="group-member-item">
            <span>${m.name}</span>
            <span>${m.id}</span>
          </div>`
          )
          .join("")}
      </div>`
    )
    .join("");
}

function handleStartGrouping() {
  const pool = state.students.filter((s) => s.registered && s.scores);
  if (pool.length < 2) {
    showToast("グループ分けにはTIPI-J登録済みの生徒が2名以上必要です");
    return;
  }
  const size = parseGroupSize(document.getElementById("groupSizeInput").value);
  if (size === null) {
    showToast(`グループ人数は${GROUP_SIZE_MIN}〜${GROUP_SIZE_MAX}人の整数で入力してください`);
    document.getElementById("groupSizeInput").focus();
    return;
  }
  state.groupSize = size;

  const groups = buildBalancedGroups(pool, state.groupSize);
  const now = new Date();
  const formatted = `${now.getFullYear()}/${String(now.getMonth() + 1).padStart(2, "0")}/${String(
    now.getDate()
  ).padStart(2, "0")} ${String(now.getHours()).padStart(2, "0")}:${String(now.getMinutes()).padStart(2, "0")}`;

  const record = {
    id: `hist-${Date.now()}`,
    createdAt: formatted,
    groupSize: state.groupSize,
    memberCount: pool.length,
    groups,
  };

  state.history.unshift(record);
  saveState();

  const panel = document.getElementById("latestResultArea");
  panel.classList.remove("hidden");
  document.getElementById("latestResultMeta").textContent = `${formatted} ｜ 対象 ${pool.length}名 ｜ ${state.groupSize}人制（全${groups.length}班）`;
  renderGroupsGrid(document.getElementById("latestGroupsGrid"), groups);
  showToast("バランスの良いグループを作成し、履歴に保存しました");
}

// 生徒管理描画
function renderStudents() {
  const allCount = state.students.length;
  const regCount = state.students.filter((s) => s.registered).length;
  const unregCount = allCount - regCount;

  document.getElementById("countAll").textContent = allCount;
  document.getElementById("countReg").textContent = regCount;
  document.getElementById("countUnreg").textContent = unregCount;

  const filtered = state.students.filter((s) => {
    if (currentFilter === "registered" && !s.registered) return false;
    if (currentFilter === "unregistered" && s.registered) return false;
    if (currentSearch.trim()) {
      const q = currentSearch.trim().toLowerCase();
      return s.id.toLowerCase().includes(q) || s.name.toLowerCase().includes(q);
    }
    return true;
  });

  const tbody = document.getElementById("studentTableBody");
  tbody.innerHTML = filtered
    .map((s) => {
      const mark = s.registered
        ? `<span class="status-mark yes">〇</span>`
        : `<span class="status-mark no">ー</span>`;

      return `
        <tr>
          <td><strong>${s.id}</strong></td>
          <td>${s.name}</td>
          <td class="col-status">${mark}</td>
          <td>
            <div class="action-btns">
              <button type="button" class="btn-edit" data-action="edit" data-id="${s.id}">編集</button>
              <button type="button" class="btn-delete" data-action="delete" data-id="${s.id}">削除</button>
            </div>
          </td>
        </tr>`;
    })
    .join("");
}

function openStudentModal(mode, studentId = null) {
  const modal = document.getElementById("studentModal");
  const title = document.getElementById("studentModalTitle");
  const origInput = document.getElementById("editingOriginalId");
  const idInput = document.getElementById("formStudentId");
  const nameInput = document.getElementById("formStudentName");
  const regSelect = document.getElementById("formRegStatus");

  if (mode === "edit" && studentId) {
    const target = state.students.find((s) => s.id === studentId);
    if (!target) return;
    title.textContent = "生徒情報の編集";
    origInput.value = target.id;
    idInput.value = target.id;
    nameInput.value = target.name;
    regSelect.value = target.registered ? "registered" : "unregistered";
    const sc = target.scores || { E: 4.0, A: 4.0, C: 4.0, N: 4.0, O: 4.0 };
    document.getElementById("scoreE").value = sc.E;
    document.getElementById("scoreA").value = sc.A;
    document.getElementById("scoreC").value = sc.C;
    document.getElementById("scoreN").value = sc.N;
    document.getElementById("scoreO").value = sc.O;
  } else {
    title.textContent = "生徒を追加";
    origInput.value = "";
    const existingNums = state.students.map((s) => Number(s.id)).filter((n) => !Number.isNaN(n));
    const nextId = existingNums.length ? String(Math.max(...existingNums) + 1) : "251041";
    idInput.value = nextId;
    nameInput.value = "";
    regSelect.value = "unregistered";
    document.getElementById("scoreE").value = 4.0;
    document.getElementById("scoreA").value = 4.0;
    document.getElementById("scoreC").value = 4.0;
    document.getElementById("scoreN").value = 4.0;
    document.getElementById("scoreO").value = 4.0;
  }

  toggleScoreInputsVisibility();
  modal.classList.remove("hidden");
}

function toggleScoreInputsVisibility() {
  const isReg = document.getElementById("formRegStatus").value === "registered";
  document.getElementById("scoreInputsWrap").classList.toggle("hidden", !isReg);
}

// TIPI-J診断
function startDiagnosisFlow() {
  diagIndex = 0;
  diagAnswers = Array(10).fill(null);
  document.getElementById("diagIntroView").classList.add("hidden");
  document.getElementById("diagResultView").classList.add("hidden");
  document.getElementById("diagQuestionView").classList.remove("hidden");
  renderCurrentQuestion();
}

function renderCurrentQuestion() {
  const q = TIPI_QUESTIONS[diagIndex];
  const pct = Math.round(((diagIndex + 1) / TIPI_QUESTIONS.length) * 100);
  document.getElementById("questionCounter").textContent = `質問 ${diagIndex + 1} / ${TIPI_QUESTIONS.length}`;
  document.getElementById("questionPercent").textContent = `${pct}%`;
  document.getElementById("questionProgressBar").style.width = `${pct}%`;
  document.getElementById("questionText").textContent = q.text;
  document.getElementById("prevQuestionBtn").disabled = diagIndex === 0;

  const scaleContainer = document.getElementById("scaleOptions");
  scaleContainer.innerHTML = SCALE_LABELS.map((lbl, idx) => {
    const val = idx + 1;
    return `
      <button type="button" class="scale-btn" data-val="${val}">
        <span class="scale-num">${val}</span>
        <span class="scale-lbl">${lbl}</span>
      </button>`;
  }).join("");

  scaleContainer.querySelectorAll(".scale-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      diagAnswers[diagIndex] = Number(btn.dataset.val);
      if (diagIndex < TIPI_QUESTIONS.length - 1) {
        diagIndex++;
        renderCurrentQuestion();
      } else {
        finishDiagnosis();
      }
    });
  });
}

function finishDiagnosis() {
  const scores = {};
  for (const t of TRAITS) {
    const matched = TIPI_QUESTIONS.filter((q) => q.trait === t.key);
    const converted = matched.map((q) => {
      const raw = diagAnswers[q.id - 1] ?? 4;
      return q.reverse ? 8 - raw : raw;
    });
    const avg = converted.reduce((acc, v) => acc + v, 0) / converted.length;
    scores[t.key] = Number(avg.toFixed(1));
  }

  latestCalculatedScores = scores;
  document.getElementById("diagQuestionView").classList.add("hidden");
  document.getElementById("diagResultView").classList.remove("hidden");

  renderRadarChart(document.getElementById("radarChartContainer"), scores);
  document.getElementById("scoresBreakdown").innerHTML = TRAITS.map(
    (t) => `
      <div class="score-bar-row trait-${t.key}">
        <span class="score-label">${t.label}</span>
        <div class="score-track">
          <div class="score-fill" style="width:${(scores[t.key] / 7) * 100}%"></div>
        </div>
        <span class="score-value">${scores[t.key].toFixed(1)}</span>
      </div>`
  ).join("");

  renderDiagnosisTargetSelect();
}

function renderRadarChart(container, scores) {
  const cx = 120;
  const cy = 120;
  const maxR = 82;
  const points = TRAITS.map((t, i) => {
    const angle = -Math.PI / 2 + (i * 2 * Math.PI) / TRAITS.length;
    const ratio = (scores[t.key] || 1) / 7;
    const x = cx + maxR * ratio * Math.cos(angle);
    const y = cy + maxR * ratio * Math.sin(angle);
    const lx = cx + (maxR + 22) * Math.cos(angle);
    const ly = cy + (maxR + 18) * Math.sin(angle);
    return { x, y, lx, ly, label: t.label, color: t.color };
  });

  const poly = points.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
  const ring = TRAITS.map((_, i) => {
    const angle = -Math.PI / 2 + (i * 2 * Math.PI) / TRAITS.length;
    return `${(cx + maxR * Math.cos(angle)).toFixed(1)},${(cy + maxR * Math.sin(angle)).toFixed(1)}`;
  }).join(" ");

  container.innerHTML = `
    <svg width="240" height="240" viewBox="0 0 240 240">
      <polygon points="${ring}" fill="#ffffff" stroke="#d5dcf5" stroke-width="1.5" />
      <polygon points="${poly}" fill="rgba(123, 132, 255, 0.28)" stroke="#6872ff" stroke-width="2.5" />
      ${points
        .map(
          (p) => `
          <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="5" fill="${p.color}" stroke="#ffffff" stroke-width="1.5" />
          <text x="${p.lx.toFixed(1)}" y="${p.ly.toFixed(1)}" text-anchor="middle" dominant-baseline="middle" font-size="11" font-weight="800" fill="${p.color}">${p.label}</text>`
        )
        .join("")}
    </svg>`;
}

function renderDiagnosisTargetSelect() {
  const select = document.getElementById("targetStudentSelect");
  select.innerHTML = state.students
    .map((s) => `<option value="${s.id}">${s.id} - ${s.name} (${s.registered ? "〇 登録済" : "ー 未登録"})</option>`)
    .join("");

  const existingNums = state.students.map((s) => Number(s.id)).filter((n) => !Number.isNaN(n));
  document.getElementById("diagNewStudentId").value = existingNums.length
    ? String(Math.max(...existingNums) + 1)
    : "251041";
}

// 履歴描画＆詳細モーダル
function renderHistory() {
  const listEl = document.getElementById("historyList");
  if (!state.history.length) {
    listEl.innerHTML = `<div class="diag-card"><p class="section-desc">まだグループ分け履歴はありません。ホーム画面からグループ分けを実行してください。</p></div>`;
    return;
  }

  listEl.innerHTML = state.history
    .map(
      (item) => `
      <div class="history-card" data-history-id="${item.id}">
        <div>
          <div class="history-dt">${item.createdAt}</div>
          <div class="history-meta">${item.groupSize}人グループ ｜ 参加 ${item.memberCount}名 ｜ 全${item.groups.length}グループ</div>
        </div>
        <div class="history-arrow">詳細を見る →</div>
      </div>`
    )
    .join("");

  listEl.querySelectorAll(".history-card").forEach((card) => {
    card.addEventListener("click", () => openHistoryDetail(card.dataset.historyId));
  });
}

function openHistoryDetail(historyId) {
  const rec = state.history.find((h) => h.id === historyId);
  if (!rec) return;

  document.getElementById("historyDetailTitle").textContent = `${rec.createdAt} のグループ分け`;
  document.getElementById("historyDetailMeta").textContent = `${rec.groupSize}人制 ／ 合計 ${rec.memberCount}名 ／ ${rec.groups.length}グループ`;

  const bodyEl = document.getElementById("historyDetailBody");
  bodyEl.innerHTML = `
    <div class="groups-grid">
      ${rec.groups
        .map((g) => {
          const avgMap = {};
          for (const t of TRAITS) {
            const sum = g.members.reduce((acc, m) => acc + (m.scores?.[t.key] ?? 4), 0);
            avgMap[t.key] = (sum / Math.max(1, g.members.length)).toFixed(1);
          }
          return `
            <div class="group-box">
              <div class="group-box-head">
                <span class="group-name">${g.name}</span>
                <span>${g.members.length}人</span>
              </div>
              <div style="font-size:11px;color:#5d6487;margin-bottom:8px;">
                平均: E ${avgMap.E} / A ${avgMap.A} / C ${avgMap.C} / N ${avgMap.N} / O ${avgMap.O}
              </div>
              ${g.members
                .map(
                  (m) => `
                  <div class="group-member-item">
                    <span>${m.name}</span>
                    <span>${m.id}</span>
                  </div>`
                )
                .join("")}
            </div>`;
        })
        .join("")}
    </div>`;

  document.getElementById("historyDetailModal").classList.remove("hidden");
}

// イベント登録
function bindEvents() {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => navigateTo(btn.dataset.page));
  });

  document.getElementById("logoutBtn").addEventListener("click", () => {
    showToast("ログアウトしました");
  });

  const sizeInput = document.getElementById("groupSizeInput");
  sizeInput.addEventListener("input", () => {
    const size = parseGroupSize(sizeInput.value);
    if (size !== null) {
      state.groupSize = size;
      saveState();
    }
    updateGroupSizeHint(registeredCountNow());
  });
  sizeInput.addEventListener("blur", () => {
    // 不正な値のまま離れたら、最後の正しい値に戻す
    if (parseGroupSize(sizeInput.value) === null) sizeInput.value = state.groupSize;
    updateGroupSizeHint(registeredCountNow());
  });

  document.getElementById("startGroupingBtn").addEventListener("click", handleStartGrouping);
  document.getElementById("goHistoryFromResultBtn").addEventListener("click", () => navigateTo("history"));

  // 生徒管理フィルタ＆検索
  document.querySelectorAll(".filter-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      document.querySelectorAll(".filter-pill").forEach((p) => p.classList.remove("active"));
      pill.classList.add("active");
      currentFilter = pill.dataset.filter;
      renderStudents();
    });
  });

  document.getElementById("studentSearchInput").addEventListener("input", (e) => {
    currentSearch = e.target.value;
    renderStudents();
  });

  document.getElementById("openAddStudentBtn").addEventListener("click", () => openStudentModal("add"));
  document.getElementById("formRegStatus").addEventListener("change", toggleScoreInputsVisibility);

  document.getElementById("studentTableBody").addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const { action, id } = btn.dataset;
    if (action === "edit") {
      openStudentModal("edit", id);
    } else if (action === "delete") {
      const target = state.students.find((s) => s.id === id);
      if (target && confirm(`${target.id} ${target.name} を削除しますか？`)) {
        state.students = state.students.filter((s) => s.id !== id);
        saveState();
        renderStudents();
        renderHome();
        showToast("生徒を削除しました");
      }
    }
  });

  document.getElementById("studentForm").addEventListener("submit", (e) => {
    e.preventDefault();
    const origId = document.getElementById("editingOriginalId").value;
    const newId = document.getElementById("formStudentId").value.trim();
    const name = document.getElementById("formStudentName").value.trim();
    const registered = document.getElementById("formRegStatus").value === "registered";

    if (!newId || !name) return;
    const duplicate = state.students.find((s) => s.id === newId && s.id !== origId);
    if (duplicate) {
      showToast("その学籍番号はすでに使用されています");
      return;
    }

    const scores = registered
      ? {
          E: Number(document.getElementById("scoreE").value) || 4.0,
          A: Number(document.getElementById("scoreA").value) || 4.0,
          C: Number(document.getElementById("scoreC").value) || 4.0,
          N: Number(document.getElementById("scoreN").value) || 4.0,
          O: Number(document.getElementById("scoreO").value) || 4.0,
        }
      : null;

    if (origId) {
      const idx = state.students.findIndex((s) => s.id === origId);
      if (idx !== -1) {
        state.students[idx] = { id: newId, name, registered, scores };
      }
      showToast("生徒情報を更新しました");
    } else {
      state.students.push({ id: newId, name, registered, scores });
      showToast("生徒を追加しました");
    }

    saveState();
    document.getElementById("studentModal").classList.add("hidden");
    renderStudents();
    renderHome();
  });

  document.getElementById("closeStudentModalBtn").addEventListener("click", () => {
    document.getElementById("studentModal").classList.add("hidden");
  });
  document.getElementById("cancelStudentModalBtn").addEventListener("click", () => {
    document.getElementById("studentModal").classList.add("hidden");
  });

  // TIPI-J診断操作
  document.getElementById("startDiagnosisBtn").addEventListener("click", startDiagnosisFlow);
  document.getElementById("retakeDiagnosisBtn").addEventListener("click", startDiagnosisFlow);
  document.getElementById("cancelDiagnosisBtn").addEventListener("click", () => {
    document.getElementById("diagQuestionView").classList.add("hidden");
    document.getElementById("diagIntroView").classList.remove("hidden");
  });
  document.getElementById("prevQuestionBtn").addEventListener("click", () => {
    if (diagIndex > 0) {
      diagIndex--;
      renderCurrentQuestion();
    }
  });

  document.querySelectorAll(".mode-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      document.querySelectorAll(".mode-tab").forEach((t) => t.classList.remove("active"));
      tab.classList.add("active");
      const mode = tab.dataset.regMode;
      document.getElementById("existingStudentForm").classList.toggle("hidden", mode !== "existing");
      document.getElementById("newStudentFromDiagForm").classList.toggle("hidden", mode !== "new");
    });
  });

  document.getElementById("saveToExistingBtn").addEventListener("click", () => {
    if (!latestCalculatedScores) return;
    const targetId = document.getElementById("targetStudentSelect").value;
    const student = state.students.find((s) => s.id === targetId);
    if (!student) return;
    student.registered = true;
    student.scores = { ...latestCalculatedScores };
    saveState();
    renderHome();
    renderStudents();
    showToast(`${student.name}（${student.id}）のTIPI-J結果を管理画面に反映しました`);
  });

  document.getElementById("saveAsNewBtn").addEventListener("click", () => {
    if (!latestCalculatedScores) return;
    const newId = document.getElementById("diagNewStudentId").value.trim();
    const name = document.getElementById("diagNewStudentName").value.trim();
    if (!newId || !name) {
      showToast("学籍番号と名前を入力してください");
      return;
    }
    if (state.students.some((s) => s.id === newId)) {
      showToast("その学籍番号はすでに存在します");
      return;
    }
    state.students.push({
      id: newId,
      name,
      registered: true,
      scores: { ...latestCalculatedScores },
    });
    saveState();
    renderHome();
    renderStudents();
    renderDiagnosisTargetSelect();
    document.getElementById("diagNewStudentName").value = "";
    showToast(`${name}（${newId}）を追加し、診断結果を登録しました`);
  });

  document.getElementById("closeHistoryDetailBtn").addEventListener("click", () => {
    document.getElementById("historyDetailModal").classList.add("hidden");
  });
}

bindEvents();
renderHome();
renderStudents();
renderDiagnosisTargetSelect();
renderHistory();