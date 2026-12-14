import { describe, it, expect, beforeEach } from "vitest";
import { mount } from "@vue/test-utils";
import { nextTick } from "vue";
import { state, ui } from "../src/store.js";
import { createSampleState } from "../src/lib/sampleData.js";
import HomePage from "../src/pages/HomePage.vue";
import HistoryPage from "../src/pages/HistoryPage.vue";

beforeEach(async () => {
  localStorage.clear();
  Object.assign(state, createSampleState());
  ui.latestGroupingId = null;
  ui.page = "home";
  await nextTick();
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

  it("creates a grouping, saves it to the history and shows the latest result", async () => {
    const wrapper = mount(HomePage);
    const before = state.history.length;
    expect(wrapper.find(".result-panel").exists()).toBe(false);

    await wrapper.find("input.group-size-input").setValue("4");
    await wrapper.find("button.primary-pill-btn").trigger("click");

    expect(state.history.length).toBe(before + 1);
    expect(state.history[0].groupSize).toBe(4);
    expect(ui.toast.message).toBe("バランスの良いグループを作成し、履歴に保存しました");
    const panel = wrapper.find(".result-panel");
    expect(panel.exists()).toBe(true);
    expect(panel.findAll(".group-box")).toHaveLength(4);
    expect(panel.text()).toContain("対象 16名 ｜ 4人制（全4班）");

    await panel.find("button.secondary-btn").trigger("click");
    expect(ui.page).toBe("history");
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
    wrapper.unmount();
  });

  it("shows the empty state when there is no history", async () => {
    state.history = [];
    const wrapper = mount(HistoryPage);
    expect(wrapper.text()).toContain("まだグループ分け履歴はありません");
    expect(wrapper.find("button.history-card").exists()).toBe(false);
  });
});
