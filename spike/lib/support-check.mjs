// Deterministic support check (ADR-0008, Option C). Runs after generation and
// before an answer is shown. No model calls.
//
// The model returns, for every factual claim, the id of ONE source chunk and a
// quote copied from it. This checks three things per claim:
//
//   1. the quote exists in that chunk as one contiguous passage, not stitched
//      together from separate places;
//   2. every number in the claim appears in the quote;
//   3. enough of the claim's key words appear in the quote itself.
//
// Any failing claim downgrades the whole answer to a refusal.
//
// Why a quote and not plain word overlap: in PP-01 the cited chunk contains
// both "Crop Cutting" and "Secondary data", in two separate numbered syllabus
// items. A check that only asks "are the claim's words somewhere in the chunk"
// passes it. Requiring one passage that states the whole claim does not.
//
// A quote that runs across two sibling numbered items (6.9 then 6.10) is
// split at them, and the claim must be stated inside one item. See MARKER.
//
// Government syllabi often gloss their own terms in English, "नलखखत परीक्षा
// (Written Examination)". An English claim word that the cited chunk glosses
// is checked through the Nepali words it glosses, the way a Nepali claim
// would be. See glossesIn. Kept identical to packages/core's support_check.py,
// whose parity test replays both.
//
// Known limits, measured against the golden set rather than assumed away:
// a claim in English over a Nepali quote can only be word-checked where the
// source glosses its terms; elsewhere only the quote and its numbers are, so
// a mistranslated label can still pass. Gloss words are paired by position,
// so a loose gloss can pair the wrong two words of the same phrase.

// Devanagari extraction in this corpus is lossy (matras misplaced, "ह"
// sometimes lost), so words are compared on a consonant skeleton and fuzzily.
const DEVANAGARI_DIGITS = "०१२३४५६७८९";
const DROP_MARKS = /[ऀ-ःऺ-ॏ॑-ॗॢॣ‌‍]/g;

// The whole string is split, not only its last line: `a + b + c.split(" ")`
// split just the last piece and made a Set of single characters, so no
// stopword of four or more letters was ever dropped here, unlike in Python.
// Found by the U-04 parity case (2026-11-28), whose name contains "with".
const EN_STOPWORDS = new Set(
  (
    "the a an of and or to in on for from by with as at is are was were be been this that these those it its " +
    "which what who whom whose how why when where according source sources provided material states stated " +
    "under section article nepal nepali constitution also such any all not no"
  ).split(" "),
);
// Common Nepali function words, compared on their skeletons.
const NE_STOPWORDS = new Set(
  // Structural words (article, sub-article, clause, schedule) label where a
  // provision sits; they are not part of what it says.
  ("र को का की मा ले लाई हो छ छन हुने हुन्छ गर्ने गरी भएको यो त्यो पनि वा तथा सम्बन्धी अनुसार बमोजिम लागि रहेको गरिएको छ " +
    "धारा उपधारा खण्ड अनुसूची परिच्छेद भाग")
    .split(" ")
    .map((w) => skeleton(w)),
);

function toAsciiDigits(s) {
  return s.replace(/[०-९]/g, (d) => String(DEVANAGARI_DIGITS.indexOf(d)));
}

function skeleton(word) {
  return toAsciiDigits(word).replace(DROP_MARKS, "");
}

/** Lowercase, ASCII digits, Devanagari reduced to consonants, punctuation to spaces. */
export function normalize(text) {
  // Only Latin letters, digits and Devanagari letters survive. The model's
  // copy of a damaged legacy-font passage sometimes contains stray Gujarati
  // letters or raw bytes the source never had; left in, they made genuine
  // quotes score below the match threshold (SMOKE-03, SMOKE-05 on a live run).
  return toAsciiDigits(String(text).toLowerCase())
    .replace(DROP_MARKS, "")
    .replace(/[^a-z0-9ऄ-हक़-ॡॲ-ॿ]+/g, " ")
    .trim();
}

