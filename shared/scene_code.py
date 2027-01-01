"""Scenes Claude draws with code (spec 0032): what a channel allows, and what a scene may hold.

Claude writes each scene as markup, style and GSAP calls. Nothing it writes is trusted: `clean` rebuilds
the scene from what the checks can read, so the browser gets what was checked and not the raw text; `problems`
then lets through a small language only - plain `tl.to/from/fromTo/set` calls with literal values, no
address, no loader, no text change - and every number on screen must be in the checked script.
These rules keep a bad scene out of the video; the render container (services/scene_render), which
has no network and no secret, keeps a hostile one away from everything else.
"""

import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from html import escape
from html.parser import HTMLParser
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
MAX_SCENES_LIMIT = 12
SOURCE = "code"  # the manifest's `source` of a drawn scene
MAX_CODE_CHARS = 40_000


@dataclass(frozen=True)
class SceneRules:
    max_scenes: int


def load_rules(slug: str, root: Path = ROOT) -> SceneRules | None:
    """config/channels/<slug>/scenes.yaml, or None: a channel without the file draws nothing."""
    path = root / "config" / "channels" / slug / "scenes.yaml"
    if not path.exists():
        return None
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    top = doc.get("max_scenes")
    if isinstance(top, bool) or not isinstance(top, int) or not 1 <= top <= MAX_SCENES_LIMIT:
        raise ValueError(f"{path}: max_scenes must be a whole number from 1 to {MAX_SCENES_LIMIT}")
    return SceneRules(top)


# --- markup and style ---------------------------------------------------------------------------

_TAGS = frozenset(
    "div span p b i strong em br svg g defs symbol use path rect circle ellipse line polyline polygon text tspan "
    "lineargradient radialgradient stop clippath mask pattern".split()
)
_INLINE = frozenset("span b i strong em tspan".split())
_ENDS_IN_NUMBER = re.compile(r"[\d.,]\Z")
_STARTS_WITH_NUMBER = re.compile(r"[\d.,]")
_LOADING = frozenset({"src", "srcset", "srcdoc", "action", "formaction", "poster", "background"})
_OUTSIDE_URL = re.compile(r"url\(\s*(?!['\"]?#)", re.I)
_ADDRESS = re.compile(r"(?:https?|ftp|file|data|blob|javascript|wss?)\s*:|(?<![:\w])//\s*\w", re.I)


def _value_problems(value: str) -> list[str]:
    out = []
    if _OUTSIDE_URL.search(value) or _ADDRESS.search(value) or "image-set" in value.lower():
        out.append("an address")
    if "\\" in value:
        out.append("an escaped character")
    return out


_NAME = re.compile(r"[a-z][a-z0-9:-]*")


