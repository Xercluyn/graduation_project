<script setup>
import { ui } from "../store.js";
</script>

<template>
  <div class="toast" :class="{ hidden: !ui.toast.visible }" role="status" aria-live="polite">
    {{ ui.toast.message }}
  </div>
</template>
