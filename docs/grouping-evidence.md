# Big Five grouping standard: evidence and rules

## Purpose

The seating experiment (README, "Seating experiment (Big Five / TIPI-J)") puts students into small groups
using their self-reported Big Five trait scores (TIPI-J) in a treatment section, and compares that section
against a randomly seated control section. This document records what the research actually supports about
personality and group work (teamwork, communication, personal growth), and turns that into the grouping
standard used by `attention/classlevel/seating.py` (`--mode traits`).

Bottom line: **no reliable evidence says that particular personality profiles or pairs of students work
better together.** The defensible standard is a short set of **group composition rules** taken from the
team-composition literature on the Big Five traits. Students answer a Big Five questionnaire directly, so the
rules apply to the same traits the research measured. Expect small effects, and measure them with the
existing before/after comparison instead of assuming them.

## Questionnaire: TIPI-J

TIPI-J is the Japanese version of the Ten Item Personality Inventory (Gosling, Rentfrow & Swann, 2003),
developed and validated by 小塩・阿部・カトローニ (2012; translated with the original author's permission and
back-translated). It has **10 items**, two per trait (one positively and one negatively keyed). Students answer
"私は自分自身のことを……" for each item on a **1–7** scale: 1 全く違うと思う, 2 おおよそ違うと思う,
3 少し違うと思う, 4 どちらでもない, 5 少しそう思う, 6 まあまあそう思う, 7 強くそう思う (paper, Appendix).

Scoring follows the paper: "逆転項目の処理をした後で，対応する下位尺度の得点を合計し，各下位尺度得点を算出した"
(p. 44–45). The reversed item is 8 − answer, and each trait is the **sum** of its two items, range 2–14. (The
English TIPI averages the two items, range 1–7; with TIPI-J use the sum so the Japanese norms below apply.)

| Trait | Formula |
|---|---|
| Extraversion (E, 外向性) | item 1 + (8 − item 6) |
| Agreeableness (A, 協調性) | item 7 + (8 − item 2) |
| Conscientiousness (C, 勤勉性) | item 3 + (8 − item 8) |
| Neuroticism (N, 神経症傾向) | item 4 + (8 − item 9) |
| Openness (O, 開放性) | item 5 + (8 − item 10) |

Official statistics from the paper (Japanese university students, mean age 19.2), used by the code
(`NORMS` and `SEM` in `roster.py`):

| Trait | Mean (n = 902) | SD | Two-week test-retest r (n = 149) | SEM = SD × √(1 − r) |
|---|---|---|---|---|
| Extraversion | 7.83 | 2.97 | .86 | 1.11 |
| Agreeableness | 9.48 | 2.16 | .79 | 0.99 |
| Conscientiousness | 6.14 | 2.41 | .64 | 1.45 |
| Neuroticism | 9.21 | 2.48 | .73 | 1.29 |
| Openness | 8.03 | 2.48 | .84 | 0.99 |

The paper also reports a small sex difference on two traits (extraversion: women 8.07, men 7.49; openness:
women 7.79, men 8.36). The code does not use sex.

