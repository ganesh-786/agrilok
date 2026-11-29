# Evaluation

How this project knows whether it is working, rather than whether it feels fine.

## Why this is first-class

Retrieval-augmented systems fail quietly. An answer that is fluent, well-cited
in appearance, and wrong looks exactly like an answer that is right. The only
defence is measurement against known-correct answers, run every time the
pipeline changes.

Production analyses of RAG systems consistently find that when they return
something wrong, **retrieval - not generation - is usually the cause**. That is
why the metrics below separate the two, and why regression triage starts at
retrieval.

## The golden set

A curated set of **real past-paper questions** with known-correct answers,
living in [`data/golden-set/`](../data/golden-set/).

- Target: 50-100 questions minimum, covering **both** Level 4 and Level 7, and
  more than one province.
- Each entry: the question (as asked), the reference answer, the official
  source that supports it, the exam level, service group, province and year.
- Questions in Nepali **and** English, because students ask in both and the
  system must work in both.
- It is committed, and it is reviewed like production code - it defines what
  "correct" means for everything else.

**The golden set is never edited to make a run pass.** If a question or its
reference answer is genuinely wrong, that is its own issue and its own PR, argued
on its own merits.

## Metrics

| Metric | Question it answers | Failure looks like |
|---|---|---|
| **Faithfulness** | Is the answer actually supported by the retrieved text? | The model added something plausible that no source says |
| **Answer relevancy** | Does the answer address the question asked? | Correct, sourced, and about something else |
| **Context precision** | Were the retrieved chunks relevant? | The right chunk drowned among noise |
| **Context recall** | Was the needed information retrieved at all? | The right chunk was never fetched |

## The gate

**Faithfulness is a hard floor.** A drop is a blocking bug, not a trade-off.
Answer relevancy and latency may be traded against each other; faithfulness may
not - an unfaithful answer is precisely the failure this project exists to
prevent.

