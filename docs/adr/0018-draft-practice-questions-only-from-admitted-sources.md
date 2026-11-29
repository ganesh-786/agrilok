# ADR-0018: Draft practice questions only from admitted sources

- **Status:** Accepted
- **Date:** 2026-11-28
- **Deciders:** @ganesh-786
- **Supersedes / Superseded by:** none. It applies ADR-0003 (answers only from retrieved text) and ADR-0004 (pre-generate once) to practice questions.

## Context

The owner asked for 100 or more practice questions per topic. On 2026-11-28
the bank held 35 questions for Lumbini Level 4 (at most 3 per topic) and 16
for Level 7; about 66 topics would need roughly 6,600.

The forces:

- **A practice question is a claim a student memorises.** A wrong one can
  cost a cycle. PRODUCT.md forbids inventing study content; data-governance
  allows mock questions only "with provenance and a review state".
- **The library is thin.** The admitted corpus is 17 syllabi, which name
  topics and teach nothing about them, and the Constitution of Nepal. No
  agriculture manual or textbook is admitted yet.
- **Damaged source text.** The Constitution's text layer comes from a legacy
  font: "समानताको हक" is stored as "समानिाको िक". Quotes match the stored
  text; the questions must read correctly.
- **Free tier.** Generation spends the shared daily quota.
- **Review capacity.** One maintainer cannot check 6,600 questions soon.

## Options considered

### Option A - write questions from the model's own knowledge

Fast, and would reach 100 per topic. It breaks ADR-0003 and the content rules
outright, and no check could tell a right question from a plausible wrong one.
Rejected.

### Option B - hand-write every question

The current demo bank. Accurate and cited, and far too slow for the target.

### Option C - draft from admitted text, check deterministically, review by hand

For one topic at a time, send the model only admitted, current chunks of the
documents named for it (this level, or reference documents for every level),
fenced as data. Each drafted question rests on one claim with a verbatim quote,
and is kept only if it passes: the measured support check used for live
answers, numbers in the answer present in the quote, every number in the
question present in the text sent, four distinct options with reasons in both
languages, no repeated stem, an article number shown only if it is in the text.
Kept questions go to `apps/web/content/questions/<syllabus>.json`; rejected ones,
with reasons, to `data/derived/questions/`.

## Decision

Option C (`agrilok-ingest questions plan|generate`, `data/questions/topics.yml`).

- The count per topic is what the sources support, at most 100. Never padded.
- Every drafted question is built by the web app as
  `ai_assisted_pending_review`, whatever its file says, and labelled so.
- No quote is shown to students: a stored passage may carry the font damage.
  The document and article are named and linked; the verbatim quote stays in
  the file for the reviewer.
- Drafting runs on the pregeneration model with no fallback (ADR-0008), under
  the quota governor, and resumes where a stopped run ended.

## Consequences

### Good

- Questions only say what an admitted document says, and every one can be
  traced to the chunk and quote it rests on.
- A topic with no teaching text gets no questions, visibly: the first sample
  run gave 0 for soil formation (Level 4, topic 7.1).

### Bad

- Most agriculture topics will have few or no drafted questions until manuals
  are admitted through the whitelist process. The target of 100 per topic is
  not reachable from the present library.
- The checks prove the answer is quoted, not that the wrong options are wrong
  or that the Nepali reads well. Human review is still the real gate.
- The question bank for a syllabus is sent to every practice session page.
  At a few hundred questions this must move to per-session loading.

### Neutral

- A review command to mark a drafted question verified, with the reviewer and
  date, as `answers verify` does for answers.
- Measure the share of drafted questions a reviewer rejects; that is the
  number that says whether the checks are strict enough.

## Verification

This decision is wrong if a reviewer finds a kept question whose correct
answer the cited passage does not state (one such question in a sample is a
blocking bug), or if more than about one in five kept questions is rejected on
review for wording or for a wrong option.

## References

- `services/ingestion/src/ingestion/questions.py`, `tests/test_questions.py`
- `apps/web/lib/data/generated.ts`, `lib/generated.test.ts`
- `data/questions/topics.yml`
