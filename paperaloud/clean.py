"""Turn paper text into text that sounds right when read aloud.

Two jobs:
* remove things a listener does not need (citations, figure-panel pointers,
  URLs, leftover PDF debris), and
* rewrite notation a text-to-speech voice reads badly (3' UTR, ~, ±, µM, et al.).
"""
from __future__ import annotations

import re

# --- citations -----------------------------------------------------------

_AUTHOR = r"[A-Z][A-Za-z'\u2019\-]+(?:\s(?:van|von|de|der|da|di|le|la)\s[A-Z][A-Za-z'\-]+)?"
_YEAR = r"(?:19|20)\d{2}[a-z]?"
_ONE_CITE = (
    rf"(?:e\.g\.,?\s*|see\s+(?:also\s+)?|reviewed\s+in\s+|cf\.\s*)?"
    rf"{_AUTHOR}(?:\s+(?:et\s*al\.?|and\s+{_AUTHOR}|&\s+{_AUTHOR}))?,?\s+{_YEAR}"
    rf"(?:\s*,\s*{_YEAR})*"
)
_YEAR_END = re.compile(rf"(?:\b{_YEAR}|\bin press|\bsubmitted|\bunpublished(?: data)?|"
                       rf"\bpersonal communication)\s*$", re.I)
_PAREN = re.compile(r"\s?[(\[]([^()\[\]]{3,400})[)\]]")


def _is_author_year_group(inner: str) -> bool:
    parts = [p.strip() for p in re.split(r";", inner) if p.strip()]
    if not parts:
        return False
    for p in parts:
        p = re.sub(r"^(?:e\.g\.,?|see(?: also)?|reviewed in|cf\.|for (?:a )?review(?:s)?,? see)\s*", "", p, flags=re.I)
        if len(p) > 120 or not re.search(r"[A-Z]", p) or not _YEAR_END.search(p):
            return False
    return True


def _drop_author_year(text: str) -> str:
    return _PAREN.sub(lambda m: "" if _is_author_year_group(m.group(1)) else m.group(0), text)


# Bare numeric citations: [1], [1,2], [3-5], [1–3, 7]
_BRACKET_NUM = re.compile(r"\s?\[\s*\d{1,3}(?:\s*[,\u2013\u2014-]\s*\d{1,3})*\s*\]")
# Parenthesised numbers in numbered-citation journals: (1, 2), (12–14). Only
# when the paper otherwise looks numbered (decided by caller).
_PAREN_NUM = re.compile(r"\s?\(\s*\d{1,3}(?:\s*[,\u2013\u2014-]\s*\d{1,3})*\s*\)")
# Superscript citation digits glued to words: "cancer.12,13" or "cancer12–14"
_SUPER_NUM = re.compile(r"(?<=[a-z\)\.,])(\d{1,3}(?:[,\u2013\u2014-]\d{1,3})+)(?=[\s.,;]|$)")
_INVISIBLE = re.compile(r"\s*\u2063(?:\s*[,;\u2013\u2014-]?\s*\u2063)*")

# --- pointers to figures and supplements ---------------------------------

_FIG_REF = (
    r"(?:Supplementa(?:ry|l)\s+|Extended\s+Data\s+|Appendix\s+|Expanded\s+View\s+)?"
    r"(?:Fig(?:ure)?s?\.?|Tables?|Movies?|Videos?|Data(?:sets?)?|Files?|Notes?|Text)[\s-]*"
    r"(?:(?:S|EV)\s?)?\d+(?:[a-z]{1,4}(?![a-z])|[\s.]?[A-Za-z](?![a-z]))?"
    r"(?:\s?[\u2014\u2013-]\s?(?:figure\s+supplements?|source\s+data|video)\s+\d+[A-Za-z]?)?"
    r"(?:\s*(?:[,\u2013\u2014-]|and|&)\s*(?:(?:Fig(?:ure)?s?\.?\s*)?(?:S|EV)?\d+)?(?:\s?[A-Za-z](?![a-z]))?)*"
)
_POINTER_PART = re.compile(
    rf"^(?:see\s+|also\s+|and\s+|e\.g\.,?\s*|right\s+|left\s+|top\s+|bottom\s+)*"
    rf"(?:{_FIG_REF}|(?:the\s+)?[“\"‘']?\s*(?:Materials\s+and\s+)?Methods\s*[”\"’']?(?:\s+section)?|"
    rf"STAR\s+Methods|Experimental\s+Procedures|"
    rf"Additional\s+file\s+\d+.*|Dataset\s+EV\d+.*|Supplementary\s+\w+.*|Source\s+data.*|"
    rf"Appendix.*|S\d+\s+(?:Fig|Table|File|Text|Data)\.?)"
    rf"(?:\s+(?:for\s+details|and\s+(?:{_FIG_REF})|in\s+(?:{_FIG_REF})|and\s+data\s+not\s+shown|in\s+(?:Document|File|Text|Dataset|Appendix)\s+S?\d+))*\s*$",
    re.I,
)


