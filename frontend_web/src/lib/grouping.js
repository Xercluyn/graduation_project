import { TRAIT_KEYS } from "./tipi.js";

// Group-size parsing and per-group averages for the UI. The grouping itself runs on the Python
// back end with the project's evidence-based standard (attention.classlevel.seating).

export const GROUP_SIZE_MIN = 2;
export const GROUP_SIZE_MAX = 10;

/** Parse a group size typed by the user: an integer 2–10, else null. */
export function parseGroupSize(raw) {
  if (raw === "" || raw === null || raw === undefined) return null;
  const n = Number(raw);
  if (!Number.isInteger(n) || n < GROUP_SIZE_MIN || n > GROUP_SIZE_MAX) return null;
  return n;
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
