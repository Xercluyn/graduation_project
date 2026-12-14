<script setup>
import { ui, navigate, showToast } from "../store.js";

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
      <div class="brand-star" aria-hidden="true">★</div>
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

    <!-- ログインは未実装（バックエンドで対応） -->
    <button type="button" class="logout-btn" @click="showToast('ログアウトしました')">
      <span aria-hidden="true">⇥</span>
      <span>ログアウト</span>
    </button>
  </aside>
</template>
