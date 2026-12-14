import { describe, expect, it } from "vitest";
import { scoreAnswers, isValidScores, TIPI_QUESTIONS } from "../src/lib/tipi.js";
import { buildBalancedGroups, parseGroupSize, shuffle } from "../src/lib/grouping.js";
import { loadState, sanitizeState, saveState, STORAGE_KEY } from "../src/lib/storage.js";

function fakeStorage(initial = {}) {
  const data = { ...initial };
  return { getItem: (k) => data[k] ?? null, setItem: (k, v) => (data[k] = String(v)), data };
}

describe("scoreAnswers", () => {
  it("averages each trait's two items with reversed items as 8 - answer", () => {
    // all 7: normal items 7, reversed items 1 → every trait (one normal + one reversed) = 4.0,
    // except N, whose pair is item 4 (normal) and item 9 (reversed): also 4.0
    expect(scoreAnswers(Array(10).fill(7))).toEqual({ E: 4, A: 4, C: 4, N: 4, O: 4 });
    // highest possible extraversion: item 1 = 7, item 6 (reversed) = 1
    const a = Array(10).fill(4);
    a[0] = 7;
    a[5] = 1;
    expect(scoreAnswers(a).E).toBe(7);
  });

  it("rejects missing or out-of-range answers", () => {
    expect(() => scoreAnswers(Array(9).fill(4))).toThrow();
    expect(() => scoreAnswers([...Array(9).fill(4), null])).toThrow();
    expect(() => scoreAnswers([...Array(9).fill(4), 8])).toThrow();
  });

  it("has two items per trait", () => {
    for (const k of ["E", "A", "C", "N", "O"]) {
      expect(TIPI_QUESTIONS.filter((q) => q.trait === k)).toHaveLength(2);
    }
  });
});

describe("parseGroupSize", () => {
  it.each([
    ["5", 5], [2, 2], [10, 10], ["1", null], ["11", null], ["4.5", null], ["", null], ["abc", null],
  ])("%s → %s", (raw, expected) => expect(parseGroupSize(raw)).toBe(expected));
});

describe("buildBalancedGroups", () => {
  const people = (n) =>
    Array.from({ length: n }, (_, i) => ({ id: String(i), name: `p${i}`, scores: { E: 1 + (i % 7), A: 4, C: 4, N: 4, O: 4 } }));

  it("uses everyone once and keeps sizes within one", () => {
    for (const [n, size] of [[16, 5], [31, 4], [7, 2], [3, 10]]) {
      const groups = buildBalancedGroups(people(n), size);
      expect(groups).toHaveLength(Math.ceil(n / size));
      const ids = groups.flatMap((g) => g.members.map((m) => m.id));
      expect(new Set(ids).size).toBe(n);
      const sizes = groups.map((g) => g.members.length);
      expect(Math.max(...sizes) - Math.min(...sizes)).toBeLessThanOrEqual(1);
      expect(Math.max(...sizes)).toBeLessThanOrEqual(size);
    }
  });

  it("shuffle keeps all items", () => {
    expect(shuffle([1, 2, 3, 4]).sort()).toEqual([1, 2, 3, 4]);
  });
});

describe("storage", () => {
  it("falls back to sample data on corrupt or missing state", () => {
    expect(loadState(fakeStorage()).students).toHaveLength(40);
    expect(loadState(fakeStorage({ [STORAGE_KEY]: "{not json" })).students).toHaveLength(40);
  });

  it("drops invalid students and scores, and ignores the removed course field", () => {
    const clean = sanitizeState({
      course: "ITエンジニア",
      groupSize: 99,
      students: [
        { id: "251001", name: "A", registered: true, scores: { E: 4, A: 4, C: 4, N: 4, O: 4 } },
        { id: "251002", name: "B", registered: true, scores: { E: 9 } },
        { name: "no id" },
      ],
      history: [],
    });
    expect(clean).not.toHaveProperty("course");
    expect(clean.groupSize).toBe(5);
    expect(clean.students).toHaveLength(2);
    expect(clean.students[1]).toMatchObject({ registered: false, scores: null });
    expect(isValidScores(clean.students[0].scores)).toBe(true);
  });

  it("round-trips through save and load", () => {
    const storage = fakeStorage();
    const state = loadState(storage);
    state.groupSize = 4;
    saveState(state, storage);
    expect(loadState(storage).groupSize).toBe(4);
  });
});