Use the **official Japanese item wording and answer labels verbatim** from the TIPI-J form published by 小塩研究室
(https://oshio.w.waseda.jp/wp-content/uploads/2024/04/TIPI-J.pdf). Do not retranslate the English TIPI: a new
translation would not be the validated instrument.

**Terms of use.** TIPI-J is not public domain; the authors keep the rights but allow free use:
- The original TIPI: "Anyone can use it for any purpose. No need to ask me for permission."
  (https://gosling.psy.utexas.edu/?p=98)
- Translations, including TIPI-J, "have been provided by their developers for research use"; the same page
  encourages contacting the translation's developers as a courtesy before use.
- 小塩研究室: "尺度使用時はこの論文を引用してください" (https://oshio.w.waseda.jp/?p=617) — cite 小塩ほか (2012).

For this project: non-commercial research use, cite the paper in the thesis and on the web form, send a short
courtesy email to 小塩先生 (graduation research, online form, consenting students), and ask again before any
commercial use of the web system.

The roster (`students.csv`) holds `student_id,consent` plus either the five trait scores
(`extraversion,agreeableness,conscientiousness,neuroticism,openness`, each 2–14) or the ten raw answers
(`tipi1..tipi10`, each 1–7), from which the code computes the scores. Only consenting students are kept,
ids are pseudonyms, and scores are self-reported, never inferred from video. Students never see each other's
scores; the teacher sees only the groups.

## How to read the evidence grades

| Grade | Meaning |
|---|---|
| **A** | Meta-analysis across many studies |
| **B** | Single well-designed study with a reasonable sample (peer-reviewed) |
| **C** | Small, exploratory or single-course study; simulations |
| **D** | No empirical evidence (popular claims, blogs, compatibility charts) |

Numbers marked *(via secondary source)* were seen only in summaries or citing papers, not in the original
article. Check them against the original before quoting them in the thesis.

## Findings

| # | Claim | Grade | Sample / effect size | Limitation | Source |
|---|---|---|---|---|---|
| F1 | Particular pairs of personality profiles are "compatible" | **D** | No peer-reviewed study found that supports rating pairs of students for group work | Absence of evidence; popular compatibility charts only | — |
| F2 | General personality similarity in couples relates to satisfaction | B | 248 couples | Romantic couples, not work groups | [Gaunt 2006](https://pubmed.ncbi.nlm.nih.gov/16958707/) |
| F3 | Team **minimum agreeableness**, **mean conscientiousness** and **mean openness** predict team performance in field settings | **A** | Meta-analysis; personality effects negligible in lab settings, strong in field settings | Work teams, mostly adults | [Bell 2007](https://pubmed.ncbi.nlm.nih.gov/17484544/) |
| F4 | Team Big Five effects are real but small; cognitive ability matters more | A | Recent meta-analysis (Qu 2024) | Only the abstract was seen | [UMN conservancy](https://conservancy.umn.edu/items/dfb944a1-f08b-448d-b984-a1dc9cc729ff) |
| F5 | Share of high extraverts in a group has a curvilinear effect: some help, too many hurt task focus | **B** | 298 graduate students, 61 groups, 8 weeks; curvilinear result *(via secondary source)* | Graduate students; analytical tasks | [Barry & Stewart 1997](https://iro.uiowa.edu/esploro/outputs/journalArticle/Composition-Process-and-Performance-in-Self-Managed/9984380420102771) |
| F6 | Mixed-personality groups: no effect on cohesion; helped low-GPA students | C | Software engineering course | Small; one course | [DergiPark](https://dergipark.org.tr/download/article-file/465634) |
| F7 | Cognitive-style composition does not change team performance | C | Homogeneous, semi-homogeneous and heterogeneous teams showed no significant difference (CoSI) | Different instrument | [ResearchGate](https://www.researchgate.net/publication/46469877) |
| F8 | **Cooperative goal structures** improve achievement and peer relationships | **A** | 148 studies, >17,000 students aged 12–15, 11 countries. Achievement ES≈.46 vs competitive, .55 vs individualistic; peer relations ES≈.48 / .42 *(via secondary source)* | Early adolescents | [Roseth et al. 2008 summary](https://sciencedaily.com/releases/2008/03/080327172216.htm) |
| F9 | Rows reduce off-task behaviour in individual work; groups or clusters support discussion | B (review) | Review of seating studies | Mostly younger pupils | [Wannarka & Ruhl 2008 via REL](https://ies.ed.gov/ncee/edLabs/regions/central/askarel/responses/literacy-0216.asp) |
| F10 | TIPI-J is a usable short Big Five measure in Japanese | B | 902 university students; correlations with five longer Big Five scales (e.g. extraversion r=.67–.85); two-week test-retest r=.64–.86 | Two items per trait: low internal consistency by design; the authors note weaker validity for agreeableness and neuroticism items | [小塩ほか 2012](https://doi.org/10.2132/personality.21.40) |

## The standard (per group)

The standard is a set of rules about the composition of each group, not ratings for pairs of students.
Rules 1–4 are applied by `seating.py --mode traits` as a cost minimised by seat swaps between groups.
Rules 5–6 concern how the experiment is run.

"High" on a trait means **above the median of the consenting students in the roster** (class-relative).
Neuroticism is stored but not used: its team-level evidence is weak.

| Rule | Code name | Statement | Grade | Basis | How `seating.py` implements it |
|---|---|---|---|---|---|
| 1 | `e_mix` | **Mix extraversion.** High-extraversion members make up 1/3 to 2/3 of the group | B | F5 | Penalty grows with the distance of the high-E share outside [1/3, 2/3] |
| 2 | `has_high_A` | **At least one high-agreeableness member** (team minimum agreeableness) | A | F3 | Large penalty if a group with n ≥ 3 has no high-A member |
| 3 | `has_high_C` | **At least one high-conscientiousness member** (team conscientiousness) | A | F3 | Large penalty if a group with n ≥ 3 has no high-C member |
| 4 | `o_mix` | **Mix openness** (soft; helps discussion and creative work) | C | F3 (mean openness), F6 | Balance term \|count(high O) − n/2\| |
| 5 | — | **Pair the seat change with cooperative task structure**, and never use scores as a label | A | F8 | Not code; part of the lesson protocol |
| 6 | — | **Expect small effects; measure, don't assume** | A | F4, F7 | The existing difference-in-differences in `compare.py` |

Rules 2 and 3 are a simplification of F3: Bell reports team *minimum* agreeableness and *mean*
conscientiousness, and "at least one member above the class median" is a practical floor, not the exact
team statistic.

The weights are in `RUBRIC_WEIGHTS` in `seating.py` (keys `extraversion_band`, `needs_agreeable`,
`needs_conscientious`, `openness_mix`). The hard rules (2, 3) carry the largest weights. The extraversion rule
comes next, and openness balance is a tie-breaker.

## Final standard v1.0 (decided 2026-12-07)

Every group gets one of three tiers. `seating.py` prints the tier per group (`table_tier()`).

| Tier | Condition | Meaning |
|---|---|---|
| **1 — Recommended** | Rules 1, 2, 3 and 4 all pass | Best-supported composition |
| **2 — Acceptable** | Rules 1, 2, 3 pass; openness not mixed | Fine; openness evidence is weak (grade C) |
| **3 — Avoid** | Rule 1, 2 or 3 fails | Do not use when a better layout exists |

A **layout meets the standard** when every group is Tier 1 or 2.

Allowed number of high-extraversion members (rule 1, between n/3 and 2n/3):

| Group size n | 3 | 4 | 5 | 6 |
|---|---|---|---|---|
| Allowed high E | 1–2 | 2 | 2–3 | 2–4 |

Rules 2–3 apply to groups of 3 or more; rule 4 needs at least one high-O and one not-high-O member.

Examples for a group of 5:
- 2 high E, at least one high A, at least one high C, 2 high O → **Tier 1**
- 3 high E, **no high A**, 1 high O → **Tier 3**
- 2 high E, at least one high A, **no high C**, 3 high O → **Tier 3**
- 3 high E, high A and high C present, all 5 high O → **Tier 2**

### Score in percent

Each group also gets a **standard score from 0 to 100%** (`table_score()`), and the whole layout gets the
size-weighted mean (`layout_score()`). Each rule earns credit from 0 to 1 and is weighted by its evidence
(`RUBRIC_WEIGHTS`, total 9):

| Rule | Weight | Credit |
|---|---|---|
| 1 extraversion band | 2 | 1 inside the allowed range, else 0 |
| 2 at least one high A | 3 | 1 or 0 |
| 3 at least one high C | 3 | 1 or 0 |
| 4 openness mix | 1 | 1 − \|high O − n/2\| / (n/2): 1 = half high O, 0 = all or none |

score = 100 × Σ(weight × credit) / 9. The score always agrees with the tiers:

| Tier | Score |
|---|---|
| 1 | above 88.9% (up to 100%) |
| 2 | exactly 88.9% |
| 3 | 77.8% or lower |

The four examples above score 98%, 60%, 64% and 89%; a group of 5 with 4 high-extraversion members (rule 1
fails, the rest met, 2–3 high O) scores 76%.
The percentage is **agreement with this standard**, not affinity between students and not a probability that
a group will work well; the evidence cannot support a predicted-effectiveness percentage. The tool uses groups
of 4–6 students: with groups of 10, random seating already scores about 92% on average, while with 8 groups
of 5 random seating averages about 85–88% and the rubric search reaches about 95–98%.

### Making it more accurate (beyond the published research)

The research-based rules above have two weak points: a 2-item scale is noisy, so a student just above or
below the median could easily land on the other side next time, and the rules were never checked in this
class. Three additions address them.

**1. Measurement uncertainty instead of hard cut-offs.** Each student gets a probability of being "high" on
each trait:

P(high) = Φ((score − class median) / SEM_trait)

where Φ is the standard normal distribution function and SEM_trait is the standard error of measurement
computed from the paper's own SD and test-retest r (table above; 0.99–1.45 points). A student exactly at the
median gets 0.5; a student 2 points above the median gets about 0.92 on conscientiousness (the least stable
trait) and about 0.98 on openness. The SEM formula is standard classical test theory; using the paper's
university-student sample for this class is the remaining assumption. The tool then reports, per group:
- `expected~` the **expected** standard score over the possible true high/not-high patterns, and
- `risk(tier3)` the **probability that the group actually fails** rule 1, 2 or 3.

Both are computed from the per-student probabilities (Poisson-binomial counts), **assuming students and
traits are independent**. The seat search uses these probabilities, so it prefers layouts whose rules still
hold if borderline students are really on the other side of the median. The per-group `tier` and `score`
round each probability at 0.5, so a student exactly at the median counts as "high"; with whole-number scores
this happens often, and `expected~` / `risk(tier3)` are the more reliable numbers.

**2. Checking the standard against this class (`validate.py`).** For every lesson and group it pairs the
group's standard score with the attention the camera measured there (`attentive_of_judged`), then reports a
rank correlation (Spearman) and a permutation p-value that compares groups within the same lesson, so
differences between lessons do not count. With fewer than 15 group-lessons the tool says it cannot confirm
or reject the standard: 8 groups × 2 lessons reaches 16, but more lessons give a clearer
answer. Rotating the groups across lessons gives more group-lessons and more variety in scores.

**3. Tuning the weights (only with enough data).** With at least 30 group-lessons, `validate.py --fit`
tests whether other rule weights predict attention in held-out lessons better than the research-based
weights. It only prints a suggestion; changing the standard stays a human decision, and any change should be
reported in the thesis as fitted to this class (it may not carry over to other classes).

What these can show: whether the standard tracks camera-measured attention in this class. What they cannot
show: personal growth or how students feel about their group; attention is only one part of "a good group".

## What we do not claim

- **No pairwise compatibility table.** There is no empirical basis for rating individual pairs of students
  (F1). Popular "compatibility charts" are grade D and are not used.
- **Personality is never inferred from video**, faces or behaviour. It is self-reported on TIPI-J, with
  consent.
- **Trait scores are not used to label, select, rank or limit any student.** They only spread traits across
  groups. Nobody is excluded from a group or activity because of a score, no type names or labels are shown,
  and "high"/"not high" is relative to this class, not a judgement of the person.
- **No claim that a "good" mix guarantees better atmosphere or grades.** Expected effects are small (F4)
  and may be zero. The experiment exists to test this.
- **Scores are not fixed identities.** A 2-item scale has substantial measurement error; students near the
  median may fall on the other side next time.

## Practical classroom guidance

1. **Cooperative structure matters most (F8).** After the seat change, give each group tasks with a shared
   goal and individual accountability, such as roles, a joint product or peer explanation. Seating without
   cooperative tasks is unlikely to change much.
2. **Keep personality information private and positive.** Students may see their own five scores (compared
   with the class), never each other's. Any classroom explanation should be general and non-judgemental, for
   example that some people think aloud and others think first, so quieter students get time to answer.
3. **Treat students near the median as uncertain.** A student close to the median should not be counted on
   to satisfy rules 1–4 alone. Check `risk(tier3)` and inspect a group by hand when a rule rests on one
   borderline student.
4. **Match the arrangement to the task (F9).** Groups suit discussion and creative work. For routine
   individual work, seating matters less than task structure.

## Limitations (thesis-ready)

> The seating rule in this study is not derived from direct evidence that specific personality combinations
> improve group outcomes; no such peer-reviewed evidence was found. Grouping rules were taken from
> team-composition research on the Big Five traits (Bell, 2007; Barry & Stewart, 1997), and students' traits
> were measured with the Japanese Ten Item Personality Inventory (TIPI-J; 小塩ほか, 2012). TIPI-J uses only two
> items per trait, so its reliability is low compared with full-length inventories; measurement error was
> modelled with SEMs derived from the published SDs and two-week test-retest correlations (0.99–1.45 points),
> which come from a university-student sample, and the probabilities treat students and traits as independent.
> "High" is defined relative to the class median, so the same score can count as high in one class and not
> in another, and rules 2 and 3 ("at least one member above the median") are a practical simplification of
> Bell's team minimum agreeableness and mean conscientiousness. Personality composition effects on team
> performance are small in meta-analyses, and most evidence comes from adult or university work teams rather
> than this classroom setting. The design (treatment vs. random control, a few lessons per phase) can detect
> only fairly large changes, and any effect may reflect the novelty of a seat change rather than the
> grouping rule itself.

## References

- Barry, B., & Stewart, G. L. (1997). Composition, process, and performance in self-managed groups: The role
  of personality. *Journal of Applied Psychology, 82*(1), 62–78.
  https://iro.uiowa.edu/esploro/outputs/journalArticle/Composition-Process-and-Performance-in-Self-Managed/9984380420102771
- Bell, S. T. (2007). Deep-level composition variables as predictors of team performance: A meta-analysis.
  *Journal of Applied Psychology, 92*(3), 595–615. https://pubmed.ncbi.nlm.nih.gov/17484544/
- Gaunt, R. (2006). Couple similarity and marital satisfaction: Are similar spouses happier?
  *Journal of Personality, 74*(5). https://pubmed.ncbi.nlm.nih.gov/16958707/
- Gosling, S. D., Rentfrow, P. J., & Swann, W. B., Jr. (2003). A very brief measure of the Big-Five
  personality domains. *Journal of Research in Personality, 37*, 504–528. Terms of use:
  https://gosling.psy.utexas.edu/?p=98
- 小塩真司・阿部晋吾・カトローニ ピノ (2012). 日本語版Ten Item Personality Inventory (TIPI-J) 作成の試み.
  *パーソナリティ研究, 21*(1), 40–52. https://doi.org/10.2132/personality.21.40 ; scale page:
  https://oshio.w.waseda.jp/?p=617
- Qu (2024). Team intelligence and team personality predicting team performance.
  https://conservancy.umn.edu/items/dfb944a1-f08b-448d-b984-a1dc9cc729ff
- Roseth, C. J., Johnson, D. W., & Johnson, R. T. (2008). Promoting early adolescents' achievement and peer
  relationships. *Psychological Bulletin, 134*(2), 223–246. Summary:
  https://sciencedaily.com/releases/2008/03/080327172216.htm
- Software engineering course, mixed-personality grouping. https://dergipark.org.tr/download/article-file/465634
- Cognitive styles and teamwork. https://www.researchgate.net/publication/46469877
- Wannarka, R., & Ruhl, K. (2008). Seating arrangements that promote positive academic and behavioural
  outcomes. *Support for Learning, 23*(2), 89–93. Via REL Central:
  https://ies.ed.gov/ncee/edLabs/regions/central/askarel/responses/literacy-0216.asp
