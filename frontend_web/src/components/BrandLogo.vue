<script setup>
/** ロゴ: 5つの性格特性（外向性・協調性・勤勉性・神経症傾向・開放性）を表す5つの点。 */
defineProps({
  size: { type: Number, default: 44 },
  /** 点をつなぐ線の色。白い背景の上では見えるよう淡い紫を渡す */
  lineColor: { type: String, default: "#ffffff" },
});
</script>

<template>
  <svg class="brand-logo" viewBox="0 0 48 48" :width="size" :height="size" aria-hidden="true">
    <path
      d="M24 10 L37.3 19.7 L32.2 35.3 L15.8 35.3 L10.7 19.7 Z"
      fill="none"
      :stroke="lineColor"
      stroke-width="1.5"
      stroke-opacity="0.8"
    />
    <circle cx="24" cy="10" r="5.5" fill="#ffb48c" />
    <circle cx="37.3" cy="19.7" r="5.5" fill="#9ee0ad" />
    <circle cx="32.2" cy="35.3" r="5.5" fill="#a9c2ff" />
    <circle cx="15.8" cy="35.3" r="5.5" fill="#8fe3ec" />
    <circle cx="10.7" cy="19.7" r="5.5" fill="#e7b6ff" />
  </svg>
</template>
