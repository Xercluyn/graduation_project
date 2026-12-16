import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import AuthPage from "../src/pages/AuthPage.vue";
import AppSidebar from "../src/components/AppSidebar.vue";
import { ui, state, navigate, checkSession, loadFromServer } from "../src/store.js";
import { installFakeApi } from "./fixtures/fakeApi.js";

let wrapper;
let api;
beforeEach(() => {
  api = installFakeApi();
  ui.user = null;
  ui.authChecked = false;
});
afterEach(() => {
  wrapper?.unmount();
  document.body.innerHTML = "";
  vi.unstubAllGlobals();
});

const VALID_SIGNUP = {
  authName: "山田 花子",
  authEmail: "Teacher@Example.com",
  authPassword: "password1",
  authConfirm: "password1",
};

async function fill(values) {
  for (const [id, value] of Object.entries(values)) {
    await wrapper.find(`#${id}`).setValue(value);
  }
}

describe("AuthPage", () => {
  it("login shows only email and password, and rejects an invalid email", async () => {
    wrapper = mount(AuthPage, { props: { mode: "login" } });
    expect(wrapper.find("h1").text()).toBe("ログイン");
    expect(wrapper.find("#authName").exists()).toBe(false);
    expect(wrapper.find("#authConfirm").exists()).toBe(false);

    navigate("login");
    await fill({ authEmail: "not-an-email", authPassword: "secret" });
    await wrapper.find("form").trigger("submit");
    expect(wrapper.find(".auth-error").text()).toContain("メールアドレス");
    expect(ui.page).toBe("login");
  });

  it("signup shows an error when the passwords do not match", async () => {
    wrapper = mount(AuthPage, { props: { mode: "signup" } });
    navigate("signup");
    await fill({
      authName: "山田 花子",
      authEmail: "teacher@example.com",
      authPassword: "password1",
      authConfirm: "password2",
    });
    await wrapper.find("form").trigger("submit");
    expect(wrapper.find(".auth-error").text()).toBe("確認用のパスワードが一致しません");
    expect(ui.page).toBe("signup");
  });

  it("a valid signup is sent to POST /api/auth/signup (without the confirmation) and moves home", async () => {
    wrapper = mount(AuthPage, { props: { mode: "signup" } });
    navigate("signup");
    await fill(VALID_SIGNUP);
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    const call = api.calls.find((c) => c.path === "/auth/signup");
    expect(call).toMatchObject({ method: "POST", body: { name: "山田 花子", email: "Teacher@Example.com", password: "password1" } });
    expect(call.body).not.toHaveProperty("confirm");
    expect(api.teachers).toEqual([{ id: 1, name: "山田 花子", email: "teacher@example.com" }]);
    expect(wrapper.find(".auth-error").exists()).toBe(false);
    expect(ui.page).toBe("home");
  });

  it("shows the server's message and stays on signup when the email is already registered", async () => {
    api.teachers.push({ id: 1, name: "先生", email: "teacher@example.com" });
    wrapper = mount(AuthPage, { props: { mode: "signup" } });
    navigate("signup");
    await fill(VALID_SIGNUP);
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find(".auth-error").text()).toBe("そのメールアドレスはすでに登録されています");
    expect(ui.page).toBe("signup");
    expect(wrapper.find(".auth-submit").attributes("disabled")).toBeUndefined();
  });

  it("shows the network error when the server cannot be reached", async () => {
    wrapper = mount(AuthPage, { props: { mode: "signup" } });
    navigate("signup");
    await fill(VALID_SIGNUP);
    api.failNetwork();
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    expect(wrapper.find(".auth-error").text()).toBe("サーバに接続できません");
    expect(ui.page).toBe("signup");
  });

  it("signup logs in and loads the data", async () => {
    api.logOut();
    wrapper = mount(AuthPage, { props: { mode: "signup" } });
    navigate("signup");
    await fill(VALID_SIGNUP);
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(ui.user).toEqual({ id: 1, name: "山田 花子", email: "teacher@example.com" });
    expect(api.calls.some((c) => c.path === "/state")).toBe(true);
  });
});

