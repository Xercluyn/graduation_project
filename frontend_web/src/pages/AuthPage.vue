<script setup>
import { computed, nextTick, reactive, ref, watch } from "vue";
import { login, navigate, showToast, signup, studentLogin, studentSignup } from "../store.js";
import BrandLogo from "../components/BrandLogo.vue";
import PasswordInput from "../components/PasswordInput.vue";

/**
 * ログイン / 新規登録の画面（1つの部品で mode により切り替え）。上の切り替えで先生用 / 生徒用を選ぶ。
 * 先生: メールアドレス + パスワード。生徒: 学籍番号 + パスワード（先生が生徒管理に登録した学籍番号だけ登録できる）。
 * 新規登録: POST /api/auth/signup でアカウントをDBに保存する（パスワードはサーバでハッシュ化）。
 * ログイン: POST /api/auth/login でDBのアカウントと照合し、サーバがセッション (Cookie) を発行する。
 * どちらも成功するとログイン状態になり、データを読み込んでホームへ移る。
 * エラーメッセージは backend/app/schemas.py と同じ文言にすること。
 */
const props = defineProps({
  /** "login" | "signup" | "student-login" | "student-signup" */
  mode: { type: String, required: true },
});

const MIN_PASSWORD = 8;
const MAX_PASSWORD = 128;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
const STUDENT_ID_RE = /^\d{6}$/;

/** サーバから返るエラー文と、その原因の入力欄 (id 名の後半) の対応 */
const FIELD_FOR_SERVER_MESSAGE = {
  氏名を入力してください: "Name",
  メールアドレスを正しく入力してください: "Email",
  そのメールアドレスはすでに登録されています: "Email",
  パスワードを入力してください: "Password",
  パスワードは8文字以上にしてください: "Password",
  パスワードは128文字以内にしてください: "Password",
  メールアドレスまたはパスワードが正しくありません: "Password",
  学籍番号は6桁の数字で入力してください: "StudentId",
  "この学籍番号は登録されていません。先生に確認してください": "StudentId",
  "この学籍番号はすでに登録されています。ログインしてください": "StudentId",
  学籍番号またはパスワードが正しくありません: "Password",
};

const isStudentMode = computed(() => props.mode.startsWith("student-"));
const isSignup = computed(() => props.mode.endsWith("signup"));
/** 同じ役割（先生 / 生徒）のログイン画面と新規登録画面 */
const loginPage = computed(() => (isStudentMode.value ? "student-login" : "login"));
const signupPage = computed(() => (isStudentMode.value ? "student-signup" : "signup"));
const form = reactive({ name: "", email: "", studentId: "", password: "", confirm: "" });
const error = ref("");
/** エラーの原因の入力欄: "Name" | "Email" | "StudentId" | "Password" | "Confirm" | "" */
const errorField = ref("");
const saving = ref(false);

function setError(message, field = "") {
  error.value = message;
  errorField.value = message ? field : "";
}

// 画面を切り替えたら入力とエラーを消す
watch(
  () => props.mode,
  () => {
    Object.assign(form, { name: "", email: "", studentId: "", password: "", confirm: "" });
    setError("");
  },
);

// 原因の欄を直し始めたら、その欄の赤枠を消す（文は送信し直すまで残す）
watch(
  () => [form.name, form.email, form.studentId, form.password, form.confirm],
  () => {
    errorField.value = "";
  },
);

/** [エラー文, 原因の欄] 。問題なければ ["", ""] */
function validate() {
  if (isStudentMode.value) {
    if (!STUDENT_ID_RE.test(form.studentId.trim())) return ["学籍番号は6桁の数字で入力してください", "StudentId"];
  } else {
    if (isSignup.value && !form.name.trim()) return ["氏名を入力してください", "Name"];
    if (!EMAIL_RE.test(form.email.trim())) return ["メールアドレスを正しく入力してください", "Email"];
  }
  if (!form.password) return ["パスワードを入力してください", "Password"];
  if (isSignup.value) {
    if (form.password.length < MIN_PASSWORD) return [`パスワードは${MIN_PASSWORD}文字以上にしてください`, "Password"];
    if (form.password.length > MAX_PASSWORD) return [`パスワードは${MAX_PASSWORD}文字以内にしてください`, "Password"];
    if (form.password !== form.confirm) return ["確認用のパスワードが一致しません", "Confirm"];
  }
  return ["", ""];
}

