<script setup>
import { computed } from "vue";
import { TRAITS, SCORE_MIN, SCORE_MAX } from "../lib/tipi.js";

const props = defineProps({
  /** { E, A, C, N, O }, each 1–7 */
  scores: { type: Object, required: true },
});

const CX = 120;
const CY = 120;
const MAX_R = 82;

function angleAt(i) {
  return -Math.PI / 2 + (i * 2 * Math.PI) / TRAITS.length;
}

function ringPoints(ratio) {
  return TRAITS.map((_, i) => {
    const a = angleAt(i);
    return `${(CX + MAX_R * ratio * Math.cos(a)).toFixed(1)},${(CY + MAX_R * ratio * Math.sin(a)).toFixed(1)}`;
  }).join(" ");
}

const outerRing = ringPoints(1);
const innerRings = [1 / 3, 2 / 3].map(ringPoints);

const axes = TRAITS.map((t, i) => {
  const a = angleAt(i);
  return {
    key: t.key,
    x: (CX + MAX_R * Math.cos(a)).toFixed(1),
    y: (CY + MAX_R * Math.sin(a)).toFixed(1),
    lx: (CX + (MAX_R + 22) * Math.cos(a)).toFixed(1),
    ly: (CY + (MAX_R + 18) * Math.sin(a)).toFixed(1),
    label: t.label,
    color: t.color,
  };
});

const points = computed(() =>
  TRAITS.map((t, i) => {
    const a = angleAt(i);
    const value = Number(props.scores?.[t.key]);
    const clamped = Number.isFinite(value) ? Math.min(SCORE_MAX, Math.max(SCORE_MIN, value)) : SCORE_MIN;
    const ratio = clamped / SCORE_MAX;
    return {
      key: t.key,
      x: (CX + MAX_R * ratio * Math.cos(a)).toFixed(1),
      y: (CY + MAX_R * ratio * Math.sin(a)).toFixed(1),
      color: t.color,
    };
  }),
);

const dataPolygon = computed(() => points.value.map((p) => `${p.x},${p.y}`).join(" "));

const ariaLabel = computed(
  () =>
    "TIPI-J レーダーチャート: " +
    TRAITS.map((t) => {
      const v = Number(props.scores?.[t.key]);
      return `${t.label} ${Number.isFinite(v) ? v.toFixed(1) : "-"}`;
    }).join("、"),
);
</script>

<template>
  <svg width="240" height="240" viewBox="0 0 240 240" role="img" :aria-label="ariaLabel">
    <polygon :points="outerRing" fill="#ffffff" stroke="#d5dcf5" stroke-width="1.5" />
    <polygon v-for="(ring, i) in innerRings" :key="'ring' + i" :points="ring" fill="none" stroke="#e3e8fa" stroke-width="1" />
    <line
      v-for="ax in axes"
      :key="'axis' + ax.key"
      x1="120"
      y1="120"
      :x2="ax.x"
      :y2="ax.y"
      stroke="#e3e8fa"
      stroke-width="1"
    />
    <polygon :points="dataPolygon" fill="rgba(123, 132, 255, 0.28)" stroke="#6872ff" stroke-width="2.5" />
    <circle
      v-for="p in points"
      :key="'pt' + p.key"
      :cx="p.x"
      :cy="p.y"
      r="5"
      :fill="p.color"
      stroke="#ffffff"
      stroke-width="1.5"
    />
    <text
      v-for="ax in axes"
      :key="'lbl' + ax.key"
      :x="ax.lx"
      :y="ax.ly"
      text-anchor="middle"
      dominant-baseline="middle"
      font-size="11"
      font-weight="800"
      :fill="ax.color"
    >
      {{ ax.label }}
    </text>
  </svg>
</template>
