<script setup>
import { groupAverages } from "../lib/grouping.js";
import { TRAITS } from "../lib/tipi.js";

/** [{ key, label, color, value }] for one group's members. */
function averages(members) {
  const avg = groupAverages(members);
  return TRAITS.map((t) => ({ ...t, value: avg[t.key] }));
}

/** Grid of group boxes (.groups-grid > .group-box). `showAverages` adds each group's trait averages. */
defineProps({
  groups: { type: Array, required: true },
  showAverages: { type: Boolean, default: false },
});
</script>

<template>
  <div class="groups-grid">
    <div v-for="g in groups" :key="g.name" class="group-box">
      <div class="group-box-head">
        <span class="group-name">
          {{ g.name }}
          <span v-if="typeof g.tier === 'number'" class="tier-badge">基準 Tier {{ g.tier }}</span>
        </span>
        <span>{{ g.members.length }}人</span>
      </div>
      <div v-if="showAverages" class="group-averages">
        <span class="group-averages-label">平均</span>
        <!-- 5つを1行に並べる: 特性名の下に値を置いて幅を詰める -->
        <div class="group-averages-list">
          <span
            v-for="t in averages(g.members)"
            :key="t.key"
            class="group-average"
            :style="{ color: t.color }"
          ><span class="group-average-label">{{ t.label }}</span> <span class="group-average-value">{{ t.value }}</span></span>
        </div>
      </div>
      <div v-for="m in g.members" :key="m.id" class="group-member-item">
        <span>{{ m.name }}</span>
        <span>{{ m.id }}</span>
      </div>
    </div>
  </div>
</template>

<style scoped>
.group-averages {
  font-size: 11px;
  color: #5d6487;
  margin-bottom: 8px;
}

.group-averages-label {
  display: block;
  margin-bottom: 4px;
}

.group-averages-list {
  display: grid;
  grid-template-columns: repeat(5, auto);
  justify-content: space-between;
  gap: 4px;
}

.group-average {
  display: flex;
  flex-direction: column;
  align-items: center;
  white-space: nowrap;
  font-weight: 700;
  line-height: 1.3;
}

.group-average-value {
  font-size: 13px;
}
</style>