/** エラーの原因の欄にカーソルを移す */
async function focusErrorField() {
  await nextTick();
  if (errorField.value) document.getElementById(`auth${errorField.value}`)?.focus();
}

async function submit() {
  if (saving.value) return;
  setError(...validate());
  if (error.value) {
    focusErrorField();
    return;
  }

  const signingUp = isSignup.value;
  const asStudent = isStudentMode.value;
  saving.value = true;
  let message;
  try {
    if (asStudent) {
      const body = { id: form.studentId, password: form.password };
      message = signingUp ? await studentSignup(body) : await studentLogin(body);
    } else {
      message = signingUp
        ? await signup({ name: form.name, email: form.email, password: form.password })
        : await login({ email: form.email, password: form.password });
    }
  } finally {
    saving.value = false;
  }
  if (message) {
    setError(message, FIELD_FOR_SERVER_MESSAGE[message] ?? "");
    focusErrorField();
    return;
  }
  form.password = form.confirm = "";
  showToast(signingUp ? "アカウントを作成しました" : "ログインしました");
  navigate(asStudent ? "diagnosis" : "home");
}
</script>

<template>
  <section class="auth-wrap">
    <div class="auth-card">
      <div class="auth-brand">
        <BrandLogo :size="48" line-color="#c9c3f2" />
        <div class="auth-brand-title">TIPI-J System</div>
      </div>

      <div class="role-tabs" role="group" aria-label="ログインする人">
        <button
          type="button"
          class="role-tab"
          :class="{ active: !isStudentMode }"
          :aria-pressed="!isStudentMode ? 'true' : 'false'"
          :disabled="saving"
          @click="navigate(isSignup ? 'signup' : 'login')"
        >
          先生
        </button>
        <button
          type="button"
          class="role-tab"
          :class="{ active: isStudentMode }"
          :aria-pressed="isStudentMode ? 'true' : 'false'"
          :disabled="saving"
          @click="navigate(isSignup ? 'student-signup' : 'student-login')"
        >
          生徒
        </button>
      </div>

      <h1 class="auth-title">{{ isSignup ? "新規登録" : "ログイン" }}</h1>
      <p class="auth-lead">
        <template v-if="isStudentMode">
          {{ isSignup ? "学籍番号とパスワードを登録します（はじめての方）" : "学籍番号とパスワードでログインしてください" }}
        </template>
        <template v-else>
          {{ isSignup ? "教員用のアカウントを作成します" : "アカウントにログインしてください" }}
        </template>
      </p>

      <form class="auth-form" novalidate :aria-busy="saving" @submit.prevent="submit">
        <div v-if="isStudentMode" class="form-field">
          <label for="authStudentId">学籍番号<span class="auth-hint">（6桁）</span></label>
          <input
            id="authStudentId"
            v-model="form.studentId"
            type="text"
            class="form-control"
            inputmode="numeric"
            autocomplete="username"
            maxlength="6"
            :disabled="saving"
            :aria-invalid="errorField === 'StudentId' ? 'true' : undefined"
          />
        </div>
        <div v-if="isSignup && !isStudentMode" class="form-field">
          <label for="authName">氏名</label>
          <input
            id="authName"
            v-model="form.name"
            type="text"
            class="form-control"
            autocomplete="name"
            :disabled="saving"
            :aria-invalid="errorField === 'Name' ? 'true' : undefined"
          />
        </div>
        <div v-if="!isStudentMode" class="form-field">
          <label for="authEmail">メールアドレス</label>
          <input
            id="authEmail"
            v-model="form.email"
            type="email"
            class="form-control"
            autocomplete="email"
            inputmode="email"
            autocapitalize="off"
            spellcheck="false"
            :disabled="saving"
            :aria-invalid="errorField === 'Email' ? 'true' : undefined"
          />
        </div>
        <div class="form-field">
          <label for="authPassword">
            パスワード<span v-if="isSignup" class="auth-hint">（{{ MIN_PASSWORD }}文字以上）</span>
          </label>
          <PasswordInput
            id="authPassword"
            v-model="form.password"
            :disabled="saving"
            :autocomplete="isSignup ? 'new-password' : 'current-password'"
            :aria-invalid="errorField === 'Password' ? 'true' : undefined"
          />
        </div>
        <div v-if="isSignup" class="form-field">
          <label for="authConfirm">パスワード（確認）</label>
          <PasswordInput
            id="authConfirm"
            v-model="form.confirm"
            :disabled="saving"
            autocomplete="new-password"
            :aria-invalid="errorField === 'Confirm' ? 'true' : undefined"
          />
        </div>

        <p v-if="error" class="auth-error" role="alert">{{ error }}</p>

        <button type="submit" class="primary-pill-btn auth-submit" :disabled="saving">
          {{ isSignup ? (saving ? "登録中…" : "登録する") : saving ? "確認中…" : "ログイン" }}
        </button>
      </form>

      <p class="auth-switch">
        <template v-if="isSignup">
          すでにアカウントをお持ちの方は
          <button type="button" class="auth-link" @click="navigate(loginPage)">ログイン</button>
        </template>
        <template v-else>
          はじめての方は
          <button type="button" class="auth-link" @click="navigate(signupPage)">新規登録</button>
        </template>
      </p>
    </div>
  </section>