def _is_cite_part(p: str) -> bool:
    p = re.sub(r"^(?:e\.g\.,?|see(?: also)?|reviewed in|cf\.|for (?:a )?reviews?,? see|and)\s*", "", p.strip(), flags=re.I)
    if re.fullmatch(rf"{_YEAR}(?:\s*,\s*{_YEAR})*", p):
        return True            # "...; 2004)" continuing the previous author
    if re.fullmatch(r"[A-Z][\w'’-]+(?:\s(?:and|&)\s[A-Z][\w'’-]+)?\s+et\s+al\.?,?", p):
        return True            # "(Zhang et al., Chu et al.)" where the reference numbers were superscripts
    return len(p) <= 120 and bool(re.search(r"[A-Z]", p)) and bool(_YEAR_END.search(p))


_LEAD_REF = re.compile(rf"^(?:see\s+|also\s+|and\s+|e\.g\.,?\s*)*{_FIG_REF}\s*", re.I)
_LOCATION = re.compile(
    r"^(?:(?:the\s+)?(?:left|right|middle|center|top|bottom|upper|lower|first|second|third|last|"
    r"inset|insets|panels?|lanes?|columns?|rows?|tracks?|bars?|red|blue|green|black|gray|grey|"
    r"orange|purple|yellow|dashed|dotted|solid|line|lines|curve|curves|arrows?|arrowheads?|"
    r"asterisks?|and|or|vs\.?|compare|\d+|[A-Za-z])\b[\s,;:–-]*)+$", re.I)


def _strip_lead_ref(p: str) -> str | None:
    """'Figure 4C, left panel' -> '' ; 'Figure 3a, P = 0.0007' -> 'P = 0.0007'; else None."""
    m = _LEAD_REF.match(p)
    if not m or not m.group(0).strip():
        return None
    end = m.end()
    # Don't let "Figure 3a, P = 0.01" lose its P to the panel-letter pattern.
    stat = re.search(r"[,\s]+([A-Za-z])\s*$", m.group(0))
    if stat and re.match(r"\s*(?:\d|squared)?\s*[=<>≤≥]", p[end:]):
        end = m.start() + stat.start()
    separated = bool(re.search(r"[,;:]\s*$", p[:end]))
    rest = p[end:]
    while True:                                   # further references: "... and Table S7, ..."
        separated = separated or bool(re.match(r"\s*[,;:]", rest))
        r2 = re.sub(r"^(?:and|&)\s+", "", rest.lstrip(" ,;:"))
        m2 = _LEAD_REF.match(r2)
        if not (m2 and m2.group(0).strip()):
            break
        separated = separated or bool(re.search(r"[,;:]\s*$", m2.group(0)))
        rest = r2[m2.end():]
    rest = rest.strip(" ,;:")
    for pat in (r"^(?:and\s+)?(?:discussed|described|shown|detailed)\s+(?:below|above|later)$",
                r"^for\s+(?:exact\s+values|details|more\s+details|examples?)$",
                r"^(?:and\s+)?(?:see\s+)?(?:the\s+)?[“\"]?\s*(?:Materials\s+and\s+)?Methods\s*[”\"]?(?:\s+section)?$",
                r"^of\s+this\s+\w+$",
                r"^clusters?\s+[A-Z]?\d+(?:\s*(?:,|and)\s*[A-Z]?\d+)*$"):
        rest = re.sub(pat, "", rest)
    if not rest or _LOCATION.match(rest) or _POINTER_PART.match(rest) \
            or re.fullmatch(r"[“\"'‘][^”\"'’]{0,40}[”\"'’]\s*\w*", rest):
        return ""
    if not separated:
        return None          # the reference is part of a real sentence; keep it all
    return rest


def _drop_parentheticals(text: str) -> str:
    """Remove citation and figure-pointer parts of each parenthetical; keep real content."""
    def fix(m):
        inner = m.group(1)
        parts = [p.strip() for p in re.split(r";|,(?=\s*(?:see\s)?(?:Fig|Figure|Table|Supp|Additional|Methods))", inner)]
        parts = [p for p in parts if p]
        keep = []
        for p in parts:
            if _POINTER_PART.match(p) or _is_cite_part(p):
                continue
            rest = _strip_lead_ref(p)
            if rest is None:
                keep.append(p)
            elif rest:
                keep.append(rest)
        if keep == parts:
            return m.group(0)
        return f" ({'; '.join(keep)})" if keep else ""
    return _PAREN.sub(fix, text)


