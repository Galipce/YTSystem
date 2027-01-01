"""Spec 0032: what the code of a drawn scene may hold (AC-4, AC-5) and a channel's scenes.yaml."""

import time
from decimal import Decimal

import pytest

from shared import scene_code

SCRIPT = ("Revenue fell from $1.4 billion in 2021 to 764 million dollars. Twenty-three people stayed, "
          "39 percent of the team, and shipments peaked at 120,000 units.")
GOOD = {
    "html": '<svg viewBox="0 0 1920 1080"><defs><linearGradient id="s1-g"><stop offset="0" stop-color="#111"/>'
            '</linearGradient></defs><rect id="s1-bar" x="200" y="300" width="400" height="500" fill="url(#s1-g)"/>'
            '<text id="s1-t" x="300" y="250" font-size="90">$1.4B</text></svg>',
    "css": "#s1-t{font-weight:700;fill:#E3262B}",
    "js": '// the bar grows\ntl.from("#s1-bar", {scaleY: 0, transformOrigin: "50% 100%", duration: 1.2, '
          'ease: "back.out(1.4)"}, 0.2);\n'
          'tl.fromTo("#s1-t", {opacity: 0, y: -40}, {opacity: 1, y: 0, duration: .6}, 1.1)\n'
          '  .to("#s1-bar", {x: "+=20", repeat: 2, yoyo: true, stagger: {each: 0.1}}, 2);',
}


def test_a_plain_scene_passes():
    assert scene_code.problems(GOOD, SCRIPT) == []


@pytest.mark.parametrize("part, code, word", [
    ("html", '<svg><image href="#x"/></svg>', "<image>"),
    ("html", "<script>1</script>", "<script>"),
    ("html", "<style>p{}</style>", "<style>"),
    ("html", "<iframe></iframe>", "<iframe>"),
    ("html", '<p onclick="x">a</p>', "onclick"),
    ("html", '<svg><use href="https://a.b/c.svg#d"/></svg>', "href"),
    ("html", '<svg><use xlink:href="other.svg#d"/></svg>', "xlink:href"),
    ("html", '<p style="background:url(//a.b/c)">a</p>', "address"),
    ("html", '<p style="background:url(c.png)">a</p>', "address"),
    ("html", '<p style="background:u\\72l(c.png)">a</p>', "escaped"),
    ("html", '<div data-composition-src="x.html"></div>', "data-composition-src"),
    ("html", "<!-- note --><p>a</p>", "comment"),
    ("css", "@import 'a.css';", "@"),
    ("css", "@font-face{font-family:x}", "@"),
    ("css", "p{background:url( 'http://a.b/c' )}", "address"),
    ("css", "p{animation:x 1s}", "animation"),
    ("css", "p{transition:all 1s}", "transition"),
    ("css", "p:after{content:'99'}", "generated text"),
    ("css", "</style><script>", "<"),
    ("js", 'fetch("x"); tl.to("#a", {x: 1}, 0);', "fetch"),
    ("js", 'setTimeout("x", 5); tl.to("#a", {x: 1}, 0);', "setTimeout"),
    ("js", 'tl.to("#a", {x: Math.random()}, 0);', "Math"),
    ("js", 'tl.to("#a", {x: "random(1, 5)"}, 0);', "random"),
    ("js", 'tl.to("#a", {text: "99"}, 0);', "text"),
    ("js", 'tl.to("#a", {innerText: 99}, 0);', "innerText"),
    ("js", 'tl.to("#a", {"innerText": 99}, 0);', "quoted"),
    ("js", 'tl.to("#a", {attr: {href: "x"}}, 0);', "attr"),
    ("js", 'tl.to("#a", {onComplete: 1}, 0);', "onComplete"),
    ("js", 'tl.to("#a", {x: 1, repeat: -1}, 0);', "endless"),
    ("js", 'tl["to"]("#a", {x: 1}, 0);', "plain values"),
    ("js", "tl.to(`#a`, {x: 1}, 0);", "plain values"),
    ("js", 'for (let i = 0; i < 3; i++) tl.to("#a", {x: 1}, 0);', "'for'"),
    ("js", 'document.title = "x"; tl.to("#a", {x: 1}, 0);', "document"),
    ("js", 'tl.to("#a", {fill: "url(http://a.b)"}, 0);', "address"),
    ("js", 'tl.to("#a", {fill: "</script>"}, 0);', "markup"),
    ("js", "", "nothing would move"),
    ("css", "p{color:red} /* never closed", "/*"),
    ("css", 'p{display:list-item;list-style-type:"99"}', "list-style"),
    ("html", '<p style="transition:all 1s">a</p>', "transition"),
])
def test_refused_code(part, code, word):
    found = scene_code.problems({**GOOD, part: code}, SCRIPT + " 99")
    assert any(word in f and f.startswith(part) for f in found), found


