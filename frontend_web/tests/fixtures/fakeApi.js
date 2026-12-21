import { vi } from "vitest";
import { createSampleState } from "./sampleData.js";

// In-memory fake of the back end's JSON API (see the plan's "API contract"), installed as the global
// fetch. It mirrors the server's status codes and Japanese error messages so the store's error paths
// can be tested without Python.

const ID_PATTERN = /^\d{6}$/;
/** The account the fake is logged in as at the start. */
export const FAKE_USER = { id: 0, name: "テスト 先生", email: "test@example.com" };
const TRAIT_KEYS = ["E", "A", "C", "N", "O"];
const letterFor = (i) => {
  let s = "";
  for (let n = i + 1; n > 0; n = Math.floor((n - 1) / 26)) s = String.fromCharCode(65 + ((n - 1) % 26)) + s;
  return s;
};
const pad = (n) => String(n).padStart(2, "0");
const formatDateTime = (d) =>
  `${d.getFullYear()}/${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;

function validScores(scores) {
  return (
    !!scores &&
    typeof scores === "object" &&
    TRAIT_KEYS.every((k) => typeof scores[k] === "number" && scores[k] >= 1 && scores[k] <= 7)
  );
}

function validGroupSize(n) {
  return Number.isInteger(n) && n >= 2 && n <= 10;
}

class HttpError extends Error {
  constructor(status, detail) {
    super(detail);
    this.status = status;
  }
}

function response(status, body) {
  const text = body === undefined ? "" : JSON.stringify(body);
  return { ok: status >= 200 && status < 300, status, text: async () => text, json: async () => JSON.parse(text) };
}

/**
 * Create a fake server holding `initial` (default: the sample data). Returns
 * { db, teachers, calls, fetch, failNext(status, detail), failNetwork(), addTeacher(), logOut(), user() }.
 * The fake starts logged in (as FAKE_USER) so the data pages work; call logOut() to start logged out.
 */
export function createFakeApi(initial = createSampleState()) {
  const db = structuredClone(initial);
  /** Accounts made through POST /auth/signup or addTeacher(): { id, name, email } */
  const teachers = [];
  const passwords = new Map(); // email -> password (a fake: the real server keeps only a hash)
  const studentPasswords = new Map(); // student id -> password
  let currentUser = { ...FAKE_USER };
  const exports = new Map();
  let nextGroupingId = 1;
  const calls = [];
  let pendingFailure = null;

  function studentBody(body) {
    const id = String(body?.id ?? "").trim();
    const name = String(body?.name ?? "").trim();
    if (!ID_PATTERN.test(id)) throw new HttpError(400, "学籍番号は6桁の数字で入力してください");
    if (!name) throw new HttpError(400, "名前を入力してください");
    const registered = !!body.registered;
    if (registered && !validScores(body.scores)) throw new HttpError(400, "スコアは1〜7の範囲で入力してください");
    return { id, name, registered, scores: registered ? { ...body.scores } : null };
  }

  function findIndex(id) {
    const idx = db.students.findIndex((s) => s.id === id);
    if (idx === -1) throw new HttpError(404, "対象の生徒が見つかりません");
    return idx;
  }

  function createGrouping(groupSize) {
    if (!validGroupSize(groupSize)) throw new HttpError(400, "グループ人数は2〜10人の整数で入力してください");
    const pool = db.students.filter((s) => s.registered && s.scores);
    if (pool.length < 2) throw new HttpError(400, "グループ分けにはTIPI-J登録済みの生徒が2名以上必要です");

    const count = Math.ceil(pool.length / groupSize);
    const base = Math.floor(pool.length / count);
    const extra = pool.length % count;
    let at = 0;
    const groups = Array.from({ length: count }, (_, i) => {
      const size = base + (i < extra ? 1 : 0);
      const members = pool.slice(at, at + size).map(({ id, name, scores }) => ({ id, name, scores: { ...scores } }));
      at += size;
      const letter = letterFor(i);
      return { name: `グループ${letter}`, letter, tier: (i % 3) + 1, score: 0.5, expected: 0.1, risk_tier3: 0.2, members };
    });
    const id = nextGroupingId++;
    const record = {
      id,
      createdAt: formatDateTime(new Date()),
      groupSize,
      memberCount: pool.length,
      layoutId: `L${count}`,
      groups,
    };
    db.groupSize = groupSize;
    db.history.unshift(record);
    exports.set(String(id), {
      layout_id: record.layoutId,
      groups: groups.map((g) => ({ group: g.letter, seats: g.members.map((_, mi) => `${g.letter}${mi + 1}`), tier: g.tier })),
    });
    return record;
  }

  function route(method, path, body) {
    let m;
    if (path.startsWith("/auth/")) return authRoute(method, path, body);
    if (!currentUser) throw new HttpError(401, "ログインしてください");
    const asStudent = currentUser.role === "student";
    if (path.startsWith("/student/")) {
      if (!asStudent) throw new HttpError(403, "生徒のアカウントでログインしてください");
      if (method === "PUT" && path === "/student/scores") {
        if (!validScores(body?.scores)) throw new HttpError(400, "診断結果が正しくありません");
        const idx = findIndex(currentUser.id);
        db.students[idx] = { ...db.students[idx], registered: true, scores: { ...body.scores } };
        currentUser = studentUser(db.students[idx]);
        return [200, { ...currentUser }];
      }
      throw new HttpError(404, "Not Found");
    }
    if (asStudent) throw new HttpError(403, "先生のアカウントでログインしてください");
    if (method === "GET" && path === "/state") return [200, structuredClone(db)];
    if (method === "GET" && path === "/students/next-id") {
      const nums = db.students.map((s) => Number(s.id));
      return [200, { id: nums.length ? String(Math.max(...nums) + 1) : "251001" }];
    }
    if (method === "POST" && path === "/students") {
      const student = studentBody(body);
      if (db.students.some((s) => s.id === student.id)) throw new HttpError(409, "その学籍番号はすでに使用されています");
      db.students.push(student);
      return [200, student];
    }
    if ((m = path.match(/^\/students\/([^/]+)\/scores$/)) && method === "PUT") {
      const idx = findIndex(decodeURIComponent(m[1]));
      if (!validScores(body?.scores)) throw new HttpError(400, "診断結果が正しくありません");
      db.students[idx] = { ...db.students[idx], registered: true, scores: { ...body.scores } };
      return [200, db.students[idx]];
    }
    if ((m = path.match(/^\/students\/([^/]+)$/))) {
      const id = decodeURIComponent(m[1]);
      if (method === "PUT") {
        const idx = findIndex(id);
        const student = studentBody(body);
        if (student.id !== id && db.students.some((s) => s.id === student.id)) {
          throw new HttpError(409, "その学籍番号はすでに使用されています");
        }
        db.students[idx] = student;
        return [200, student];
      }
      if (method === "DELETE") {
        db.students.splice(findIndex(id), 1);
        return [204, undefined];
      }
    }
    if (method === "PUT" && path === "/settings/group-size") {
      if (!validGroupSize(body?.groupSize)) throw new HttpError(400, "グループ人数は2〜10人の整数で入力してください");
      db.groupSize = body.groupSize;
      return [200, { groupSize: db.groupSize }];
    }
    if (method === "POST" && path === "/groupings") return [200, createGrouping(body?.groupSize)];
    if ((m = path.match(/^\/groupings\/([^/]+)(\/groups\.json)?$/)) && method === "GET") {
      const id = decodeURIComponent(m[1]);
      const record = db.history.find((h) => String(h.id) === id);
      if (!record) throw new HttpError(404, "対象のグループ分けが見つかりません");
      return [200, m[2] ? exports.get(id) ?? {} : record];
    }
    throw new HttpError(404, "Not Found");
  }

  function authRoute(method, path, body) {
    if (method === "GET" && path === "/auth/me") {
      if (!currentUser) throw new HttpError(401, "ログインしてください");
      return [200, { ...currentUser }];
    }
    if (method === "POST" && path === "/auth/login") {
      const email = String(body?.email ?? "").trim().toLowerCase();
      const teacher = teachers.find((t) => t.email === email);
      if (!teacher || passwords.get(email) !== body?.password) {
        throw new HttpError(401, "メールアドレスまたはパスワードが正しくありません");
      }
      currentUser = { ...teacher };
      return [200, { ...teacher }];
    }
    if (method === "POST" && path === "/auth/student/signup") {
      const id = String(body?.id ?? "").trim();
      const password = typeof body?.password === "string" ? body.password : "";
      if (!ID_PATTERN.test(id)) throw new HttpError(400, "学籍番号は6桁の数字で入力してください");
      if (password.length < 8) throw new HttpError(400, "パスワードは8文字以上にしてください");
      const student = db.students.find((s) => s.id === id);
      if (!student) throw new HttpError(404, "この学籍番号は登録されていません。先生に確認してください");
      if (studentPasswords.has(id)) throw new HttpError(409, "この学籍番号はすでに登録されています。ログインしてください");
      studentPasswords.set(id, password);
      currentUser = studentUser(student);
      return [201, { ...currentUser }];
    }
    if (method === "POST" && path === "/auth/student/login") {
      const id = String(body?.id ?? "").trim();
      const student = db.students.find((s) => s.id === id);
      if (!student || studentPasswords.get(id) !== body?.password) {
        throw new HttpError(401, "学籍番号またはパスワードが正しくありません");
      }
      currentUser = studentUser(student);
      return [200, { ...currentUser }];
    }
    if (method === "POST" && path === "/auth/logout") {
      currentUser = null;
      return [204, undefined];
    }
    if (method === "POST" && path === "/auth/signup") {
      const name = String(body?.name ?? "").trim();
      const email = String(body?.email ?? "").trim().toLowerCase();
      const password = typeof body?.password === "string" ? body.password : "";
      if (!name) throw new HttpError(400, "氏名を入力してください");
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) throw new HttpError(400, "メールアドレスを正しく入力してください");
      if (password.length < 8) throw new HttpError(400, "パスワードは8文字以上にしてください");
      if (teachers.some((t) => t.email === email)) throw new HttpError(409, "そのメールアドレスはすでに登録されています");
      const teacher = addTeacher({ name, email, password });
      currentUser = { ...teacher };
      return [201, { ...teacher }];
    }
    throw new HttpError(404, "Not Found");
  }

  function studentUser(student) {
    return { role: "student", ...structuredClone(student) };
  }

  /** Give a student on the roster an account (like the student sign-up page). */
  function addStudentAccount(id, password) {
    studentPasswords.set(id, password);
  }

  function addTeacher({ name, email, password }) {
    const teacher = { id: teachers.length + 1, name, email: email.toLowerCase() };
    teachers.push(teacher);
    passwords.set(teacher.email, password);
    return teacher;
  }

  async function fakeFetch(url, options = {}) {
    const method = (options.method ?? "GET").toUpperCase();
    const path = String(url).replace(/^\/api/, "");
    const body = options.body ? JSON.parse(options.body) : undefined;
    calls.push({ method, path, body });
    if (pendingFailure) {
      const failure = pendingFailure;
      pendingFailure = null;
      if (failure === "network") throw new TypeError("Failed to fetch");
      return response(failure.status, { detail: failure.detail });
    }
    try {
      const [status, data] = route(method, path, body);
      return response(status, data);
    } catch (e) {
      if (e instanceof HttpError) return response(e.status, { detail: e.message });
      throw e;
    }
  }

  return {
    db,
    teachers,
    calls,
    fetch: vi.fn(fakeFetch),
    /** Make the next request fail with this status and detail. */
    failNext(status, detail) {
      pendingFailure = { status, detail };
    },
    /** Make the next request fail as if the server were down. */
    failNetwork() {
      pendingFailure = "network";
    },
    /** Register an account that can log in. */
    addTeacher,
    /** Give a student on the roster an account: addStudentAccount(id, password). */
    addStudentAccount,
    /** End the session, as if the cookie had expired. */
    logOut() {
      currentUser = null;
    },
    /** The logged-in user, or null. */
    user: () => currentUser,
  };
}

/** Create a fake API from the sample data, install it as the global fetch, and return it. */
export function installFakeApi(initial) {
  const api = createFakeApi(initial);
  vi.stubGlobal("fetch", api.fetch);
  return api;
}
