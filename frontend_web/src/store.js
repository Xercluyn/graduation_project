import { reactive } from "vue";
import { request, setUnauthorizedHandler } from "./lib/api.js";
import { parseGroupSize } from "./lib/grouping.js";
import { isValidScores } from "./lib/tipi.js";

/**
 * App state shared by all pages. The Python back end (/api) holds the data: loadFromServer() fills
 * this at startup, and every change goes through the actions below, which call the API and then
 * update `state` from the response.
 */
export const state = reactive({ groupSize: 5, students: [], history: [] });

export const PAGE_NAMES = ["home", "students", "diagnosis", "history", "seating"];

/** サイドバーなしの全画面ページ（ログインしていなくても開ける）。先生用と生徒用がある。 */
export const AUTH_PAGES = ["login", "signup", "student-login", "student-signup"];

/** 生徒のアカウントで開けるページ（TIPI-J診断だけ） */
export const STUDENT_PAGES = ["diagnosis"];

/** 生徒のアカウントでログインしているか（先生のアカウントには role がない） */
export function isStudent() {
  return ui.user?.role === "student";
}

const ALL_PAGES = [...PAGE_NAMES, ...AUTH_PAGES];

function pageFromHash() {
  const name = globalThis.location?.hash?.slice(1);
  return ALL_PAGES.includes(name) ? name : "home";
}

/** UI-only state (not saved). The page is mirrored in the URL hash (#students …) for back/reload. */
export const ui = reactive({
  page: pageFromHash(),
  toast: { message: "", visible: false, error: false },
  latestGroupingId: null,
  /** true while the initial GET /api/state is in flight */
  loading: false,
  /** ログイン中の教員 {id, name, email}。未ログインなら null */
  user: null,
  /** 起動時のログイン確認 (GET /api/auth/me) が済んだら true。済むまではページの制限をかけない */
  authChecked: false,
});

/** ログインが確認できていないとき、ログイン画面以外は開かせない。生徒は診断ページだけ。 */
function guardPage(page) {
  if (ui.authChecked && !ui.user && !AUTH_PAGES.includes(page)) return "login";
  if (isStudent() && !STUDENT_PAGES.includes(page) && !AUTH_PAGES.includes(page)) return STUDENT_PAGES[0];
  return page;
}

export const TOAST_MS = 2400;
/** エラーは読み逃さないように長めに出す */
export const ERROR_TOAST_MS = 5000;

let toastTimer = null;
/** 画面右下に短いメッセージを出す。`{ error: true }` なら赤系で長めに出す。 */
export function showToast(message, { error = false } = {}) {
  ui.toast.message = message;
  ui.toast.error = error;
  ui.toast.visible = true;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (ui.toast.visible = false), error ? ERROR_TOAST_MS : TOAST_MS);
}

export function navigate(page) {
  if (!ALL_PAGES.includes(page)) return;
  page = guardPage(page);
  ui.page = page;
  if (globalThis.location && globalThis.location.hash !== `#${page}`) globalThis.location.hash = page;
}

function onHashChange() {
  const page = pageFromHash();
  if (guardPage(page) !== page) navigate(guardPage(page));
  else ui.page = page;
}
globalThis.addEventListener?.("hashchange", onHashChange);

// 開発中: このファイル (と api.js) を書き換えたら、画面を部分的に差し替えずに全体を読み込み直す。
// 部分的な差し替えだと古い ui と新しい ui が同時に残り、ログイン後にログイン画面へ戻されることがある。
if (import.meta.hot) {
  import.meta.hot.dispose(() => globalThis.removeEventListener?.("hashchange", onHashChange));
  import.meta.hot.accept(() => globalThis.location.reload());
}

/** Load everything (GET /api/state) and replace the local state. Throws on failure. */
export async function loadFromServer() {
  ui.loading = true;
  try {
    const data = await request("GET", "/state");
    state.groupSize = parseGroupSize(data?.groupSize) ?? 5;
    state.students = sortStudents(Array.isArray(data?.students) ? data.students : []);
    state.history = Array.isArray(data?.history) ? data.history : [];
  } finally {
    ui.loading = false;
  }
}

