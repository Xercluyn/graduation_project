import { beforeEach, describe, expect, it } from "vitest";
import { flushPromises, mount } from "@vue/test-utils";
import { state, loadFromServer } from "../src/store.js";
import { installFakeApi } from "./fixtures/fakeApi.js";
import { GROUP_COLORS, assignSeats, groupColor, seatNumber, seatOrder } from "../src/lib/seating.js";
import SeatingPage from "../src/pages/SeatingPage.vue";

describe("seating lib", () => {
  it("has 40 seats in the three tables", () => {
    const seats = seatOrder();
    expect(seats).toHaveLength(40);
    expect(seats.filter((s) => s.table === 1)).toHaveLength(12);
    expect(seats.filter((s) => s.side === "top")).toHaveLength(4);
    expect(new Set(seats.map((s) => s.key)).size).toBe(40);
  });

  it("shows the last two digits of the student id without a leading zero", () => {
    expect(seatNumber("251001")).toBe("1");
    expect(seatNumber("251010")).toBe("10");
    expect(seatNumber("251039")).toBe("39");
    expect(seatNumber("251100")).toBe("0");
  });

  it("has 20 group colors and wraps after them", () => {
    expect(GROUP_COLORS).toHaveLength(20);
    expect(groupColor(20)).toBe(groupColor(0));
  });

  it("seats the groups in order, facing each other across the table", () => {
    const groups = [
      { name: "グループA", members: [{ id: "251001", name: "a" }, { id: "251002", name: "b" }, { id: "251003", name: "c" }] },
      { name: "グループB", members: [{ id: "251004", name: "d" }] },
    ];
    const { bySeat, overflow } = assignSeats(groups);
    expect(bySeat.get("1-left-1")).toMatchObject({ number: "1", groupIndex: 0 });
    expect(bySeat.get("1-right-1")).toMatchObject({ number: "2", groupIndex: 0 });
    expect(bySeat.get("1-left-2")).toMatchObject({ number: "3", groupIndex: 0 });
    expect(bySeat.get("1-right-2")).toMatchObject({ number: "4", groupIndex: 1, groupName: "グループB" });
    expect(overflow).toEqual([]);
  });

  it("puts students beyond 40 seats in overflow", () => {
    const members = Array.from({ length: 42 }, (_, i) => ({ id: String(251001 + i), name: `s${i}` }));
    const { bySeat, overflow } = assignSeats([{ name: "グループA", members }]);
    expect(bySeat.size).toBe(40);
    expect(overflow).toHaveLength(2);
  });
});

describe("SeatingPage", () => {
  beforeEach(async () => {
    installFakeApi();
    await loadFromServer();
    await flushPromises();
  });

  it("shows the latest grouping on the seats with each group's color", () => {
    const wrapper = mount(SeatingPage);
    const latest = state.history[0];
    const filled = wrapper.findAll(".seat:not(.empty)");
    const total = latest.groups.reduce((n, g) => n + g.members.length, 0);
    expect(filled).toHaveLength(Math.min(total, 40));
    expect(wrapper.findAll(".seat")).toHaveLength(40);
    expect(filled[0].text()).toBe(seatNumber(latest.groups[0].members[0].id));
    expect(filled[0].attributes("style")).toContain("background");
    expect(wrapper.findAll(".seating-legend li")).toHaveLength(latest.groups.length);
  });

  it("shows empty seats and a hint when there is no grouping yet", async () => {
    state.history = [];
    const wrapper = mount(SeatingPage);
    expect(wrapper.findAll(".seat.empty")).toHaveLength(40);
    expect(wrapper.text()).toContain("まだグループ分けがありません");
  });
});
