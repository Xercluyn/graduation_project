<script setup>
import { ui } from "./store.js";
import AppSidebar from "./components/AppSidebar.vue";
import AppToast from "./components/AppToast.vue";
import HomePage from "./pages/HomePage.vue";
import StudentsPage from "./pages/StudentsPage.vue";
import DiagnosisPage from "./pages/DiagnosisPage.vue";
import HistoryPage from "./pages/HistoryPage.vue";

const PAGES = {
  home: HomePage,
  students: StudentsPage,
  diagnosis: DiagnosisPage,
  history: HistoryPage,
};
</script>

<template>
  <div class="app-shell">
    <AppSidebar />

    <main class="main-area">
      <!-- 背景装飾 -->
      <div class="bg-blob blob-top-left" aria-hidden="true"></div>
      <div class="bg-blob blob-bottom-right" aria-hidden="true"></div>
      <div class="bg-dot dot-1" aria-hidden="true"></div>
      <div class="bg-dot dot-2" aria-hidden="true"></div>
      <div class="bg-dot dot-3" aria-hidden="true"></div>

      <!-- KeepAlive: the diagnosis keeps its progress when the user switches pages -->
      <KeepAlive>
        <component :is="PAGES[ui.page]" :key="ui.page" class="page active" />
      </KeepAlive>
    </main>
  </div>

  <AppToast />
</template>
