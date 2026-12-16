<script setup>
import { ui, navigate, showToast, logout } from "../store.js";
import BrandLogo from "./BrandLogo.vue";

// サーバのセッションを消し、画面のデータも消してログイン画面へ
async function onLogout() {
  await logout();
  showToast("ログアウトしました");
}

const NAV = [
  { page: "home", icon: "⌂", label: "ホーム" },
  { page: "students", icon: "👥", label: "生徒管理" },
  { page: "diagnosis", icon: "⋈", label: "TIPI-J診断" },
  { page: "history", icon: "▤", label: "履歴" },
];
</script>

<template>
  <aside class="sidebar">
    <div class="brand">
      <BrandLogo />
      <div class="brand-title">TIPI-J<br />System</div>
    </div>

    <nav class="nav-list" aria-label="メインメニュー">
      <button
        v-for="item in NAV"
        :key="item.page"
        type="button"
        class="nav-item"
        :class="{ active: ui.page === item.page }"
        :aria-current="ui.page === item.page ? 'page' : undefined"
        :aria-label="item.label"
        @click="navigate(item.page)"
      >
        <span class="nav-icon" aria-hidden="true">{{ item.icon }}</span>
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