const studentPath = (id) => `/students/${encodeURIComponent(id)}`;

// ---------------------------------------------------------------- students

export const STUDENT_ID_PATTERN = /^\d{6}$/;

/** 生徒を学籍番号の小さい順に並べ替える（その場で並べ替えて同じ配列を返す）。 */
export function sortStudents(students) {
  return students.sort((a, b) => String(a.id).localeCompare(String(b.id), "ja", { numeric: true }));
}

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
 * Add (originalId = null) or update a student. Resolves to an error message, or null on success.
 * `scores` is required when `registered` is true. Obvious errors are caught here without a request.
 */
export async function saveStudent({ originalId = null, id, name, registered, scores }) {
  id = String(id ?? "").trim();
  name = String(name ?? "").trim();
  if (!STUDENT_ID_PATTERN.test(id)) return "学籍番号は6桁の数字で入力してください";
  if (!name) return "名前を入力してください";
  if (state.students.some((s) => s.id === id && s.id !== originalId)) {
    return "その学籍番号はすでに使用されています";
  }
  if (registered && !isValidScores(scores)) return "スコアは1〜7の範囲で入力してください";
  if (originalId && !findStudent(originalId)) return "対象の生徒が見つかりません";

  const body = { id, name, registered: !!registered, scores: registered ? { ...scores } : null };
  try {
    if (originalId) {
      const saved = await request("PUT", studentPath(originalId), body);
      const idx = state.students.findIndex((s) => s.id === originalId);
      if (idx === -1) state.students.push(saved);
      else state.students[idx] = saved;
      sortStudents(state.students); // 学籍番号を変えたときも順番を保つ
    } else {
      const saved = await request("POST", "/students", body);
      state.students.push(saved);
      sortStudents(state.students); // 追加順ではなく学籍番号順に並べる
    }
  } catch (e) {
    return e.message;
  }
  return null;
}

/** Delete a student. Resolves to an error message, or null on success. */
export async function deleteStudent(id) {
  try {
    await request("DELETE", studentPath(id));
  } catch (e) {
    return e.message;
  }
  state.students = state.students.filter((s) => s.id !== id);
  return null;
}

// ---------------------------------------------------------------- teacher accounts

// ログイン状態はサーバのセッション (HttpOnly の Cookie) で管理する。ここでは表示用に ui.user を持つだけ。

/**
 * 起動時のログイン確認 (GET /api/auth/me)。ログイン中なら ui.user を入れて返し、未ログインなら null。
 * サーバに接続できないときは例外を投げる。
 */
export async function checkSession() {
  try {
    ui.user = await request("GET", "/auth/me");
  } catch (e) {
    if (e.status !== 401) throw e;
    ui.user = null;
  } finally {
    ui.authChecked = true;
  }
  return ui.user;
}

/** ログイン後: 利用者を記録してデータを読み込む（生徒は自分の情報だけなので読み込まない）。 */
async function startSession(user) {
  ui.user = user;
  ui.authChecked = true;
  if (isStudent()) return;
  try {
    await loadFromServer();
  } catch {
    showToast("データを読み込めませんでした", { error: true });
  }
}

/**
 * 新規登録: POST /api/auth/signup でアカウントをDBに保存し、そのままログインする
 * （パスワードはサーバでハッシュ化される）。入力チェックは AuthPage.vue で済ませてから呼ぶ。
 * 成功なら null、失敗ならエラーメッセージを返す。
 */
export async function signup({ name, email, password }) {
  let user;
  try {
    user = await request("POST", "/auth/signup", { name: String(name).trim(), email: String(email).trim(), password });
  } catch (e) {
    return e.message;
  }
  await startSession(user);
  return null;
}

/** ログイン: POST /api/auth/login でDBのアカウントと照合する。成功なら null、失敗ならエラーメッセージ。 */
export async function login({ email, password }) {
  let user;
  try {
    user = await request("POST", "/auth/login", { email: String(email).trim(), password });
  } catch (e) {
    return e.message;
  }
  await startSession(user);
  return null;
}

// ---------------------------------------------------------------- student accounts

