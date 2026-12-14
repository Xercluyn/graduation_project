import { reactive, watch } from "vue";
import { loadState, saveState } from "./lib/storage.js";
import { buildBalancedGroups, parseGroupSize } from "./lib/grouping.js";
import { isValidScores } from "./lib/tipi.js";
import { formatDateTime } from "./lib/format.js";

/**
 * App state shared by all pages. Persisted to localStorage for the prototype; every change goes
 * through the actions below so the back end can replace them one by one with API calls.
 */
export const state = reactive(loadState());

watch(state, () => saveState(state), { deep: true });

export const PAGE_NAMES = ["home", "students", "diagnosis", "history"];

function pageFromHash() {
  const name = globalThis.location?.hash?.slice(1);
  return PAGE_NAMES.includes(name) ? name : "home";
}

/** UI-only state (not saved). The page is mirrored in the URL hash (#students …) for back/reload. */
export const ui = reactive({
  page: pageFromHash(),
  toast: { message: "", visible: false },
  latestGroupingId: null,
});

let toastTimer = null;
export function showToast(message) {
  ui.toast.message = message;
  ui.toast.visible = true;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (ui.toast.visible = false), 2400);
}

export function navigate(page) {
  if (!PAGE_NAMES.includes(page)) return;
  ui.page = page;
  if (globalThis.location && globalThis.location.hash !== `#${page}`) globalThis.location.hash = page;
}

globalThis.addEventListener?.("hashchange", () => {
  ui.page = pageFromHash();
});

// ---------------------------------------------------------------- students

export const STUDENT_ID_PATTERN = /^\d{6}$/;

export function registeredStudents() {
  return state.students.filter((s) => s.registered && s.scores);
}

export function findStudent(id) {
  return state.students.find((s) => s.id === id) ?? null;
}

export function nextStudentId() {
  const nums = state.students.map((s) => Number(s.id)).filter((n) => Number.isInteger(n));
  return nums.length ? String(Math.max(...nums) + 1) : "251001";
}

/**
 * Add (originalId = null) or update a student. Returns an error message, or null on success.
 * `scores` is required when `registered` is true.
 */
export function saveStudent({ originalId = null, id, name, registered, scores }) {
  id = String(id ?? "").trim();
  name = String(name ?? "").trim();
  if (!STUDENT_ID_PATTERN.test(id)) return "学籍番号は6桁の数字で入力してください";
  if (!name) return "名前を入力してください";
  if (state.students.some((s) => s.id === id && s.id !== originalId)) {
    return "その学籍番号はすでに使用されています";
  }
  if (registered && !isValidScores(scores)) return "スコアは1〜7の範囲で入力してください";

  const record = { id, name, registered: !!registered, scores: registered ? { ...scores } : null };
  if (originalId) {
    const idx = state.students.findIndex((s) => s.id === originalId);
    if (idx === -1) return "対象の生徒が見つかりません";
    state.students[idx] = record;
  } else {
    state.students.push(record);
  }
  return null;
}

export function deleteStudent(id) {
  state.students = state.students.filter((s) => s.id !== id);
}

/** Attach diagnosis scores to an existing student. Returns an error message or null. */
export function setStudentScores(id, scores) {
  const student = findStudent(id);
  if (!student) return "対象の生徒が見つかりません";
  if (!isValidScores(scores)) return "診断結果が正しくありません";
  student.registered = true;
  student.scores = { ...scores };
  return null;
}

// ---------------------------------------------------------------- grouping

export function setGroupSize(raw) {
  const size = parseGroupSize(raw);
  if (size !== null) state.groupSize = size;
  return size;
}

/**
 * Run the grouping for all registered students and save it to the history.
 * Returns { record } or { error }.
 */
export function createGrouping(groupSize = state.groupSize, now = new Date()) {
  const size = parseGroupSize(groupSize);
  if (size === null) return { error: "グループ人数は2〜10人の整数で入力してください" };
  const pool = registeredStudents();
  if (pool.length < 2) return { error: "グループ分けにはTIPI-J登録済みの生徒が2名以上必要です" };

  const groups = buildBalancedGroups(
    pool.map(({ id, name, scores }) => ({ id, name, scores: { ...scores } })),
    size,
  );
  const record = {
    id: `hist-${now.getTime()}`,
    createdAt: formatDateTime(now),
    groupSize: size,
    memberCount: pool.length,
    groups,
  };
  state.groupSize = size;
  state.history.unshift(record);
  ui.latestGroupingId = record.id;
  return { record };
}

export function findHistory(id) {
  return state.history.find((h) => h.id === id) ?? null;
}
