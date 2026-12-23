<script setup>
import { computed } from "vue";
import { state, navigate } from "../store.js";
import { TABLES, assignSeats, groupColor } from "../lib/seating.js";

/** 最新のグループ分け (履歴は新しい順) */
const latest = computed(() => state.history[0] ?? null);
const assigned = computed(() => assignSeats(latest.value?.groups ?? []));

const legend = computed(() =>
  (latest.value?.groups ?? []).map((g, i) => ({ name: g.name, count: g.members?.length ?? 0, color: groupColor(i) })),
);

/** 机ごとの座席 (上の席、左右の行) */
function rowsOf(t) {
  return Array.from({ length: t.rows }, (_, i) => i + 1);
}

function seat(key) {
  return assigned.value.bySeat.get(key) ?? null;
}

function seatStyle(s) {
  if (!s) return null;
  const c = groupColor(s.groupIndex);
  return { background: c.bg, color: c.dark ? "#ffffff" : "#141748" };
}

function seatTitle(s) {
  return s ? `${s.groupName}：${s.name}（${s.id}）` : "空席";
}
</script>

<template>
  <section>
    <div class="page-head-row">
      <div>
        <h1 class="page-title">席替え表</h1>
        <p class="page-subtitle">
          <template v-if="latest">{{ latest.createdAt }} のグループ分けを座席に表示しています。丸の数字は学籍番号の下2桁です。</template>
          <template v-else>まだグループ分けがありません。</template>
        </p>
      </div>
    </div>

    <div class="diag-card seating-card">
      <p v-if="!latest" class="section-desc">
        ホーム画面でグループ分けを実行すると、最新のグループがここに表示されます。
        <button type="button" class="secondary-btn seating-home-btn" @click="navigate('home')">ホームへ</button>
      </p>

      <div class="seating-scroll">
        <div class="seating-room">
          <div v-for="t in TABLES" :key="t.id" class="seating-table" :aria-label="`机${t.id}`">
            <div class="seating-top">
              <span
                v-for="i in t.top"
                :key="i"
                class="seat"
                :class="{ empty: !seat(`${t.id}-top-${i - 1}`) }"
                :style="seatStyle(seat(`${t.id}-top-${i - 1}`))"
                :title="seatTitle(seat(`${t.id}-top-${i - 1}`))"
              >{{ seat(`${t.id}-top-${i - 1}`)?.number }}</span>
            </div>
            <div class="seating-body" :style="{ '--rows': t.rows }">
              <div class="seating-col">
                <span
                  v-for="r in rowsOf(t)"
                  :key="r"
                  class="seat"
                  :class="{ empty: !seat(`${t.id}-left-${r}`) }"
                  :style="seatStyle(seat(`${t.id}-left-${r}`))"
                  :title="seatTitle(seat(`${t.id}-left-${r}`))"
                >{{ seat(`${t.id}-left-${r}`)?.number }}</span>
              </div>
              <div class="desk" aria-hidden="true"></div>
              <div class="seating-col">
                <span
                  v-for="r in rowsOf(t)"
                  :key="r"
                  class="seat"
                  :class="{ empty: !seat(`${t.id}-right-${r}`) }"
                  :style="seatStyle(seat(`${t.id}-right-${r}`))"
                  :title="seatTitle(seat(`${t.id}-right-${r}`))"
                >{{ seat(`${t.id}-right-${r}`)?.number }}</span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <ul v-if="legend.length" class="seating-legend" aria-label="グループの色">
        <li v-for="g in legend" :key="g.name">
          <span class="legend-dot" :style="{ background: g.color.bg }"></span>
          {{ g.name }}（{{ g.count }}人）
        </li>
      </ul>
      <p v-if="assigned.overflow.length" class="section-desc seating-overflow">
        座席が足りないため、{{ assigned.overflow.length }}名は表示していません。
      </p>
    </div>
  </section>
</template>

<style scoped>
.seating-card {
  padding: 28px;
}

.seating-home-btn {
  margin-left: 8px;
}

.seating-scroll {
  overflow-x: auto;
}

.seating-room {
  display: flex;
  justify-content: space-around;
  align-items: flex-end;
  gap: 40px;
  min-width: 640px;
  padding: 8px 8px 16px;
}

.seating-top {
  display: flex;
  justify-content: center;
  gap: 40px;
  min-height: 44px;
  margin-bottom: 14px;
}

.seating-body {
  display: grid;
  grid-template-columns: auto 84px auto;
  gap: 0 16px;
}

.seating-col {
  display: grid;
  grid-template-rows: repeat(var(--rows), 44px);
  row-gap: 28px;
  align-items: center;
}

.desk {
  background: #dbc797;
  box-shadow: 4px 6px 10px rgba(48, 62, 130, 0.18);
  margin: -6px 0;
}

.seat {
  width: 42px;
  height: 42px;
  border-radius: 50%;
  border: 1px solid #3c3f55;
  background: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 15px;
  font-weight: 800;
  box-sizing: border-box;
}

.seat.empty {
  border-color: #b7bcd3;
}

.seating-legend {
  list-style: none;
  margin: 20px 0 0;
  padding: 16px 0 0;
  border-top: 1px solid var(--border-soft);
  display: flex;
  flex-wrap: wrap;
  gap: 10px 20px;
  font-size: 13px;
  font-weight: 700;
  color: var(--text-muted);
}

.seating-legend li {
  display: flex;
  align-items: center;
  gap: 6px;
}

.legend-dot {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  border: 1px solid #3c3f55;
}

.seating-overflow {
  color: #c93756;
}
</style>