/**
 * 生徒の新規登録: 先生が生徒管理に登録した学籍番号にパスワードを決め、そのままログインする。
 * 成功なら null、失敗ならエラーメッセージ。
 */
export async function studentSignup({ id, password }) {
  let user;
  try {
    user = await request("POST", "/auth/student/signup", { id: String(id).trim(), password });
  } catch (e) {
    return e.message;
  }
  await startSession(user);
  return null;
}

/** 生徒のログイン (学籍番号 + パスワード)。成功なら null、失敗ならエラーメッセージ。 */
export async function studentLogin({ id, password }) {
  let user;
  try {
    user = await request("POST", "/auth/student/login", { id: String(id).trim(), password });
  } catch (e) {
    return e.message;
  }
  await startSession(user);
  return null;
}

/** ログイン中の生徒が自分の診断結果を保存する (PUT /api/student/scores)。成功なら null、失敗ならエラーメッセージ。 */
export async function saveOwnScores(scores) {
  if (!isValidScores(scores)) return "診断結果が正しくありません";
  try {
    ui.user = await request("PUT", "/student/scores", { scores: { ...scores } });
  } catch (e) {
    return e.message;
  }
  return null;
}

/** 画面に残っている前の利用者のデータを消す（ログアウト時、ログインが切れたとき）。 */
function clearSession() {
  ui.user = null;
  ui.authChecked = true;
  ui.latestGroupingId = null;
  state.students = [];
  state.history = [];
}

/** ログアウト: サーバのセッションを消し、画面のデータも消してログイン画面へ。 */
export async function logout() {
  try {
    await request("POST", "/auth/logout");
  } catch {
    // サーバに届かなくても画面側はログアウトする（Cookie は期限で切れる）
  }
  clearSession();
  navigate("login");
}

// 使用中にログインが切れたら (401)、データを消してログイン画面へ戻す。
setUnauthorizedHandler(() => {
  if (!ui.user) return;
  clearSession();
  navigate("login");
  showToast("ログインの有効期限が切れました。もう一度ログインしてください", { error: true });
});

/** Attach diagnosis scores to an existing student. Resolves to an error message or null. */
export async function setStudentScores(id, scores) {
  if (!findStudent(id)) return "対象の生徒が見つかりません";
  if (!isValidScores(scores)) return "診断結果が正しくありません";
  try {
    const saved = await request("PUT", `${studentPath(id)}/scores`, { scores: { ...scores } });
    const idx = state.students.findIndex((s) => s.id === id);
    if (idx !== -1) state.students[idx] = saved;
  } catch (e) {
    return e.message;
  }
  return null;
}

// ---------------------------------------------------------------- grouping

export const GROUP_SIZE_SAVE_DELAY = 400;
let groupSizeTimer = null;

/**
 * Set the group size typed in the UI (synchronous), and save it to the server after a short pause
 * so typing does not send a request per keystroke. Returns the parsed size or null.
 */
export function setGroupSize(raw) {
  const size = parseGroupSize(raw);
  if (size === null) return null;
  state.groupSize = size;
  clearTimeout(groupSizeTimer);
  groupSizeTimer = setTimeout(async () => {
    groupSizeTimer = null;
    try {
      await request("PUT", "/settings/group-size", { groupSize: size });
    } catch (e) {
      showToast(e.message, { error: true });
    }
  }, GROUP_SIZE_SAVE_DELAY);
  return size;
}

/**
 * Run the grouping on the server for all registered students; the server saves it to the history.
 * Resolves to { record } or { error }.
 */
export async function createGrouping(groupSize = state.groupSize) {
  const size = parseGroupSize(groupSize);
  if (size === null) return { error: "グループ人数は2〜10人の整数で入力してください" };
  if (registeredStudents().length < 2) {
    return { error: "グループ分けにはTIPI-J登録済みの生徒が2名以上必要です" };
  }

  let record;
  try {
    record = await request("POST", "/groupings", { groupSize: size });
  } catch (e) {
    return { error: e.message };
  }
  state.groupSize = size;
  state.history.unshift(record);
  ui.latestGroupingId = record.id;
  return { record };
}

export function findHistory(id) {
  return state.history.find((h) => h.id === id) ?? null;
}
