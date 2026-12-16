import { afterEach, describe, expect, it, vi } from "vitest";
import { scoreAnswers, TIPI_QUESTIONS } from "../src/lib/tipi.js";
import { groupAverages, parseGroupSize } from "../src/lib/grouping.js";
import { request, NETWORK_ERROR_MESSAGE } from "../src/lib/api.js";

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

describe("groupAverages", () => {
  it("averages each trait with one decimal", () => {
    const avg = groupAverages([
      { scores: { E: 2, A: 4, C: 6, N: 1, O: 7 } },
      { scores: { E: 3, A: 4, C: 5, N: 2, O: 6 } },
    ]);
    expect(avg).toEqual({ E: "2.5", A: "4.0", C: "5.5", N: "1.5", O: "6.5" });
  });
});

describe("api request", () => {
  afterEach(() => vi.unstubAllGlobals());

  const reply = (status, body) =>
    vi.fn(async () => ({ ok: status >= 200 && status < 300, status, text: async () => (body === undefined ? "" : JSON.stringify(body)) }));

  it("sends JSON to /api and returns the parsed response", async () => {
    const fetch = reply(200, { groupSize: 4 });
    vi.stubGlobal("fetch", fetch);
    await expect(request("PUT", "/settings/group-size", { groupSize: 4 })).resolves.toEqual({ groupSize: 4 });
    const [url, options] = fetch.mock.calls[0];
    expect(url).toBe("/api/settings/group-size");
    expect(options.method).toBe("PUT");
    expect(options.headers["Content-Type"]).toBe("application/json");
    expect(JSON.parse(options.body)).toEqual({ groupSize: 4 });
  });

  it("returns null for 204 No Content", async () => {
    vi.stubGlobal("fetch", reply(204));
    await expect(request("DELETE", "/students/251001")).resolves.toBeNull();
  });

  it("throws the response's detail message on errors", async () => {
    vi.stubGlobal("fetch", reply(409, { detail: "その学籍番号はすでに使用されています" }));
    const err = await request("POST", "/students", {}).catch((e) => e);
    expect(err).toBeInstanceOf(Error);
    expect(err.message).toBe("その学籍番号はすでに使用されています");
    expect(err.status).toBe(409);
  });

  it("joins FastAPI validation errors (422) into one message", async () => {
    vi.stubGlobal("fetch", reply(422, { detail: [{ msg: "field required" }, { msg: "bad id" }] }));
    await expect(request("POST", "/students", {})).rejects.toThrow("field required / bad id");
  });

  it("throws the connection message when the server cannot be reached", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    await expect(request("GET", "/state")).rejects.toThrow(NETWORK_ERROR_MESSAGE);
    expect(NETWORK_ERROR_MESSAGE).toBe("サーバに接続できません");
  });
});
