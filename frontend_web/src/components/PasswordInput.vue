<script setup>
import { ref, useId } from "vue";

/**
 * パスワード入力欄。
 * - 右端の目のボタンで、入力した文字の表示 / 非表示を切り替える（Edge 独自の表示ボタンは CSS で消す）。
 * - Caps Lock がオンのまま入力していると、欄の下に知らせる。
 * v-model で値を受け渡す。id / autocomplete / aria-invalid / disabled などの属性は input にそのまま付く。
 */
defineOptions({ inheritAttrs: false });
defineProps({
  modelValue: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
});
defineEmits(["update:modelValue"]);

const visible = ref(false);
const capsLock = ref(false);
const capsId = useId();

function checkCapsLock(e) {
  if (typeof e.getModifierState === "function") capsLock.value = e.getModifierState("CapsLock");
}
</script>

<template>
  <div class="password-input">
    <div class="password-field">
      <input
        v-bind="$attrs"
        :value="modelValue"
        :type="visible ? 'text' : 'password'"
        :disabled="disabled"
        :aria-describedby="capsLock ? capsId : undefined"
        class="form-control"
        spellcheck="false"
        autocapitalize="off"
        @input="$emit('update:modelValue', $event.target.value)"
        @keydown="checkCapsLock"
        @keyup="checkCapsLock"
        @blur="capsLock = false"
      />
      <button
        type="button"
        class="password-toggle"
        :disabled="disabled"
        :aria-label="visible ? 'パスワードを隠す' : 'パスワードを表示'"
        :aria-pressed="visible"
        :title="visible ? 'パスワードを隠す' : 'パスワードを表示'"
        @click="visible = !visible"
      >
        <!-- 目（表示中は斜線なし、非表示中は斜線あり） -->
        <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" fill="none" stroke="currentColor"
          stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">
          <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Z" />
          <circle cx="12" cy="12" r="3" />
          <path v-if="!visible" d="M4 4l16 16" />
        </svg>
      </button>
    </div>
    <p v-if="capsLock" :id="capsId" class="caps-hint" role="status">Caps Lock がオンです</p>
  </div>
</template>

<style scoped>
.password-field {
  position: relative;
}

.password-field .form-control {
  width: 100%;
  box-sizing: border-box;
  padding: 12px 46px 12px 14px; /* 右側は目のボタンの分をあける */
}

/* Edge が自動で付ける表示ボタン・消去ボタンを消す（こちらの目のボタンと2個にならないように） */
.password-field .form-control::-ms-reveal,
.password-field .form-control::-ms-clear {
  display: none;
}

.password-toggle {
  position: absolute;
  top: 50%;
  right: 6px;
  transform: translateY(-50%);
  width: 36px;
  height: 36px;
  display: grid;
  place-items: center;
  border: none;
  border-radius: 10px;
  background: transparent;
  color: #8a86b8;
  cursor: pointer;
}

.password-toggle:hover:not(:disabled) {
  color: #5b5fd6;
  background: rgba(157, 139, 230, 0.12);
}

.password-toggle:focus-visible {
  outline: 2px solid #9d8be6;
  outline-offset: 1px;
}

.password-toggle:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.password-toggle[aria-pressed="true"] {
  color: #5b5fd6;
}

.caps-hint {
  margin: 6px 0 0;
  font-size: 12px;
  font-weight: 700;
  color: #b4690e;
}
</style>
