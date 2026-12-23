<script setup>
import { computed, watchEffect } from "vue";
import { ui, navigate, isStudent, AUTH_PAGES, STUDENT_PAGES } from "./store.js";
import AppSidebar from "./components/AppSidebar.vue";
import AppToast from "./components/AppToast.vue";
import HomePage from "./pages/HomePage.vue";
import StudentsPage from "./pages/StudentsPage.vue";
import DiagnosisPage from "./pages/DiagnosisPage.vue";
import HistoryPage from "./pages/HistoryPage.vue";
import SeatingPage from "./pages/SeatingPage.vue";
import AuthPage from "./pages/AuthPage.vue";

const PAGES = {
  home: HomePage,
  students: StudentsPage,
  diagnosis: DiagnosisPage,
  history: HistoryPage,
  seating: SeatingPage,
};

/** ログイン / 新規登録はサイドバーなしの全画面で表示する */
const isAuthPage = computed(() => AUTH_PAGES.includes(ui.page));

/** 表示するページ。生徒には診断ページしか出さない */
const pageName = computed(() => (isStudent() && !STUDENT_PAGES.includes(ui.page) ? STUDENT_PAGES[0] : ui.page));

// ログイン済みでログイン / 新規登録画面にいる必要はないので、ホームへ移す
watchEffect(() => {
  if (ui.user && isAuthPage.value) navigate("home");
});
</script>

<template>
  <main v-if="isAuthPage" class="auth-area">
    <div class="bg-blob blob-top-left" aria-hidden="true"></div>
    <div class="bg-blob blob-bottom-right" aria-hidden="true"></div>
    <AuthPage :mode="ui.page" />
  </main>

  <div v-else class="app-shell">
    <AppSidebar />

    <main class="main-area">
      <!-- 背景装飾 -->
      <div class="bg-blob blob-top-left" aria-hidden="true"></div>
      <div class="bg-blob blob-bottom-right" aria-hidden="true"></div>

      <!-- KeepAlive: the diagnosis keeps its progress when the user switches pages -->
      <KeepAlive>
        <component :is="PAGES[pageName]" :key="pageName" class="page active" />
      </KeepAlive>
    </main>
  </div>

  <AppToast />
</template>
