# MBTI grouping standard: evidence and rules

## Purpose

The seating experiment (README, "Seating experiment (MBTI)") puts students with self-reported MBTI types
into tables for a treatment section and compares that section against a randomly seated control section. This
document records what the research actually supports about MBTI and group work (teamwork, communication,
personal growth), and turns that into the grouping standard used by `attention/classlevel/seating.py`
(`--mode mbti`).

Bottom line: **no reliable evidence says that particular MBTI types or type pairs work better together.**
The defensible standard is a short set of **group composition rules**. They come from translating MBTI
scales into Big Five traits and applying the stronger team-composition literature on those traits. Expect
small effects, and measure them with the existing before/after comparison instead of assuming them.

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
| F1 | Specific type pairs (e.g. "INTJ + ENFP") are more compatible | **D** | No peer-reviewed study found. Couple studies: no link between similarity across all 4 scales and dyadic adjustment; Korean clinic study (62 couples) found no difference in marital satisfaction by type similarity | Couple studies, not classrooms; small samples | [Korean couple study](https://synapse.koreamed.org/articles/1002623), [Lindenwood thesis](https://digitalcommons.lindenwood.edu/theses/1527) |
| F2 | General personality similarity in couples relates to satisfaction | B | 248 couples (not MBTI-specific) | Romantic couples, not work groups | [Gaunt 2006](https://pubmed.ncbi.nlm.nih.gov/16958707/) |
| F3 | MBTI measures four continuous dimensions, not distinct types; they map onto Big Five | **B** | 468 adults. E/I ↔ Extraversion r≈−.74, S/N ↔ Openness r≈.72, T/F ↔ Agreeableness r≈.44, J/P ↔ Conscientiousness r≈−.49 *(via secondary source)* | Correlations from one sample; T/F and J/P only moderate | [McCrae & Costa 1989](https://pubmed.ncbi.nlm.nih.gov/2709300/) |
| F4 | Team **minimum agreeableness**, **mean conscientiousness** and **mean openness** predict team performance in field settings | **A** | Meta-analysis; personality effects negligible in lab settings, strong in field settings | Work teams, mostly adults; MBTI not measured directly (requires the F3 mapping) | [Bell 2007](https://pubmed.ncbi.nlm.nih.gov/17484544/) |
| F5 | Team Big Five effects are real but small; cognitive ability matters more | A | Recent meta-analysis (Qu 2024) | Only the abstract was seen | [UMN conservancy](https://conservancy.umn.edu/items/dfb944a1-f08b-448d-b984-a1dc9cc729ff) |
| F6 | Share of high extraverts in a group has a curvilinear effect: some help, too many hurt task focus | **B** | 298 graduate students, 61 groups, 8 weeks; curvilinear result *(via secondary source)* | Graduate students; analytical tasks | [Barry & Stewart 1997](https://iro.uiowa.edu/esploro/outputs/journalArticle/Composition-Process-and-Performance-in-Self-Managed/9984380420102771) |
| F7 | MBTI diversity in student teams relates to better grades | C | SUTD first-year design course: significant but **weak** correlation | One course; correlational | [Cambridge (SUTD)](https://www.cambridge.org/core/product/E1FD7E1E5A8320657271FDF1FD201A81/core-reader) |
| F8 | Deliberate type mixing improves satisfaction more than grades | C | Freshman engineering teams: no clear grade gain; higher satisfaction | Small; one institution | [ASEE 2009](https://peer.asee.org/building-the-team-assessing-two-design-group-formation-methodologies.pdf) |
| F9 | Mixed personality groups: no effect on cohesion; helped low-GPA students | C | Software engineering course | Small; one course | [DergiPark](https://dergipark.org.tr/download/article-file/465634) |
| F10 | Heterogeneous teams better for creative tasks, homogeneous for routine or efficiency tasks | C | 80 undergraduates, 19 teams; also a simulation of 4-member MBTI teams | Small sample; simulation is not human data | [Academia.edu](https://www.academia.edu/1644303/Analyzing_personality_types_to_predict_team_performance), [ResearchGate](https://www.researchgate.net/publication/405585551_MBTI_Personality_Types_and_Team_Project_Performance_in_Creative_Education) |
| F11 | Cognitive-style composition does not change team performance | C | Homogeneous, semi-homogeneous and heterogeneous teams showed no significant difference (CoSI, not MBTI) | Different instrument | [ResearchGate](https://www.researchgate.net/publication/46469877) |
| F12 | Use MBTI as a training aid for communication, not as a prescriptive team-formation tool | C | Chemical engineering capstone, expert recommendation | Practice paper | [ASEE 9472](https://peer.asee.org/mitigating-chemical-engineering-design-team-miscommunications-with-knowledge-of-myers-briggs-type.pdf) |
| F13 | **Cooperative goal structures** improve achievement and peer relationships | **A** | 148 studies, >17,000 students aged 12–15, 11 countries. Achievement ES≈.46 vs competitive, .55 vs individualistic; peer relations ES≈.48 / .42 *(via secondary source)* | Early adolescents; college extension (Hilk 2013) is a dissertation | [Roseth et al. 2008 summary](https://sciencedaily.com/releases/2008/03/080327172216.htm) |
| F14 | MBTI types are unstable at retest | B / disputed | Pittenger: ~50% change on ≥1 scale within 5 weeks *(via secondary source)*; publisher: r=.81–.86 over 6–15 weeks (n=1,721; publisher has a stake) | People near a cut-off flip most easily | [WKU summary](https://people.wku.edu/richard.miller/MBTI%20reliability%20validity.pdf), [Myers-Briggs](https://www.myersbriggs.org/research-and-library/validity-reliability) |
| F15 | Results must never be used to label, select or limit anyone | (ethics) | Myers & Briggs Foundation code of ethics | No rule on team assignment specifically | [Ethical use](https://www.myersbriggs.org/unique-features-of-myers-briggs/ethical-use-of-the-mbti/) |
| F16 | Rows reduce off-task behaviour in individual work; groups or clusters support discussion | B (review) | Review of seating studies | Mostly younger pupils | [Wannarka & Ruhl 2008 via REL](https://ies.ed.gov/ncee/edLabs/regions/central/askarel/responses/literacy-0216.asp) |

## The standard (per table)

The standard is a set of rules about the composition of each table, not ratings for pairs of types.
Rules 1–4 are applied by `seating.py --mode mbti` as a cost minimised by seat swaps between tables.
Rules 5–6 concern how the experiment is run.

| Rule | Statement | Grade | Basis | How `seating.py` implements it |
|---|---|---|---|---|
| 1 | **Mix E and I.** E share at the table between 1/3 and 2/3; never all-E or all-I | B | F6 (via F3: E/I ↔ Extraversion, strong mapping) | Penalty grows with the distance of the E share outside [1/3, 2/3] |
| 2 | **At least one F per table** (proxy for minimum agreeableness) | A via B mapping, weak proxy | F4 + F3 (T/F ↔ Agreeableness r≈.44) | Large penalty if a table with n ≥ 3 has zero F |
| 3 | **At least one J per table** (proxy for conscientiousness) | A via B mapping, weak proxy | F4 + F3 (J/P ↔ Conscientiousness r≈−.49) | Large penalty if a table with n ≥ 3 has zero J |
| 4 | **Mix S and N** (openness diversity; helps discussion and creative work) | C | F7, F10, F4 (mean openness) | Balance term \|count(S) − n/2\| |
| 5 | **Pair the seat change with cooperative task structure** and present MBTI as a communication-awareness tool, never as a label | A | F13, F12, F15 | Not code; part of the lesson protocol |
| 6 | **Expect small effects; measure, don't assume** | A | F5, F7, F8 | The existing difference-in-differences in `compare.py` |

The weights are in `RUBRIC_WEIGHTS` in `seating.py`. The hard rules (2, 3) carry the largest weights.
The E-share rule comes next, and S/N balance is a tie-breaker.

## Final standard v1.0 (decided 2026-12-07)

Every table (or work group) gets one of three tiers. `seating.py` prints the tier per table
(`table_tier()`).

| Tier | Condition | Meaning |
|---|---|---|
| **1 — Recommended** | Rules 1, 2, 3 and 4 all pass | Best-supported composition |
| **2 — Acceptable** | Rules 1, 2, 3 pass; S/N not mixed | Fine; S/N evidence is weak (grade C) |
| **3 — Avoid** | Rule 1, 2 or 3 fails | Do not use when a better layout exists |

A **layout meets the standard** when every table is Tier 1 or 2.

Allowed number of extraverts (rule 1, E between n/3 and 2n/3):

| Table size n | 3 | 4 | 5 | 6 | 8 | 10 |
|---|---|---|---|---|---|---|
| Allowed E | 1–2 | 2 | 2–3 | 2–4 | 3–5 | 4–6 |

Rules 2–3 (≥1 F, ≥1 J) apply to tables of 3 or more; rule 4 needs at least one S and one N.

Examples for a table of 5:
- E E I I I with types ENFJ, ESTP, ISTJ, INFP, INTP → E 2/5 ✓, F ✓, J ✓, S and N ✓ → **Tier 1**
- ESTJ, ENTP, INTJ, INTP, ENTJ → E 3/5 ✓, **no F** ✗ → **Tier 3**
- ENFP, ESTP, ISFP, INFP, ESFP → **no J** ✗ → **Tier 3**
- ENFJ, ENTP, INFJ, INTP, INFP → rules 1–3 ✓, all N → **Tier 2**

### Score in percent

Each table also gets a **standard score from 0 to 100%** (`table_score()`), and the whole layout gets the
size-weighted mean (`layout_score()`). Each rule earns credit from 0 to 1 and is weighted by its evidence
(`RUBRIC_WEIGHTS`, total 9):

| Rule | Weight | Credit |
|---|---|---|
| 1 E/I band | 2 | 1 inside the allowed range, else 0 |
| 2 at least one F | 3 | 1 or 0 |
| 3 at least one J | 3 | 1 or 0 |
| 4 S/N mix | 1 | 1 − \|S − n/2\| / (n/2): 1 = half S, 0 = all S or all N |

score = 100 × Σ(weight × credit) / 9. The score always agrees with the tiers:

| Tier | Score |
|---|---|
| 1 | above 88.9% (up to 100%) |
| 2 | exactly 88.9% |
| 3 | 77.8% or lower |

The four examples above score 98%, 60%, 64% and 89%; a table of 5 with 4 extraverts (rule 1 fails, the
rest met, S/N 2–3) scores 76%.
The percentage is **agreement with this standard**, not a probability that a group will work well; the
evidence cannot support a predicted-effectiveness percentage. The tool uses groups of 4–6 students: with groups
of 10, random seating already scores about 92% on average, while with 8 groups of 5 random seating averages
about 88% and the rubric search reaches about 98%.

### Making it more accurate (beyond the published research)

The research-based rules above have two weak points: MBTI letters are unstable for students near the middle
of a scale, and the rules were never checked in this class. Two additions address them.

**1. Preference strength instead of letters.** The roster can carry `e_pct,s_pct,t_pct,j_pct`
(0–100 = % preference for E, S, T, J, as the MBTI web system reports it). A student at 52% F is treated as
"probably F, could easily be T", not as a certain F. The tool then reports, per table:
- `expected~` the **expected** standard score over the possible true letters, and
- `risk(tier3)` the **probability that the table actually fails** rule 1, 2 or 3.
The seat search prefers layouts whose rules still hold if borderline students are really the other letter.
Assumptions: the % preference is used as the probability of that letter, and the four scales are treated
as independent. Both are approximations; without the columns the tool behaves exactly as v1.0.

**2. Checking the standard against this class (`validate.py`).** For every lesson and table it pairs the
table's standard score with the attention the camera measured there (`attentive_of_judged`), then reports a
rank correlation (Spearman) and a permutation p-value that compares tables within the same lesson, so
differences between lessons do not count. With fewer than 15 table-lessons the tool says it cannot confirm
or reject the standard: 8 groups × 2 lessons reaches 16, but more lessons give a clearer
answer. Rotating the groups across lessons gives more table-lessons and more variety in scores.

**3. Tuning the weights (only with enough data).** With at least 30 table-lessons, `validate.py --fit`
tests whether other rule weights predict attention in held-out lessons better than the research-based
weights. It only prints a suggestion; changing the standard stays a human decision, and any change should be
reported in the thesis as fitted to this class (it may not carry over to other classes).

What these can show: whether the standard tracks camera-measured attention in this class. What they cannot
show: personal growth or how students feel about their group; attention is only one part of "a good group".

The standard deliberately says nothing about individual type pairs (no "INTJ + ENFP is good" claims);
see "What we do not claim".

## What we do not claim

- **No pairwise or 16×16 compatibility table.** There is no empirical basis for rating individual type pairs
  (F1). Popular "compatibility charts" are grade D and are not used.
- **MBTI is never inferred from video**, faces or behaviour. It is self-reported through the separate MBTI web
  system, with consent.
- **MBTI is not used to label, select, rank or limit any student** (F15). It only spreads preferences across
  tables. Nobody is excluded from a table or activity because of type.
- **No claim that a "good" mix guarantees better atmosphere or grades.** Expected effects are small (F5,
  F7) and may be zero. The experiment exists to test this.
- **Types are not fixed identities.** Students near a cut-off may score differently next time (F14).

## Practical classroom guidance

1. **Cooperative structure matters most (F13).** After the seat change, give each table tasks with a shared
   goal and individual accountability, such as roles, a joint product or peer explanation. Seating without
   cooperative tasks is unlikely to change much.
2. **Use MBTI for communication awareness (F12).** For example, a short explanation that E/I differ in
   thinking aloud versus thinking first, so quieter students get time to answer. Keep this framing positive
   and non-judgemental.
3. **Treat borderline students as uncertain on that axis (F14).** If the web system gives preference
   strengths, a student close to the middle of a scale should not be counted on to satisfy rules 1–4 alone.
   Inspect the tables by hand when a rule rests on one borderline student.
4. **Match composition to the task (F10).** Mixed tables suit discussion and creative work. For routine
   individual work, seating matters less than task structure (F16).

## Limitations (thesis-ready)

> The MBTI-based seating rule in this study is not derived from direct evidence that specific MBTI type
> combinations improve group outcomes; no such peer-reviewed evidence was found. Instead, MBTI preferences
> were translated into Big Five traits using published correlations (McCrae & Costa, 1989), and grouping
> rules were taken from team-composition research on those traits (Bell, 2007; Barry & Stewart, 1997). The
> T/F–agreeableness and J/P–conscientiousness correspondences are only moderate, so rules 2 and 3 are weak
> proxies. MBTI test-retest stability is disputed (Pittenger vs. publisher data), and students near a scale
> cut-off may be misclassified. Personality composition effects on team performance are small in
> meta-analyses, and most evidence comes from adult or university work teams rather than this classroom
> setting. The design (treatment vs. random control, a few lessons per phase) can detect only fairly large
> changes, and any effect may reflect the novelty of a seat change rather than the MBTI rule itself.

## References

- Barry, B., & Stewart, G. L. (1997). Composition, process, and performance in self-managed groups: The role
  of personality. *Journal of Applied Psychology, 82*(1), 62–78.
  https://iro.uiowa.edu/esploro/outputs/journalArticle/Composition-Process-and-Performance-in-Self-Managed/9984380420102771
- Bell, S. T. (2007). Deep-level composition variables as predictors of team performance: A meta-analysis.
  *Journal of Applied Psychology, 92*(3), 595–615. https://pubmed.ncbi.nlm.nih.gov/17484544/
- Bielefeldt, A. (2009). Building the team: Assessing two design group formation methodologies. ASEE.
  https://peer.asee.org/building-the-team-assessing-two-design-group-formation-methodologies.pdf
- Gaunt, R. (2006). Couple similarity and marital satisfaction: Are similar spouses happier?
  *Journal of Personality, 74*(5). https://pubmed.ncbi.nlm.nih.gov/16958707/
- McCrae, R. R., & Costa, P. T. (1989). Reinterpreting the Myers-Briggs Type Indicator from the perspective of
  the five-factor model of personality. *Journal of Personality, 57*(1), 17–40.
  https://pubmed.ncbi.nlm.nih.gov/2709300/
- Mitigating chemical engineering design team miscommunications with knowledge of Myers-Briggs type. ASEE,
  paper #9472.
  https://peer.asee.org/mitigating-chemical-engineering-design-team-miscommunications-with-knowledge-of-myers-briggs-type.pdf
- Myers & Briggs Foundation. Ethical use of the MBTI.
  https://www.myersbriggs.org/unique-features-of-myers-briggs/ethical-use-of-the-mbti/
- Myers & Briggs Foundation. Validity and reliability.
  https://www.myersbriggs.org/research-and-library/validity-reliability
- Pittenger, D. J. (1993, 2005). Critiques of the MBTI (summarised in):
  https://people.wku.edu/richard.miller/MBTI%20reliability%20validity.pdf
- Qu (2024). Team intelligence and team personality predicting team performance.
  https://conservancy.umn.edu/items/dfb944a1-f08b-448d-b984-a1dc9cc729ff
- Roseth, C. J., Johnson, D. W., & Johnson, R. T. (2008). Promoting early adolescents' achievement and peer
  relationships. *Psychological Bulletin, 134*(2), 223–246. Summary:
  https://sciencedaily.com/releases/2008/03/080327172216.htm
- SUTD first-year design course: MBTI diversity and project grades.
  https://www.cambridge.org/core/product/E1FD7E1E5A8320657271FDF1FD201A81/core-reader
- Software engineering course, mixed-personality grouping. https://dergipark.org.tr/download/article-file/465634
- Analyzing personality types to predict team performance. https://www.academia.edu/1644303/Analyzing_personality_types_to_predict_team_performance
- MBTI personality types and team project performance in creative education.
  https://www.researchgate.net/publication/405585551_MBTI_Personality_Types_and_Team_Project_Performance_in_Creative_Education
- Cognitive styles and teamwork. https://www.researchgate.net/publication/46469877
- Korean MBTI couple-similarity study (2010). https://synapse.koreamed.org/articles/1002623
- MBTI type and couple relationship (thesis). https://digitalcommons.lindenwood.edu/theses/1527
- Wannarka, R., & Ruhl, K. (2008). Seating arrangements that promote positive academic and behavioural
  outcomes. *Support for Learning, 23*(2), 89–93. Via REL Central:
  https://ies.ed.gov/ncee/edLabs/regions/central/askarel/responses/literacy-0216.asp