class _Markup(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.problems: list[str] = []
        self.text: list[str] = []
        self.out: list[str] = []  # the markup again, from the parsed parts only
        self._joined = False  # only inline elements since the last text: both read as one word

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        self.out[-1] = self.out[-1][:-1] + "/>"
        self.handle_endtag(tag, shown=False)

    def handle_starttag(self, tag, attrs):
        self.out.append(f"<{tag}{''.join(f' {n}=\"{escape(v or str())}\"' for n, v in attrs)}>")
        if tag not in _TAGS:
            self.problems.append(f"the element <{tag}> is not allowed")
        self._joined = self._joined and tag in _INLINE
        for name, value in attrs:
            value = value or ""
            if name.startswith("on"):
                self.problems.append(f"the attribute {name} runs code")
            elif name.startswith("data-"):
                self.problems.append(f"the attribute {name} steers the renderer")
            elif name in _LOADING:
                self.problems.append(f"the attribute {name} loads something")
            elif name in ("href", "xlink:href") and not value.startswith("#"):
                self.problems.append(f"{name} points outside the scene")
            elif name != "xmlns" and not name.startswith("xmlns:"):
                found = _css_problems(value) if name == "style" else _value_problems(value)
                self.problems += [f"{name}: {p}" for p in found]
                if not _NAME.fullmatch(name):
                    self.problems.append(f"the attribute {name!r} is not a plain name")

    def handle_endtag(self, tag, shown=True):
        if shown:
            self.out.append(f"</{tag}>")
        self._joined = self._joined and tag in _INLINE

    def handle_data(self, data):
        if self._joined and _ENDS_IN_NUMBER.search(self.text[-1]) and _STARTS_WITH_NUMBER.match(data):
            self.problems.append(f"the number {self.text[-1][-9:]}{data[:9]} is split over elements")
        self.text.append(data)
        self.out.append(escape(data, quote=False))
        self._joined = True


def _read(html: str) -> _Markup:
    parser = _Markup()
    parser.feed(html)
    parser.close()
    return parser


def _css_problems(css: str) -> list[str]:
    low = css.lower()
    out = _value_problems(css)
    out += [f"{word} is not allowed" for word in ("@", "animation", "transition", "list-style", "<", "/*") if word in low]
    if re.search(r"(?<![-\w])content\s*:", low):
        out.append("generated text is not allowed")
    return out


# --- script: a list of timeline calls, nothing else ---------------------------------------------

_TEXT = r"\"(?:[^\"\\\n]|\\.)*\"|'(?:[^'\\\n]|\\.)*'"
_STRING = re.compile(_TEXT)
# One scan from left to right: a quote inside a comment, or "//" inside a text, is what it is for the browser too.
_TEXT_OR_COMMENT = re.compile(rf"({_TEXT})|/\*.*?\*/|//[^\n]*", re.S)
_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_LINE_ENDS = re.compile("[\r\u2028\u2029]")  # they end a line, and so a "//" comment, for the browser
_WORD = re.compile(r"[A-Za-z_$][\w$]*")
_CALLS = frozenset({"to", "from", "fromTo", "set"})
_PROPS = frozenset(
    "x y xPercent yPercent scale scaleX scaleY rotation rotate skewX skewY opacity autoAlpha strokeDashoffset "
    "strokeDasharray transformOrigin svgOrigin transformPerspective duration delay stagger each amount from ease "
    "repeat yoyo immediateRender overwrite fill stroke".split()
)
_NEGATIVE_REPEAT = re.compile(r"\brepeat\s*:\s*-")
_ALLOWED_CHARS = re.compile(r"[\w\s$.,:;(){}+\-*\"]*")  # no "/": it could open a regular expression


def _script_problems(js: str) -> list[str]:
    strings = _STRING.findall(js)
    out = []
    if any("<" in s or "\\" in s or "random" in s.lower() or _ADDRESS.search(s) for s in strings):
        out.append("a text value with markup, an address, an escape or a random value")
    if "<" in js:
        out.append("markup")
    code = _STRING.sub('""', js)
    if not _ALLOWED_CHARS.fullmatch(code) or '"' in code.replace('""', ""):
        out.append("something other than timeline calls with plain values")
    if re.search(r'""\s*:', code):
        out.append("a quoted property name")
    if _NEGATIVE_REPEAT.search(code):
        out.append("an endless repeat")
    for match in _WORD.finditer(code):
        word = match.group()
        before, after = code[:match.start()].rstrip(), code[match.end():].lstrip()
        if word == "tl" and after.startswith("."):
            continue
        if before.endswith(".") and word in _CALLS and after.startswith("("):
            continue
        if after.startswith(":") and word in _PROPS:
            continue
        if word in ("true", "false"):
            continue
        out.append(f"{word!r} is not allowed")
    if not re.search(r"\btl\s*\.", code):
        out.append("no timeline call: nothing would move")
    return out


# --- numbers --------------------------------------------------------------------------------------

_SCALE = {"thousand": 3, "k": 3, "million": 6, "mn": 6, "mm": 6, "m": 6, "billion": 9, "bn": 9, "b": 9,
          "trillion": 12, "tn": 12, "t": 12}
_UNITS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
          "seventeen eighteen nineteen").split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_WORD_VALUE = {w: n for n, w in enumerate(_UNITS)} | {w: (n + 2) * 10 for n, w in enumerate(_TENS)}
_UNIT, _TEN = "|".join(_UNITS[1:10]), "|".join(_TENS)
_BELOW_100 = rf"(?:(?:{_TEN})(?:[ -](?:{_UNIT}))?|(?:{'|'.join(_UNITS)}))"
_BELOW_1000 = rf"(?:(?:(?:{_BELOW_100}|\d+(?:\.\d+)?|an?)[ -])?hundred(?:[ -](?:and )?{_BELOW_100})?|{_BELOW_100})"
_DOZEN = re.compile(rf"\b(?:({_BELOW_1000}|\d+(?:\.\d+)?|an?)[ -])?dozen\b", re.I)
_THOUSANDS = re.compile(rf"\b({_BELOW_1000}|an?)[ -]thousand(?:[ -](?:and )?({_BELOW_1000}))?\b", re.I)
_WORDS = re.compile(rf"\b{_BELOW_1000}\b", re.I)
_BARE_SCALE = re.compile(r"(?<![\d])(?<![\d][ -])\b(thousand|million|billion|trillion)\b", re.I)
# Shares, multiples and vague amounts in words count as numbers too: an invented "half" is as wrong as an invented 50%.
_SHARES = ("", "", "half", "third", "quarter", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
           "eleventh", "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth", "eighteenth", "nineteenth", "twentieth")
