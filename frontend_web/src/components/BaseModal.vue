<script setup>
import { nextTick, ref, useId, watch, onBeforeUnmount } from "vue";

/**
 * Modal dialog in the existing .modal-* styles. Closes on Esc, on the ✕ button and on a click on
 * the backdrop; moves focus into the dialog when it opens and back to the opener when it closes.
 *
 * Slots: default (body), `subtitle` (under the title).
 */
const props = defineProps({
  open: { type: Boolean, required: true },
  title: { type: String, required: true },
  wide: { type: Boolean, default: false },
});
const emit = defineEmits(["close"]);

const titleId = useId();
const card = ref(null);
let opener = null;

function onKeydown(e) {
  if (e.key === "Escape") emit("close");
}

watch(
  () => props.open,
  async (open) => {
    if (open) {
      opener = document.activeElement;
      document.addEventListener("keydown", onKeydown);
      await nextTick();
      const first = card.value?.querySelector(
        "input:not([type=hidden]), select, textarea, button:not(.icon-close-btn)",
      );
      (first ?? card.value)?.focus();
    } else {
      document.removeEventListener("keydown", onKeydown);
      opener?.focus?.();
    }
  },
  { immediate: true },
);

onBeforeUnmount(() => document.removeEventListener("keydown", onKeydown));
</script>

<template>
  <!-- body の直下に出す: ページの重なり順 (.page の z-index) の中だと、サイドバーの下に隠れてしまうため -->
  <Teleport to="body">
  <div v-if="open" class="modal-backdrop" @click.self="emit('close')">
    <div
      ref="card"
      class="modal-card"
      :class="{ wide }"
      role="dialog"
      aria-modal="true"
      :aria-labelledby="titleId"
      tabindex="-1"
    >
      <div class="modal-header">
        <div>
          <h2 :id="titleId">{{ title }}</h2>
          <slot name="subtitle" />
        </div>
        <button type="button" class="icon-close-btn" aria-label="閉じる" @click="emit('close')">✕</button>
      </div>
      <div class="modal-body">
        <slot />
      </div>
    </div>
  </div>
  </Teleport>
</template>
