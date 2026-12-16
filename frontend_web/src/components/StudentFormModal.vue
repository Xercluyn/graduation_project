<script setup>
import { computed, reactive, ref, watch } from "vue";
import BaseModal from "./BaseModal.vue";
import { nextStudentId, saveStudent, showToast } from "../store.js";
import { TRAITS, SCORE_MIN, SCORE_MAX } from "../lib/tipi.js";

/** Add (student = null) or edit a student. */
const props = defineProps({
  open: { type: Boolean, required: true },
  student: { type: Object, default: null },
});
const emit = defineEmits(["close", "saved"]);

const DEFAULT_SCORE = 4.0;
const isEdit = computed(() => !!props.student);
const title = computed(() => (isEdit.value ? "生徒情報の編集" : "生徒を追加"));

const form = reactive({ id: "", name: "", registered: false, scores: {} });
const error = ref("");
const saving = ref(false);

function resetForm() {
  const s = props.student;
  form.id = s ? s.id : nextStudentId();
  form.name = s ? s.name : "";
  form.registered = s ? !!s.registered : false;
  form.scores = Object.fromEntries(TRAITS.map((t) => [t.key, s?.scores?.[t.key] ?? DEFAULT_SCORE]));
  error.value = "";
}

watch(
  () => props.open,
  (open) => {
    if (open) resetForm();
  },
  { immediate: true },
);

async function onSubmit() {
  if (saving.value) return;
  const scores = Object.fromEntries(TRAITS.map((t) => [t.key, Number(form.scores[t.key])]));
  saving.value = true;
  const err = await saveStudent({
    originalId: props.student?.id ?? null,
    id: form.id,
    name: form.name,
    registered: form.registered,
    scores: form.registered ? scores : null,
  });
  saving.value = false;
  if (err) {
    error.value = err;
    return;
  }
  showToast(isEdit.value ? "生徒情報を更新しました" : "生徒を追加しました");
  emit("saved");
  emit("close");
}
</script>

<template>
  <BaseModal :open="open" :title="title" @close="emit('close')">
    <form novalidate @submit.prevent="onSubmit">
      <div class="form-grid-2">
        <div class="form-field">
          <label for="formStudentId">学籍番号（6桁）</label>
          <input id="formStudentId" v-model="form.id" type="text" class="form-control" required maxlength="6" />
        </div>
        <div class="form-field">
          <label for="formStudentName">名前</label>
          <input
            id="formStudentName"
            v-model="form.name"
            type="text"
            class="form-control"
            required
            placeholder="氏名を入力"
          />
        </div>
      </div>

      <div class="form-field">
        <label for="formRegStatus">登録情報</label>
        <select id="formRegStatus" v-model="form.registered" class="form-control">
          <option :value="true">〇（TIPI-J登録済み）</option>
          <option :value="false">ー（未登録）</option>
        </select>
      </div>

      <div v-if="form.registered" class="score-inputs-grid">
        <div v-for="t in TRAITS" :key="t.key" class="form-field" :class="`trait-${t.key}`">
          <label class="trait-label" :for="`score${t.key}`">{{ t.label }} ({{ SCORE_MIN }}-{{ SCORE_MAX }})</label>
          <input
            :id="`score${t.key}`"
            v-model.number="form.scores[t.key]"
            type="number"
            class="form-control"
            :min="SCORE_MIN"
            :max="SCORE_MAX"
            step="0.5"
          />
        </div>
      </div>

      <p v-if="error" class="form-error" role="alert">{{ error }}</p>

      <div class="modal-footer">
        <button type="button" class="secondary-btn" @click="emit('close')">キャンセル</button>
        <button type="submit" class="primary-pill-btn sm" :disabled="saving">保存する</button>
      </div>
    </form>
  </BaseModal>
</template>

<style scoped>
.trait-label {
  color: var(--trait);
}
.form-error {
  margin: 8px 0 0;
  color: #c62828;
  font-size: 0.9rem;
  font-weight: 600;
}
</style>