@pytest.mark.parametrize("part, code, word", [
    ("js", '/* " */ document.title=1; /* " */ tl.to("#a", {x: 1}, 0);', "document"),
    ("js", '// a\rdocument.title=1; tl.to("#a", {x: 1}, 0);', "document"),
    ("js", '// a\u2028document.title=1; tl.to("#a", {x: 1}, 0);', "document"),
    ("js", 'tl.to("#a", {x: /"/}); document.title=1; tl.to("#a", {x: /"/}, 0);', "plain values"),
    ("js", "tl.to('#a', {x: /\"/}); document.title=1; tl.to('#b', {x: /\"/}, 0);", "plain values"),
    ("js", 'tl.to("#a", {fill: "//"}, 0); document.title=1;', "document"),
    ("js", '" /*\n*/ "//" </script><img src=x onerror=alert(1)>\n' + GOOD["js"], "markup"),  # another text when cleaned twice
    ("js", '" \n' + GOOD["js"], "plain values"),
    ("css", 'p:after{content/**/:"99"}', "generated text"),
])
def test_code_hidden_by_a_comment_is_found(part, code, word):
    found = scene_code.problems({**GOOD, part: code}, SCRIPT + " 99")
    assert any(word in f and f.startswith(part) for f in found), found


def test_what_is_rendered_is_what_was_checked():
    raw = {"html": '<svg viewBox="0 0 9 9"><path d="M0 0" fill=\'red\'/><text x=1>a &lt;b&gt; &amp; c</text></svg><!-- n -->'
                   '<p title="a>b">ok</p><img src=x onerror=alert(1) ',
           "css": "p{color:red}/* note */", "js": 'tl.to("#a", {x: 1}, 0); // </script><b>'}
    done = scene_code.clean(raw)
    assert done["html"].startswith('<svg viewbox="0 0 9 9"><path d="M0 0" fill="red"/><text x="1">a &lt;b&gt; &amp; c</text></svg>')
    assert '<p title="a&gt;b">ok</p>' in done["html"] and "<img" not in done["html"] and "<!--" not in done["html"]
    assert "/*" not in done["css"] and done["js"].rstrip() == 'tl.to("#a", {x: 1}, 0);'
    assert scene_code.clean(done) == done


def test_empty_and_oversized_code():
    assert scene_code.problems({**GOOD, "html": " "}, SCRIPT) == ["no markup"]
    assert "characters" in scene_code.problems({**GOOD, "css": "a" * 40_001}, SCRIPT)[0]


@pytest.mark.parametrize("text, value, unit", [
    ("$1.4 billion", "1400000000", ""), ("1.4B", "1400000000", ""), ("$1,400,000,000", "1400000000", ""),
    ("1.4-billion", "1400000000", ""), ("$764M", "764000000", ""), ("120K", "120000", ""), ("120,000", "120000", ""),
    ("39%", "39", "%"), ("39 percent", "39", "%"), ("twenty-three", "23", ""), ("Seven", "7", ""), (".5", "0.5", ""), ("half", "50", "%"),
    ("Q3", "3", ""), ("2010s", "2010", ""), ("7.50", "7.5", ""), ("five hundred", "500", ""), ("Two thousand four hundred", "2400", ""),
    ("a hundred and five", "105", ""), ("fifteen hundred", "1500", ""), ("two thousand twenty-one", "2021", ""), ("a dozen", "12", ""),
    ("two dozen", "24", ""), ("a million", "1000000", ""), ("five hundred million", "500000000", ""), ("½", "50", "%"),
    ("1/2", "50", "%"), ("3 hundred", "300", ""),
])
def test_numbers_by_value(text, value, unit):
    (found, sign), = scene_code.numbers(text)
    assert (found, sign) == (Decimal(value), unit)


@pytest.mark.parametrize("shown", ["$1.4B", "1.4 billion", "$764M", "23 people", "39%", "120K", "in 2021", "no number", "twenty-three",
                                   "<span>39</span><span>%</span>", "<b>2021</b> <b>23</b>"])
def test_a_number_of_the_script_passes(shown):
    assert scene_code.problems({**GOOD, "html": f"<p>{shown}</p>"}, SCRIPT) == []


@pytest.mark.parametrize("shown", ["$1.5B", "1.4 million", "39", "40%", "2022", "Q3", "12", "half", "a third", "three quarters", "doubled",
                                   "½", "&frac12;", "¾", "a fifth", "a tenth", "a hundred", "a dozen", "dozens", "thousands", "a million",
                                   "quadrupled", "tenfold", "10-fold", "23x", "23×", "twenty-three hundred", "twenty-three thousand", "23²", "$23 M", "$23MM",
                                   "<tspan>$23</tspan> <tspan>M</tspan>", "a twelfth", "one-twentieth", "thousandfold", "❸", "Ⅳ", "1/12",
                                   "fıve hundred", "ſixth"])
