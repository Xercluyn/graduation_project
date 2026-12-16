<script setup>
import { ui } from "../store.js";
</script>

<template>
  <div
    class="toast"
    :class="{ hidden: !ui.toast.visible, error: ui.toast.error }"
    :role="ui.toast.error ? 'alert' : 'status'"
    :aria-live="ui.toast.error ? 'assertive' : 'polite'"
  >
    {{ ui.toast.message }}
  </div>
</template>