// Matching form. Two things the model does to a damaged passage when copying
// it, both seen on a live run: it writes a character it cannot reproduce as a
// literal escape code ("ी" as text, SMOKE-03), and it writes a word
// correctly where the extraction split it with a stray space ("क ष" for
// "कृषि", SMOKE-05). Escapes are decoded, and spaces between two Devanagari
// letters are removed, on both sides of the comparison.
function compact(text) {
  const decoded = String(text)
    .replace(/\\u([0-9a-fA-F]{4})/g, (_, h) => String.fromCharCode(parseInt(h, 16)))
    .replace(/\\x[0-9a-fA-F]{2}/g, "");
  return normalize(decoded).replace(/([ऀ-ॿ]) (?=[ऀ-ॿ])/g, "$1");
}

function numbersIn(text) {
  return new Set((toAsciiDigits(String(text)).match(/\d+(?:\.\d+)?/g) || []).map((n) => n.replace(/^0+(?=\d)/, "")));
}

// A section number or a decimal, whole: "5.1", "3.1.1".
const DOTTED = /(?<![0-9.])[0-9]+(?:\.[0-9]+)+(?!\.?[0-9])/g;

function dottedIn(text) {
  return [...new Set(toAsciiDigits(String(text)).match(DOTTED) || [])];
}

// The source writes this number, or a deeper one under it ("3.1" over "3.1.1").
function dottedSupported(number, sources) {
  return sources.some((s) => s === number || s.startsWith(number + "."));
}

// The dotted numbers the source itself writes inside the quoted passage. Read
// from the chunk as extracted: the matching form turns "5.1" into "5 1". Each
// one is placed by the length of the matching form before it; one outside the
// passage does not count.
function dottedInPassage(chunk, at, passage) {
  const raw = toAsciiDigits(chunk);
  const out = [];
  for (const m of raw.matchAll(DOTTED)) {
    const start = compact(raw.slice(0, m.index)).length;
    const end = compact(raw.slice(0, m.index + m[0].length)).length;
    if (at - 1 <= start && end <= at + passage.length) out.push(m[0]);
  }
  return out;
}

function keyTerms(text) {
  const out = [];
  for (const raw of normalize(text).split(" ")) {
    if (!raw || /^\d/.test(raw)) continue;
    const isDevanagari = /[ऀ-ॿ]/.test(raw);
    if (isDevanagari) {
      // A stem under 3 consonants ("जव") matches unrelated words by chance;
      // on a live run it flagged a correct PP-16 answer as borrowing words.
      if (stem(raw).length < 3 || NE_STOPWORDS.has(raw)) continue;
    } else if (raw.length < 4 || EN_STOPWORDS.has(raw)) {
      continue;
    }
    out.push({ term: raw, devanagari: isDevanagari });
  }
  return out;
}

function trigrams(s) {
  const set = new Set();
  const t = ` ${s} `;
  for (let i = 0; i + 3 <= t.length; i++) set.add(t.slice(i, i + 3));
  return set;
}

// Best contiguous match of `quote` inside `chunk`: slide a window the length of
// the quote across the chunk and take the highest trigram containment. A quote
// assembled from two distant passages cannot score well in any single window.
export function bestWindowMatch(quote, chunk) {
  const q = compact(quote);
  const c = compact(chunk);
  if (!q) return { score: 0, window: "" };
  if (c.includes(q)) return { score: 1, window: q };
  const qGrams = trigrams(q);
  const len = q.length;
  let best = { score: 0, window: "" };
  const step = Math.max(1, Math.floor(len / 10));
  for (let start = 0; start <= Math.max(0, c.length - Math.floor(len * 0.8)); start += step) {
    for (const size of [Math.floor(len * 0.9), len, Math.ceil(len * 1.15)]) {
      const window = c.slice(start, start + size);
      const wGrams = trigrams(window);
      let hit = 0;
      for (const g of qGrams) if (wGrams.has(g)) hit++;
      const score = hit / qGrams.size;
      if (score > best.score) best = { score, window };
    }
  }
  return best;
}

