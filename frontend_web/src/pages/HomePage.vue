<script setup>
import { computed, ref, useId, watch } from "vue";
import {
  state,
  ui,
  registeredStudents,
  createGrouping,
  setGroupSize,
  findHistory,
  navigate,
  showToast,
} from "../store.js";
import { parseGroupSize, GROUP_SIZE_MIN, GROUP_SIZE_MAX } from "../lib/grouping.js";
import GroupsGrid from "../components/GroupsGrid.vue";

const inputId = useId();
const sizeInput = ref(null);
const sizeText = ref(String(state.groupSize));

// Keep the field in step with state.groupSize when it changes elsewhere (e.g. data reset).
watch(
  () => state.groupSize,
  (size) => {
    if (parseGroupSize(sizeText.value) !== size) sizeText.value = String(size);
  },
);

const registeredCount = computed(() => registeredStudents().length);
const totalCount = computed(() => state.students.length);
const parsedSize = computed(() => parseGroupSize(sizeText.value));

const sizeHint = computed(() => {
  const size = parsedSize.value;
  if (size === null) return `${GROUP_SIZE_MIN}〜${GROUP_SIZE_MAX}人の整数で入力してください`;
  return registeredCount.value > 0
    ? `登録済み${registeredCount.value}名 → 約${Math.ceil(registeredCount.value / size)}グループ`
    : `${GROUP_SIZE_MIN}〜${GROUP_SIZE_MAX}人で入力`;
});

function onSizeInput(e) {
  sizeText.value = e.target.value;
  setGroupSize(e.target.value);
}

function onSizeBlur() {
  if (parsedSize.value === null) sizeText.value = String(state.groupSize);
}

const busy = ref(false);

const latest = computed(() => (ui.latestGroupingId ? findHistory(ui.latestGroupingId) : null));

async function startGrouping() {
  if (busy.value) return;
  busy.value = true;
  const { error } = await createGrouping(sizeText.value);
  busy.value = false;
  if (error) {
    showToast(error);
    if (parsedSize.value === null) sizeInput.value?.focus();
    return;
  }
  showToast("バランスの良いグループを作成し、履歴に保存しました");
}
</script>

<template>
  <section class="home-page">
    <div class="hero-header">
      <h1 class="hero-title">TIPI-Jグループ最適化</h1>
      <p class="hero-subtitle">TIPI-Jの結果をもとに、バランスの良いグループを作成します</p>
    </div>

    <div class="home-cards">
      <div class="stat-card">
        <div class="stat-label">登録人数</div>
        <div class="stat-value">
          <span>{{ registeredCount }}</span><span class="stat-unit">人</span>
        </div>
        <div class="stat-sub">全{{ totalCount }}名中（未登録{{ totalCount - registeredCount }}名）</div>
      </div>

      <div class="stat-card">
        <label class="stat-label" :for="inputId">グループ人数</label>
        <div class="group-size-input-row">
          <input
            :id="inputId"
            ref="sizeInput"
            type="number"
            class="group-size-input"
            :min="GROUP_SIZE_MIN"
            :max="GROUP_SIZE_MAX"
            step="1"
            inputmode="numeric"
            :value="sizeText"
            :aria-invalid="parsedSize === null"
            @input="onSizeInput"
            @blur="onSizeBlur"
          />
          <span class="selected-size-unit">人</span>
        </div>
        <div class="stat-sub" :class="{ invalid: parsedSize === null }" aria-live="polite">{{ sizeHint }}</div>
      </div>
    </div>

    <div class="cta-wrap">
      <button type="button" class="primary-pill-btn" :disabled="busy" @click="startGrouping">
        <span>▶</span>
        <span>グループ分けを開始</span>
      </button>
    </div>

    <!-- 最新のグループ分け結果 -->
    <div v-if="latest" class="result-panel">
      <div class="result-panel-header">
        <div>
          <h2 class="section-title">最新のグループ分け結果</h2>
          <p class="section-desc">
            {{ latest.createdAt }} ｜ 対象 {{ latest.memberCount }}名 ｜ {{ latest.groupSize }}人制（全{{ latest.groups.length }}班）
          </p>
        </div>
        <button type="button" class="secondary-btn" @click="navigate('history')">履歴で見る</button>
      </div>
      <GroupsGrid :groups="latest.groups" />
    </div>
  </section>
</template>
