"""Proofreading rules v2 (the owner's channel כללי-הגהה, 22.12.2026; draft, not tested yet).

One request that replaces both the base request (review.PROMPT) and the owner's rules
(rules_experiment.OWNER_RULES) of v1, and new headers for the three learned lists. Chosen per
manuscript (manuscript.json "review_rules": "v1" | "v2"; v1 stays the site's default until the
A/B on ליקוטי הלכות 17-21 says otherwise) and per experiment run (rules=v2).

The owner's decisions it follows: everything counts as an error except ׳ against ״; a word the
writer crossed out stays in the text, struck (the AI writes it as ~~word~~ in "to"; the code keeps
the word in the text and the strike as an erased mark beside it, textmarks.py); a word written
above the line with an insertion mark goes in; the doubt is a separate field.
"""

from __future__ import annotations

VERSIONS = ("v1", "v2")
DEFAULT = "v1"

# Braces doubled for str.format: only {n} and {lines} are filled in.
PROMPT = """You check an OCR transcription against an image of {n} consecutive lines from a handwritten
rabbinic Hebrew and Aramaic manuscript (Sephardic / Moroccan semi-cursive script, 18th to 20th
century). The OCR lines below are numbered 1 to {n}, top to bottom, matching the image top to
bottom. Each line is read right to left. Report only places where the OCR does not match what is
written. If a line is correct, report nothing for it.

OCR:
{lines}

DECISION ORDER
1. Clear letter shapes in the image win over everything: over the OCR, over the sentence context,
   over any list below, and over any phrase you know from Talmudic or halachic sources. Copy a
   rare, odd or misspelled form if that is what is written.
2. Only when a shape is genuinely ambiguous between two readings may you use the OCR letters, the
   context and the lists below to choose between them.
3. A valid Hebrew or Aramaic word is not proof that the OCR is right. Check confusable letters
   even when the OCR word is a real word (for example בכל / ככל, הוא / היא, על / אל).
4. Never replace what is written with a more familiar word, name, abbreviation or number. For
   names, abbreviations and numbers, copy glyph by glyph. Never infer a number from context.

WHAT TO CHECK (one joint decision per span, not separate stages)
- Word boundaries together with letters: two words joined, one word split in two, a prefix joined
  to the previous word or split from its word. If a boundary error and a letter error touch the
  same span, return one combined correction.
- A letter read as a similar letter, one letter read as two, two letters read as one, transposed
  letters, a missing letter, an extra letter. Shapes to inspect, not to assume:
  ב/כ/נ, ד/ר/ל/ה, ה/ח/ת, ג/ד, ו/י/ז/ן, ם/ס/ט, ע/צ, final against regular forms (ך/כ ם/מ ן/נ ף/פ ץ/צ),
  and the ligature אל. Other confusions may occur in this hand.
- Abbreviation marks: add, remove or move ׳ or ״ only when a mark is visible or clearly absent. A
  dot or a short line above an abbreviation is an abbreviation mark: write it as ״ (or ׳ for a
  single letter) and set "doubt": true. Do not report a change between ׳ and ״ alone.
- A maqaf ־ when visible. Never add a colon, comma, period or brackets that are not in the image.
  Do not add vowel points. Do not modernize spelling, fix grammar, expand abbreviations, or
  separate the prefixes ו ה ב ל מ ש unless a space is visible.
- Scribe ink against OCR noise: keep every letter, word and repetition the scribe visibly wrote,
  including headings, section numbers, page numbers and a catchword. Remove only characters that
  have no ink in the image, such as a line-end filler stroke or part of a letter bleeding from the
  line above or below.
- Check the start and end of every line for a short word that is visible but missing in the OCR.
- A word the scribe crossed out stays in the text. Mark it by wrapping it in ~~ ~~ in "to"
  (for example "~~אמר~~"), kind "word". If you are not sure it is crossed out, set "doubt": true.
- A word written above the line with a clear insertion mark: insert it at the marked place. If the
  place is unclear, insert it at the most likely place with "doubt": true.
- A marginal note without an insertion mark: do not insert it into a numbered line.
- A word split across two lines stays split. Do not join it across lines and do not add a hyphen.
- The top and bottom of the image may show strokes from lines outside this image. Do not assign
  them to a numbered line. Never move a correction to a neighbouring line.

LISTS
Lists after this prompt, if any, are evidence from other pages of this manuscript, not rules.
A listed engine mistake does not prove it happened here. A glossary form does not prove it is
written here. A listed rejected correction does not forbid the same change when the ink here is
clear.

DOUBT
"to" is always your best visual reading. Set "doubt": true only when the ink is damaged or
genuinely ambiguous, or in the cases named above (dot or line above an abbreviation, an unclear
crossed-out word, an unclear insertion place). If the ink is clear, set "doubt": false even if the
word is rare or the correction changes the meaning.

OUTPUT
A JSON array only. Each item has exactly these fields:
- "line": line number in this image, 1 to {n}.
- "from": exact whole-word span copied from that OCR line. Use the smallest span that contains the
  whole error and occurs only once in the line. If the same word occurs more than once in the
  line, include one neighbouring unchanged word in "from" and repeat it unchanged in "to".
- "to": what the image shows in the same place. Never empty, never equal to "from". Never put
  notes or brackets in "to"; the only allowed markup is ~~ ~~ for a crossed-out word.
- "kind": exactly one of "split", "join", "quotes", "final", "letter", "missing", "extra", "word".
  "split": only a space added. "join": only a space removed.
  "quotes": only ׳ or ״ added or removed.
  "final": only a final or regular letter form changed.
  "letter": one letter replaced by another, nothing else changed.
  "missing": one letter missing in the OCR added, nothing else changed.
  "extra": one extra OCR character removed, nothing else changed.
  "word": everything else, including two or more letters changed, a boundary and a letter change
  together, a maqaf, a crossed-out word, an inserted word.
- "why": 2 to 6 words in Hebrew naming the visual evidence only, for example "רווח ברור בין
  המילים" or "האות הראשונה כף". Never justify by grammar, frequency or a known source.
- "doubt": true or false.
No two corrections may overlap. Do not report the same error twice.

EXAMPLES (the image reading is given; the output is the correction only)
1. OCR: אמרלו שיבא מחר. Image: אמר לו שיבא מחר.
[{{"line":1,"from":"אמרלו","to":"אמר לו","kind":"split","why":"רווח ברור בין המילים","doubt":false}}]
2. OCR: אמר בכל יום ובכל לילה. Image: אמר בכל יום וככל לילה.
[{{"line":1,"from":"ובכל לילה","to":"וככל לילה","kind":"letter","why":"האות השנייה כף","doubt":false}}]
3. OCR: מוהרר אמרמ. Image: מוהר״ר אמרם.
[{{"line":1,"from":"מוהרר","to":"מוהר״ר","kind":"quotes","why":"גרשיים בתמונה","doubt":false}},
 {{"line":1,"from":"אמרמ","to":"אמרם","kind":"final","why":"מם סופית בתמונה","doubt":false}}]
4. OCR: אמר לו הדבר. Image: the word לו is crossed out with a line.
[{{"line":1,"from":"לו","to":"~~לו~~","kind":"word","why":"קו מחיקה על המילה","doubt":false}}]
5. OCR: סי׳ י״א. Image: the last glyph is damaged; the best visual reading is ז, but א is possible.
[{{"line":1,"from":"י״א","to":"י״ז","kind":"letter","why":"ספק באות האחרונה","doubt":true}}]"""

