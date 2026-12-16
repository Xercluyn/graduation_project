import { describe, it, expect, beforeEach, afterEach, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import DiagnosisPage from "../src/pages/DiagnosisPage.vue";
import { state, loadFromServer } from "../src/store.js";
import { installFakeApi } from "./fixtures/fakeApi.js";
import { TRAITS, scoreAnswers } from "../src/lib/tipi.js";

let api;
async function resetState() {
  api = installFakeApi();
  await loadFromServer();
}

async function startDiagnosis(wrapper) {
  await wrapper.find(".primary-pill-btn").trigger("click");
}

async function clickAnswer(wrapper, value) {
  await wrapper.findAll(".scale-btn")[value - 1].trigger("click");
}

const ANSWERS = [5, 3, 6, 2, 7, 4, 6, 2, 5, 1];

describe("DiagnosisPage", () => {
  beforeEach(resetState);
  afterEach(() => vi.unstubAllGlobals());

  it("shows the result view with five coloured score rows after 10 answers", async () => {
    const wrapper = mount(DiagnosisPage);
    await startDiagnosis(wrapper);
    expect(wrapper.text()).toContain("質問 1 / 10");
    expect(wrapper.find(".progress-track").attributes("aria-valuenow")).toBe("0");

    for (const a of ANSWERS) await clickAnswer(wrapper, a);

    expect(wrapper.text()).toContain("DIAGNOSIS COMPLETE");
    const rows = wrapper.findAll(".score-bar-row");
    expect(rows).toHaveLength(5);
    const expected = scoreAnswers(ANSWERS);
    TRAITS.forEach((t, i) => {
      expect(rows[i].classes()).toContain(`trait-${t.key}`);
      expect(rows[i].find(".score-value").text()).toBe(expected[t.key].toFixed(1));
    });
    expect(wrapper.find("svg[role='img']").attributes("aria-label")).toContain(`外向性 ${expected.E.toFixed(1)}`);
  });

  it("marks the earlier answer as selected when going back", async () => {
    const wrapper = mount(DiagnosisPage);
    await startDiagnosis(wrapper);
    const prevBtn = () => wrapper.findAll(".question-nav button")[0];
    expect(prevBtn().attributes("disabled")).toBeDefined();

    await clickAnswer(wrapper, 3);
    expect(wrapper.text()).toContain("質問 2 / 10");
    expect(wrapper.text()).toContain("10%");
    expect(wrapper.findAll(".scale-btn.selected")).toHaveLength(0);

    await prevBtn().trigger("click");
    expect(wrapper.text()).toContain("質問 1 / 10");
    const buttons = wrapper.findAll(".scale-btn");
    expect(buttons[2].classes()).toContain("selected");
    expect(buttons[2].attributes("aria-pressed")).toBe("true");
    expect(wrapper.findAll(".scale-btn.selected")).toHaveLength(1);
  });

  it("registers the result to an existing student", async () => {
    const wrapper = mount(DiagnosisPage);
    await startDiagnosis(wrapper);
    for (const a of ANSWERS) await clickAnswer(wrapper, a);

    const target = state.students.find((s) => !s.registered);
    await wrapper.find("#targetStudentSelect").setValue(target.id);
    const saveBtn = wrapper.findAll("button").find((b) => b.text() === "管理画面に反映する");
    await saveBtn.trigger("click");
    await flushPromises();

    expect(api.calls.at(-1)).toEqual({
      method: "PUT",
      path: `/students/${target.id}/scores`,
      body: { scores: scoreAnswers(ANSWERS) },
    });

    const updated = state.students.find((s) => s.id === target.id);
    expect(updated.registered).toBe(true);
    expect(updated.scores).toEqual(scoreAnswers(ANSWERS));
  });

  it("adds a new student with the result", async () => {
    const wrapper = mount(DiagnosisPage);
    await startDiagnosis(wrapper);
    for (const a of ANSWERS) await clickAnswer(wrapper, a);

    const tabs = wrapper.findAll(".mode-tab");
    await tabs[1].trigger("click");
    expect(tabs[1].attributes("aria-pressed")).toBe("true");
    const id = wrapper.find("#diagNewStudentId").element.value;
    expect(id).toMatch(/^\d{6}$/);
    await wrapper.find("#diagNewStudentName").setValue("テスト 太郎");
    await wrapper.findAll("button").find((b) => b.text() === "生徒を追加して登録").trigger("click");
    await flushPromises();

    const added = state.students.find((s) => s.id === id);
    expect(added).toMatchObject({ name: "テスト 太郎", registered: true, scores: scoreAnswers(ANSWERS) });
    expect(wrapper.find("#diagNewStudentName").element.value).toBe("");
  });

  it("asks before overwriting a student who already has scores, and cancel keeps the old scores", async () => {
    const wrapper = mount(DiagnosisPage);
    await startDiagnosis(wrapper);
    for (const a of ANSWERS) await clickAnswer(wrapper, a);

    const target = state.students.find((s) => s.registered);
    const before = { ...target.scores };
    await wrapper.find("#targetStudentSelect").setValue(target.id);
    const saveBtn = () => wrapper.findAll("button").find((b) => b.text() === "管理画面に反映する");
    await saveBtn().trigger("click");
    await flushPromises();

    expect(wrapper.find("[role='dialog']").text()).toContain("上書きしますか");
    expect(api.calls.some((c) => c.method === "PUT")).toBe(false);

    await wrapper.findAll("[role='dialog'] button").find((b) => b.text() === "キャンセル").trigger("click");
    expect(wrapper.find("[role='dialog']").exists()).toBe(false);
    expect(state.students.find((s) => s.id === target.id).scores).toEqual(before);

    await saveBtn().trigger("click");
    await wrapper.findAll("[role='dialog'] button").find((b) => b.text() === "上書きする").trigger("click");
    await flushPromises();
    expect(state.students.find((s) => s.id === target.id).scores).toEqual(scoreAnswers(ANSWERS));
  });

  it("after saving, the button reads 反映済み and is disabled until another student is chosen", async () => {
    const wrapper = mount(DiagnosisPage);
    await startDiagnosis(wrapper);
    for (const a of ANSWERS) await clickAnswer(wrapper, a);

    const [first, second] = state.students.filter((s) => !s.registered);
    await wrapper.find("#targetStudentSelect").setValue(first.id);
    await wrapper.findAll("button").find((b) => b.text() === "管理画面に反映する").trigger("click");
    await flushPromises();

    const done = wrapper.findAll("button").find((b) => b.text() === "反映済み ✓");
    expect(done.attributes("disabled")).toBeDefined();

    await wrapper.find("#targetStudentSelect").setValue(second.id);
    const again = wrapper.findAll("button").find((b) => b.text() === "管理画面に反映する");
    expect(again.attributes("disabled")).toBeUndefined();
  });

  it("after adding a new student, the button reads 登録済み until a new name is typed", async () => {
    const wrapper = mount(DiagnosisPage);
    await startDiagnosis(wrapper);
    for (const a of ANSWERS) await clickAnswer(wrapper, a);
    await wrapper.findAll(".mode-tab")[1].trigger("click");
    await wrapper.find("#diagNewStudentName").setValue("テスト 花子");
    await wrapper.findAll("button").find((b) => b.text() === "生徒を追加して登録").trigger("click");
    await flushPromises();

    expect(wrapper.findAll("button").find((b) => b.text() === "登録済み ✓").attributes("disabled")).toBeDefined();
    await wrapper.find("#diagNewStudentName").setValue("テスト 次郎");
    expect(wrapper.findAll("button").find((b) => b.text() === "生徒を追加して登録").attributes("disabled")).toBeUndefined();
  });
});
