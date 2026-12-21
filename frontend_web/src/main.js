import { createApp } from "vue";
import App from "./App.vue";
import { checkSession, isStudent, loadFromServer, navigate, showToast, ui, AUTH_PAGES } from "./store.js";
import "./styles/style.css";

// ログインを確認してから画面を出す（未ログインのときにホームが一瞬見えないように）。
async function start() {
  let user = null;
  try {
    user = await checkSession();
  } catch {
    showToast("サーバに接続できません。バックエンドを起動してください", { error: true });
  }

  if (!user) {
    if (!AUTH_PAGES.includes(ui.page)) navigate("login");
    return;
  }
  // 生徒は navigate の制限で診断ページへ移る
  navigate(AUTH_PAGES.includes(ui.page) ? "home" : ui.page);
  if (isStudent()) return;
  loadFromServer().catch(() => showToast("データを読み込めませんでした", { error: true }));
}

start().finally(() => createApp(App).mount("#app"));
