<script setup>
import { computed, reactive, ref, watch } from "vue";
import { login, navigate, showToast, signup } from "../store.js";
import BrandLogo from "../components/BrandLogo.vue";

/**
 * ログイン / 新規登録の画面（1つの部品で mode により切り替え）。
 * 新規登録: POST /api/auth/signup でアカウントをDBに保存する（パスワードはサーバでハッシュ化）。
 * ログイン: POST /api/auth/login でDBのアカウントと照合し、サーバがセッション (Cookie) を発行する。
 * どちらも成功するとログイン状態になり、データを読み込んでホームへ移る。
 * エラーメッセージは backend/app/schemas.py と同じ文言にすること。
 */
const props = defineProps({
  /** "login" | "signup" */
  mode: { type: String, required: true },
});

const MIN_PASSWORD = 8;
const MAX_PASSWORD = 128;
const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const isSignup = computed(() => props.mode === "signup");
const form = reactive({ name: "", email: "", password: "", confirm: "" });
const error = ref("");
const saving = ref(false);

// 画面を切り替えたら入力とエラーを消す
watch(
  () => props.mode,
  () => {
    Object.assign(form, { name: "", email: "", password: "", confirm: "" });
    error.value = "";
  },
);

function validate() {
  if (isSignup.value && !form.name.trim()) return "氏名を入力してください";
  if (!EMAIL_RE.test(form.email.trim())) return "メールアドレスを正しく入力してください";
  if (!form.password) return "パスワードを入力してください";
  if (isSignup.value) {
    if (form.password.length < MIN_PASSWORD) return `パスワードは${MIN_PASSWORD}文字以上にしてください`;
    if (form.password.length > MAX_PASSWORD) return `パスワードは${MAX_PASSWORD}文字以内にしてください`;
    if (form.password !== form.confirm) return "確認用のパスワードが一致しません";
  }
  return "";
}

async function submit() {
  if (saving.value) return;
  error.value = validate();
  if (error.value) return;

  const signingUp = isSignup.value;
  saving.value = true;
  try {
    const message = signingUp
      ? await signup({ name: form.name, email: form.email, password: form.password })
      : await login({ email: form.email, password: form.password });
    if (message) {
      error.value = message;
      return;
    }
  } finally {
    saving.value = false;
  }
  form.password = form.confirm = "";
  showToast(signingUp ? "アカウントを作成しました" : "ログインしました");
  navigate("home");
}
</script>

<template>
  <section class="auth-wrap">
    <div class="auth-card">
      <div class="auth-brand">
        <BrandLogo :size="48" line-color="#c9c3f2" />
        <div class="auth-brand-title">TIPI-J System</div>
      </div>

      <h1 class="auth-title">{{ isSignup ? "新規登録" : "ログイン" }}</h1>
      <p class="auth-lead">
        {{ isSignup ? "教員用のアカウントを作成します" : "アカウントにログインしてください" }}
      </p>

      <form class="auth-form" novalidate @submit.prevent="submit">
        <div v-if="isSignup" class="form-field">
          <label for="authName">氏名</label>
          <input id="authName" v-model="form.name" type="text" class="form-control" autocomplete="name" />
        </div>
        <div class="form-field">
          <label for="authEmail">メールアドレス</label>
          <input id="authEmail" v-model="form.email" type="email" class="form-control" autocomplete="email" />
        </div>
        <div class="form-field">
          <label for="authPassword">
            パスワード<span v-if="isSignup" class="auth-hint">（{{ MIN_PASSWORD }}文字以上）</span>
          </label>
          <input
            id="authPassword"
            v-model="form.password"
            type="password"
            class="form-control"
            :autocomplete="isSignup ? 'new-password' : 'current-password'"
          />
        </div>
        <div v-if="isSignup" class="form-field">
          <label for="authConfirm">パスワード（確認）</label>
          <input id="authConfirm" v-model="form.confirm" type="password" class="form-control" autocomplete="new-password" />
        </div>

        <p v-if="error" class="auth-error" role="alert">{{ error }}</p>

        <button type="submit" class="primary-pill-btn auth-submit" :disabled="saving">
          {{ isSignup ? (saving ? "登録中…" : "登録する") : saving ? "確認中…" : "ログイン" }}
        </button>
      </form>

      <p class="auth-switch">
        <template v-if="isSignup">
          すでにアカウントをお持ちの方は
          <button type="button" class="auth-link" @click="navigate('login')">ログイン</button>
        </template>
        <template v-else>
          はじめての方は
          <button type="button" class="auth-link" @click="navigate('signup')">新規登録</button>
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
  padding: 0;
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
