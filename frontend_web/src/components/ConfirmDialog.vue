<script setup>
import BaseModal from "./BaseModal.vue";

/** In-page replacement for window.confirm(). */
defineProps({
  open: { type: Boolean, required: true },
  title: { type: String, default: "確認" },
  message: { type: String, required: true },
  confirmLabel: { type: String, default: "OK" },
  danger: { type: Boolean, default: false },
  /** 処理中は両方のボタンを押せないようにする */
  busy: { type: Boolean, default: false },
});
const emit = defineEmits(["confirm", "cancel"]);
</script>

<template>
  <BaseModal :open="open" :title="title" @close="emit('cancel')">
    <p class="confirm-message">{{ message }}</p>
    <div class="modal-footer">
      <button type="button" class="secondary-btn" :disabled="busy" @click="emit('cancel')">キャンセル</button>
      <button
        type="button"
        :class="danger ? 'danger-pill-btn' : 'primary-pill-btn sm'"
        :disabled="busy"
        @click="emit('confirm')"
      >
        {{ confirmLabel }}
      </button>
    </div>
  </BaseModal>
</template>