_URL = re.compile(r"\s?(?:https?://|www\.)[^\s()]+?(?=[).,;:\]]*(?:\s|$))|\s?doi:\s*[^\s()]+?(?=[).,;:\]]*(?:\s|$))"
                  r"|\s?\b10\.\d{4,9}/[^\s()]+?(?=[).,;:\]]*(?:\s|$))")

# --- speech normalisation ------------------------------------------------

_SPEECH = [
    (re.compile(r"\b([35])\s?(?:\u2032|'|\u2019)?\s(and|or|to|versus|vs\.?)\s([35])\s?(?:\u2032|'|\u2019)(?=[\s-])"),
     r"\1-prime \2 \3-prime"),                      # "5 and 3′ ends" -> both spoken as prime
    (re.compile(r"\b([35])\s?(?:\u2032|'|\u2019)\s?-\s?(?=[A-Za-z35])"), r"\1-prime "),
    (re.compile(r"\b([35])\s?(?:0|\u2032|'|\u2019|\u02b9)\s?(?=[- ]?(?:UTRs?|untranslated|ends?|terminal|terminus|termini|regions?|splice|cap|leader|flank|most|to|-|ss\b|SS\b|RACE|seq|biased|tag|tails?|exons?|sites?))"), r"\1-prime "),
    (re.compile(r"\b([35])\s?(?:\u2032|'|\u2019)"), r"\1-prime"),
    (re.compile(r"\bet\s*al\.(?=\s+[A-Z])"), "and colleagues."),
    (re.compile(r"\bet\s*al\.?(?=\s|,|;|\)|$|\.)"), "and colleagues"),
    (re.compile(r"\be\.g\.,?"), "for example,"),
    (re.compile(r"\bi\.e\.,?"), "that is,"),
    (re.compile(r"\bvs?\.(?=\s)"), "versus"),
    (re.compile(r"\bcf\.\s"), "compare "),
    (re.compile(r"\bapprox\.\s"), "approximately "),
    (re.compile(r"\bresp\.\s"), "respectively "),
    (re.compile(r"\bFigs?\.\s?(?=\d)"), "Figure "),
    (re.compile(r"\bEqs?\.\s?(?=\d)"), "Equation "),
    (re.compile(r"\bRef\.\s?(?=\d)"), "reference "),
    (re.compile(r"\s?~\s?(?=\d)"), " about "),
    (re.compile(r"\s?\u2248\s?"), " approximately "),
    (re.compile(r"\s?\u00b1\s?"), " plus or minus "),
    (re.compile(r"\s?\u2264\s?"), " less than or equal to "),
    (re.compile(r"\s?\u2265\s?"), " greater than or equal to "),
    (re.compile(r"(?<=\s)<\s?(?=[\d.])"), "less than "),
    (re.compile(r"(?<=\s)>\s?(?=[\d.])"), "greater than "),
    (re.compile(r"\s?\u00d7\s?(?=\d)"), " times "),
    (re.compile(r"(?<=\d)\s?\u00d7(?=\s|$)"), "-fold"),
    (re.compile(r"(?<=\d)\s?\u00b0C\b"), " degrees Celsius"),
    (re.compile(r"(?<=\d)\s?(?:\u00b5|\u03bc)M\b"), " micromolar"),
    (re.compile(r"(?<=\d)\s?nM\b"), " nanomolar"),
    (re.compile(r"(?<=\d)\s?mM\b"), " millimolar"),
    (re.compile(r"(?<=\d)\s?(?:\u00b5|\u03bc)g\b"), " micrograms"),
    (re.compile(r"(?<=\d)\s?(?:\u00b5|\u03bc)[lL]\b"), " microliters"),
    (re.compile(r"(?<=\d)\s?(?:\u00b5|\u03bc)m\b"), " micrometers"),
    (re.compile(r"(?<=\d)\s?ng\b"), " nanograms"),
    (re.compile(r"(?<=\d)\s?kb\b"), " kilobases"),
    (re.compile(r"(?<=\d)\s?nt\b"), " nucleotides"),
    (re.compile(r"(?<=\d)\s?bp\b"), " base pairs"),
    (re.compile(r"\b(?:\u00b5|\u03bc)(?=[gLlMm]\b)"), "micro"),
    (re.compile(r"(?<=\d)\s?%"), " percent"),
    (re.compile(r"\bp\s?<\s?"), "p less than "),
    (re.compile(r"\bP\s?<\s?"), "P less than "),
    (re.compile(r"\b[pP]\s?=\s?(?=[\d.])"), "P equals "),
    (re.compile(r"\b[pP]\s?>\s?(?=[\d.])"), "P greater than "),
    (re.compile(r"(?<=\d)\s?[\u2013\u2014](?=\d)"), " to "),
    (re.compile(r"\bn\s?=\s?(?=\d)"), "n equals "),
    (re.compile(r"\bR\s?2\b|\bR\u00b2"), "R squared"),
    (re.compile(r"\blog\s?2\b|\blog\u2082"), "log 2"),
    (re.compile(r"\b10\^(-?\d+)\b"), r"10 to the power \1"),
    (re.compile(r"\u2192"), " to "),
    (re.compile(r"\s?/\s?(?=(?:mL|ml|L|kg|g|h|min|s|day|cell|cells)\b)"), " per "),
]

