<script setup>
import { computed, ref, watch } from "vue";
import { TRAITS, TIPI_QUESTIONS, SCALE_LABELS, SCORE_MAX, scoreAnswers } from "../lib/tipi.js";
import { state, ui, saveStudent, setStudentScores, nextStudentId, showToast, isStudent, saveOwnScores } from "../store.js";
import RadarChart from "../components/RadarChart.vue";
import ConfirmDialog from "../components/ConfirmDialog.vue";

const TRAIT_DESCRIPTIONS = {
  E: "社交的・エネルギッシュ",
  A: "思いやり・協力・温かさ",
  C: "計画性・責任感・几帳面さ",
  N: "繊細・ストレスへの敏感さ",
  O: "好奇心・独創性・柔軟さ",
};

const TOTAL = TIPI_QUESTIONS.length;

/** "intro" | "question" | "result" */
const view = ref("intro");
const index = ref(0);
const answers = ref(Array(TOTAL).fill(null));
const scores = ref(null);

const question = computed(() => TIPI_QUESTIONS[index.value]);
const answeredCount = computed(() => answers.value.filter((a) => a !== null).length);
const percent = computed(() => Math.round((answeredCount.value / TOTAL) * 100));

function start() {
  index.value = 0;
  answers.value = Array(TOTAL).fill(null);
  scores.value = null;
  view.value = "question";
}

function answer(value) {
  answers.value[index.value] = value;
  if (index.value < TOTAL - 1) {
    index.value++;
  } else {
    finish();
  }
}

function prev() {
  if (index.value > 0) index.value--;
}

function backToIntro() {
  view.value = "intro";
}

// ---------------------------------------------------------------- student (own result only)

/** 生徒の結果の保存: "" | "saving" | "saved" | "error" */
const ownSave = ref("");
const ownSaveError = ref("");

async function saveOwn() {
  ownSave.value = "saving";
  const error = await saveOwnScores(scores.value);
  ownSave.value = error ? "error" : "saved";
  ownSaveError.value = error ?? "";
  if (error) showToast(error, { error: true });
}

function finish() {
  scores.value = scoreAnswers(answers.value);
  if (isStudent()) {
    view.value = "result";
    saveOwn();
    return;
  }
  regMode.value = "existing";
  if (!state.students.some((s) => s.id === targetId.value)) {
    targetId.value = state.students[0]?.id ?? "";
  }
  newId.value = nextStudentId();
  newName.value = "";
  savedTo.value = "";
  savedNew.value = false;
  view.value = "result";
}

// ---------------------------------------------------------------- register

/** "existing" | "new" */
const regMode = ref("existing");
const targetId = ref(state.students[0]?.id ?? "");
const newId = ref("");
const newName = ref("");
const saving = ref(false);
/** この診断結果を反映した生徒の学籍番号（同じ結果の二重登録を防ぐ）。生徒を選び直すと空に戻る */
const savedTo = ref("");
const selectedStudent = computed(() => state.students.find((s) => s.id === targetId.value) ?? null);
const alreadySaved = computed(() => !!savedTo.value && savedTo.value === targetId.value);
watch(targetId, () => {
  if (targetId.value !== savedTo.value) savedTo.value = "";
});

/** 新規生徒として追加した直後は true（名前・学籍番号を入れ直すまで、同じ結果を続けて登録しない） */
const savedNew = ref(false);
watch([newId, newName], () => {
  if (newName.value) savedNew.value = false;
});

/** 登録済み（スコアあり）の生徒に反映するときは、上書きしてよいか確認する */
const confirmOverwrite = ref(false);

function requestSaveToExisting() {
  const student = selectedStudent.value;
  if (!student) {
    showToast("対象の生徒を選択してください", { error: true });
    return;
  }
  if (student.registered) confirmOverwrite.value = true;
  else saveToExisting();
}

async function saveToExisting() {
  const student = selectedStudent.value;
  if (!student || saving.value) return;
  saving.value = true;
  const error = await setStudentScores(student.id, scores.value);
  saving.value = false;
  confirmOverwrite.value = false;
  if (error) {
    showToast(error, { error: true });
    return;
  }
  savedTo.value = student.id;
  showToast(`${student.name}（${student.id}）のTIPI-J結果を管理画面に反映しました`);
}

