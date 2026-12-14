import { isValidScores } from "./tipi.js";
import { createSampleState } from "./sampleData.js";
import { parseGroupSize } from "./grouping.js";

// Prototype persistence in localStorage. The back end replaces this; keep the shape small and checked
// so a corrupt or old saved state never breaks the page.

export const STORAGE_KEY = "tipi_j_system_v1";

function cleanStudent(s) {
  if (!s || typeof s.id !== "string" || typeof s.name !== "string") return null;
  const scores = isValidScores(s.scores) ? { ...s.scores } : null;
  return { id: s.id, name: s.name, registered: !!s.registered && !!scores, scores };
}

/** Validate a parsed saved state; returns a clean state or null if it is unusable. */
export function sanitizeState(raw) {
  if (!raw || typeof raw !== "object" || !Array.isArray(raw.students)) return null;
  const students = raw.students.map(cleanStudent).filter(Boolean);
  const history = Array.isArray(raw.history)
    ? raw.history.filter((h) => h && typeof h.id === "string" && Array.isArray(h.groups))
    : [];
  return { groupSize: parseGroupSize(raw.groupSize) ?? 5, students, history };
}

export function loadState(storage = globalThis.localStorage) {
  try {
    const raw = storage?.getItem(STORAGE_KEY);
    if (raw) {
      const clean = sanitizeState(JSON.parse(raw));
      if (clean) return clean;
    }
  } catch {
    // fall through to the sample data
  }
  return createSampleState();
}

export function saveState(state, storage = globalThis.localStorage) {
  try {
    storage?.setItem(
      STORAGE_KEY,
      JSON.stringify({ groupSize: state.groupSize, students: state.students, history: state.history }),
    );
  } catch {
    // storage full or blocked: the app keeps working for this visit
  }
}
