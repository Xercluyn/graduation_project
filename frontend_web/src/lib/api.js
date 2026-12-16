// Small fetch wrapper for the Python back end. In development Vite forwards /api to
// http://127.0.0.1:8000 (vite.config.js).

export const API_BASE = "/api";

export const NETWORK_ERROR_MESSAGE = "サーバに接続できません";

/** ログインが切れていたとき (/auth/ 以外の要求が401) に呼ぶ関数。store.js が登録する。 */
let unauthorizedHandler = null;
export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = fn;
}

/**
 * Send a JSON request and return the parsed response (null for 204 / empty bodies).
 * Throws an Error whose message is the response's `detail` (the back end's Japanese message),
 * or NETWORK_ERROR_MESSAGE when the server cannot be reached.
 */
export async function request(method, path, body) {
  const options = { method, headers: { Accept: "application/json" } };
  if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }

  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, options);
  } catch {
    throw new Error(NETWORK_ERROR_MESSAGE);
  }

  const text = res.status === 204 ? "" : await res.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!res.ok) {
    // 開発中、バックエンドが止まっているとViteの転送が本文なしの500/502/503/504を返す
    if (res.status >= 500 && !detailMessage(data)) throw Object.assign(new Error(NETWORK_ERROR_MESSAGE), { status: res.status });
    if (res.status === 401 && !path.startsWith("/auth/")) unauthorizedHandler?.();
    const err = new Error(detailMessage(data) ?? `サーバエラーが発生しました（${res.status}）`);
    err.status = res.status;
    throw err;
  }
  return data;
}

/** FastAPI sends `detail` as a string, or as a list of validation errors for 422. */
function detailMessage(data) {
  const detail = data?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail.map((d) => d?.msg ?? String(d)).join(" / ");
  }
  return null;
}