_RATIO = {"half": "50%", "halves": "50%", "halved": "50%", "halve": "50%", "halving": "50%", "fourth": "1/4", "fourths": "1/4",
          "hundredth": "1/100", "hundredths": "1/100", "thousandth": "1/1000", "thousandths": "1/1000",
          **{w + s: f"1/{n}" for n, w in enumerate(_SHARES) if n > 2 for s in ("", "s")},
          **{w: f"{n}x" for n, words in {2: "double doubled doubles doubling twice", 3: "triple tripled triples tripling treble trebled thrice",
                                         4: "quadruple quadrupled quadruples quadrupling", 5: "quintuple quintupled quintuples", 6: "sextuple sextupled sextuples",
                                         1000: "thousandfold"}.items()
             for w in words.split()},
          **{w: w for w in ("dozens", "hundreds", "thousands", "millions", "billions", "trillions")}}
_RATIO_WORD = re.compile(rf"\b({'|'.join(_RATIO)})\b", re.I)
_VAGUE = re.compile(r"\b(?:several|(?:a )?few|many|some)[ -](dozen|hundred|thousand|million|billion|trillion)\b", re.I)
_N_IN_M = re.compile(r"(?<![\d.,])(\d{1,2}) (?:in|out of) (?:every )?(\d{1,2})(?![\d.,]\d|\d)", re.I)
_LOOKALIKES = str.maketrans({"\u0131": "i", "\u017f": "s"})  # re.I takes them for i and s, lower() does not
_FRACTION = re.compile(r"(?<![\d.,/])(\d{1,2}) ?[/\u2044] ?(\d{1,2})(?![\d/])")
_FOLD = re.compile(rf"\b({_BELOW_1000}|\d+(?:\.\d+)?)[ -]?fold\b", re.I)
_TIMES = re.compile(r"(?<![\d.,])(\d+(?:,\d{3})*(?:\.\d+)?)(?: ?[x\u00d7](?!\w)|[ -](times)\b)", re.I)
_NUMBER = re.compile(
    r"(?<![\d.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
    r"(?:\s*(%|percent\b|per cent\b)|[\s-]*(thousand|million|billion|trillion)\b|(k|mn|m|bn|b|tn|t)\b|(?-i:\s?(K|MM|MN|M|BN|B|TN|T)(?![\w&-])))?", re.I)
# A minus sign before a figure says "down" or "taken off": the script must say so of that very figure.
# A dash between two things, with a space on each side, is none; "\n" stands between the texts of two elements.
_MINUS = re.compile(r"(?<![\w.%)])(?:[-\u2212\u2013]|(?<![\w.%)] )(?<!\d\n)[-\u2212\u2013][ \n])[$\u20ac\u00a3]?(?=\.?\d)")
_DOWN = re.compile(r"\b(?:minus|negative|fell|fall|falls|falling|fallen|drop\w*|down|declin\w*|los[est]\w*|loss\w*|less|lower\w*|shr[aiu]nk\w*|cut\w*|"
                   r"decreas\w*|reduc\w*|deduct\w*|subtract\w*|withh\w+|slip\w*|plung\w*|plummet\w*|crash\w*|tumbl\w*|collaps\w*|slump\w*|losing|slid\w*|"
                   r"sank|sink\w*)\b", re.I)
_TAKEN = re.compile(r"\b(?:tak(?:e|es|en|ing)|took|off|out)\b", re.I)  # says so only where nothing grows
_UP = re.compile(r"\b(?:gr[eo]w\w*|ris\w+|rose|up|gain\w*|increas\w*|climb\w*|jump\w*|more|higher)\b", re.I)


def _amount(words: str | None) -> Decimal:
    """The value of a run of number words below a thousand ("two hundred and five"); "a" and nothing are 1."""
    total = Decimal(0)
    for word in re.split(r"[ -]+", (words or "a").lower()):
        if word in ("a", "an"):
            total = Decimal(1)
        elif word == "hundred":
            total = (total or Decimal(1)) * 100
        elif word != "and":
            total += _WORD_VALUE[word] if word in _WORD_VALUE else Decimal(word)
    return total


