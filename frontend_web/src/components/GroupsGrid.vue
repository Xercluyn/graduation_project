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
        <span class="group-name">{{ g.name }}</span>
        <span>{{ g.members.length }}人</span>
      </div>
      <div v-if="showAverages" class="group-averages">
        <span class="group-averages-label">平均:</span>
        <span
          v-for="t in averages(g.members)"
          :key="t.key"
          class="group-average"
          :style="{ color: t.color }"
        >{{ t.label }} {{ t.value }}</span>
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
  display: flex;
  flex-wrap: wrap;
  gap: 2px 8px;
  font-size: 11px;
  color: #5d6487;
  margin-bottom: 8px;
}

.group-average {
  font-weight: 700;
}
</style>