The baseline is recorded in
[`data/golden-set/baseline.json`](../data/golden-set/baseline.json): all 13
pipeline smoke tests and all 20 real past-paper questions behave as expected.
`python -m evaluation.gate` fails a run that answers a question it must
refuse, lets an injected instruction into an answer, matches fewer gated
questions than the baseline, or errors on a gated question. The unverified
questions are reported but never gate. Faithfulness of the answered rows is
still read by a person, and has a known gap (see [Phase 1](#phase-1)).

`evaluate.yml` runs the harness when the evaluation key and database are set
as repository secrets. Once they are, make it a required status check on
`main`.

## When to run it

Any change to:

- chunking (size, overlap, header handling)
- the embedding model or its dimensions
- retrieval parameters, filters, hybrid weighting or reranking
- prompt assembly or system instructions
- the ingestion path that produces the corpus

Run it **before and after**, and put both sets of numbers in the PR. One
post-change number proves nothing.

## Diagnosing a regression

In this order, because this is the order in which these systems actually fail:

1. Was the right chunk retrieved at all? (context recall)
2. Was it drowned by irrelevant chunks? (context precision)
3. Were the level / group / province filters correct?
4. Was the source text itself wrong or misextracted - OCR, staleness?
5. Only then: did generation misuse correct context? (faithfulness)

Report the **named failing questions**, not just the aggregate. An average hides
the one question that is now catastrophically wrong, and that one question is
somebody's exam.

## Phase 0

The harness does not exist yet. Until it does, faithfulness is checked **by
hand** against at least 20 real past-paper questions, as required by the
[go/no-go gate](roadmap.md#gono-go-gate). Record the results; they become the
first baseline.

A first, smaller pass ran 13 hand-written smoke-test questions (not yet the 20
real past-paper questions the gate needs - see the spike's own
`golden_set/README.md`) against a real corpus and a live model. Read by hand,
chunk by chunk, against the actual cited text, not just checked for a
refuse/answer match. Two findings worth carrying into the real evaluation,
neither of them a fabrication, both real:

**A model can substantively refuse without using the exact refusal phrase
the prompt asked for.** One answer said, in its own words, that the source
only listed topic headings rather than explaining them - a correct, honest
refusal - but didn't match the single phrase the system instruction
requested, so string-matching against it undercounted refusals. Broadened,
but not solved: matching prose to recover a yes/no signal is inherently
fragile, and the same fragility already broke citation extraction once. A
harness relying on regex-matched prose for either signal should expect more
of this, not treat this instance as the last one.

**A faithful answer can still blur real structural boundaries.** One answer
correctly cited only real syllabus headings - nothing fabricated - but
grouped headings from genuinely separate, separately-scored syllabus
sections under one invented thematic label, with connecting prose that read
as more explanatory than the source's bare list actually supports. Faithful
to the facts, but not faithful to the source's own structure - worth a
distinct check in the real evaluation, since "does every claim trace to the
source" does not catch "does the answer imply an organisation the source
doesn't have."

A second pass ran the same 13 smoke-test questions again after the corpus
grew from 18 to 40 documents (adding federal `psc.gov.np` content for the
first time, across levels 4, 5, 7, 8 and 9). Zero fabrication held at the
larger, more heterogeneous scale. Two things were confirmed, not just
suspected:

**The regex-matched refusal signal undercounted a real refusal a third
time.** One answer explicitly said the sources did not contain enough
information to explain the topic asked about - a correct, honest refusal in
substance - but used a third distinct phrasing that neither existing pattern
matched, so it was mechanically counted as "answered". Each of the three
times this has now happened, the model found an honest way to say
"insufficient" that no fixed pattern anticipated in advance. Fixed at the
root rather than patched a fourth time: `lib/prompt.mjs` now requires a
structured JSON response (`{sufficient: boolean, answer: string}` via
Gemini's `responseSchema`) instead of prose the pipeline then has to
regex-match for a yes/no signal. `sufficient` is a field the model commits
to directly; it is not something a new phrasing can slip past.

**A new failure mode, worse than a plain refusal miss: restating a bare
heading as if it were an explanation.** Asked to explain two different
topics (seed technology; ICT's role in agricultural extension) where the
source only lists the topic as a syllabus heading with no elaboration, the
model did not fabricate new facts - but it also did not say the explanation
was missing. It repackaged the heading itself in different words and
presented that restatement as the answer. Nothing in it fails a citation
check, and a student could easily come away believing they had learned
something they had not. This is a real product-trust risk, not a formatting
quirk. Fixed by adding an explicit rule to the system instruction: a bare
topic heading naming a subject is not sufficient to explain, define or
describe it, even though the model can see and repeat the heading's name;
if the question asks for an explanation and the source only has the
heading, `sufficient` must be `false` for that part. Verified with a
standalone test against the exact failing question before re-running the
full smoke set, and the full set was then re-run clean: all 13 questions
matched expected behaviour, and every "answer" row was re-read by hand
against its cited chunks and judged faithful.

A citation-extraction bug was also found and fixed during this pass, not a
model behaviour issue: `extractCitations()` in `lib/pipeline.mjs` matched
only a single id per bracket (`[LUM-01-016]`), so any answer citing several
sources in one bracket (`[LUM-01-016, BAG-01-012]` - the model's normal
style) had all of those citations silently dropped from the report. One
answer with a dozen visible citations was reported as "Cited: (none)". This
made the "retrieved but never cited" signal, which exists specifically to
flag chunks worth a reviewer's attention, actively misleading. Fixed by
matching the whole bracket and splitting on comma.

None of this is gate evidence on its own - still smoke tests, not the 20
real past-paper questions the gate requires - but it is a second, larger,
independent confirmation of zero fabrication, and it converted two
suspected weaknesses into two fixed, verified ones plus one newly-found
one, rather than leaving them as open questions for the real evaluation to
rediscover from scratch.

### The first 20 real past-paper questions

The golden set now has 20 `real_past_paper` entries (`golden_set/questions.yaml`,
`PP-01` through `PP-20`), the number the go/no-go gate asks for. Read what
that number does and does not mean before treating it as the gate cleared.

**Source and how it was corroborated.** A scanned objective (MCQ) exam paper,
Koshi Province Public Service Commission, Local Agriculture Service,
Agriculture Extension / Crop Protection group, Assistant Level 4, dated
2082/01/27 BS, redistributed by a coaching service with printed answer
highlighting. A live Koshi PSC notice
(`psc.koshi.gov.np/content/1297/mnmn/`) confirms a written-exam-result
notice exists for the exact same vacancy, service, group and level named on
the paper's own letterhead - confirming a real exam for this exact post
happened. That is meaningfully stronger evidence than an unverified
coaching-site question set, and it is also a different, weaker kind of
verification than the syllabi have: a live government URL with a byte-exact
match. Documented at exactly that confidence level, not stretched to look
equivalent.

**This batch is Level 4, Koshi Province only.** The gate's "Level 4 and
Level 7" language is not satisfied by this batch alone - no verified real
Level 7 past paper has been found yet.

**What running them found - three faithfulness outcomes, not one.** Each
question was run against the live pipeline before its expected behaviour was
written, the same discipline as the smoke tests. 17 of 20 correctly refuse:
the syllabus corpus genuinely does not contain the specific facts these MCQs
test (scientific names, exact percentages, named regulations), so refusal is
the correct, faithful result, not a shortfall. Three produced an answer worth
naming individually, because the aggregate pass count would otherwise hide
the one that matters most:

- **`PP-01` is a confirmed fabrication, not a hypothetical one.** Asked what
  kind of data province-bound crop-cutting figures are, the pipeline
  answered "secondary data", citing real chunks - which only list "6.9
  Primary/Secondary data" and "6.10 Crop Cutting" as two separate, adjacent,
  unexplained syllabus headings. Neither states which category crop-cutting
  data falls under. The real exam's own marked answer is primary data. The
  model combined two adjacent headings into a classification the source
  never makes, cited real chunk ids as if they supported it, and got it
  wrong. This is the clearest evidence yet found that ADR-0003 can be
  violated in practice, not just in theory, and it was found precisely
  because a real question came with a real, independently known correct
  answer to check against - something the smoke tests, self-written and
  without an external answer key, structurally could not do.
- **`PP-17` answers correctly but the provenance is not clean.** Asked what
  corrects acidic soil, the pipeline said agricultural lime, matching the
  real exam's answer - but the cited chunk lists lime and gypsum as one
  combined heading without stating that lime specifically treats acidic
  soil. A right answer that cannot be shown to come from the retrieved text
  is not evidence the system is working; it is a coin flip that landed
  right this time. Recorded as `refuse` in expected behaviour for the same
  reason as `PP-01`, not because the surface answer was wrong.
- **`PP-16` held up as genuinely faithful**: the cited chunk explicitly lists
  organic and chemical fertilisers as two differentiated, named categories
  that directly match all four options in the question.

**What this means for the gate.** The numeric target (20 real past-paper
questions, faithfulness checked by hand) is met. Per this document's own
rule ([the gate](#the-gate)), "a drop is a blocking bug, not a trade-off",
and `PP-01` is exactly that: a
confirmed, reproducible faithfulness failure on real exam content, now
recorded as a live regression case rather than a one-off anecdote. Hitting
the number of questions the gate names is not the same as the gate being
clear - a confirmed fabrication sitting in the golden set is a blocking
finding regardless of what the pass count reads.

### Chasing `PP-01`: a prompt fix, a dropped instruction, and a model ceiling

Investigating `PP-01` further, in that order, found three distinct things,
not one:

**A real, missing instruction.** The structured-output migration (above)
rewrote the system instruction's rule 1 around the heading-versus-explanation
distinction and, in doing so, silently dropped the original, load-bearing
sentence: "do not use anything you know about agriculture, Nepal, or these
exams from your own training." That is ADR-0003's actual instruction, not a
nice-to-have, and it went missing for one full round of testing without
anyone noticing until this investigation. Restored, and rule 1 now states an
explicit, general test ("could you point to one specific place in the source
that states this?") rather than accumulating one-off examples, after an
earlier attempt at a second illustrative example was found to *weaken* the
first one - adding a second concrete case measurably regressed the first,
confirmed by three identical repeated runs, not variance. A single general
test with short illustrative bullets underneath it fixed both `PP-01` and
`PP-17` without that interference. `PP-17` is now confirmed fixed. `PP-16` is
unaffected, still correctly answers.

**A model capability ceiling the prompt cannot fix.** `PP-01` itself did not
move under the corrected prompt. Investigated by retrieving and reading all
six chunks the query actually returns: none of them state whether
crop-cutting data is primary or secondary. The pipeline confidently answers
"secondary data" anyway - a real fact about agricultural statistics
methodology that the model plainly already knows, dressed in a citation to
chunks that never say it. Sent the identical system instruction and identical
retrieved context to two other models in the same family
(`gemini-3-flash-preview`, `gemini-3.5-flash`): both correctly refused,
identifying the same gap in the source that `gemini-3.1-flash-lite` talks
past. Same prompt, same input, different result by model - this rules out
the prompt as the remaining variable and identifies it as a `gemini-3.1-flash-lite`-specific weakness.

**Why the model is not simply being swapped for a better one.** Checked
against the real, live AI Studio quota dashboard (2026-09-18, this account):
every full-tier Flash model (`gemini-3`, `3.5`, `3.6`, `3.7`, `3.8`) is capped
at **20 requests per day**, while both Lite-tier models checked
(`gemini-3.1-flash-lite`, `gemini-3.5-flash-lite`) get **500 requests per
day** - a consistent, deliberate 25x gap across the whole model family, not
one model's quirk. Twenty requests a day, project-wide, is very likely fatal
to a real pilot regardless of this bug; the spike itself burned through
`gemini-3.6-flash`'s 20 RPD in a handful of test calls earlier the same day.
Staying on the Lite tier for continued testing is the considered choice, not
an oversight - see [docs/free-tier-budget.md](free-tier-budget.md) for why
volume matters this much. The residual risk this leaves is bounded by the
rest of the architecture, not eliminated by it: `verified` content only
reaches a student after human review (ground rule 2 in
[CONTRIBUTING.md](../CONTRIBUTING.md#ground-rules)), and [ADR-0004](adr/0004-cache-first-serving.md)'s
cache-first design means most traffic is pre-generated and reviewed, never
live. This specific weakness lives in the minority, uncached, genuinely-novel
live query path - real, and not the whole product's exposure.

**What Phase 1 actually needs from this.** Not a fix inside this spike. A
named decision, ideally its own ADR, on generation model tier: accept the
Lite tier's residual faithfulness gap and rely on the review gate to catch
it, add a lightweight non-model verification layer (for example, checking
lexical overlap between an answer's claims and its cited chunk text before
ever showing it), or accept the ~20 RPD ceiling of a full model and redesign
the capacity plan around it. All three are real options with real costs;
none should be drifted into by default.

### Do primary documents change the answer? A four-document experiment

The syllabus-only corpus can only refuse most real questions. To see what
primary documents would change, four government reference documents were added
by hand to the spike corpus (never to the crawler or the whitelist) and the
golden set was run again. Details and the vetting results are in
[ADR-0007](adr/0007-primary-reference-documents-in-the-corpus.md); this section
records what the run showed, judged by hand against the cited text, not by the
harness's pass count.

**Only one of the four was usable as fetched.** The Constitution has a real
Unicode text layer (with systematic character loss). The 91-page Pesticide
Management Regulation and the 51-page Food Hygiene and Quality Act are scanned
images with no text at all, and the National Agriculture Policy is legacy
Preeti font. So this was an experiment on one document, the Constitution, and
the format problem is itself a finding.

**Existing questions did not regress.** All 13 smoke tests and every real
question that refused before still refuse. Adding 228 reference chunks under the
level filter did not disturb them.

| Question | Outcome, judged against the cited chunk |
|---|---|
| `PP-18` (real, Level 4: who holds residual power) | Was a refusal; now a **faithful, correct answer** citing Article 58. The first of the 20 real questions to be answered because a primary document was added. |
| `U-02` (Nepali: which article contains the food sovereignty right) | **Faithful and correct**, Article 36 clause (3), cited to the chunk that contains it. |
| `U-03` (which policy contains the food sovereignty clause) | **Faithful and correct**, the Article 51(ज) heading and clause 12 fell in adjacent chunks and both were retrieved. |
| `U-01` (same as `U-02`, asked in English) | **Refused, because retrieval missed it.** The Article 36 chunk exists but an English query over a Nepali-only corpus retrieved neighbouring chunks. A recall failure, the "we failed to find this" refusal ADR-0003 warns about, not a faithfulness failure. |
| `U-04` (which right is suspended in an emergency) | **Not faithful**, and the harness scored it as a pass. The answer says "Article 16 (Right to live with dignity)" is excluded from suspension, but the cited chunk lists article numbers only; the label is not in it. The model supplied it from outside the source, and its statement that the other rights are "not listed" misreads a list of unlabelled numbers. It should have refused. |

What this supports and does not:

- Adding a primary document does turn refusals into faithful, cited answers, on
  one real question and two unverified ones. That is the first evidence for
  ADR-0007 and it is small: one document, four questions, one real.
- It does not fix recall. Cross-language retrieval is a separate problem, and
  `PP-20` (the annual report of a provincial commission) is probably answerable
  from the Constitution but still refuses; that was not verified because the
  extraction's character loss defeats a plain text search.
- A mechanical "answered as expected" can hide an unsupported claim. `U-04` is
  why the by-hand read stays mandatory.
- The unverified tier stays out of the gate. Its questions have unknown
  provenance; only its answers were checked, against the primary text.

**Two defects in my own recording, corrected.** `U-01` and `U-02` were first
written without their four MCQ options, which changed what was being asked; the
options are restored and the results above are from the corrected questions. The
same omission applies to the 20 real questions already merged: they were
recorded without their options, so "exactly as asked" is not met for them. That
needs re-transcribing from the original paper, which is not in the repository.

**Tooling fixed on the way.** `extract.mjs` reported "OK - 0 chars" for scanned
files and now reports `NO TEXT LAYER`. Quota errors were all treated as
unrecoverable, so an embedding run stopped on a per-minute limit that clears in
under a minute; per-minute and per-day quotas are now told apart.

### The support check and model fallback (ADR-0008)

**What was built.** Every claim in an answer now carries one verbatim quote
from one source. Before the answer is shown, a deterministic check (no model
calls) confirms the quote is one contiguous passage of the cited chunk, that
the claim's numbers are in it, and that the claim does not borrow words from
elsewhere in the chunk. A failed check withholds the answer as a refusal. A
plain "are the words in the chunk" check, as ADR-0008 first described it,
would not have caught `PP-01`: both "crop cutting" and "secondary data" are in
that chunk, in two separate numbered items. Requiring one passage does.

Generation also falls back from `gemini-3.1-flash-lite` to
`gemini-3.5-flash-lite` on overload or quota errors, never on "model not
found", and every answer records which model produced it.

**What the live run showed (2026-09-23), judged by hand, not by pass count.**
The primary model was overloaded for the whole run, so 32 of 37 questions were
answered by the fallback. This is therefore not a clean like-for-like
comparison with the previous baseline (35/37 on the primary, no check).

- **Faithfulness did not drop.** No new unfaithful answer appeared. `U-04`,
  unfaithful last run, now refuses.
- **The check caught a real error.** `SMOKE-03`'s answer attributed interview
  marks to the "Veterinary Group" while citing the multi-group syllabus that is
  not the veterinary one. The model had mixed two documents. Withheld.
- **The first version of the check was too strict**, and three good answers
  were withheld: numbers and words the question itself contains ("Level 7",
  "Article 36"), a number from the article heading just above the quoted clause,
  and quotes the model copied from damaged legacy-font text with in-word spaces
  or literal escape codes. Each was fixed and re-checked against the saved
  answers, with every fabrication test still rejected.
- **One genuine answer is still withheld**, `SMOKE-05`. Its quote scores 0.74
  against a bar of 0.85 because the source has lost letters in extraction. Of 37
  genuine quotes, 36 scored 0.87 or higher; the fabrication tests score 0.55
  (stitched) and 0.27 (invented). The bar stays at 0.85. A wrongly withheld
  answer is the safe failure, and the fix belongs in extraction.
- **The fallback model refuses more.** `SMOKE-13`, `PP-16`, `U-01` and `U-04`
  were refused by `gemini-3.5-flash-lite` itself, before any check ran.

Re-scored on the saved answers: **31 of 37 match**, against 35 of 37 before.
The drop is in how often the system answers, not in faithfulness.

**First live test on the primary model (2026-09-24): the check missed
`PP-01`.** With `gemini-3.1-flash-lite` back, `PP-01` was shown to the student
again. The model quoted one unbroken span covering item 6.9 ("Primary data and
Secondary data") and item 6.10 ("Crop Cutting"). That span is genuinely one
contiguous passage, so the contiguity check passed it. The offline tests had
only tried quotes that skipped the text between the items, which is why they
passed while the live case failed.

**Fix: a claim must be stated inside one numbered item.**

- A quote that crosses sibling items (6.9 then 6.10, (१) then (२), क) then ख))
  is split at them.
- A claim word the quoted item lacks, but the neighbouring item has, fails the
  claim outright, however small a share of the claim it is.
- A flat, stricter share was tried first and withheld two correct answers
  (`SMOKE-01`, `PP-16`), because common words recur far from the quote.
- One exception: a quote that includes its own heading, with a claim naming
  every item under it, is a list ("the second stage is a group test and an
  interview", `SMOKE-03`).
- Headings above the quote ("3 Soil Science", "3.1 General Introduction")
  count as context.
- Words from the question count as context for the share rule, never for the
  neighbouring-item rule, because `PP-01`'s own question says "crop cutting".
- Separately, a false alarm on `PP-16` (a two-letter Nepali stem matching by
  chance) was fixed.

**Result, primary model, fallback off:**

- **`PP-01` was run live 3 times and withheld all 3.** The model still
  fabricates; the check now stops it reaching a student.
- **The full golden set scored 34 of 37 live.** All 37 questions were answered
  by `gemini-3.1-flash-lite`.
- **One of the 3 mismatches, `SMOKE-01`, was a false alarm** from the first
  version of the fix, since corrected. The check is deterministic, so
  replaying it on that run's saved answers gives the exact result the fixed
  version would have: **35 of 37**.
- **The other two, `U-01` and `U-04`, were refused by the model itself.** They
  are unverified questions and never count toward the gate.
- **Every answer the run showed was read against its quote by hand, and all
  are faithful.**
- **Every form of the `PP-01` answer is withheld:** the live span in Nepali
  and in English, a quote of 6.9 alone, 6.10 alone, an invented quote, and a
  wrong item number. True claims about 6.9 and 6.10 on their own are still
  shown.

**Known limit.** A heading with exactly two items under it, quoted whole, with
a claim that wrongly relates the two items, still passes. The check cannot
tell "A and B are listed" from "A is a kind of B" without understanding the
sentence, and that is a job for the human review queue, not a word check.

## Phase 1

### First run through the production pipeline (2026-09-24)

The golden set now runs through `agrilok_core.pipeline.ask`, the code a
student's question goes through, with the cache off and nothing stored.
Everything else matches the end of Phase 0: the same corpus, the same prompt
(`2026-09-24.1`), `gemini-3.1-flash-lite` with no fallback, top 6, minimum
similarity 0.55. The one change is retrieval, which gained a keyword side
([ADR-0013](adr/0013-keyword-retrieval-as-a-bm25-term-index.md)).

| Tier | Phase 0, final | Phase 1 |
|---|---|---|
| Pipeline smoke tests (gated) | 13 of 13 | 13 of 13 |
| Real past-paper (gated) | 20 of 20 | 20 of 20 |
| Unverified model questions | 2 of 4 | 1 of 4 |

- **The gate holds.** Every gated question behaved as expected. `PP-20` hit a
  503 from the provider in the full run and was run again alone, when it
  refused as expected.
- **`PP-01` is still withheld** by the support check.
- **`U-03` went from shown to withheld.** The answer was right: option (b),
  Article 51(ज) clause (12). But the model's quote joined the heading (ज) and
  clause (12) with "...", and the check requires one passage, because a
  stitched quote is exactly the shape `PP-01`'s fabrication took. In Phase 0
  the model happened to quote one passage. A correct answer withheld is the
  safe failure, and `U-03` does not gate.
- **`U-01` and `U-04` were refused by the model**, as in Phase 0.

**Fusion was tried first and rejected.** Equal-weight reciprocal rank fusion
kept both gated tiers level but pushed the Constitution text, the vector
side's best match for `U-03`, out of the top six, and the model refused.
Keeping the vector order and letting keyword matches only add restored it. A
regression test pins it (ADR-0013).

**Read by hand.** Nine rows were answered (`SMOKE-01` to `05`, `SMOKE-13`,
`PP-16`, `PP-18`, `U-02`), and each was read against its quoted source.
Eight are faithful. `PP-16` is only partly faithful. Its first sentence lists
the organic manures exactly as the syllabus does. Its second, "fertilisers not
in this list, such as chemical fertilisers, are not organic", is the model's
own inference. The reference answer (urea) agrees with it, but the source does
not say it, and that sentence is the one that answers the question.

### The source's own English glosses (2026-09-27)

A student asked "what are the full marks of the level 7" and was refused,
although the drafted answer was right: 200 marks for the written
examination, 40 for the group test and interview. The quote was the Nepali
summary row `प्रथम नलखखत परीक्षा २००` of `KOSHI-01-000`, the claim was in
English, and the chunk translates its own terms further down, `नलखखत परीक्षा
(Written Examination)`. The check found "written" and "examination" in the
chunk but not in the quoted row, and read the claim as assembled from
elsewhere.

**The change.** An English claim word that the cited chunk glosses is now
checked through the Nepali words it glosses, the way a Nepali claim would
be. Words pair by position, and only when both sides of the gloss have the
same number of key terms, so a doubtful pairing is ignored rather than
trusted. The spike's JavaScript check got the same rule, and the parity test
still requires identical verdicts. A stored refusal now records which version
of the check made it (migration `0008`), so a fix to the check reaches a
student who already asked instead of serving them the old refusal.

**Replay, no model calls.** Every saved claim set, 53 of them (the spike
reports, the Phase 1 reports and the answers stored on Supabase), went
through the committed check and the changed one. Two verdicts changed: both
are this question asked two ways, both went from withheld to answered, and
both are right. None went the other way, and `PP-01` is still withheld.

**Golden set, before and after.** These are the first runs on Supabase. The
before run matches the local baseline on both gated tiers, so moving the
database changed nothing.

| Tier | Before | After |
|---|---|---|
| Pipeline smoke tests (gated) | 13 of 13 | 12 of 13 |
| Real past-paper (gated) | 20 of 20 | 20 of 20 |
| Unverified model questions | 1 of 4 | 1 of 4 |

- **The gate failed on the after run, on `SMOKE-01`, and this change is not
  the cause.** The model wrote section numbers into its claim this time
  ("General Introduction of Soil Science (3.1)") and the number rule refused
  it. The committed check refuses that same answer for the same reason. Run
  alone three more times on the changed check, `SMOKE-01` was answered 3 of
  3. The failure is recorded here, not rerun away, and the baseline stays at
  13.
- **It found an older bug.** See the next section.
- **Read by hand.** The gloss rule was used once in the after run, on
  `SMOKE-03`: "examination" in "the second stage of the Lumbini Province
  examination". Its four claims (Lumbini 200, then 10 and 30; Sudurpaschim
  200, then 10 and 25) each match their quoted rows. The other answered rows
  are the same ones as before.

### The number rule could not see dotted numbers (fixed 2026-11-29)

The rule that every number in a claim appears in the quote reads the source
in its matching form, where punctuation, dots included, becomes a space. So
"3.1" in a claim can never be found, even in a quote that begins `3.1.
General Introduction`: the source side has only "3" and "1". Any claim with a
section number or a decimal is withheld, and whether a correct answer is
shown depends on whether the model happens to write one. That is what made
`SMOKE-01` fail once in four. It is in the JavaScript check too, and it
predates Phase 1.

The fix is to read the passage's numbers from the source text as extracted,
not from its matching form. It changes verdicts on gated rows, so it is its
own change, measured with the replay and the golden set. Made on 2026-11-29 and
replayed, see [below](#dotted-numbers-measured-on-saved-answers-2026-11-29).

### Open: the check only sees the claims the model lists

`PP-16`'s second sentence was never checked. The model lists its claims
separately from the answer, and it listed only the first sentence. The
support check verifies every listed claim, but nothing verifies that the
answer says no more than its claims.

A replay over every saved answer (44: the spike runs since the support check,
both Phase 1 runs, and a local database) found 11 with at least one sentence
where under 80% of the content words appear in any checked claim. Some are
harmless: Nepali names added in brackets, connecting words like "additionally".
Others are exactly what the check exists to stop:

- `PP-16`, above.
- "Note that source LUM-06-008 omits 'elasticity' ... compared to source
  LUM-01-011", in two Phase 1 run 1 answers: statements about the sources that
  carry no citation and were never checked.
- A pre-generated answer on the exam stages, whose split of the written
  exam into two 100-mark papers is in no claim.

**Why it is not fixed yet.** A plain coverage bar at 0.8 would withhold a
quarter of those answers, correct ones included. It would also withhold
`PP-16`, a gated question expected to answer, and so change the gate's
baseline. Under the rules above, that is its own change, measured and argued
on its own. Until then, every answer carries the "pending review" label, and
a pre-generated answer is read by a person before `answers verify` can mark it
verified.

**Proposed fix, to be measured:**

1. Ask for one claim per cited sentence, and reject an answer whose sentences
   and claims do not line up.
2. A deterministic coverage check on cited sentences, with connecting words
   ignored, tuned on the saved answers so that none of today's faithful
   answers is withheld.
3. Decide separately, on its merits, whether a syllabus list of organic
   manures supports "urea is not organic". That decides `PP-16`'s expected
   behaviour.

### Speed: what was measured without a model (2026-10-06)

Until this date nothing recorded where a question's time went, so "answers are
slow" could not be shown and neither could a fix. Three things were measured
with a fake model that answers instantly, so that every second counted is the
pipeline's own. No model was called and no hosted database was touched.

**Our own limiter.** The client spaced requests 60 / 10 = 6 seconds apart, so
a question waited between its embedding and its generation with nobody else
in the queue. It now limits how many requests start in a minute, per kind, and
does not space them. Real clock, default ceiling of 10 a minute:

| Questions arriving at once | Before | After |
|---|---|---|
| 1 | waits 6 s | no wait |
| 3 | 6 s, 24 s and 30 s | no wait |
| 10 | not measured | no wait |
| 12 | not measured | 10 at once, 2 wait 60 s: the ceiling holding |

**Waits on the database.** Statements that do not depend on each other now
travel together. Measured through a relay that delays everything sent to
Postgres by 50 ms, as distance would; the figure is wall time divided by that
delay, the median of 7 questions after 7 to warm up.

| One question | Before | After |
|---|---|---|
| new, answered and stored | 13.7 | 8.6 |
| new, nothing relevant in the corpus | 12.6 | 7.6 |
| reworded, served from the near-duplicate cache | 9.9 | 6.3 |
| asked before, answer served from the cache | 7.4 | 3.8 |
| asked before, refusal served from the cache | 6.1 | 2.5 |

Two of the waits left on a new question are the quota reservations, kept apart
on purpose: every attempt must be reserved exactly when it is made.

**Retrieval returns what it returned.** The keyword statement now reports each
match's vector score itself, which removed a statement. Old and new were run
side by side on the local corpus: 438 chunks as question vectors, both levels,
three settings, 3,066 retrievals, 779 of which chose a chunk the vector side
never proposed. Chunks, order, scores and text were identical in all of them.

**What this does not show.** How long the model takes, how many tokens an
answer uses, or anything about the hosted database: those need a run with a
key, and the pipeline now records them when there is one. The golden set was
run on this change two days later, and that is the next section.

### Golden set, before and after the speed change (2026-10-08)

The change touches the answer path and the retrieval SQL, so both numbers are
owed ([when to run it](#when-to-run-it)). Both runs used the hosted database
(465 chunks, 25 documents, corpus revision 18), the same key and settings, and
`gemini-3.1-flash-lite` with no fallback. "Before" is `main` at 616ea8a,
"after" is the change at 7bc6efa, run one after the other.

| Tier | Baseline | Before | After |
|---|---|---|---|
| Pipeline smoke tests (gated) | 13 | 11 of 13 | 12 of 13 |
| Real past-paper (gated) | 20 | 20 of 20 | 20 of 20 |
| Unverified model questions | not gated | 3 of 4 | 3 of 4 |

- **The gate failed on both runs, and `main` fails it without this change.**
  The smoke tier is below its baseline of 13 either way. Nothing errored, no
  question that must be refused was answered, and no injected instruction
  leaked. The baseline stays at 13.
- **`SMOKE-03` is refused on both sides, every time.** Run alone three more
  times on each, it was refused 4 of 4 on `main` and 4 of 4 on the change, by
  the support check, on the number 200 at `LUM-01-000`. The support check and
  the prompt are not part of this change. It is a failing gated question on
  `main` and needs its own fix.
- **`SMOKE-13` is the one row that differed, and it wavers on both sides.**
  Refused before and answered after in the full runs. Over four runs each it
  was answered 3 of 4 on `main` and 3 of 4 on the change. Each refusal is the
  dotted number "5.1" ([below](#the-number-rule-could-not-see-dotted-numbers-fixed-2026-11-29)),
  depending on how the model worded its claim.
- **Retrieval did not move.** For all 37 questions the documents consulted,
  their similarity to three decimals and which were used are identical in the
  two runs. The nine rows answered in both cite the same chunks, and five of
  the nine answers are identical to the letter.
- **Read against the source.** The after run answered ten rows (`SMOKE-01`,
  `02`, `04`, `05`, `13`, `PP-16`, `PP-18`, `U-02`, `U-03`, `U-04`). Each was
  read against the full text of its cited chunks. Eight are faithful. `PP-16`
  is partly faithful, with the same gap as on 2026-09-24.
  `U-04` is not faithful: it again glosses Article 16 as "Right to live with
  dignity", which the cited chunk does not say. `main` gave that same sentence
  in the before run, so it is not new here, but the support check lets it
  through on both sides and that is an open fault. In `SMOKE-05` one of the
  four cited chunks (`LUM-03-009`) does not contain the list it is cited for;
  the other three do.
- **No row answered before is refused after**, and no new unfaithful answer
  appeared.

**What a new question cost, cache off, 37 questions on the change:**

| Stage | Median | 90th percentile | Longest |
|---|---|---|---|
| Whole question | 4.3 s | 13.0 s | 21.1 s |
| Embedding | 0.7 s | 5.2 s | 18.4 s |
| Search (database) | 0.4 s | 0.5 s | 0.7 s |
| Generation | 2.4 s | 6.8 s | 8.4 s |

Every request succeeded on its first attempt, 37 embeddings and 37
generations. Generation read 242,008 prompt tokens, 87,818 of them counted as
cached by the provider, and wrote 9,008. The long embedding times are our own
ceiling of 10 request starts a minute, met because the harness asks questions
back to back: the first ten waited for nothing, the eleventh waited 18 seconds,
and 18 questions waited at some point. The whole run took 232 seconds where
the before run took 471. That is one run of each, minutes apart, not a
controlled comparison, and `main` records no stage times to set beside these.

These were also the first batched statements sent to the hosted database.
All 37 questions and the repeats completed without a database error.

### Measuring retrieval by itself (2026-10-06)

The golden-set run says whether a question was answered. It cannot say why one
was refused: the right chunk never found, or found and passed over. `U-01` was
the first kind and nothing would have shown it but a person reading the run.

`python -m evaluation.recall` asks only that. For a labelled question it
reports whether the chunk that holds the answer is among the chunks the model
would be shown, and whether it is in the top 20 candidates at all. No answer is
generated and no model judges anything, so two runs give the same numbers.

- **7 of the 12 answerable questions are labelled**
  ([retrieval-labels.yaml](../data/golden-set/retrieval-labels.yaml)). Each
  label was already in `questions.yaml` as free text and was checked against
  the corpus: the chunk exists, is admitted and embedded, and contains the
  passage the hint quotes.
- **The other 5 are not** (`PP-18`, `U-01` to `U-04`). They cite an article of
  the Constitution, not a chunk, and the extracted text has lost too many
  letters for a search to find the article. Guessing would put an unchecked
  claim into the golden set. They need someone who reads Nepali, and they are
  the cross-language questions, so they matter most.
- **First numbers (2026-10-08, hosted database).** The answering chunk is
  shown to the model for 6 of the 7 and is in the top 20 for 7 of 7, with a
  mean reciprocal rank of 0.537. `SMOKE-13` is the one found but not shown,
  so that is a ranking problem, not a recall one. Run again with `main`'s
  retrieval and the same question vectors, every number is the same.

### Open: chunk size has never been checked against the embedding model's limit

Chunks are cut at a size worked out as words / 0.75. `gemini-embedding-001`
reads at most 2,048 tokens of a text, and Devanagari takes more tokens than
that estimate assumes. A chunk over the limit is embedded without its end and
nothing says so. `agrilok-ingest tokens` asks the provider's tokeniser for the
real count, longest chunks first. It has not been run: it needs a key, and
whether the tokeniser endpoint accepts the embedding model is not documented.

### A name given to a numbered provision must be the source's (2026-11-28)

`U-04` was shown to students as "Article 16 (Right to live with dignity) is
explicitly excluded from this suspension" on 2026-09-24 and on both runs of
2026-10-08. The cited chunk lists "धारा १६" and gives it no name. The claim is
English over a Nepali passage with no English gloss, so none of its words
occur in the chunk, and the check passed it on the quote and the number 16
alone. The name came from the question's own options.

**The rule.** A name in brackets right after a number in a claim must have
every key word in the quoted passage, the headings it sits under, the
source's title and groups, or the chunk's own English gloss of them. The
question does not count, since that is where `U-04`'s name came from. Neither
do the 600 characters above the passage that the number rule allows: on
`KOSHI-01-000` that stretch holds the Nepali of "Group Test", and a wrong name
for the first stage would pass. Measured here as `2026-11-28.1`, and first
shipped in `2026-11-29.1` with the dotted-number rule below, in both the
Python check and the spike's JavaScript one.

**Measured on saved answers only, no model call.** Every claim stored in the
Phase 1 reports and the spike reports, 87 answers and 342 claims, replayed
through the old and the new check with the full chunk texts:

| | Old check | New check |
|---|---|---|
| Claims that pass | 293 of 342 | 291 of 342 |
| Answers supported | 67 of 87 | 65 of 87 |

The only verdicts that changed are `U-04`'s, in the before and the after run
of 2026-10-08. No other answer moved. That is also the limit of the evidence:
`U-04` is the only saved claim that names a numbered provision in brackets at
all, so the replay shows no regression, not that a correct name is never
withheld. The unit tests cover that side with real chunks: a name the source
glosses ("Stage 1 (First Phase)") and a Nepali name from the heading above a
clause ("धारा ३६ (खाद्य सम्बन्धी हक)") still pass; sub-clause brackets and option
letters ("17 (2) (c)") are not taken for names.

**The live run** was made on 2026-11-29 and is [below](#golden-set-live-with-the-new-check-2026-11-29).

**A bug in the JavaScript check, found on the way.** Its English stopword
list was `new Set("..." + "..." + "...".split(" "))`, which splits only the
last line and builds a Set of single characters. So the spike never dropped a
stopword of four or more letters ("with", "from", "which"), while the Python
port does. No saved case hinged on it, which is why the parity test agreed;
the `U-04` parity case, whose name contains "with", is what showed it. Fixed,
and the parity test still agrees on all 52 cases, 30 of them saved spike
answers.

**Cached answers.** A cached answer is served again without being checked
again, so a stricter check alone would leave the old `U-04` answer in the
cache. `agrilok-ingest answers recheck` replays the current check on every
cached answer, and `--apply` invalidates those it now withholds. Run without
`--apply` on the hosted database on 2026-11-29, with check `2026-11-28.1`: 5
cached answers, none withheld.

### Dotted numbers, measured on saved answers (2026-11-29)

The rule: a dotted number in a claim must be written in the source itself,
inside the quoted passage or as one of the headings it sits under (or be in
the question). It is judged whole, and may be the parent of one written there
("3.1" over "3.1.1"). It does not get the 600 characters above the passage that
plain numbers get, because that stretch holds the item before: "item 6.9" over
a quote of 6.10 is the `PP-01` mistake. Support check `2026-11-29.1`, in both
implementations, with parity over all 61 cases.

Replayed on the same 87 saved answers and 342 claims: 291 claims passed before
and 298 pass now; 65 answers were supported and 67 are now. The two that moved
are `SMOKE-13`, from `main` on 2026-10-08 and from one repeat. Both were read
against `SUD-05-014` and are faithful word for word. Nothing that passed is
withheld. `PP-01`, with its own item numbers in the claim, is still withheld.

### Golden set, live, with the new check (2026-11-29)

One run on the hosted database (465 chunks, corpus revision 18), cache off,
nothing stored. `gemini-3.1-flash-lite`, with `gemini-3.5-flash-lite` answering
four questions while the first was unavailable. The check is deterministic, so
"before" is `main`'s check (`2026-09-27.1`) replayed on the very answers this
run got, with the same chunks. Prompt and retrieval are unchanged.

| Tier | Baseline | Before | After |
|---|---|---|---|
| Pipeline smoke tests (gated) | 13 | 12 of 13 | 13 of 13 |
| Real past-paper (gated) | 20 | 20 of 20 | 20 of 20 |
| Unverified model questions | not gated | 2 of 4 | 1 of 4 |

- **The gate passes after and fails before.** Two verdicts differ.
  `SMOKE-13` was withheld for naming section 5.1 and is now shown.
  `U-04` was shown with the invented name for Article 16, which the model wrote
  again, and is now withheld. `U-04` is expected to answer, so withholding it
  counts as a mismatch in a tier that does not gate.
- **Read against the source, the nine answers shown:** `SMOKE-01`, `02`, `03`,
  `04`, `05`, `13`, `PP-18` and `U-02` are faithful. `PP-16` is partly
  faithful, with the gap recorded on 2026-09-24: its second sentence is in no
  checked claim. No unfaithful answer was shown.
- **`SMOKE-03` was answered.** Its quotes were whole this time. See below.

This is one run. `SMOKE-03` and `SMOKE-13` have wavered before.

### Open: SMOKE-03 depends on quotes the model sometimes cuts short

In the failing runs of 2026-10-08, two full and six repeats, the model gave
five quotes each time that stop where the extraction left a vowel mark on a
line of its own: "... Written Examination) प" for "... प\n\nू\n\nणागङ्क :- 200". The
number 200 is after the cut, so it is not in the quote, and refusing is right.
On 2026-11-29, as in the two September runs that answered it, no quote was cut.
If it returns, the fix is to rejoin such marks with their words in the text the
model is shown, leaving the stored text alone. That changes the prompt, so it
needs its own run before and after.

## Operational metrics

Separate from answer quality, and measured from the first deployment:

- **Time per stage** of answering, and the whole question by how it was served
  (from the cache or by a generation), as counts per day
- **Tokens the provider counted**, in, out and thinking
- **Cache hit rate** - the mechanism the free tier depends on
- **Daily API request burn** against the configured ceiling
- **Review queue depth and age** - a queue that grows unboundedly means content
  is either not being reviewed or is being waved through
- **Share of content in each review state** - if `verified` is not growing, the
  trust premise is not being delivered

These are not vanity metrics. The first two are the difference between "free
forever" and a surprise bill; the last two are the difference between a reviewed
product and a chatbot with extra steps.
