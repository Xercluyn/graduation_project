/**
 * 席替え表: 教室の机と座席の並び、グループの色、座席への割り当て。
 *
 * 机は左から3つ。各机は左右に6席ずつ並び、真ん中と右の机は上(黒板側の反対の端)にも2席ある
 * (12 + 14 + 14 = 40席)。グループは机を挟んで向かい合うように、各机の上の2席 → 1行目の左右 → 2行目の左右 … の
 * 順に、グループA から詰めて座らせる。
 */

/** 机の定義。`top` = 机の上の席の数、`rows` = 左右の列の行数。 */
export const TABLES = [
  { id: 1, top: 0, rows: 6 },
  { id: 2, top: 2, rows: 6 },
  { id: 3, top: 2, rows: 6 },
];

/** グループの色 (グループA から順に20色)。`dark` の色の上は白い文字にする。 */
export const GROUP_COLORS = [
  { bg: "#ffb6ec" },
  { bg: "#ff8a8a" },
  { bg: "#ffe98f" },
  { bg: "#ffc37a" },
  { bg: "#ffe6c0" },
  { bg: "#bcff90" },
  { bg: "#7dc277" },
  { bg: "#3b9f63", dark: true },
  { bg: "#8ff0d6" },
  { bg: "#a6f4ff" },
  { bg: "#a6c4ff" },
  { bg: "#4566aa", dark: true },
  { bg: "#dd95ff" },
  { bg: "#ff56a1", dark: true },
  { bg: "#88549e", dark: true },
  { bg: "#c4a571" },
  { bg: "#96734a", dark: true },
  { bg: "#424242", dark: true },
  { bg: "#c4c4c4" },
  { bg: "#ffffff" },
];

/** i 番目 (0から) のグループの色。21番目以降は最初の色に戻る。 */
export function groupColor(index) {
  return GROUP_COLORS[index % GROUP_COLORS.length];
}

/** 学籍番号の下2桁。先頭の0は付けない ("251001" → "1"、"251010" → "10")。 */
export function seatNumber(studentId) {
  const digits = String(studentId ?? "").replace(/\D/g, "");
  if (!digits) return "";
  return String(Number(digits.slice(-2)));
}

/**
 * 座席の一覧 (座らせる順)。各座席は { key, table, side: "top"|"left"|"right", row }。
 * `row` は top なら 0、left / right なら 1〜rows。
 */
export function seatOrder(tables = TABLES) {
  const seats = [];
  for (const t of tables) {
    for (let i = 0; i < t.top; i++) seats.push({ key: `${t.id}-top-${i}`, table: t.id, side: "top", row: 0 });
    for (let r = 1; r <= t.rows; r++) {
      seats.push({ key: `${t.id}-left-${r}`, table: t.id, side: "left", row: r });
      seats.push({ key: `${t.id}-right-${r}`, table: t.id, side: "right", row: r });
    }
  }
  return seats;
}

/**
 * グループ分けの記録の groups を座席に割り当てる。
 * 戻り値: Map<座席key, { id, name, number, groupIndex, groupName }>。席が足りない分は `overflow` に入る。
 */
export function assignSeats(groups, tables = TABLES) {
  const seats = seatOrder(tables);
  const bySeat = new Map();
  const overflow = [];
  let next = 0;
  (groups ?? []).forEach((g, groupIndex) => {
    for (const m of g.members ?? []) {
      const entry = { id: m.id, name: m.name, number: seatNumber(m.id), groupIndex, groupName: g.name };
      if (next < seats.length) bySeat.set(seats[next++].key, entry);
      else overflow.push(entry);
    }
  });
  return { bySeat, overflow };
}