// Nepali case endings and postpositions, on their skeletons (मा -> म, को -> क,
// लाई -> ल, बाट -> बट, हरू -> हर). The same noun turns up as संघमा in an
// answer and संघको in the source; comparing stems lets them meet.
const NE_SUFFIXES = ["हरक", "हरल", "हरम", "बट", "सग", "हर", "म", "क", "ल"];

function stem(term) {
  for (const s of NE_SUFFIXES) {
    if (term.endsWith(s) && term.length - s.length >= 2) return term.slice(0, -s.length);
  }
  return term;
}

function plainTrigrams(s) {
  const set = new Set();
  for (let i = 0; i + 3 <= s.length; i++) set.add(s.slice(i, i + 3));
  return set;
}

// A term counts as present if it, or something close to it, appears in the
// text. Devanagari is compared with spaces removed, because extraction splits
// words ("स ं विधान"), and on stems. Latin is compared word by word.
function termPresent(t, text) {
  if (t.devanagari) {
    const flat = text.replace(/ /g, "");
    const s = stem(t.term);
    if (flat.includes(s)) return true;
    if (s.length < 4) return false;
    const tg = plainTrigrams(s);
    const fg = plainTrigrams(flat);
    let hit = 0;
    for (const g of tg) if (fg.has(g)) hit++;
    // 0.66, not 0.67: a damaged word that keeps two of its three trigrams
    // scores 0.667 and must count (PP-16, "बायोग्यासको" extracted without ब).
    return hit / tg.size >= 0.66;
  }
  const words = text.split(" ");
  const bare = t.term.replace(/s$/, "");
  return words.some((w) => w === t.term || w.replace(/s$/, "") === bare);
}