function cancelOverwrite() {
  if (!saving.value) confirmOverwrite.value = false;
}

async function saveAsNew() {
  const id = newId.value.trim();
  const name = newName.value.trim();
  saving.value = true;
  const error = await saveStudent({ originalId: null, id, name, registered: true, scores: scores.value });
  saving.value = false;
  if (error) {
    showToast(error, { error: true });
    return;
  }
  showToast(`${name}（${id}）を追加し、診断結果を登録しました`);
  newName.value = "";
  newId.value = nextStudentId();
  savedNew.value = true;
}
</script>

<template>
  <section id="page-diagnosis">
    <!-- 導入・説明ビュー -->
    <div v-if="view === 'intro'" class="diag-card">
      <span class="badge-pill">BIG FIVE / 10 ITEMS</span>
      <h1 class="page-title">TIPI-J診断</h1>
      <p class="diag-lead">
        TIPI-J（日本語版Ten-Item Personality Inventory）は、わずか<strong>10個の質問</strong>で性格の5つの側面（外向性・協調性・勤勉性・神経症傾向・開放性）を手軽に把握できる心理尺度です。
      </p>

      <div class="trait-grid">
        <div v-for="t in TRAITS" :key="t.key" class="trait-box" :class="`trait-${t.key}`">
          <strong>{{ t.label }}</strong><span>{{ TRAIT_DESCRIPTIONS[t.key] }}</span>
        </div>
      </div>

      <ul class="diag-notes">
        <li>所要時間は約1〜2分です。1問ずつ順番に回答していきます。</li>
        <li>直感に一番近いものを <strong>1（全くそう思わない）〜 7（強くそう思う）</strong> で選んでください。</li>
        <li v-if="isStudent()">診断が終わると、結果は自動で保存され先生に届きます。ほかの人の結果は見えません。</li>
        <li v-else>診断完了後、そのまま生徒管理画面へ結果を登録できます。</li>
        <li v-if="isStudent() && ui.user?.registered">すでに回答済みです。もう一度診断すると、前回の結果は今回の結果に置き換わります。</li>
      </ul>

      <div class="center-action">
        <button type="button" class="primary-pill-btn" @click="start">
          <span>▶</span>
          <span>診断を始める</span>
        </button>
      </div>
    </div>

    <!-- 質問回答ビュー（1問ずつ） -->
    <div v-else-if="view === 'question'" class="diag-card">
      <div class="progress-header">
        <span>質問 {{ index + 1 }} / {{ TOTAL }}</span>
        <span>{{ percent }}%</span>
      </div>
      <div
        class="progress-track"
        role="progressbar"
        aria-label="回答の進み具合"
        :aria-valuenow="answeredCount"
        aria-valuemin="0"
        :aria-valuemax="TOTAL"
      >
        <div class="progress-fill" :style="{ width: `${percent}%` }"></div>
      </div>

      <div class="question-stage">
        <p class="question-prompt">あなた自身について、次の言葉がどのくらい当てはまりますか？</p>
        <h2 class="question-text">{{ question.text }}</h2>
        <p class="question-sub">「私は〜だと思う」</p>

        <div class="scale-options">
          <button
            v-for="(lbl, i) in SCALE_LABELS"
            :key="i"
            type="button"
            class="scale-btn"
            :class="{ selected: answers[index] === i + 1 }"
            :aria-pressed="answers[index] === i + 1 ? 'true' : 'false'"
            @click="answer(i + 1)"
          >
            <span class="scale-num">{{ i + 1 }}</span>
            <span class="scale-lbl">{{ lbl }}</span>
          </button>
        </div>
      </div>

      <div class="question-nav">
        <button type="button" class="secondary-btn" :disabled="index === 0" @click="prev">← 前の質問</button>
        <button type="button" class="secondary-btn" @click="backToIntro">説明へ戻る</button>
      </div>
    </div>

    <!-- 結果＆管理画面登録ビュー -->
    <div v-else class="diag-card">
      <div class="result-top">
        <div>
          <span class="badge-pill">DIAGNOSIS COMPLETE</span>
          <h2 class="page-title">TIPI-J 診断結果</h2>
        </div>
        <button type="button" class="secondary-btn" @click="start">もう一度診断する</button>
      </div>

      <div class="diag-result-layout">
        <div class="radar-box">
          <RadarChart :scores="scores" />
        </div>
        <div class="scores-box">
          <div v-for="t in TRAITS" :key="t.key" class="score-bar-row" :class="`trait-${t.key}`">
            <span class="score-label">{{ t.label }}</span>
            <div class="score-track">
              <div class="score-fill" :style="{ width: `${(scores[t.key] / SCORE_MAX) * 100}%` }"></div>
            </div>
            <span class="score-value">{{ scores[t.key].toFixed(1) }}</span>
          </div>
        </div>
      </div>

      <div v-if="isStudent()" class="register-box own-save" role="status">
        <p v-if="ownSave === 'saving'" class="register-box-desc">結果を保存しています…</p>
        <p v-else-if="ownSave === 'saved'" class="register-box-title">✓ 結果を保存しました。回答ありがとうございました。</p>
        <template v-else-if="ownSave === 'error'">
          <p class="register-box-desc own-save-error">保存できませんでした：{{ ownSaveError }}</p>
          <button type="button" class="primary-pill-btn sm" @click="saveOwn">もう一度保存する</button>
        </template>
      </div>

      <div v-else class="register-box">
        <h3 class="register-box-title">このまま管理画面に追加・登録</h3>
        <p class="register-box-desc">既存の生徒に結果を紐づけるか、新しい生徒として追加できます。</p>

        <div class="mode-tabs">
          <button
            type="button"
            class="mode-tab"
            :class="{ active: regMode === 'existing' }"
            :aria-pressed="regMode === 'existing' ? 'true' : 'false'"
            @click="regMode = 'existing'"
          >
            既存生徒に紐づける
          </button>
          <button
            type="button"
            class="mode-tab"
            :class="{ active: regMode === 'new' }"
            :aria-pressed="regMode === 'new' ? 'true' : 'false'"
            @click="regMode = 'new'"
          >
            新規生徒として追加
          </button>
        </div>

        <div v-if="regMode === 'existing'" class="form-row">
          <div class="form-field">
            <label for="targetStudentSelect">対象生徒を選択</label>
            <select id="targetStudentSelect" v-model="targetId" class="form-control">
              <option v-for="s in state.students" :key="s.id" :value="s.id">
                {{ s.id }} - {{ s.name }} ({{ s.registered ? "〇 登録済" : "ー 未登録" }})
              </option>
            </select>
          </div>
          <button
            type="button"
            class="primary-pill-btn sm"
            :disabled="saving || alreadySaved || !selectedStudent"
            @click="requestSaveToExisting"
          >
            {{ alreadySaved ? "反映済み ✓" : saving ? "反映中…" : "管理画面に反映する" }}
          </button>
        </div>

        <div v-else class="form-row">
          <div class="form-field">
            <label for="diagNewStudentId">学籍番号</label>
            <input id="diagNewStudentId" v-model="newId" type="text" class="form-control" maxlength="6" />
          </div>
          <div class="form-field">
            <label for="diagNewStudentName">名前</label>
            <input id="diagNewStudentName" v-model="newName" type="text" class="form-control" placeholder="例：山田 花子" />
          </div>
          <button type="button" class="primary-pill-btn sm" :disabled="saving || savedNew" @click="saveAsNew">
            {{ savedNew ? "登録済み ✓" : saving ? "登録中…" : "生徒を追加して登録" }}
          </button>
        </div>
      </div>

      <ConfirmDialog
        :open="confirmOverwrite"
        title="診断結果の上書き"
        :message="selectedStudent ? `${selectedStudent.id} ${selectedStudent.name} はすでにTIPI-Jスコアが登録されています。\n今回の結果で上書きしますか？` : ''"
        :confirm-label="saving ? '上書き中…' : '上書きする'"
        :busy="saving"
        @confirm="saveToExisting"
        @cancel="cancelOverwrite"
      />
    </div>
  </section>
</template>

<style scoped>
.own-save-error {
  color: #c62828;
}

.scale-btn.selected {
  border-color: #6872ff;
  background: #f0f1ff;
}
</style>