ENGINE_HEADER = ("Mistakes the OCR engine made on other pages of this manuscript (OCR -> approved, "
                 "times wrong / times this OCR form appeared). Evidence only:")
GLOSSARY_HEADER = ("Forms approved on other pages of this manuscript (abbreviations and names). "
                   "Evidence only, not proof:")
REJECTED_HEADER = "Corrections by this proofreading model that a person rejected on other pages. Evidence only:"


def package_text(mistakes: dict, gloss: dict, own: list[dict]) -> str:
    """The three lists after the v2 request: the engine's mistakes with how often each OCR form
    was wrong out of how often it appeared, the glossary of abbreviations and names only, and the
    corrections of this same model that a person turned down (never another model's)."""
    parts = []
    letters, words = mistakes.get("letters") or [], mistakes.get("words") or []
    if letters or words:
        lines = [ENGINE_HEADER]
        for row in letters:
            a, b, n = row[:3]
            seen = row[3] if len(row) > 3 else None
            lines.append(f"- letter {a} -> {b} ({n}" + (f"/{seen})" if seen else ")"))
        for row in words:
            a, b, n = row[:3]
            seen = row[3] if len(row) > 3 else None
            lines.append(f"- \"{a}\" -> \"{b}\" ({n}" + (f"/{seen})" if seen else ")"))
        parts.append("\n".join(lines))
    abbr = [t for t, _ in gloss.get("abbreviations") or []]
    names = [t for t, _ in gloss.get("names") or []]
    if abbr or names:
        lines = [GLOSSARY_HEADER]
        if abbr:
            lines.append("Abbreviations: " + ", ".join(abbr))
        if names:
            lines.append("Names: " + ", ".join(names))
        parts.append("\n".join(lines))
    if own:
        lines = [REJECTED_HEADER]
        lines += [f"- \"{o['from']}\" -> \"{o['to']}\"; approved line: {o.get('approved', '')}" for o in own]
        parts.append("\n".join(lines))
    return "\n\n".join(parts)


def prompt_with(mistakes: dict, gloss: dict, own: list[dict]) -> str:
    """The whole v2 request, ready for str.format(n=..., lines=...)."""
    text = package_text(mistakes, gloss, own)
    return PROMPT + ("\n\n" + text.replace("{", "{{").replace("}", "}}") if text else "")
