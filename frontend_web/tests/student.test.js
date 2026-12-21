import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import AuthPage from "../src/pages/AuthPage.vue";
import AppSidebar from "../src/components/AppSidebar.vue";
import DiagnosisPage from "../src/pages/DiagnosisPage.vue";
import { ui, state, navigate, studentLogin } from "../src/store.js";
import { installFakeApi } from "./fixtures/fakeApi.js";

// 251020 (清水 杏) is on the sample roster without TIPI-J scores.
const SID = "251020";
const PASSWORD = "student-pass";

let wrapper;
let api;
beforeEach(() => {
  api = installFakeApi();
  api.logOut();
  ui.user = null;
  ui.authChecked = true;
  state.students = [];
  state.history = [];
  navigate("login");
});
afterEach(() => {
  wrapper?.unmount();
  wrapper = null;
  document.body.innerHTML = "";
  vi.unstubAllGlobals();
});

async function fill(values) {
  for (const [id, value] of Object.entries(values)) {
    await wrapper.find(`#${id}`).setValue(value);
  }
}

describe("student login screen", () => {
  it("switches between the teacher and student forms", async () => {
    wrapper = mount(AuthPage, { props: { mode: "login" } });
    expect(wrapper.find("#authEmail").exists()).toBe(true);
    expect(wrapper.find("#authStudentId").exists()).toBe(false);

    const studentTab = wrapper.findAll(".role-tab")[1];
    expect(studentTab.text()).toBe("生徒");
    await studentTab.trigger("click");
    expect(ui.page).toBe("student-login");

    await wrapper.setProps({ mode: "student-login" });
    expect(wrapper.find("#authStudentId").exists()).toBe(true);
    expect(wrapper.find("#authEmail").exists()).toBe(false);
    expect(wrapper.find(".role-tab.active").text()).toBe("生徒");
  });

  it("signs up a student on the roster and opens only the diagnosis", async () => {
    navigate("student-signup");
    wrapper = mount(AuthPage, { props: { mode: "student-signup" } });
    await fill({ authStudentId: SID, authPassword: PASSWORD, authConfirm: PASSWORD });
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(ui.user).toMatchObject({ role: "student", id: SID, name: "清水 杏" });
    expect(ui.page).toBe("diagnosis");
    expect(api.calls.some((c) => c.path === "/state")).toBe(false);

    navigate("students");
    expect(ui.page).toBe("diagnosis");
  });

  it("shows the server's message for a 学籍番号 that is not on the roster", async () => {
    navigate("student-signup");
    wrapper = mount(AuthPage, { props: { mode: "student-signup" } });
    await fill({ authStudentId: "999999", authPassword: PASSWORD, authConfirm: PASSWORD });
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find(".auth-error").text()).toBe("この学籍番号は登録されていません。先生に確認してください");
    expect(wrapper.find("#authStudentId").attributes("aria-invalid")).toBe("true");
    expect(ui.user).toBe(null);
  });

  it("rejects a wrong password", async () => {
    api.addStudentAccount(SID, PASSWORD);
    navigate("student-login");
    wrapper = mount(AuthPage, { props: { mode: "student-login" } });
    await fill({ authStudentId: SID, authPassword: "wrong-pass" });
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".auth-error").text()).toBe("学籍番号またはパスワードが正しくありません");
    expect(ui.user).toBe(null);
  });
});

describe("logged in as a student", () => {
  beforeEach(async () => {
    api.addStudentAccount(SID, PASSWORD);
    expect(await studentLogin({ id: SID, password: PASSWORD })).toBe(null);
    navigate("diagnosis");
  });

  it("the sidebar shows only the TIPI-J diagnosis", () => {
    wrapper = mount(AppSidebar);
    const items = wrapper.findAll(".nav-item");
    expect(items).toHaveLength(1);
    expect(items[0].text()).toContain("TIPI-J診断");
  });

  it("saves the result to the student's own record and shows it, without the register panel", async () => {
    wrapper = mount(DiagnosisPage);
    await wrapper.find(".center-action button").trigger("click");
    for (let i = 0; i < 10; i++) await wrapper.findAll(".scale-btn")[3].trigger("click");
    await flushPromises();

    const save = api.calls.find((c) => c.method === "PUT" && c.path === "/student/scores");
    expect(save).toBeTruthy();
    expect(Object.keys(save.body.scores).sort()).toEqual(["A", "C", "E", "N", "O"]);
    expect(wrapper.text()).toContain("結果を保存しました");
    expect(wrapper.find("#targetStudentSelect").exists()).toBe(false);
    expect(wrapper.find(".score-bar-row").exists()).toBe(true);
    expect(ui.user.registered).toBe(true);
    expect(api.db.students.find((s) => s.id === SID).registered).toBe(true);
  });
});