def _in_digits(text: str) -> str:
    """The text with its number words and fraction signs written as digits or as the plain word of a share."""
    # One sign for a whole number or a fraction (raised, circled, Roman) is spelled out, apart from the digits before it.
    text = "".join(f" {Fraction(unicodedata.numeric(c)).limit_denominator(1000)} " if unicodedata.category(c) in ("No", "Nl") else c
                   for c in text.translate(_LOOKALIKES))
    text = _VAGUE.sub(lambda m: f"{m[1]}s", re.sub(r"\s+", " ", text))

    def share(m):
        top, bottom = int(m[1]), int(m[2])
        if not 0 < top < bottom < len(_SHARES):
            return m[0]
        return f" {'' if top == 1 else top} {_SHARES[bottom]} "

    text = _FRACTION.sub(share, text)
    text = _FOLD.sub(lambda m: f"{_amount(m[1]):f}x", text)
    text = _DOZEN.sub(lambda m: f"{_amount(m[1]) * 12:f}", text)
    text = _THOUSANDS.sub(lambda m: f"{_amount(m[1]) * 1000 + (_amount(m[2]) if m[2] else 0):f}", text)
    text = _WORDS.sub(lambda m: f"{_amount(m[0]):f}", text)
    return _BARE_SCALE.sub(r"1 \1", text)


def numbers(text: str) -> set[tuple[Decimal, str]]:
    """Every number in a text as (value, unit), whatever its notation: $1.4 billion = 1.4B, half = 50%, five hundred = 500.
    The unit is "%", "" or, for a share, a multiple and a vague amount, the word's own sign ("1/3", "2x", "dozens")."""
    text = _in_digits(text)
    signs = {_RATIO[w.lower()] for w in _RATIO_WORD.findall(text)}

    def multiple(m):
        signs.add(f"{Decimal(m[1].replace(',', '')).normalize():f}x")
        return m[0] if m[2] else " "  # "3 times" is a count as well, "3x" is not

    text = _TIMES.sub(multiple, text)
    out = {(Decimal(50), "%") if s == "50%" else (Decimal(1), f" ({s})") for s in signs}
    for raw, percent, word, short, capital in _NUMBER.findall(text):
        value = Decimal(raw.replace(",", "")) * (Decimal(10) ** _SCALE.get((word or short or capital).lower(), 0))
        out.add((value.normalize(), "%" if percent else ""))
    return out


def _said(script: str) -> set[tuple[Decimal, str]]:
    """The script's numbers, with "four out of five" read as the share 4/5 as well."""
    shares = [f"{m[1]}/{m[2]}" for m in _N_IN_M.finditer(_in_digits(script))]
    return numbers(script) | numbers(" . ".join(shares))


def _says_down(sentence: str) -> bool:
    return bool(_DOWN.search(sentence) or _MINUS.search(sentence) or _TAKEN.search(sentence) and not _UP.search(sentence))


def _minus_problems(texts: list[str], script: str) -> list[str]:
    shown = "\n".join(re.sub(r"\s+", " ", t).strip() for t in texts if t.strip())
    figures = {m[0].strip() for sign in _MINUS.finditer(shown) if (m := _NUMBER.match(shown, sign.end()))}
    if not figures:
        return []
    down = set().union(*(numbers(s) for s in re.split(r"(?<=[.!?])\s+", script) if _says_down(s)))
    return [f"a minus sign before {figure}, but the script does not say that figure went down or was taken off"
            for figure in sorted(figures) if not numbers(figure) <= down]


def clean(scene: dict) -> dict:
    """The scene as it is checked and rendered: its markup built again from the parsed parts, no comments."""
    js = _LINE_ENDS.sub("\n", str(scene.get("js") or ""))
    return {**scene, "html": "".join(_read(str(scene.get("html") or "")).out),
            "css": _CSS_COMMENT.sub(" ", str(scene.get("css") or "")),
            "js": _TEXT_OR_COMMENT.sub(lambda m: m[1] or " ", js)}


def problems(scene: dict, script: str) -> list[str]:
    """Why this scene must not be rendered; empty = `clean(scene)` may be. The rules read that same text: cleaned once more it
    could come out different (review round 2, H-2), so whoever renders cleans the scene as it was given here, once."""
    raw = str(scene.get("html") or "")
    if not raw.strip():
        return ["no markup"]
    if sum(len(str(scene.get(k) or "")) for k in ("html", "css", "js")) > MAX_CODE_CHARS:
        return [f"more than {MAX_CODE_CHARS} characters of code"]
    done = clean(scene)
    html, css, js = (done[k] for k in ("html", "css", "js"))
    markup = _read(html)
    out = [f"html: {p}" for p in markup.problems]
    if "<!" in raw or "<?" in raw:
        out.append("html: a declaration or a comment")
    out += [f"css: {p}" for p in _css_problems(css)]
    out += [f"js: {p}" for p in _script_problems(js)]
    for value, unit in sorted(numbers(" ".join(markup.text)) - _said(script)):
        out.append(f"the number {value:f}{unit} is on screen but not in the script")
    out += _minus_problems(markup.text, script)
    return list(dict.fromkeys(out))