</template>

<style scoped>
.auth-wrap {
  position: relative;
  z-index: 1;
  min-height: 100vh;
  box-sizing: border-box;
  padding: 48px 20px;
  display: flex;
  align-items: center;
  justify-content: center;
}

.auth-card {
  width: 100%;
  max-width: 400px;
  background: var(--card-bg);
  border-radius: 28px;
  box-shadow: var(--shadow-card);
  padding: 40px 36px 32px;
  box-sizing: border-box;
}

.auth-brand {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  margin-bottom: 20px;
}

.auth-brand :deep(.brand-logo) {
  margin: 0;
}

.auth-brand-title {
  font-size: 14px;
  font-weight: 800;
  color: var(--text-navy);
  letter-spacing: 0.04em;
}

.role-tabs {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px;
  padding: 4px;
  margin-bottom: 20px;
  background: #eef0fb;
  border-radius: 999px;
}

.role-tab {
  border: none;
  background: transparent;
  color: var(--text-muted);
  font-family: inherit;
  font-size: 14px;
  font-weight: 800;
  padding: 9px 12px;
  border-radius: 999px;
  cursor: pointer;
}

.role-tab.active {
  background: linear-gradient(90deg, #8388ff 0%, #a580ff 100%);
  color: #ffffff;
  box-shadow: 0 6px 14px rgba(131, 136, 255, 0.28);
}

.role-tab:focus-visible {
  outline: 3px solid #6269f5;
  outline-offset: 2px;
}

.auth-title {
  margin: 0;
  text-align: center;
  font-size: 26px;
  font-weight: 800;
  color: var(--text-navy);
}

.auth-lead {
  margin: 6px 0 24px;
  text-align: center;
  font-size: 13px;
  color: var(--text-muted);
}

.auth-form {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.auth-form .form-field {
  min-width: 0;
}

.auth-form .form-control {
  padding: 12px 14px;
}

.auth-hint {
  font-weight: 500;
  color: var(--text-muted);
}

.auth-error {
  margin: 0;
  color: #c62828;
  font-size: 13px;
  font-weight: 600;
}

.auth-submit {
  justify-content: center;
  width: 100%;
  margin-top: 6px;
  font-size: 16px;
  padding: 14px 24px;
}

.auth-switch {
  margin: 22px 0 0;
  text-align: center;
  font-size: 13px;
  color: var(--text-muted);
}

.auth-link {
  border: none;
  background: none;
  padding: 10px 4px; /* 押せる範囲を広げる（見た目の行の高さは変えない） */
  margin: -10px 0;
  border-radius: 8px;
  font: inherit;
  font-weight: 700;
  color: #5b5fd6;
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.auth-link:hover {
  color: #3f43b8;
}
</style>