describe("login", () => {
  async function submitLogin(email, password) {
    wrapper = mount(AuthPage, { props: { mode: "login" } });
    navigate("login");
    await fill({ authEmail: email, authPassword: password });
    await wrapper.find("form").trigger("submit");
    await flushPromises();
  }

  beforeEach(() => {
    api.logOut();
    api.addTeacher({ name: "山田 花子", email: "teacher@example.com", password: "password1" });
  });

  it("the right password is checked by the server, logs in, loads the data and moves home", async () => {
    await submitLogin("Teacher@Example.com", "password1");
    expect(api.calls.find((c) => c.path === "/auth/login")).toMatchObject({
      method: "POST",
      body: { email: "Teacher@Example.com", password: "password1" },
    });
    expect(ui.user).toMatchObject({ name: "山田 花子" });
    expect(state.students.length).toBeGreaterThan(0);
    expect(ui.page).toBe("home");
  });

  it("a wrong password shows the server's message and stays on login", async () => {
    await submitLogin("teacher@example.com", "wrong-password");
    expect(wrapper.find(".auth-error").text()).toBe("メールアドレスまたはパスワードが正しくありません");
    expect(ui.user).toBeNull();
    expect(ui.page).toBe("login");
  });
});

describe("session", () => {
  it("checkSession reads the logged-in user, or null after logout", async () => {
    expect(await checkSession()).toMatchObject({ name: "テスト 先生" });
    api.logOut();
    expect(await checkSession()).toBeNull();
    expect(ui.authChecked).toBe(true);
  });

  it("when logged out, pages other than login / signup go to login", async () => {
    api.logOut();
    await checkSession();
    navigate("students");
    expect(ui.page).toBe("login");
    navigate("signup");
    expect(ui.page).toBe("signup");
  });

  it("logout ends the session on the server and clears the data on screen", async () => {
    await checkSession();
    await loadFromServer();
    expect(state.students.length).toBeGreaterThan(0);
    navigate("home");
    wrapper = mount(AppSidebar);
    expect(wrapper.find(".sidebar-user").text()).toContain("テスト 先生");

    await wrapper.find(".logout-btn").trigger("click");
    await flushPromises();
    expect(api.calls.some((c) => c.method === "POST" && c.path === "/auth/logout")).toBe(true);
    expect(api.user()).toBeNull();
    expect(ui.user).toBeNull();
    expect(state.students).toEqual([]);
    expect(state.history).toEqual([]);
    expect(ui.page).toBe("login");
  });

  it("a 401 during use (expired session) goes back to login", async () => {
    await checkSession();
    navigate("students");
    api.logOut();
    await expect(loadFromServer()).rejects.toThrow("ログインしてください");
    expect(ui.user).toBeNull();
    expect(state.students).toEqual([]);
    expect(ui.page).toBe("login");
  });

  it("switching mode clears the form", async () => {
    wrapper = mount(AuthPage, { props: { mode: "signup" } });
    await fill({ authEmail: "teacher@example.com" });
    await wrapper.setProps({ mode: "login" });
    expect(wrapper.find("#authEmail").element.value).toBe("");
  });
});

describe("password field", () => {
  it("the eye button shows and hides the password (each field on its own)", async () => {
    wrapper = mount(AuthPage, { props: { mode: "signup" } });
    const password = () => wrapper.find("#authPassword");
    const confirm = () => wrapper.find("#authConfirm");
    const [eye] = wrapper.findAll(".password-toggle");
    expect(password().attributes("type")).toBe("password");
    expect(eye.attributes("aria-label")).toBe("パスワードを表示");

    await eye.trigger("click");
    expect(password().attributes("type")).toBe("text");
    expect(eye.attributes("aria-pressed")).toBe("true");
    expect(eye.attributes("aria-label")).toBe("パスワードを隠す");
    expect(confirm().attributes("type")).toBe("password");

    await password().setValue("password1");
    await eye.trigger("click");
    expect(password().attributes("type")).toBe("password");
    expect(password().element.value).toBe("password1");
  });

  it("the eye button does not submit the form", async () => {
    wrapper = mount(AuthPage, { props: { mode: "login" } });
    await wrapper.find(".password-toggle").trigger("click");
    await flushPromises();
    expect(api.calls).toHaveLength(0);
  });
});

