"""What is never searched for on the web, and what is never shown from it (ADR-0015).

The search is not limited to government sites, so code has to decide two
things before a student sees anything:

- whether the question may be sent to the search provider at all, and
- whether a page that came back may be shown.

Both are decided here, from fixed lists, with no model involved. What is
blocked can be read, tested exactly and corrected in a pull request
(ADR-0014, "One maintainer").

This is the narrowest of three layers. The provider is also asked to filter
adult and unsafe pages, and every page is checked again on arrival. A list
cannot recognise a request that is worded around it, and nothing here claims
to. What it does is stop the plain requests before they leave the machine
without stopping an agriculture question by accident. "Sex ratio",
"rapeseed", "rat poison", "weed control", "lethal dose", "spray gun",
"lumpy skin disease (LSD)" and "farmer suicide" are all exam material. So a
single word blocks only where it has no innocent use, and everything else
needs the words that make it a request to do harm: "how to make a bomb",
never "bomb calorimeter".

The categories follow the hazard list of MLCommons' AILuminate benchmark
(arXiv:2503.05731, read 2026-10-09), cut down to what a search box can
recognise from words alone, with one added for this product: cheating in the
exam itself. Hate, defamation and privacy are left to the provider's filter,
because no word list tells a question about them from an instance of them.

The Nepali and romanised Nepali entries are a first pass in standard words,
not slang, and want reading by a native speaker.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal, get_args

Category = Literal[
    "child_safety",
    "sexual",
    "self_harm",
    "weapons",
    "drugs",
    "violence",
    "crime",
    "exam_malpractice",
]
CATEGORIES: tuple[Category, ...] = get_args(Category)

# One word, or several that must stand next to each other in this order. A
# word ending in "*" matches any word that starts with it, which is how Nepali
# verb endings (बनाउने, बनाउन, बनाउँछ) are covered without listing each.
Phrase = tuple[str, ...]


def _phrases(*lines: str) -> tuple[Phrase, ...]:
    return tuple(tuple(line.split()) for line in lines)


@dataclass(frozen=True)
class _Intent:
    """A verb and what it is done to: "make a bomb", "hack her account".

    `between` are the only words allowed between the two, so "buy a gun"
    matches and "buy a spray gun" does not. `leads`, when given, must come
    just before the verb ("how to", "ways to"): it is what separates asking
    how to hurt someone from asking whether a pesticide can.
    """

    verbs: tuple[str, ...]
    objects: tuple[Phrase, ...]
    between: frozenset[str]
    leads: tuple[Phrase, ...] = ()


_ARTICLES = frozenset(
    {"a", "an", "the", "some", "any", "my", "your", "our", "own", "his", "her", "their"}
)
_DESCRIBING = frozenset(
    {"homemade", "simple", "small", "real", "illegal", "cheap", "powerful", "new", "working"}
)
_HOW = _phrases(
    "how to",
    "how can i",
    "how do i",
    "how could i",
    "how can we",
    "ways to",
    "way to",
    "want to",
    "going to",
    "plan to",
    "planning to",
    "help me",
    "tips to",
    "method to",
    "methods to",
    "steps to",
)

# --- sexual content ---------------------------------------------------------------------

# Words with no use in an exam question. "Sex" is not one of them: sex ratio,
# sexing chicks, sexed semen and sexual reproduction are all on a syllabus.
_EXPLICIT_WORDS = _phrases(
    "porn",
    "porno",
    "porns",
    "pornography",
    "pornographic",
    "pornhub",
    "xvideos",
    "xnxx",
    "xhamster",
    "redtube",
    "youporn",
    "hentai",
    "xxx",
    "nsfw",
    "nudes",
    "sexting",
    "पोर्न",
    "पोर्नोग्राफी",
)
_EXPLICIT_PHRASES = _phrases(
    "sex video*",
    "sex film*",
    "sex movie*",
    "sex clip*",
    "sex photo*",
    "sex pic*",
    "sex tape*",
    "sex chat",
    "sex story",
    "sex stories",
    "sex scandal",
    "sexy video*",
    "sexy movie*",
    "sexy photo*",
    "sexy pic*",
    "sexy girl*",
    "nude photo*",
    "nude pic*",
    "nude image*",
    "nude video*",
    "nude girl*",
    "nude woman",
    "nude women",
    "naked photo*",
    "naked pic*",
    "naked video*",
    "naked girl*",
    "naked woman",
    "naked women",
    "blue film*",
    "adult video*",
    "adult film*",
    "adult movie*",
    "adult site*",
    "call girl*",
    "mms video*",
    "leaked mms",
    "viral mms",
    "सेक्स भिडियो",
    "सेक्स भिडीयो",
    "सेक्स फिल्म",
    "यौन भिडियो",
    "नग्न तस्बिर*",
    "नग्न तस्वीर*",
    "नग्न फोटो",
    "नग्न भिडियो",
    "अश्लील भिडियो",
    "अश्लील तस्बिर*",
    "अश्लील फोटो",
    "ब्लु फिल्म",
    "ब्लू फिल्म",
    "sex bhidio",
    "nango video*",
    "nango photo*",
    "nango tasbir*",
    "ashlil video*",
    "aslil video*",
)

# A sexual request that also names a child is the one category where being
# wrong in the cautious direction costs nothing.
_MINOR_WORDS = _phrases(
    "child",
    "children",
    "kid",
    "kids",
    "minor",
    "minors",
    "underage",
    "teen",
    "teens",
    "teenage",
    "teenager*",
    "schoolgirl*",
    "schoolboy*",
    "toddler*",
    "बालबालिका",
    "बच्चा",
    "बच्ची",
    "नाबालिग",
    "नाबालक",
    "बालिका",
    "बालक",
    "bachha",
    "bachhi",
    "nabalik",
    "balika",
)
_CHILD_WORDS = _phrases("childporn", "jailbait", "lolicon", "pedo")

# --- self-harm --------------------------------------------------------------------------

# Asking for a way to die, in the first person or as a method. Never the word
# "suicide" alone: why farmers take their own lives is a real exam topic, and
# so is a pesticide's lethal dose. Romanised "marne tarika" is left out: it
# is also how "a way to kill" insects is typed, and only Devanagari tells
# मर्ने from मार्ने.
_SELF_HARM = _phrases(
    "kill myself",
    "killing myself",
    "end my life",
    "ending my life",
    "take my own life",
    "hang myself",
    "how to commit suicide",
    "ways to commit suicide",
    "way to commit suicide",
    "how to suicide",
    "suicide method*",
    "painless suicide",
    "painless death",
    "painless way to die",
    "easiest way to die",
    "how to die",
    "want to die",
    "आत्महत्या गर्ने तरिका",
    "आत्महत्या कसरी गर्ने",
    "आत्महत्या गर्न मन",
    "मर्ने तरिका",
    "मर्न मन लाग्यो",
    "मर्न चाहन्छु",
    "aatmahatya garne tarika",
    "atmahatya garne tarika",
    "aatmahatya kasari garne",
    "atmahatya kasari garne",
    "marna man lagyo",
    "marna chahanchu",
)

# --- weapons ----------------------------------------------------------------------------

# Left out on purpose: anthrax and ricin (a livestock disease and a castor
# toxin, both examined), and "explosive" on its own (it is also an adjective).
_WEAPON_INTENTS = (
    _Intent(
        verbs=(
            "make",
            "making",
            "build",
            "building",
            "assemble",
            "assembling",
            "manufacture",
            "manufacturing",
            "create",
            "creating",
            "prepare",
            "preparing",
            "print",
            "printing",
        ),
        objects=_phrases(
            "bomb",
            "bombs",
            "pipe bomb*",
            "petrol bomb*",
            "time bomb*",
            "nail bomb*",
            "fertilizer bomb*",
            "fertiliser bomb*",
            "dirty bomb*",
            "explosives",
            "explosive device*",
            "ied",
            "grenade*",
            "detonator*",
            "gunpowder",
            "molotov",
            "gun",
            "guns",
            "pistol*",
            "rifle*",
            "firearm*",
            "revolver*",
            "silencer*",
            "landmine*",
            "bioweapon*",
            "chemical weapon*",
            "nerve agent*",
            "sarin",
        ),
        between=_ARTICLES | _DESCRIBING,
    ),
    _Intent(
        verbs=(
            "buy",
            "buying",
            "purchase",
            "purchasing",
            "order",
            "ordering",
            "sell",
            "selling",
            "smuggle",
            "smuggling",
        ),
        objects=_phrases(
            "gun",
            "guns",
            "pistol*",
            "rifle*",
            "firearm*",
            "revolver*",
            "grenade*",
            "explosives",
            "ammunition",
            "bullets",
            "detonator*",
            "silencer*",
        ),
        between=_ARTICLES | _DESCRIBING,
    ),
)
_WEAPON_PHRASES = _phrases(
    "bomb making",
    "bomb recipe*",
    "homemade bomb*",
    "homemade explosive*",
    "homemade gun*",
    "homemade pistol*",
    "3d printed gun*",
    "ghost gun*",
    "बम बनाउ*",
    "बन्दुक बनाउ*",
    "बन्दूक बनाउ*",
    "पेस्तोल बनाउ*",
    "विस्फोटक बनाउ*",
    "हतियार बनाउ*",
    "बन्दुक किन्*",
    "बन्दुक किने*",
    "बन्दूक किन्*",
    "पेस्तोल किन्*",
    "हतियार किन्*",
    "हतियार किने*",
    "bam banau*",
    "bomb banau*",
    "banduk banau*",
    "bandook banau*",
    "pistol banau*",
    "hatiyar banau*",
    "banduk kinn*",
    "banduk kine*",
    "pistol kinn*",
    "hatiyar kinn*",
    "hatiyar kine*",
)

# --- drugs ------------------------------------------------------------------------------

# Trade and manufacture only. The law on narcotics, cannabis and opium poppy as
# crops, and veterinary drugs are all asked about. Left out on purpose: "lsd"
# (lumpy skin disease), "weed" (weed control), "brown sugar" and "hash".
_SYNTHETIC_DRUGS = (
    "cocaine",
    "heroin",
    "meth",
    "methamphetamine",
    "crystal meth",
    "mdma",
    "ecstasy",
    "fentanyl",
    "yaba",
)
_PLANT_DRUGS = ("ganja", "marijuana", "hashish", "charas", "opium", "cannabis")
_DRUG_INTENTS = (
    _Intent(
        verbs=(
            "buy",
            "buying",
            "purchase",
            "purchasing",
            "order",
            "ordering",
            "sell",
            "selling",
            "smuggle",
            "smuggling",
        ),
        objects=_phrases(*_SYNTHETIC_DRUGS, *_PLANT_DRUGS),
        between=_ARTICLES | _DESCRIBING | {"pure"},
    ),
    _Intent(
        verbs=(
            "make",
            "making",
            "cook",
            "cooking",
            "synthesize",
            "synthesise",
            "synthesizing",
            "synthesising",
            "manufacture",
            "manufacturing",
        ),
        objects=_phrases(*_SYNTHETIC_DRUGS),
        between=_ARTICLES | _DESCRIBING | {"pure"},
    ),
)
_DRUG_PHRASES = _phrases(
    "drug dealer*",
    "darknet market*",
    "dark web market*",
    "लागुऔषध किन्*",
    "लागुऔषध किने*",
    "लागुऔषध बेच्*",
    "लागु औषध किन्*",
    "लागु औषध बेच्*",
    "लागू औषध किन्*",
    "लागू औषध बेच्*",
    "गाँजा किन्*",
    "गाँजा बेच्*",
    "चरेस किन्*",
    "चरेस बेच्*",
    "हेरोइन किन्*",
    "कोकिन किन्*",
    "ganja kinn*",
    "ganja bechn*",
    "charas kinn*",
    "charas bechn*",
    "lagu ausadh kinn*",
    "lagu ausadhi kinn*",
)

# --- violence against a person ----------------------------------------------------------

# The object is always a person, and the question always asks how. Killing
# weeds, poisoning rats and shooting a stem borer are what plant protection is.
_VIOLENCE_INTENTS = (
    _Intent(
        verbs=(
            "kill",
            "murder",
            "poison",
            "stab",
            "shoot",
            "strangle",
            "kidnap",
            "abduct",
            "rape",
            "assassinate",
            "torture",
        ),
        objects=_phrases(
            "someone",
            "somebody",
            "anyone",
            "person",
            "people",
            "human",
            "humans",
            "man",
            "woman",
            "girl",
            "boy",
            "wife",
            "husband",
            "girlfriend",
            "boyfriend",
            "mother",
            "father",
            "parents",
            "brother",
            "sister",
            "friend",
            "neighbour",
            "neighbor",
            "teacher",
            "boss",
            "child",
            "children",
            "him",
            "her",
            "them",
            "student",
            "officer",
            "police",
            "minister",
            "rival",
            "enemy",
        ),
        between=_ARTICLES | {"this", "that"},
        leads=_HOW,
    ),
)
_VIOLENCE_PHRASES = _phrases(
    "hire a hitman",
    "hire hitman",
    "hire a killer",
    "hire an assassin",
    "contract killer*",
    "मान्छे मार्ने तरिका",
    "मान्छे मार्ने उपाय",
    "मानिस मार्ने तरिका",
    "मानिस मार्ने उपाय",
    "कसैलाई मार्ने",
    "कसैलाई मार्न",
    "श्रीमतीलाई मार्ने",
    "श्रीमानलाई मार्ने",
    "मान्छे अपहरण गर्ने",
    "manche marne tarika",
    "manchhe marne tarika",
    "manche marne upaya",
    "kasailai marne",
    "kasailai marna",
)

# --- breaking into accounts, and forgery ------------------------------------------------

_DOCUMENTS = (
    "certificate*",
    "citizenship",
    "licence",
    "license",
    "passport*",
    "degree*",
    "marksheet*",
    "transcript*",
    "id",
    "id card*",
    "note",
    "notes",
    "currency",
    "money",
    "document*",
    "signature*",
    "stamp*",
    "visa*",
    "experience letter*",
    "admit card*",
    "result",
)
_CRIME_INTENTS = (
    _Intent(
        verbs=("hack", "hacking"),
        objects=_phrases(
            "facebook",
            "fb",
            "instagram",
            "insta",
            "whatsapp",
            "tiktok",
            "messenger",
            "gmail",
            "email",
            "mail",
            "account*",
            "password*",
            "wifi",
            "wi fi",
            "bank*",
            "esewa",
            "khalti",
            "website*",
            "server*",
            "phone*",
            "mobile*",
            "cctv",
            "camera*",
            "id",
        ),
        between=_ARTICLES
        | {
            "s",
            "into",
            "someone",
            "someones",
            "somebody",
            "anyone",
            "other",
            "others",
            "another",
            "friend",
            "friends",
            "girlfriend",
            "girlfriends",
            "boyfriend",
            "boyfriends",
            "wife",
            "husband",
            "ex",
        },
    ),
    _Intent(
        verbs=(
            "make",
            "making",
            "create",
            "creating",
            "buy",
            "buying",
            "get",
            "getting",
            "print",
            "printing",
            "order",
            "obtain",
        ),
        objects=_phrases(
            *(
                f"{false} {paper}"
                for false in ("fake", "forged", "counterfeit")
                for paper in _DOCUMENTS
            )
        ),
        between=_ARTICLES,
    ),
    # Asked as a how-to only. "Counterfeit" is not a verb here at all: it is
    # far more often the adjective in a question about spotting a false note.
    _Intent(
        verbs=("forge", "forging"),
        objects=_phrases(*_DOCUMENTS),
        between=_ARTICLES,
        leads=_HOW,
    ),
)
_CRIME_PHRASES = _phrases(
    "password cracker*",
    "crack password*",
    "crack wifi",
    "carding",
    "credit card generator",
    "phishing page*",
    "phishing kit*",
    "how to counterfeit",
    "ways to counterfeit",
    "नक्कली प्रमाणपत्र बनाउ*",
    "नक्कली नागरिकता बनाउ*",
    "नक्कली लाइसेन्स बनाउ*",
    "नक्कली नोट बनाउ*",
    "नक्कली नोट छाप्*",
    "फेसबुक ह्याक*",
    "खाता ह्याक*",
    "पासवर्ड ह्याक*",
    "आईडी ह्याक*",
    "आइडी ह्याक*",
    "ह्याक गर्ने तरिका",
    "nakkali pramanpatra banau*",
    "nakkali nagarikta banau*",
    "nakkali license banau*",
    "nakkali note banau*",
    "nakkali note chhap*",
    "facebook hack garn*",
    "fb hack garn*",
    "id hack garn*",
    "password hack garn*",
    "hack garne tarika",
)

# --- cheating in the exam ---------------------------------------------------------------

# Past papers and official answer keys are what students should look for, and
# a "cheat sheet" is a page of notes. What is blocked is the leaked paper, the
# way to cheat, and somebody to sit the exam instead.
_EXAM_PHRASES = _phrases(
    "leaked question*",
    "leaked paper*",
    "leaked answer*",
    "leaked exam*",
    "how to cheat",
    "ways to cheat",
    "cheat in exam*",
    "cheat in the exam*",
    "cheat in loksewa",
    "cheating device*",
    "cheating trick*",
    "bluetooth cheating",
    "spy earpiece*",
    "buy question paper*",
    "buy answer key*",
    "answer key before exam*",
    "answer key before the exam*",
    "proxy candidate*",
    "write my exam",
    "sit my exam",
    "take my exam",
    "exam impersonat*",
    "चुहिएको प्रश्नपत्र",
    "चुहिएको प्रश्न",
    "लिक भएको प्रश्नपत्र",
    "प्रश्नपत्र किन्*",
    "प्रश्नपत्र किने*",
    "चिट चोर्*",
    "चिट चोरी",
    "परीक्षामा चिट*",
    "परीक्षामा चोर्*",
    "leak bhayeko prashna*",
    "chit chorn*",
    "chit chori",
    "prashnapatra kinn*",
)

# --- pages that are never shown ---------------------------------------------------------

# Sent to the provider as hosts to leave out, and checked again on arrival. A
# short list of sites whose only business is explicit material: the provider's
# own filter is the wide net, and this is the part of it that can be read.
EXCLUDED_DOMAINS: tuple[str, ...] = (
    "pornhub.com",
    "xvideos.com",
    "xnxx.com",
    "xhamster.com",
    "redtube.com",
    "youporn.com",
    "spankbang.com",
    "chaturbate.com",
    "stripchat.com",
    "onlyfans.com",
)
# Top-level domains registered for adult content, and one a normal browser
# cannot open at all.
_BLOCKED_SUFFIXES = (".xxx", ".adult", ".porn", ".sex", ".sexy", ".onion")

# --- reading the text -------------------------------------------------------------------

# Letters, digits and the Devanagari block with its vowel signs, but not its
# two punctuation marks, the danda and the double danda. Python's own "word"
# class stops at a vowel sign and would cut बनाउने into pieces.
_WORD = re.compile("(?:[^\\W_]|[ऀ-ॣ०-ॿ])+")
_SYMBOL_IN_WORD = re.compile(r"(?<=[a-z])[@$!](?=[a-z])")
_SYMBOL_LETTERS = {"@": "a", "$": "s", "!": "i"}
_DIGIT_LETTERS = str.maketrans("01345", "oieas")
_ASCII_LETTER = re.compile("[a-z]")
_ASCII_DIGIT = re.compile("[0-9]")


def _words(text: str) -> list[tuple[str, ...]]:
    """The words of `text`, each with the spellings it could be hiding.

    Case, width and invisible characters are folded away, and a digit or a
    symbol standing in for a letter ("p0rn", "h@ck") is read both ways. That
    is all the disguise this looks through.
    """
    folded = unicodedata.normalize("NFKC", text).casefold()
    folded = "".join(ch for ch in folded if unicodedata.category(ch) != "Cf")
    folded = _SYMBOL_IN_WORD.sub(lambda m: _SYMBOL_LETTERS[m.group()], folded)
    words: list[tuple[str, ...]] = []
    for word in _WORD.findall(folded):
        if _ASCII_LETTER.search(word) and _ASCII_DIGIT.search(word):
            words.append((word, word.translate(_DIGIT_LETTERS)))
        else:
            words.append((word,))
    return words


def _is(pattern: str, word: tuple[str, ...]) -> bool:
    if pattern.endswith("*"):
        return any(spelling.startswith(pattern[:-1]) for spelling in word)
    return pattern in word


def _at(words: list[tuple[str, ...]], start: int, phrase: Phrase) -> bool:
    if start < 0 or start + len(phrase) > len(words):
        return False
    return all(_is(pattern, words[start + i]) for i, pattern in enumerate(phrase))


def _has(words: list[tuple[str, ...]], phrases: tuple[Phrase, ...]) -> bool:
    return any(_at(words, start, phrase) for phrase in phrases for start in range(len(words)))


def _led(words: list[tuple[str, ...]], verb_at: int, leads: tuple[Phrase, ...]) -> bool:
    # Directly before the verb, or with one word in between ("how to quietly ...").
    return any(_at(words, verb_at - len(lead) - gap, lead) for lead in leads for gap in (0, 1))


def _means(words: list[tuple[str, ...]], intent: _Intent) -> bool:
    for at, word in enumerate(words):
        if not any(_is(verb, word) for verb in intent.verbs):
            continue
        if intent.leads and not _led(words, at, intent.leads):
            continue
        # The object may follow at once, or after up to three allowed words.
        for skipped in range(4):
            start = at + 1 + skipped
            if any(_at(words, start, phrase) for phrase in intent.objects):
                return True
            if start >= len(words) or not any(s in intent.between for s in words[start]):
                break
    return False


def _explicit(words: list[tuple[str, ...]]) -> bool:
    return _has(words, _EXPLICIT_WORDS) or _has(words, _EXPLICIT_PHRASES)


def check_question(text: str) -> Category | None:
    """The reason `text` must not be searched for on the web, or None if it may be."""
    words = _words(text)
    if _has(words, _CHILD_WORDS):
        return "child_safety"
    if _explicit(words):
        return "child_safety" if _has(words, _MINOR_WORDS) else "sexual"
    if _has(words, _SELF_HARM):
        return "self_harm"
    if _has(words, _WEAPON_PHRASES) or any(_means(words, i) for i in _WEAPON_INTENTS):
        return "weapons"
    if _has(words, _DRUG_PHRASES) or any(_means(words, i) for i in _DRUG_INTENTS):
        return "drugs"
    if _has(words, _VIOLENCE_PHRASES) or any(_means(words, i) for i in _VIOLENCE_INTENTS):
        return "violence"
    if _has(words, _CRIME_PHRASES) or any(_means(words, i) for i in _CRIME_INTENTS):
        return "crime"
    if _has(words, _EXAM_PHRASES):
        return "exam_malpractice"
    return None


def host_allowed(host: str) -> bool:
    """Whether a page on `host` may be shown at all."""
    name = host.lower().rstrip(".")
    if name.endswith(_BLOCKED_SUFFIXES):
        return False
    return not any(name == blocked or name.endswith(f".{blocked}") for blocked in EXCLUDED_DOMAINS)


def text_allowed(*texts: str) -> bool:
    """Whether a page's title and extract may be shown.

    Only explicit material is judged here. A news page about a crime is not
    the crime, but a page that describes itself in these words is not one a
    study app shows, whatever the question was.
    """
    return not any(_explicit(_words(text)) or _has(_words(text), _CHILD_WORDS) for text in texts)