def test_an_invented_number_is_refused(shown):
    found = scene_code.problems({**GOOD, "html": f"<p>{shown}</p>"}, SCRIPT)
    assert found and all("not in the script" in f for f in found)


def test_ratio_words_compare_by_meaning():
    share = {**GOOD, "html": "<p>50%</p>"}
    assert scene_code.problems(share, "Half of them left.") == [] != scene_code.problems(share, "Most of them left.")
    twice = {**GOOD, "html": "<p>TWICE</p>"}
    assert scene_code.problems(twice, "Output doubled.") == [] != scene_code.problems(twice, "Output tripled.")
    for shown, said in (("3x", "It tripled."), ("3x", "It is three times as big."), ("tenfold", "It is 10 times as big."), ("1/3", "A third left."),
                        ("¾", "Three quarters left."), ("2x", "It doubled."), ("500", "Five hundred left."), ("A DOZEN", "12 left."), ("$764 M", "It lost 764 million."), ("4/5", "Four out of five left."),
                        ("3/4", "Three in every four left."), ("1/12", "A twelfth a month."), ("DOZENS", "A few dozen left."),
                        ("2020", "In 2020 T-Mobile closed the deal."), ("2023", "In 2023 M&A slowed.")):
        assert scene_code.problems({**GOOD, "html": f"<p>{shown}</p>"}, said) == [], shown


def test_a_vague_amount_does_not_allow_an_exact_one():
    for shown, said in (("1 MILLION", "Several million were sold."), ("12", "A few dozen left."), ("5 MILLION", "It is 5 m long.")):
        assert scene_code.problems({**GOOD, "html": f"<p>{shown}</p>"}, said), shown


@pytest.mark.parametrize("shown", ["-39%", "−39%", "–39%", "- 39%", "-$41.80", "−\n   39%", "<b>−</b> <b>39%</b>", "Sales -39%"])
def test_a_minus_sign_needs_a_decline_of_that_figure(shown):
    scene = {**GOOD, "html": f"<p>{shown}</p>"}
    down = "Sales fell 39%. They took $41.80 out of the pay."
    assert scene_code.problems(scene, down) == []
    up = scene_code.problems(scene, "Sales grew 39%. A lunch costs $41.80. Everything else fell.")
    assert len(up) == 1 and "minus sign" in up[0]


@pytest.mark.parametrize("said, good", [("It plummeted 39%.", True), ("Losing 39% a year hurts.", True), ("It collapsed by 39 percent.", True),
                                        ("It turned out sales grew 39%.", False), ("Profit rose 39% as the product took off.", False)])
def test_which_words_say_down(said, good):
    assert (scene_code.problems({**GOOD, "html": "<p>-39%</p>"}, said) == []) is good


def test_many_minus_signs_are_checked_quickly():
    script = " ".join(f"Sales fell {n}% that year." for n in range(1, 200))
    started = time.perf_counter()
    scene_code._minus_problems(["- 39% " * 13000], script)
    assert time.perf_counter() - started < 2


def test_a_range_or_a_hyphen_is_no_minus():
    scene = {**GOOD, "html": "<p>2020-2021</p><p>Form W-2</p><p>10–12 weeks</p><p>2020 – 2021</p><p>10 - 12 weeks</p><p>Kodak – 2021</p>"}
    assert scene_code.problems(scene, "From 2020 to 2021, 10 to 12 weeks, on the W-2.") == []


@pytest.mark.parametrize("html", [
    "<svg><text><tspan>2</tspan><tspan>3</tspan></text></svg>", "<p>2<b>3</b></p>", "<p><b>1</b><i>.4</i></p>"])
def test_a_number_split_over_elements_is_refused(html):
    assert any("split over" in f for f in scene_code.problems({**GOOD, "html": html}, "2 3 23 1.4 4 1 0.4"))


def test_rules_file(tmp_path):
    folder = tmp_path / "config" / "channels" / "one"
    folder.mkdir(parents=True)
    assert scene_code.load_rules("one", tmp_path) is None
    (folder / "scenes.yaml").write_text("max_scenes: 4\n", encoding="utf-8")
    assert scene_code.load_rules("one", tmp_path) == scene_code.SceneRules(4)
    for bad in ("0", "13", "true", "'4'", ""):
        (folder / "scenes.yaml").write_text(f"max_scenes: {bad}\n", encoding="utf-8")
        with pytest.raises(ValueError):
            scene_code.load_rules("one", tmp_path)


def test_both_channels_draw():
    assert {s: scene_code.load_rules(s).max_scenes for s in ("delta_ledger", "mind_patterns")} == {
        "delta_ledger": 6, "mind_patterns": 6}
