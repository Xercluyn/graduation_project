<script setup>
import { computed, ref } from "vue";
import { state, findHistory } from "../store.js";
import BaseModal from "../components/BaseModal.vue";
import GroupsGrid from "../components/GroupsGrid.vue";

const openId = ref(null);
const detail = computed(() => (openId.value ? findHistory(openId.value) : null));
</script>

<template>
  <section>
    <div class="page-head-row">
      <div>
        <h1 class="page-title">グループ分け履歴</h1>
        <p class="page-subtitle">過去に作成したグループ分けを日付・時間・人数で確認できます。クリックで詳細を表示します。</p>
      </div>
    </div>

    <div class="history-list">
      <div v-if="!state.history.length" class="diag-card">
        <p class="section-desc">まだグループ分け履歴はありません。ホーム画面からグループ分けを実行してください。</p>
      </div>
      <button
        v-for="item in state.history"
        :key="item.id"
        type="button"
        class="history-card"
        @click="openId = item.id"
      >
        <div>
          <div class="history-dt">{{ item.createdAt }}</div>
          <div class="history-meta">
            {{ item.groupSize }}人グループ ｜ 参加 {{ item.memberCount }}名 ｜ 全{{ item.groups.length }}グループ
          </div>
        </div>
        <div class="history-arrow">詳細を見る →</div>
      </button>
    </div>

    <BaseModal
      :open="!!detail"
      :title="detail ? `${detail.createdAt} のグループ分け` : ''"
      wide
      @close="openId = null"
    >
      <template #subtitle>
        <p v-if="detail" class="section-desc">
          {{ detail.groupSize }}人制 ／ 合計 {{ detail.memberCount }}名 ／ {{ detail.groups.length }}グループ
        </p>
      </template>
      <GroupsGrid v-if="detail" :groups="detail.groups" show-averages />
      <div v-if="detail && detail.layoutId" class="history-export">
        <a class="secondary-btn" :href="`/api/groupings/${encodeURIComponent(detail.id)}/groups.json`" download>
          groups.json をダウンロード
        </a>
      </div>
    </BaseModal>
  </section>
</template>

<style scoped>
/* The cards are buttons for keyboard access; reset the button defaults so they look like the legacy cards. */
button.history-card {
  width: 100%;
  margin: 0;
  text-align: left;
  font: inherit;
  color: inherit;
  appearance: none;
}

button.history-card:focus-visible {
  outline: 3px solid #6269f5;
  outline-offset: 2px;
}
</style>
