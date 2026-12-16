// TIPI-J (小塩・阿部・カトローニ 2012): 10 items, 7-point scale, 5 traits (2 items each).
// TODO before real use: the item and scale wording below must match the official 小塩研究室 text word
// for word. Several items currently differ from it.

/**
 * Trait order, labels and colors. The colors must match .trait-E … .trait-O in styles/style.css:
 * `color` is --trait (text), `light` is --trait-light (chart fills).
 */
export const TRAITS = [
  { key: "E", label: "外向性", color: "#c2410c", light: "#f6a173" },
  { key: "A", label: "協調性", color: "#237a35", light: "#7cc98c" },
  { key: "C", label: "勤勉性", color: "#1c4fd8", light: "#8aa8f8" },
  { key: "N", label: "神経症傾向", color: "#0b7285", light: "#6fc6d3" },
  { key: "O", label: "開放性", color: "#9c36b5", light: "#cf95e6" },
];

export const TRAIT_KEYS = TRAITS.map((t) => t.key);

/** `reverse` items are scored 8 - answer. Items 2, 6, 8, 10 and the stability item 9 are reversed. */
export const TIPI_QUESTIONS = [
  { id: 1, text: "活発で、外向的だと思う", trait: "E", reverse: false },
  { id: 2, text: "他人に不満を持ちやすく、もめごとを起こしやすいと思う", trait: "A", reverse: true },
  { id: 3, text: "しっかりしていて、頼りになると思う", trait: "C", reverse: false },
  { id: 4, text: "心配性で、うろたえやすいと思う", trait: "N", reverse: false },
  { id: 5, text: "新しい物事が好きで、変わった考えを持つと思う", trait: "O", reverse: false },
  { id: 6, text: "ひかえめで、おとなしいと思う", trait: "E", reverse: true },
  { id: 7, text: "思いやりがあり、温かみがあると思う", trait: "A", reverse: false },
  { id: 8, text: "だらしなく、不注意だと思う", trait: "C", reverse: true },
  { id: 9, text: "落ち着いていて、感情が安定していると思う", trait: "N", reverse: true },
  { id: 10, text: "発想力に乏しく、興味関心が狭いと思う", trait: "O", reverse: true },
];

export const SCALE_LABELS = [
  "全くそう思わない",
  "かなりそう思わない",
  "あまりそう思わない",
  "どちらともいえない",
  "少しそう思う",
  "かなりそう思う",
  "強くそう思う",
];

export const SCORE_MIN = 1;
export const SCORE_MAX = 7;

/**
 * Trait scores (1.0–7.0, one decimal) from 10 answers (1–7, in question order).
 * Throws if an answer is missing or out of range: a half-finished test must not produce scores.
 */
export function scoreAnswers(answers) {
  if (!Array.isArray(answers) || answers.length !== TIPI_QUESTIONS.length) {
    throw new Error(`expected ${TIPI_QUESTIONS.length} answers`);
  }
  answers.forEach((a, i) => {
    if (!Number.isInteger(a) || a < SCORE_MIN || a > SCORE_MAX) {
      throw new Error(`answer ${i + 1} must be an integer ${SCORE_MIN}-${SCORE_MAX}`);
    }
  });
  const scores = {};
  for (const key of TRAIT_KEYS) {
    const values = TIPI_QUESTIONS.filter((q) => q.trait === key).map((q) => {
      const raw = answers[q.id - 1];
      return q.reverse ? SCORE_MAX + 1 - raw : raw;
    });
    scores[key] = Math.round((values.reduce((a, v) => a + v, 0) / values.length) * 10) / 10;
  }
  return scores;
}

/** True if `scores` has all 5 traits as numbers in 1–7. */
export function isValidScores(scores) {
  return (
    !!scores &&
    TRAIT_KEYS.every((k) => typeof scores[k] === "number" && scores[k] >= SCORE_MIN && scores[k] <= SCORE_MAX)
  );
}