_GREEK = {"α": "alpha", "β": "beta", "γ": "gamma", "δ": "delta", "ε": "epsilon", "κ": "kappa",
          "λ": "lambda", "σ": "sigma", "τ": "tau", "ω": "omega", "Δ": "delta", "χ": "chi"}

_DEBRIS = [
    (re.compile(r"\(\s*(?:refs?|REFS?|ReFS?)\.?\s*[\d,\u2013\s-]*\)", re.I), ""),   # "(Ref. 70)"
    (re.compile(r"\s?\(\s*(?:reviewed\s+in|see(?:\s+also)?|e\.g\.,?|for\s+(?:a\s+)?reviews?,?\s+see|"
                r"as\s+in|and|refs?\.?)\s*[,;]?\s*\)", re.I), ""),
    (re.compile(r"\(\s*[,;\s]*\)"), ""),          # empty parens left after removal
    (re.compile(r"\[\s*[,;\s]*\]"), ""),
    (re.compile(r"\(\s*[;,]\s*"), "("),
    (re.compile(r"\s*[;,]\s*\)"), ")"),
    (re.compile(r"\s+([,.;:!?])"), r"\1"),
    (re.compile(r"([,;])\1+"), r"\1"),
    (re.compile(r"\.\s*\.(?!\.)"), "."),
    (re.compile(r"\s{2,}"), " "),
    (re.compile(r"\(\s+"), "("),
    (re.compile(r"\s+\)"), ")"),
    (re.compile(r"\b(\w+)- (?=[a-z])"), r"\1-"),   # "isoform- specific" from line wraps
    (re.compile(r"\b(cis|trans|in|ex|de|non|pre|post|anti|co|re|self)\s-(?=[a-z])", re.I), r"\1-"),
]


def looks_numbered(text: str) -> bool:
    """Does the paper cite by number rather than author-year?"""
    nums = len(_BRACKET_NUM.findall(text)) + len(_PAREN_NUM.findall(text))
    years = len(re.findall(rf"\(\s*{_AUTHOR}[^()]{{0,40}}{_YEAR}", text))
    return nums > 8 and nums > years


def strip_citations(text: str, numbered: bool = False) -> str:
    text = _INVISIBLE.sub("", text)
    # "(Zhang et al., Chu et al.)": citations whose numbers or years were set as superscripts
    text = re.sub(r"\s?\((?:(?:see |e\.g\.,? )?[A-Z][\w'’-]+(?:\s(?:and|&)\s[A-Z][\w'’-]+)?\s+et\s+al\.?"
                  r"(?:\s*[,;]\s*(?:and\s+)?|\s*(?=\))))+\)", "", text)
    text = _drop_parentheticals(text)
    # Author-year citations inside a sentence: "as shown by Smith et al. (2020)" -> keep the name.
    text = re.sub(rf"(\bet\s*al\.?)\s*\(\s*{_YEAR}(?:\s*[,;]\s*{_YEAR})*\s*\)", r"\1", text)
    text = re.sub(rf"({_AUTHOR})\s*\(\s*{_YEAR}\s*\)", r"\1", text)
    text = _BRACKET_NUM.sub("", text)
    if numbered:
        text = _PAREN_NUM.sub("", text)
        text = _SUPER_NUM.sub("", text)
    return text


def strip_pointers(text: str) -> str:
    text = _drop_parentheticals(text)
    text = _URL.sub("", text)
    return text


