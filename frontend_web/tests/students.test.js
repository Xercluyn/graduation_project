import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import StudentsPage from "../src/pages/StudentsPage.vue";
import { state, ui, loadFromServer } from "../src/store.js";
import { installFakeApi } from "./fixtures/fakeApi.js";

let api;
async function resetState() {
  api = installFakeApi();
  await loadFromServer();
}

let wrapper;
beforeEach(async () => {
  await resetState();
  wrapper = mount(StudentsPage, { attachTo: document.body });
});
afterEach(() => {
  wrapper.unmount();
  document.body.innerHTML = "";
  vi.unstubAllGlobals();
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
    await flushPromises();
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
    await flushPromises();
    expect(api.calls.at(-1)).toMatchObject({ method: "POST", path: "/students" });
    expect(state.students.length).toBe(before + 1);
    expect(state.students.at(-1)).toMatchObject({ id: "251041", name: "テスト 花子", registered: false });
    expect(api.db.students.at(-1)).toMatchObject({ id: "251041", name: "テスト 花子" });
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });

  it("deleting through the confirm dialog removes the student", async () => {
    const target = state.students[0];
    await wrapper.find(`button[aria-label="${target.name}を削除"]`).trigger("click");
    const dialog = wrapper.find('[role="dialog"]');
    expect(dialog.text()).toContain(`${target.id} ${target.name} を削除しますか？`);
    await dialog.findAll("button").find((b) => b.text() === "削除する").trigger("click");
    await flushPromises();
    expect(api.calls.at(-1)).toMatchObject({ method: "DELETE", path: `/students/${target.id}` });
    expect(state.students.some((s) => s.id === target.id)).toBe(false);
    expect(api.db.students.some((s) => s.id === target.id)).toBe(false);
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });

  it("keeps the student and shows a toast when the server refuses the delete", async () => {
    const target = state.students[0];
    api.failNext(404, "対象の生徒が見つかりません");
    await wrapper.find(`button[aria-label="${target.name}を削除"]`).trigger("click");
    await wrapper.find('[role="dialog"]').findAll("button").find((b) => b.text() === "削除する").trigger("click");
    await flushPromises();
    expect(state.students.some((s) => s.id === target.id)).toBe(true);
    expect(ui.toast.message).toBe("対象の生徒が見つかりません");
    expect(ui.toast.error).toBe(true);
  });

  it("disables both dialog buttons while the delete is in flight", async () => {
    const target = state.students[0];
    await wrapper.find(`button[aria-label="${target.name}を削除"]`).trigger("click");
    await wrapper.find('[role="dialog"]').findAll("button").find((b) => b.text() === "削除する").trigger("click");
    const buttons = wrapper.find('[role="dialog"]').findAll(".modal-footer button");
    expect(buttons.map((b) => b.attributes("disabled"))).toEqual(["", ""]);
    expect(buttons[1].text()).toBe("削除中…");
    await flushPromises();
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
  });

  it("a new student is listed in student-id order, not at the end", async () => {
    // 先頭の 251001 を消してから 251001 を追加し直すと、末尾ではなく先頭に並ぶ
    const first = state.students[0];
    expect(first.id).toBe("251001");
    await wrapper.find(`button[aria-label="${first.name}を削除"]`).trigger("click");
    await wrapper.find('[role="dialog"]').findAll("button").find((b) => b.text() === "削除する").trigger("click");
    await flushPromises();

    await wrapper.find(".page-head-row .primary-pill-btn").trigger("click");
    await wrapper.find("#formStudentId").setValue("251001");
    await wrapper.find("#formStudentName").setValue("順番 確認");
    await wrapper.find('[role="dialog"] form').trigger("submit");
    await flushPromises();

    const ids = state.students.map((s) => s.id);
    expect(ids[0]).toBe("251001");
    expect(ids).toEqual([...ids].sort());
    expect(wrapper.find("tbody tr td").text()).toBe("251001");
  });

  it("changing a student's id keeps the list in student-id order", async () => {
    const target = state.students[0];
    await wrapper.find(`button[aria-label="${target.name}を編集"]`).trigger("click");
    await wrapper.find("#formStudentId").setValue("259999");
    await wrapper.find('[role="dialog"] form').trigger("submit");
    await flushPromises();
    expect(state.students.at(-1).id).toBe("259999");
  });

  it("shows 読み込み中 instead of the empty message while loading", async () => {
    ui.loading = true;
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".empty-row").text()).toBe("読み込み中…");
    ui.loading = false;
  });

  it("shows the server's message inline when the id is taken on the server", async () => {
    await wrapper.findAll("button").find((b) => b.text().includes("生徒を追加")).trigger("click");
    await wrapper.find("#formStudentName").setValue("テスト 次郎");
    api.failNext(409, "その学籍番号はすでに使用されています");
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(wrapper.find('p[role="alert"]').text()).toBe("その学籍番号はすでに使用されています");
    expect(wrapper.find('[role="dialog"]').exists()).toBe(true);
  });

  it("edits a student through PUT /api/students/{id}, including an id change", async () => {
    const target = state.students[20];
    await wrapper.find(`button[aria-label="${target.name}を編集"]`).trigger("click");
    await wrapper.find("#formStudentId").setValue("259999");
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(api.calls.at(-1)).toMatchObject({ method: "PUT", path: `/students/${target.id}`, body: { id: "259999" } });
    // 学籍番号順に並び直すので、位置ではなく学籍番号で探す
    expect(state.students.find((s) => s.id === "259999")).toMatchObject({ name: target.name });
    expect(state.students.some((s) => s.id === target.id)).toBe(false);
  });
});