describe("server down", () => {
  it("an empty 500 from the dev proxy reads as サーバに接続できません", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 500, text: async () => "" })));
    wrapper = mount(AuthPage, { props: { mode: "signup" } });
    navigate("signup");
    await fill(VALID_SIGNUP);
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".auth-error").text()).toBe("サーバに接続できません");
  });
});

describe("field errors", () => {
  it("marks the field with the problem, moves the cursor there, and clears the mark when edited", async () => {
    wrapper = mount(AuthPage, { props: { mode: "signup" }, attachTo: document.body });
    await fill({ authName: "山田 花子", authEmail: "not-an-email", authPassword: "password1", authConfirm: "password1" });
    await wrapper.find("form").trigger("submit");
    await flushPromises();

    const email = wrapper.find("#authEmail");
    expect(email.attributes("aria-invalid")).toBe("true");
    expect(wrapper.find("#authName").attributes("aria-invalid")).toBeUndefined();
    expect(document.activeElement).toBe(email.element);

    await email.setValue("teacher@example.com");
    expect(email.attributes("aria-invalid")).toBeUndefined();
  });

  it("a duplicate email from the server marks the email field", async () => {
    api.teachers.push({ id: 1, name: "先生", email: "teacher@example.com" });
    wrapper = mount(AuthPage, { props: { mode: "signup" }, attachTo: document.body });
    await fill(VALID_SIGNUP);
    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(wrapper.find("#authEmail").attributes("aria-invalid")).toBe("true");
  });

  it("a mismatched confirmation is reported only on submit, on the confirmation field", async () => {
    wrapper = mount(AuthPage, { props: { mode: "signup" }, attachTo: document.body });
    await fill({ authName: "山田 花子", authEmail: "teacher@example.com", authPassword: "password1", authConfirm: "passw" });
    expect(wrapper.find(".auth-error").exists()).toBe(false);
    expect(wrapper.text()).not.toContain("一致して");

    await wrapper.find("form").trigger("submit");
    await flushPromises();
    expect(wrapper.find(".auth-error").text()).toBe("確認用のパスワードが一致しません");
    expect(wrapper.find("#authConfirm").attributes("aria-invalid")).toBe("true");
  });

  it("the inputs are disabled while sending", async () => {
    wrapper = mount(AuthPage, { props: { mode: "signup" } });
    await fill(VALID_SIGNUP);
    await wrapper.find("form").trigger("submit");
    expect(wrapper.find("#authEmail").attributes("disabled")).toBeDefined();
    expect(wrapper.find("#authPassword").attributes("disabled")).toBeDefined();
    await flushPromises();
  });

  it("warns when Caps Lock is on", async () => {
    wrapper = mount(AuthPage, { props: { mode: "login" } });
    const input = wrapper.find("#authPassword");
    const event = new KeyboardEvent("keydown", { key: "A" });
    Object.defineProperty(event, "getModifierState", { value: (k) => k === "CapsLock" });
    input.element.dispatchEvent(event);
    await wrapper.vm.$nextTick();
    expect(wrapper.find(".caps-hint").text()).toBe("Caps Lock がオンです");
    await input.trigger("blur");
    expect(wrapper.find(".caps-hint").exists()).toBe(false);
  });
});

describe("toast", () => {
  it("error toasts stay longer and are marked as errors", async () => {
    vi.useFakeTimers();
    try {
      const { showToast, TOAST_MS } = await import("../src/store.js");
      showToast("保存しました");
      expect(ui.toast.error).toBe(false);
      vi.advanceTimersByTime(TOAST_MS + 1);
      expect(ui.toast.visible).toBe(false);

      showToast("サーバに接続できません", { error: true });
      vi.advanceTimersByTime(TOAST_MS + 1);
      expect(ui.toast.visible).toBe(true);
      expect(ui.toast.error).toBe(true);
      vi.advanceTimersByTime(5000);
      expect(ui.toast.visible).toBe(false);
    } finally {
      vi.useRealTimers();
    }
  });
});