// A parenthesised English gloss in the source text, and what ends the Nepali
// phrase it translates when reading back from its "(".
const GLOSS = /\(([A-Za-z][A-Za-z &\/,.'-]*)\)/g;
const GLOSS_START = /[()\r\n:;,।|]/g;
// A vowel sign or other mark stranded on its own between line breaks, as the
// extraction leaves "सामूहिक" ("साम\n\nू\n\nवहक"). A mark never starts a word,
// so the pieces on either side are one word; rejoined, the glossed phrase keeps
// its word count and lines up with its English.
const LONE_MARK = /[ \t\r\n]+([ऀ-ःऺ-ॏ॑-ॗॢॣ])[ \t\r\n]+/g;
// How far back from "(" the glossed phrase may start (characters of raw text).
const GLOSS_WINDOW = 80;

// English words the chunk uses to translate its own Nepali terms: "नलखखत
// परीक्षा (Written Examination)" pairs "written" with नलखखत and "examination"
// with परीक्षा. Words are paired by position, and only when both sides have
// the same number of key terms; a gloss whose sides do not line up is
// ignored, so a doubtful pairing can only make the check stricter.
function glossesIn(rawChunk) {
  const out = new Map();
  for (const m of rawChunk.matchAll(GLOSS)) {
    const latin = keyTerms(m[1]).filter((t) => !t.devanagari);
    if (latin.length === 0) continue;
    const before = rawChunk.slice(Math.max(0, m.index - GLOSS_WINDOW), m.index).replace(LONE_MARK, "$1");
    let start = 0;
    for (const d of before.matchAll(GLOSS_START)) start = d.index + d[0].length;
    const nepali = keyTerms(before.slice(start)).filter((t) => t.devanagari);
    if (nepali.length !== latin.length) continue;
    latin.forEach((en, i) => {
      const key = en.term.replace(/s$/, "");
      if (!out.has(key)) out.set(key, []);
      out.get(key).push(nepali[i]);
    });
  }
  return out;
}

// An English term is present if a Nepali word the chunk glosses it with is.
function glossedPresent(t, text, glosses) {
  return !t.devanagari && (glosses.get(t.term.replace(/s$/, "")) || []).some((ne) => termPresent(ne, text));
}

// How far above the quoted passage a heading number may sit (characters of
// normalised text).
const HEADING_WINDOW = 600;

// A name the claim gives a numbered provision, in brackets right after its
// number: "Article 16 (Right to live with dignity)", "6.10 (Crop Cutting)",
// "धारा १६ (...)" once its digits are converted. Read on the raw claim, since
// normalising drops the brackets. No digits inside the label, so "(2)" and
// "(10 marks)" are not taken for names.
const LABELLED_NUMBER = /(?<![0-9.])([0-9]+(?:\.[0-9]+)*)\s*\(([^()0-9]{3,})\)/g;

// Why a name the claim gives a numbered provision is not the source's, or
// null. Every key word of the name must be in the quoted passage or the
// headings it sits under (with the source's title and groups), directly or
// through the chunk's own English gloss. Not the 600 characters above the
// passage that the number rule allows: that is a stretch of other items, and
// on KOSHI-01-000 it holds the gloss of "Group Test", so a wrong name would
// pass. Strict on purpose: a correct translation of a Nepali heading the
// source does not gloss is withheld too, which is the safe failure. A name
// given without brackets is not seen.
function unsupportedLabel(claim, passage, contextNorm, glosses) {
  for (const m of toAsciiDigits(String(claim)).matchAll(LABELLED_NUMBER)) {
    const number = m[1];
    const label = m[2].trim();
    const absent = keyTerms(label)
      .filter(
        (t) =>
          !(
            termPresent(t, passage) ||
            termPresent(t, contextNorm) ||
            glossedPresent(t, passage, glosses) ||
            glossedPresent(t, contextNorm, glosses)
          ),
      )
      .map((t) => t.term);
    if (absent.length) {
      return `the claim names ${number} "${label}", and the quoted passage does not: ${absent.join(", ")}`;
    }
  }
  return null;
}

// --- Numbered items -----------------------------------------------------
// Syllabi and Acts are lists of numbered items: 6.9, 6.10 / (१), (२) / क), ख).
// Two items at the same level are siblings, and being next to each other does
// not connect them. On a live run PP-01 quoted "6.9 ... Secondary data" and
// "6.10 Crop Cutting" as one unbroken passage, so a contiguity check passed a
// claim neither item makes. Siblings are now split apart, and a claim must be
// stated inside one of them.
const MARKER = /(?<![\d.])(\d+(?:\.\d+)*)\.(?=\s)|(?<![\d.])(\d+(?:\.\d+)+)(?=\s)|\((\d+)\)|\(([क-ह])\)|(?<=^|\s)([क-ह])\)/g;

function markersIn(rawText) {
  const out = [];
  const text = toAsciiDigits(rawText);
  for (const m of text.matchAll(MARKER)) {
    const dotted = m[1] ?? m[2];
    let key;
    let label;
    if (dotted) {
      const parts = dotted.split(".");
      key = `n${parts.length}:${parts.slice(0, -1).join(".")}`;
      label = dotted;
    } else if (m[3]) {
      key = "p";
      label = `(${m[3]})`;
    } else if (m[4]) {
      key = "pl";
      label = `(${m[4]})`;
    } else {
      key = "l";
      label = `${m[5]})`;
    }
    out.push({ index: m.index, key, label, dotted: dotted ?? null });
  }
  return out;
}

// Splits a quote at sibling items. Returns [whole] when there are none, else
// one string per sibling, each prefixed with any text before the first
// sibling (a parent heading the quote itself included).
function siblingSegments(rawQuote) {
  const marks = markersIn(rawQuote);
  const counts = {};
  for (const m of marks) counts[m.key] = (counts[m.key] || 0) + 1;
  const splits = marks.filter((m) => counts[m.key] >= 2).map((m) => m.index);
  if (splits.length < 2) return { segments: [rawQuote], items: [], preamble: "", siblings: false };
  const text = toAsciiDigits(rawQuote);
  const preamble = text.slice(0, splits[0]);
  const items = splits.map((start, i) => text.slice(start, splits[i + 1] ?? text.length));
  const segments = items.map((item) => preamble + " " + item);
  return { segments, items, preamble, siblings: true };
}

// The headings above the quote's first item, looked up in the source: "3.1"
// and "3" above "3.1.1", "6" above "6.10", or the article ("36.") above a
// clause "(३)". A claim may restate them ("the General Introduction of Soil
// Science", "Article 36") without that counting as borrowed words. All
// ancestors, not just the parent: SMOKE-01 names heading 3 while quoting 3.1.1.
function parentHeading(rawQuote, rawChunk) {
  const first = markersIn(rawQuote)[0];
  if (!first) return "";
  const chunk = toAsciiDigits(rawChunk);
  const at = chunk.indexOf(first.dotted ?? first.label);
  if (at < 0) return "";
  const before = chunk.slice(0, at);
  const ancestors = [];
  if (first.dotted && first.dotted.includes(".")) {
    const parts = first.dotted.split(".");
    for (let n = parts.length - 1; n >= 1; n--) ancestors.push(parts.slice(0, n).join("."));
  } else {
    ancestors.push(null);
  }
  const out = [];
  for (const a of ancestors) {
    // A bare top-level number needs its dot, or "3 घण्टा" (3 hours) would
    // pass for heading 3.
    const re = a
      ? new RegExp(`(?<![\\d.])${a.replace(/\./g, "\\.")}\\.${a.includes(".") ? "?" : ""}(?=\\s)`, "g")
      : /(?<![\d.])\d+\.(?=\s)/g;
    let last = -1;
    for (const m of before.matchAll(re)) last = m.index;
    if (last >= 0) out.push(chunk.slice(last, Math.min(at, last + 200)));
  }
  return out.join(" ");
}

// The items directly before and after the quoted one, as source text. A claim
// word the quote lacks but a neighbouring item has is the PP-01 pattern
// exactly ("crop cutting" from 6.10 pinned onto "secondary data" in 6.9), so
// it fails however small a share of the claim it is. A flat, stricter share
// was tried first and withheld correct answers (SMOKE-01, PP-16), because
// common words recur far from the quote; the next item over is narrower.
function neighbourItems(rawQuote, rawChunk) {
  const quoteMarks = markersIn(rawQuote);
  if (!quoteMarks.length) return "";
  const chunk = toAsciiDigits(rawChunk);
  const chunkMarks = markersIn(chunk);
  const labels = new Set(quoteMarks.map((m) => m.label));
  const out = [];
  for (const key of new Set(quoteMarks.map((m) => m.key))) {
    const same = chunkMarks.filter((m) => m.key === key);
    const idx = same.map((m, i) => (labels.has(m.label) ? i : -1)).filter((i) => i >= 0);
    if (!idx.length) continue;
    for (const i of [Math.min(...idx) - 1, Math.max(...idx) + 1]) {
      const m = same[i];
      if (!m) continue;
      const next = chunkMarks.find((n) => n.index > m.index);
      out.push(chunk.slice(m.index, Math.min(next ? next.index : chunk.length, m.index + 300)));
    }
  }
  return out.join(" ");
}

export const THRESHOLDS = {
  quoteMatch: 0.85, // share of the quote's trigrams found in one window of the chunk
  // Stitching: a claim term that the cited chunk contains, but outside the
  // quoted passage. At or above this share of the claim's checkable terms,
  // the claim is taken to be assembled from separate places.
  stitchedShare: 0.34,
};

/**
 * @param {{claim: string, source_id: string, quote: string}[]} claims
 * @param {Map<string, string>} chunkTextById  retrieved chunks only
 */
/**
 * @param metaById  per chunk: its source title, province and service groups.
 *   The model is shown these in each <source> tag, so a claim that names the
 *   province or group a passage belongs to is using given context, not
 *   stitching (SMOKE-03 on a live run: "Veterinary Group" from the title).
 */
export function checkSupport(claims, chunkTextById, thresholds = THRESHOLDS, question = "", metaById = new Map()) {
  // Numbers the student's question already contains ("Level 7", "Article
  // 36") are context the answer may restate, not facts it must quote.
  const questionNumbers = numbersIn(question);
  if (!Array.isArray(claims) || claims.length === 0) {
    return { supported: false, reason: "no claims were given to check", results: [] };
  }
  const results = claims.map((c) => {
    const chunk = chunkTextById.get(c.source_id);
    if (!chunk) return { ...c, ok: false, reason: `cites ${c.source_id}, which was not retrieved` };
    if (!c.quote || !c.quote.trim()) return { ...c, ok: false, reason: "no quote given" };

    const match = bestWindowMatch(c.quote, chunk);
    if (match.score < thresholds.quoteMatch) {
      return { ...c, ok: false, quoteMatch: +match.score.toFixed(2), reason: "quote is not one passage of the cited chunk" };
    }

    const passage = match.window;
    // A number may also come from the heading just above the quoted passage:
    // quoting clause (3) of Article 36 and calling it "Article 36" is right
    // (U-02 on a live run). The window is limited to the text before the
    // passage, so a number from an unrelated later item still fails.
    const chunkNorm = compact(chunk);
    const at = chunkNorm.indexOf(passage);
    const heading = at > 0 ? chunkNorm.slice(Math.max(0, at - HEADING_WINDOW), at) : "";
    const allowed = new Set([...numbersIn(passage), ...numbersIn(heading), ...questionNumbers]);
    const decodedQuote = String(c.quote)
      .replace(/\\u([0-9a-fA-F]{4})/g, (_, h) => String.fromCharCode(parseInt(h, 16)))
      .replace(/\\x[0-9a-fA-F]{2}/g, "");
    const parents = parentHeading(decodedQuote, chunk);
    // Dotted numbers are judged whole, against the passage and the headings it
    // sits under, not the window above: "item 6.9" over a quote of 6.10 fails.
    const dottedAllowed = [...dottedInPassage(chunk, at, passage), ...dottedIn(parents), ...dottedIn(question)];
    const plain = toAsciiDigits(String(c.claim)).replace(DOTTED, " ");
    const missingNumbers = [
      ...dottedIn(c.claim).filter((n) => !dottedSupported(n, dottedAllowed)),
      ...[...numbersIn(plain)].filter((n) => !allowed.has(n)),
    ];
    if (missingNumbers.length) {
      return { ...c, ok: false, quoteMatch: +match.score.toFixed(2), reason: `numbers not in the quoted passage: ${missingNumbers.join(", ")}` };
    }

    // Checkable terms are the claim's words that occur somewhere in the cited
    // chunk. Words that occur nowhere in it (a paraphrase, a translation, or a
    // word the lossy extraction mangled) cannot tell us anything, so they are
    // left out rather than counted as failures. Words from the source's title,
    // province and groups, or from the parent heading above the quote, are
    // given context and not counted either. Words from the question are
    // context for the share rule below ("agriculture officer syllabus",
    // SMOKE-01), but never for the neighbouring-item rule: PP-01's question
    // itself says "crop cutting", and exempting it there lets PP-01 through.
    const contextNorm = compact(`${metaById.get(c.source_id) || ""} ${parents}`);
    const glosses = glossesIn(chunk);

    // A name given to a numbered provision must be the source's own. The rule
    // below lets a claim through on its quote and numbers alone when none of
    // its words occur in the chunk, which is what an English claim over a
    // Nepali passage looks like. U-04 got through that way: it quoted the
    // clause listing "धारा १६" and called it "Article 16 (Right to live with
    // dignity)", a name the chunk never gives. The name came from the
    // question's own options, so the question is not context here.
    const unnamed = unsupportedLabel(c.claim, passage, contextNorm, glosses);
    if (unnamed) return { ...c, ok: false, quoteMatch: +match.score.toFixed(2), reason: unnamed };

    const checkable = keyTerms(c.claim).filter((t) => termPresent(t, chunkNorm) && !termPresent(t, contextNorm));
    if (checkable.length === 0) {
      return {
        ...c,
        ok: true,
        quoteMatch: +match.score.toFixed(2),
        stitched: [],
        note: "no claim words occur in the chunk; only the quote and numbers were checked",
      };
    }

    // The claim must be stated inside one item. Without sibling items the
    // whole quoted passage is that item.
    const { segments, items, preamble, siblings: hasSiblings } = siblingSegments(decodedQuote);
    // One exception: a quote that includes the heading the items sit under,
    // and a claim that names every item under it, is listing them ("the
    // second stage is a group test and an interview", SMOKE-03). That is a
    // statement about the heading, which the quote contains. PP-01 does not
    // qualify: its quote has no heading, and a quote that reached back to
    // heading 6 would have to include 6.1 to 6.8 as well, which the claim
    // does not cover. Known limit: a heading with exactly two items, and a
    // claim that wrongly relates them, still passes.
    const enumeration =
      hasSiblings &&
      keyTerms(preamble).length > 0 &&
      items.every((it) => checkable.some((t) => termPresent(t, compact(it))));
    const siblings = hasSiblings && !enumeration;
    const candidates = siblings ? segments.map((s) => compact(s)) : [passage];
    let best = null;
    for (const cand of candidates) {
      const stitched = [];
      const glossed = [];
      for (const t of checkable) {
        if (termPresent(t, cand)) continue;
        if (glossedPresent(t, cand, glosses)) glossed.push(t.term);
        else stitched.push(t.term);
      }
      if (!best || stitched.length < best.stitched.length) best = { stitched, glossed };
    }
    // Other items inside the quote count as neighbours too. The best item is
    // included harmlessly: by definition it lacks every missing word.
    const neighbourNorm = compact(`${neighbourItems(decodedQuote, chunk)} ${siblings ? segments.join(" ") : ""}`);
    const fromNeighbour = checkable
      .filter((t) => best.stitched.includes(t.term) && termPresent(t, neighbourNorm))
      .map((t) => t.term);
    if (fromNeighbour.length) {
      return {
        ...c,
        ok: false,
        quoteMatch: +match.score.toFixed(2),
        stitched: best.stitched,
        reason: `the claim takes words from the neighbouring numbered item, not the quoted one: ${fromNeighbour.join(", ")}`,
      };
    }
    const questionNorm = compact(question);
    const shareTerms = checkable.filter((t) => !termPresent(t, questionNorm));
    const shareStitched = best.stitched.filter((term) => shareTerms.some((t) => t.term === term));
    const share = shareTerms.length ? shareStitched.length / shareTerms.length : 0;
    if (share >= thresholds.stitchedShare) {
      return {
        ...c,
        ok: false,
        quoteMatch: +match.score.toFixed(2),
        stitched: best.stitched,
        reason: siblings
          ? `the claim joins separate numbered items; no single item states it (missing from the best item: ${best.stitched.join(", ")})`
          : `the claim uses words from elsewhere in the chunk, not from the quoted passage: ${best.stitched.join(", ")}`,
      };
    }
    return {
      ...c,
      ok: true,
      quoteMatch: +match.score.toFixed(2),
      stitched: best.stitched,
      ...(best.glossed.length ? { note: `checked through the source's own English gloss: ${best.glossed.join(", ")}` } : {}),
    };
  });
  const failed = results.filter((r) => !r.ok);
  return {
    supported: failed.length === 0,
    reason: failed.length ? failed.map((f) => `${f.source_id}: ${f.reason}`).join("; ") : null,
    results,
  };
}
