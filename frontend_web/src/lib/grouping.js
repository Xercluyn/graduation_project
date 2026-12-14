import { TRAIT_KEYS } from "./tipi.js";

// Temporary in-browser grouping, kept from the first version. The real grouping will run on the
// Python back end with the project's evidence-based standard (attention.classlevel.seating);
// this file goes away then.

export const GROUP_SIZE_MIN = 2;
export const GROUP_SIZE_MAX = 10;

/** Parse a group size typed by the user: an integer 2–10, else null. */
export function parseGroupSize(raw) {
  if (raw === "" || raw === null || raw === undefined) return null;
  const n = Number(raw);
  if (!Number.isInteger(n) || n < GROUP_SIZE_MIN || n > GROUP_SIZE_MAX) return null;
  return n;
}

/** Unbiased Fisher–Yates shuffle (returns a new array). `random` is injectable for tests. */
export function shuffle(items, random = Math.random) {
  const a = [...items];
  for (let i = a.length - 1; i > 0; i--) {
    const j = Math.floor(random() * (i + 1));
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

/**
 * Split members into ceil(n / groupSize) groups whose trait averages stay near the scale middle (4).
 * Greedy: each person goes to the open group where it keeps the averages closest to 4, preferring
 * smaller groups. Group sizes differ by at most one.
 */
export function buildBalancedGroups(members, groupSize, random = Math.random) {
  const groupCount = Math.max(1, Math.ceil(members.length / groupSize));
  // Capacity per group so sizes differ by at most one (e.g. 16 people, size 5 → 4,4,4,4).
  const base = Math.floor(members.length / groupCount);
  const extra = members.length % groupCount;
  const groups = Array.from({ length: groupCount }, (_, i) => ({
    name: `第${i + 1}グループ`,
    capacity: base + (i < extra ? 1 : 0),
    members: [],
    sums: Object.fromEntries(TRAIT_KEYS.map((k) => [k, 0])),
  }));

  for (const person of shuffle(members, random)) {
    let best = null;
    let bestCost = Infinity;
    for (const g of groups) {
      if (g.members.length >= g.capacity) continue;
      const n = g.members.length + 1;
      let cost = g.members.length * 0.25;
      for (const k of TRAIT_KEYS) {
        const avg = (g.sums[k] + (person.scores?.[k] ?? 4)) / n;
        cost += (avg - 4) ** 2;
      }
      if (cost < bestCost) {
        bestCost = cost;
        best = g;
      }
    }
    best.members.push(person);
    for (const k of TRAIT_KEYS) best.sums[k] += person.scores?.[k] ?? 4;
  }

  return groups.map(({ name, members: m }) => ({ name, members: m }));
}

/** Average of each trait in a group, as strings with one decimal. */
export function groupAverages(members) {
  const out = {};
  for (const k of TRAIT_KEYS) {
    const sum = members.reduce((acc, m) => acc + (m.scores?.[k] ?? 4), 0);
    out[k] = (sum / Math.max(1, members.length)).toFixed(1);
  }
  return out;
}
