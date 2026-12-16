<script setup>
import { computed, ref } from "vue";
import StudentFormModal from "../components/StudentFormModal.vue";
import ConfirmDialog from "../components/ConfirmDialog.vue";
import { state, ui, deleteStudent, showToast } from "../store.js";

const filter = ref("all");
const search = ref("");

const counts = computed(() => {
  const all = state.students.length;
  const registered = state.students.filter((s) => s.registered).length;
  return { all, registered, unregistered: all - registered };
});

const filters = computed(() => [
  { key: "all", label: "すべて", count: counts.value.all },
  { key: "registered", label: "登録済 〇", count: counts.value.registered },
  { key: "unregistered", label: "未登録 ー", count: counts.value.unregistered },
]);

const filtered = computed(() => {
  const q = search.value.trim().toLowerCase();
  return state.students.filter((s) => {
    if (filter.value === "registered" && !s.registered) return false;
    if (filter.value === "unregistered" && s.registered) return false;
    if (q) return s.id.toLowerCase().includes(q) || s.name.toLowerCase().includes(q);
    return true;
  });
});

// Add / edit modal
const modalOpen = ref(false);
const editing = ref(null);
function openAdd() {
  editing.value = null;
  modalOpen.value = true;
}
function openEdit(student) {
  editing.value = { ...student, scores: student.scores ? { ...student.scores } : null };
  modalOpen.value = true;
}

// Delete confirmation
const deleting = ref(null);
const deleteBusy = ref(false);
const deleteMessage = computed(() =>
  deleting.value ? `${deleting.value.id} ${deleting.value.name} を削除しますか？` : "",
);
async function confirmDelete() {
  const target = deleting.value;
  if (!target || deleteBusy.value) return;
  deleteBusy.value = true;
  const error = await deleteStudent(target.id);
  deleteBusy.value = false;
  deleting.value = null;
  if (error) showToast(error, { error: true });
  else showToast(`${target.name} を削除しました`);
}
function cancelDelete() {
  if (!deleteBusy.value) deleting.value = null;
}
</script>

<template>
  <section>
    <div class="page-head-row">
      <div>
        <h1 class="page-title">生徒管理</h1>
        <p class="page-subtitle">生徒の登録状況とTIPI-Jスコアを管理します</p>
      </div>
      <button type="button" class="primary-pill-btn sm" @click="openAdd">
        <span>＋</span>
        <span>生徒を追加</span>
      </button>
    </div>

    <div class="toolbar-card">
      <div class="filter-pills">
        <button
          v-for="f in filters"
          :key="f.key"
          type="button"
          class="filter-pill"
          :class="{ active: filter === f.key }"
          :aria-pressed="filter === f.key ? 'true' : 'false'"
          @click="filter = f.key"
        >
          {{ f.label }} ({{ f.count }})
        </button>
      </div>
      <input
        v-model="search"
        type="search"
        class="search-input"
        placeholder="学籍番号・名前で検索..."
        aria-label="学籍番号・名前で検索"
      />
    </div>

    <div class="table-card">
      <div class="table-scroll-box">
        <table class="student-table">
          <thead>
            <tr>
              <th>学籍番号</th>
              <th>名前</th>
              <th>登録情報</th>
              <th>編集</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="s in filtered" :key="s.id">
              <td><strong>{{ s.id }}</strong></td>
              <td>{{ s.name }}</td>
              <td class="col-status">
                <span v-if="s.registered" class="status-mark yes" aria-label="登録済み">〇</span>
                <span v-else class="status-mark no" aria-label="未登録">ー</span>
              </td>
              <td>
                <div class="action-btns">
                  <button type="button" class="btn-edit" :aria-label="`${s.name}を編集`" @click="openEdit(s)">
                    編集
                  </button>
                  <button type="button" class="btn-delete" :aria-label="`${s.name}を削除`" @click="deleting = s">
                    削除
                  </button>
                </div>
              </td>
            </tr>
            <tr v-if="ui.loading" class="empty-row">
              <td colspan="4">読み込み中…</td>
            </tr>
            <tr v-else-if="filtered.length === 0" class="empty-row">
              <td colspan="4">{{ state.students.length ? "該当する生徒がいません" : "まだ生徒が登録されていません。「生徒を追加」から登録してください" }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <StudentFormModal :open="modalOpen" :student="editing" @close="modalOpen = false" />

    <ConfirmDialog
      :open="!!deleting"
      title="生徒の削除"
      :message="deleteMessage"
      :confirm-label="deleteBusy ? '削除中…' : '削除する'"
      danger
      :busy="deleteBusy"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </section>
</template>

<style scoped>
.empty-row td {
  text-align: center;
  color: #6b7280;
  padding: 24px 12px;
}
</style>