def speechify(text: str) -> str:
    for pat, rep in _SPEECH:
        text = pat.sub(rep, text)
    for g, name in _GREEK.items():
        text = re.sub(rf"(?<=\w){g}|{g}(?=\w)", f" {name} ", text)
        text = text.replace(g, name)
    return text


def tidy(text: str) -> str:
    # "Figure 2 c, d" (panel letters set in another font) -> "Figure 2c, d"
    text = re.sub(r"\b((?:Fig(?:ure)?s?\.?|Table)\s?S?\d+) ([a-hA-H])(?=\s?[,.;:)–-]|\s(?:and|to|or)\s)", r"\1\2", text)
    text = re.sub(r"\(\s+(?=\S)", "(", text)
    text = re.sub(r"(?<=\S)\s+\)", ")", text)
    for pat, rep in _DEBRIS:
        text = pat.sub(rep, text)
    text = text.strip()
    if text and text[0].islower() and not re.match(r"^(?:[a-z]+[A-Z0-9]|mRNA|lncRNA|miRNA|uORF|siRNA|shRNA|cDNA|tRNA|rRNA|snRNA|circRNA|piRNA|iPSC)", text):
        text = text[0].upper() + text[1:]
    return text


_MATH_STRONG = set("\u2202\u2211\u2190\u2192\u2208\u02c6\u0303\u2207\u222b^_{}|\u221d\u03a9\u2217\u2200\u2203\u222a\u2229\u2286\u221a\u220f")
_MATH_WEAK = set("=<>+\u2212\u00d7\u00b1\u2264\u2265\u2248*/")


def drop_math(text: str) -> str:
    """Replace sentences that are mostly a displayed equation with a short spoken note.

    A PDF gives an equation as a scatter of letters and symbols; read aloud it is
    noise. Ordinary sentences with a little notation ("n = 3", "P < 0.05") are kept:
    it takes several real mathematical signs, not just "=" and "<".
    """
    out, omitted = [], False
    for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z\[(])", text):
        toks = sent.split()
        strong = sum(1 for t in toks if any(ch in _MATH_STRONG for ch in t))
        weak = sum(1 for t in toks if any(ch in _MATH_WEAK for ch in t))
        letters = sum(1 for t in toks if len(t.strip(".,;:()[]")) == 1 and t.strip(".,;:()[]").isalpha()
                      and t not in ("a", "A", "I"))
        if len(toks) >= 6 and strong >= 2 and strong + weak + letters >= 0.4 * len(toks):
            if not omitted:
                out.append("Equation omitted.")
            omitted = True
        else:
            out.append(sent)
            omitted = False
    return " ".join(out)


def clean_for_listening(text: str, numbered: bool = False, speech: bool = True) -> str:
    """Full pipeline for one paragraph."""
    text = strip_citations(text, numbered)
    text = strip_pointers(text)
    if speech:
        text = drop_math(text)
    if speech:
        text = speechify(text)
    return tidy(text)


def clean_caption(caption: str, speech: bool = True) -> str:
    """Make a figure legend readable: panel letters become 'Panel A:'."""
    def panel(m):
        return f" Panel {m.group(1).upper()}: "
    text = re.sub(r"(?<![A-Za-z0-9])\(\s*([A-Ha-h])\s*\)\s*", panel, caption)       # (A) ...
    text = re.sub(r"(?<=[a-z0-9′)])\s+Panel A: ", ". Panel A: ", text, count=1)        # title with no full stop
    text = re.sub(r"(?:(?<=[.;]\s)|^)([A-Ha-h])\s*\|\s*", panel, text)                # a | ...
    # "A Illustration of ... B Descriptive statistics ...": bare capitals before a capitalised word,
    # accepted only when A and B are both there.
    bare = r"(?:(?<=[.;)]\s)|^)([A-H]),?\s+(?=[A-Z][A-Za-z])"
    found = [m.group(1) for m in re.finditer(bare, text)]
    if "A" in found and "B" in found:
        text = re.sub(bare, panel, text)
    text = re.sub(r"(?<=[.;]\s)([A-H])\s*[.:]\s+(?=[A-Z])", panel, text)              # A. ...
    text = re.sub(r"^([A-H])\s*[.:]\s+(?=[A-Z])", panel, text)
    text = re.sub(r"(?<=[.;]\s)([a-h])\s+(?=[A-Z])", panel, text)                      # a Schematic ...
    text = re.sub(r"^([a-h])\s+(?=[A-Z][a-z])", panel, text)
    return clean_for_listening(text, numbered=True, speech=speech)
