import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { mount } from "@vue/test-utils";
import { nextTick } from "vue";
import StudentsPage from "../src/pages/StudentsPage.vue";
import { state } from "../src/store.js";
import { createSampleState } from "../src/lib/sampleData.js";

function resetState() {
  localStorage.clear();
  const fresh = createSampleState();
  for (const key of Object.keys(state)) delete state[key];
  Object.assign(state, fresh);
}

let wrapper;
beforeEach(() => {
  resetState();
  wrapper = mount(StudentsPage, { attachTo: document.body });
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = "";
});

const rows = () => wrapper.findAll(".student-table tbody tr:not(.empty-row)");

describe("StudentsPage", () => {
  it("has exactly 4 header cells and no TIPI-J傾向 column", () => {
    const ths = wrapper.findAll(".student-table thead th");
    expect(ths.map((th) => th.text())).toEqual(["学籍番号", "名前", "登録情報", "編集"]);
    expect(wrapper.find(".student-table").text()).not.toContain("TIPI-J傾向");
  });

  it("registered filter shows only registered students", async () => {
    const pill = wrapper.findAll(".filter-pill").find((b) => b.text().startsWith("登録済"));
    await pill.trigger("click");
    expect(pill.attributes("aria-pressed")).toBe("true");
    const expected = state.students.filter((s) => s.registered).length;
    expect(expected).toBeGreaterThan(0);
    expect(rows()).toHaveLength(expected);
    rows().forEach((r) => expect(r.find(".status-mark.yes").exists()).toBe(true));
  });

  it("shows the empty state when search matches nothing", async () => {
    await wrapper.find(".search-input").setValue("zzz-none");
    expect(rows()).toHaveLength(0);
    expect(wrapper.text()).toContain("該当する生徒がいません");
  });

  it("adding a student with a bad id shows an inline error and does not add", async () => {
    const before = state.students.length;
    await wrapper.findAll("button").find((b) => b.text().includes("生徒を追加")).trigger("click");
    const dialog = wrapper.find('[role="dialog"]');
    expect(dialog.text()).toContain("生徒を追加");
    await dialog.find("#formStudentId").setValue("12ab");
    await dialog.find("#formStudentName").setValue("テスト 太郎");
    await dialog.find("form").trigger("submit");
    const alert = wrapper.find('p[role="alert"]');
    expect(alert.exists()).toBe(true);
    expect(alert.text()).toContain("6桁");
    expect(state.students.length).toBe(before);
    expect(wrapper.find('[role="dialog"]').exists()).toBe(true);
  });

  it("adds a valid student and closes the modal", async () => {
    const before = state.students.length;
    await wrapper.findAll("button").find((b) => b.text().includes("生徒を追加")).trigger("click");
    await wrapper.find("#formStudentName").setValue("テスト 花子");
    await wrapper.find("form").trigger("submit");
    expect(state.students.length).toBe(before + 1);
    expect(state.students.at(-1)).toMatchObject({ id: "251041", name: "テスト 花子", registered: false });
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });

  it("deleting through the confirm dialog removes the student", async () => {
    const target = state.students[0];
    await wrapper.find(`button[aria-label="${target.name}を削除"]`).trigger("click");
    const dialog = wrapper.find('[role="dialog"]');
    expect(dialog.text()).toContain(`${target.id} ${target.name} を削除しますか？`);
    await dialog.findAll("button").find((b) => b.text() === "削除する").trigger("click");
    await nextTick();
    expect(state.students.some((s) => s.id === target.id)).toBe(false);
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });
});
