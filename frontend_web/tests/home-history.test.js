import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import { state, ui, loadFromServer, setGroupSize, createGrouping, GROUP_SIZE_SAVE_DELAY } from "../src/store.js";
import { installFakeApi } from "./fixtures/fakeApi.js";
import HomePage from "../src/pages/HomePage.vue";
import HistoryPage from "../src/pages/HistoryPage.vue";

let api;
beforeEach(async () => {
  api = installFakeApi();
  await loadFromServer();
  ui.latestGroupingId = null;
  ui.page = "home";
  await flushPromises();
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("loadFromServer", () => {
  it("fills the state from GET /api/state", () => {
    expect(api.calls[0]).toMatchObject({ method: "GET", path: "/state" });
    expect(state.students).toHaveLength(40);
    expect(state.history).toHaveLength(1);
    expect(state.groupSize).toBe(5);
  });

  it("rejects with the connection message when the server is down", async () => {
    api.failNetwork();
    await expect(loadFromServer()).rejects.toThrow("サーバに接続できません");
    expect(ui.loading).toBe(false);
  });
});

describe("HomePage", () => {
  it("shows the invalid hint for an out-of-range group size", async () => {
    const wrapper = mount(HomePage);
    const input = wrapper.find("input.group-size-input");
    await input.setValue("11");
    const hint = wrapper.findAll(".stat-sub")[1];
    expect(hint.text()).toBe("2〜10人の整数で入力してください");
    expect(hint.classes()).toContain("invalid");
    expect(state.groupSize).toBe(5);

    await input.trigger("blur");
    expect(input.element.value).toBe("5");
    expect(hint.classes()).not.toContain("invalid");
  });

  it("updates state.groupSize and the hint for a valid size", async () => {
    const wrapper = mount(HomePage);
    await wrapper.find("input.group-size-input").setValue("4");
    expect(state.groupSize).toBe(4);
    const hint = wrapper.findAll(".stat-sub")[1];
    expect(hint.text()).toBe("登録済み16名 → 約4グループ");
    expect(hint.classes()).not.toContain("invalid");
  });

  it("creates a grouping on the server, adds it to the history and shows the latest result", async () => {
    const wrapper = mount(HomePage);
    const before = state.history.length;
    expect(wrapper.find(".result-panel").exists()).toBe(false);

    await wrapper.find("input.group-size-input").setValue("4");
    await wrapper.find("button.primary-pill-btn").trigger("click");
    await flushPromises();

    expect(api.calls.at(-1)).toMatchObject({ method: "POST", path: "/groupings", body: { groupSize: 4 } });
    expect(state.history.length).toBe(before + 1);
    expect(state.history[0].groupSize).toBe(4);
    expect(ui.toast.message).toBe("バランスの良いグループを作成し、履歴に保存しました");
    const panel = wrapper.find(".result-panel");
    expect(panel.exists()).toBe(true);
    expect(panel.findAll(".group-box")).toHaveLength(4);
    expect(panel.text()).toContain("対象 16名 ｜ 4人制（全4班）");
    expect(panel.find(".tier-badge").text()).toBe("基準 Tier 1");

    await panel.find("button.secondary-btn").trigger("click");
    expect(ui.page).toBe("history");
  });

  it("shows the server's error message when the grouping fails", async () => {
    const wrapper = mount(HomePage);
    const before = state.history.length;
    api.failNext(400, "グループ分けにはTIPI-J登録済みの生徒が2名以上必要です");
    await wrapper.find("button.primary-pill-btn").trigger("click");
    await flushPromises();
    expect(ui.toast.message).toBe("グループ分けにはTIPI-J登録済みの生徒が2名以上必要です");
    expect(state.history.length).toBe(before);
  });
});

describe("store grouping actions", () => {
  it("rejects an invalid size and too few registered students without a request", async () => {
    const calls = api.calls.length;
    expect(await createGrouping("1")).toEqual({ error: "グループ人数は2〜10人の整数で入力してください" });
    state.students = state.students.map((s) => ({ ...s, registered: false, scores: null }));
    expect(await createGrouping(5)).toEqual({ error: "グループ分けにはTIPI-J登録済みの生徒が2名以上必要です" });
    expect(api.calls.length).toBe(calls);
  });

  it("returns groups of the right sizes (16 people, size 5 → 4,4,4,4)", async () => {
    const { record } = await createGrouping(5);
    expect(record.groups.map((g) => g.members.length)).toEqual([4, 4, 4, 4]);
    expect(ui.latestGroupingId).toBe(record.id);
  });

  it("saves the group size once, after typing stops", async () => {
    vi.useFakeTimers();
    const calls = api.calls.length;
    setGroupSize("3");
    setGroupSize("4");
    setGroupSize("6");
    expect(state.groupSize).toBe(6);
    expect(api.calls.length).toBe(calls);
    await vi.advanceTimersByTimeAsync(GROUP_SIZE_SAVE_DELAY);
    const puts = api.calls.slice(calls);
    expect(puts).toEqual([{ method: "PUT", path: "/settings/group-size", body: { groupSize: 6 } }]);
    expect(api.db.groupSize).toBe(6);
  });
});

describe("HistoryPage", () => {
  it("lists history cards as buttons and opens the detail modal with averages", async () => {
    const wrapper = mount(HistoryPage, { attachTo: document.body });
    const cards = wrapper.findAll("button.history-card");
    expect(cards).toHaveLength(1);
    expect(cards[0].text()).toContain("5人グループ ｜ 参加 15名 ｜ 全3グループ");

    await cards[0].trigger("click");
    const modal = wrapper.find(".modal-card");
    expect(modal.find("h2").text()).toBe("2026/12/01 14:30 のグループ分け");
    expect(modal.text()).toContain("5人制 ／ 合計 15名 ／ 3グループ");
    expect(modal.findAll(".group-box")).toHaveLength(3);
    expect(modal.find(".group-averages").text()).toContain("外向性");
    // The demo record predates the server grouping: it has no layout, so no groups.json to download.
    expect(modal.find("a[download]").exists()).toBe(false);
    wrapper.unmount();
  });

  it("offers groups.json for a grouping made by the server", async () => {
    const { record } = await createGrouping(5);
    const wrapper = mount(HistoryPage, { attachTo: document.body });
    await wrapper.findAll("button.history-card")[0].trigger("click");
    const link = wrapper.find(".modal-card a[download]");
    expect(link.attributes("href")).toBe(`/api/groupings/${record.id}/groups.json`);
    expect(link.text()).toBe("groups.json をダウンロード");
    wrapper.unmount();
  });

  it("shows the empty state when there is no history", async () => {
    state.history = [];
    const wrapper = mount(HistoryPage);
    expect(wrapper.text()).toContain("まだグループ分け履歴はありません");
    expect(wrapper.find("button.history-card").exists()).toBe(false);
  });
});
