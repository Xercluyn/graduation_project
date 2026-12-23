<script setup>
import { computed } from "vue";
import { ui, navigate, showToast, logout, isStudent, STUDENT_PAGES } from "../store.js";
import BrandLogo from "./BrandLogo.vue";

// サーバのセッションを消し、画面のデータも消してログイン画面へ
async function onLogout() {
  await logout();
  showToast("ログアウトしました");
}

const NAV = [
  { page: "home", icon: "⌂", label: "ホーム" },
  { page: "students", icon: "people", label: "生徒管理" },
  { page: "diagnosis", icon: "⋈", label: "TIPI-J診断" },
  { page: "history", icon: "▤", label: "履歴" },
  { page: "seating", icon: "chair", label: "席替え表" },
];

/** 生徒にはTIPI-J診断だけを出す */
const items = computed(() => (isStudent() ? NAV.filter((n) => STUDENT_PAGES.includes(n.page)) : NAV));
</script>

<template>
  <aside class="sidebar">
    <div class="brand">
      <BrandLogo />
      <div class="brand-title">TIPI-J<br />System</div>
    </div>

    <nav class="nav-list" aria-label="メインメニュー">
      <button
        v-for="item in items"
        :key="item.page"
        type="button"
        class="nav-item"
        :class="{ active: ui.page === item.page }"
        :aria-current="ui.page === item.page ? 'page' : undefined"
        :aria-label="item.label"
        @click="navigate(item.page)"
      >
        <span class="nav-icon" aria-hidden="true">
          <!-- 人と椅子: 絵文字はカラーになるので、ほかのアイコンと同じ文字色 (currentColor) の線画にする -->
          <svg v-if="item.icon === 'people'" class="nav-icon-svg" viewBox="0 0 24 24" fill="none"
            stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="9" cy="8" r="3.5" />
            <path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6" />
            <path d="M15.5 4.8a3.5 3.5 0 0 1 0 6.4" />
            <path d="M17.5 14.4c2.4.7 4 2.8 4 5.6" />
          </svg>
          <svg v-else-if="item.icon === 'chair'" class="nav-icon-svg" viewBox="0 0 24 24" fill="none"
            stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M7 3h10v9H7z" />
            <path d="M5 12h14v3H5z" />
            <path d="M7 15v6M17 15v6" />
          </svg>
          <template v-else>{{ item.icon }}</template>
        </span>
        <span>{{ item.label }}</span>
      </button>
    </nav>

    <div class="sidebar-footer">
      <p v-if="ui.user" class="sidebar-user" :title="ui.user.email">
        <span class="sidebar-user-name">{{ ui.user.name }}</span> さん
      </p>
      <button type="button" class="logout-btn" @click="onLogout">
        <span aria-hidden="true">⇥</span>
        <span>ログアウト</span>
      </button>
    </div>
  </aside>
</template>

<style scoped>
.nav-icon-svg {
  width: 18px;
  height: 18px;
  display: block;
  margin: 0 auto;
}
</style>
