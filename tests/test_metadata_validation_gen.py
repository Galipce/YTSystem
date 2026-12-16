"""Spec 0008, AC-3 / AC-4: metadata_gen validates its answer, sends a
hard-limit break back exactly once, and never cuts anything silently."""

import copy

import pytest

from services.metadata_gen import generator as metadata_gen
from shared.models import VideoState
from tests.test_synthetic_media_disclosure import _assembled_video, _FakeSession, _wire

REAL_LOCALIZATIONS = metadata_gen._generate_localizations

GOOD = {
    "title_variants": [
        {"text": "Why You Procrastinate — Present Bias", "keyword": "why you procrastinate", "rationale": "r"},
        {"text": "Why You Put Off What You Love", "keyword": "why you procrastinate", "rationale": "r"},
    ],
    "description": "Why you procrastinate, explained by research. More. #psychology #procrastination #mind",
    "tags": [f"tag{i}" for i in range(12)],
    "chapters": [{"scene_index": 0, "label": "Start"}, {"scene_index": 1, "label": "Middle"}],
    "shorts_title": "The procrastination trap",
    "shorts_description": "Why we delay.",
}
GOOD_LOCAL = {"de": {"title": "Warum du aufschiebst", "description": "Text"}}


def broken(**over):
    answer = copy.deepcopy(GOOD)
    answer.update(over)
    return answer


class ScriptedLLM:
    """Answers main and localization calls from separate queues; records prompts."""

    def __init__(self, main, local):
        self.main, self.local = list(main), list(local)
        self.calls = []

    def __call__(self):
        return self

    async def generate_json(self, prompt, schema, **kwargs):
        if schema is metadata_gen.LOCALIZATION_SCHEMA:
            self.calls.append(("local", prompt))
            return copy.deepcopy(self.local.pop(0))
        self.calls.append(("main", prompt))
        return copy.deepcopy(self.main.pop(0))


async def _run(monkeypatch, main, local=(GOOD_LOCAL, GOOD_LOCAL, GOOD_LOCAL)):
    video = _assembled_video()
    session = _FakeSession(video)
    _wire(monkeypatch, session)
    llm = ScriptedLLM(main, local)
    monkeypatch.setattr(metadata_gen, "LLMClient", llm)
    monkeypatch.setattr(metadata_gen, "_generate_localizations", REAL_LOCALIZATIONS)
    await metadata_gen.run_metadata_gen()
    return video, session, llm


async def test_a_valid_answer_passes_with_one_call(monkeypatch):
    video, _, llm = await _run(monkeypatch, [GOOD])
    assert [c[0] for c in llm.calls] == ["main", "local"]
    assert video.metadata_validation["status"] == "passed"
    assert video.state == VideoState.PENDING_REVIEW


async def test_a_hard_break_is_sent_back_once_and_a_valid_second_answer_passes(monkeypatch):
    # AC-3
    first = broken(shorts_title="s" * 101)
    video, session, llm = await _run(monkeypatch, [first, GOOD])
    # Checked before translating: the broken answer is never translated (review r1, I-1).
    assert [c[0] for c in llm.calls] == ["main", "main", "local"]
    assert "shorts_title: 101 > 100 characters" in llm.calls[1][1]  # the fix request names the break
    assert video.metadata_validation["status"] == "passed"
    assert video.shorts_title == GOOD["shorts_title"]
    assert "regenerated: metadata)" in session.added[-1].reason


async def test_a_second_break_blocks_with_field_and_limit_and_nothing_is_cut(monkeypatch):
    # AC-3
    long_title = "w" * 120
    answer = broken(title_variants=[{"text": long_title, "keyword": "", "rationale": "r"},
                                    GOOD["title_variants"][1]],
                    description=GOOD["description"] + " <tag>",
                    shorts_title="s" * 101,
                    tags=[f"tag{i}" for i in range(16)])
    video, session, llm = await _run(monkeypatch, [answer, answer])
    assert [c[0] for c in llm.calls].count("main") == 2  # exactly one regeneration
    result = video.metadata_validation
    assert result["status"] == "blocked"
    assert "title_variants[0].text: 120 > 100 characters" in result["hard"]
    assert 'description: contains "<"' in result["hard"]
    # Nothing cut or cleaned anywhere (VERIFY r1, G-2): stored exactly as answered.
    assert video.metadata_titles == answer["title_variants"]
    assert video.metadata_description == answer["description"]
    assert video.shorts_title == answer["shorts_title"]
    assert video.metadata_tags == answer["tags"]
    assert video.shorts_description == answer["shorts_description"]
    # Spec 0011 (supersedes 0008/AC-3's "left in review"): rejected, never reviewed nor uploaded.
    assert video.state == VideoState.REJECTED
    assert "blocked: title_variants[0].text: 120 > 100" in session.added[-1].reason


async def test_a_translation_still_too_long_drops_only_that_language(monkeypatch):
    # AC-3 as amended (review r1, M-2): the old 97 + "..." clamp is gone; the
    # translation call alone is repeated; a language still breaking is dropped
    # and listed - the video is not blocked over one translation.
    long_local = {"fr": {"title": "é" * 101, "description": "d"}, "de": {"title": "Gut", "description": "d"}}
    video, _, llm = await _run(monkeypatch, [GOOD], [long_local, long_local])
    assert [c[0] for c in llm.calls] == ["main", "local", "local"]
    assert "localizations.fr.title: 101 > 100 characters" in llm.calls[2][1]
    assert video.localizations == {"de": {"title": "Gut", "description": "d"}}  # fr dropped, nothing cut
    result = video.metadata_validation
    assert result["status"] == "warnings" and result["hard"] == []
    assert "localizations.fr.title: 101 > 100 characters - language dropped" in result["warnings"]


async def test_the_translation_fix_is_never_inside_the_text_to_translate(monkeypatch):
    # Review r1, M-1: the instruction sits before "## Title", the description is verbatim.
    long_local = {"hi": {"title": "t", "description": "क" * 1700}}
    video, _, llm = await _run(monkeypatch, [GOOD], [long_local, GOOD_LOCAL])
    retry = llm.calls[2][1]
    instructions, text = retry.split("## Title", 1)
    assert "## Instructions (not part of the text to translate)" in instructions
    assert "localizations.hi.description: 5100 > 5000 bytes" in instructions
    assert text.split("## Description\n\n", 1)[1] == GOOD["description"]
    assert video.metadata_validation["status"] == "passed"


async def test_a_fixed_translation_passes(monkeypatch):
    long_local = {"fr": {"title": "é" * 101, "description": "d"}}
    video, _, llm = await _run(monkeypatch, [GOOD], [long_local, GOOD_LOCAL])
    assert video.metadata_validation["status"] == "passed"
    assert video.localizations == GOOD_LOCAL


async def test_channel_rule_breaks_only_warn(monkeypatch):
    # AC-4: no regeneration, still to review, every warning listed.
    answer = broken(tags=["only", "three", "tags"], shorts_title=GOOD["title_variants"][0]["text"])
    video, _, llm = await _run(monkeypatch, [answer])
    assert [c[0] for c in llm.calls] == ["main", "local"]
    result = video.metadata_validation
    assert result["status"] == "warnings" and result["hard"] == []
    assert "tags: 3 tags, expected 10-15" in result["warnings"]
    assert "shorts_title: same as the long title" in result["warnings"]
    assert video.state == VideoState.PENDING_REVIEW


def test_the_schema_asks_for_a_keyword_per_variant():
    item = metadata_gen.METADATA_SCHEMA["properties"]["title_variants"]["items"]
    assert item["required"] == ["text", "keyword", "rationale"]
    # Plan 0013, A-2: Mind Patterns moved to v3 (concept-first titles, spec 0013), which keeps
    # `keyword` and the limits - see tests/test_concept_policy_metadata.py.
    # Plan 0017, A-1: Delta Ledger moved to v3 (actor titles, the system's Sources block); v2 stays in place.
    # Spec 0024 (plan R-7): v3 is what a video made before 0024 still gets; a video with a search
    # term gets v4, which keeps `keyword` and the limits (test below).
    assert metadata_gen._prompt_path("delta_ledger", searched=False).name == "delta_ledger_v3.md"
    assert metadata_gen._prompt_path("delta_ledger").name == "delta_ledger_v4.md"
    assert (metadata_gen._prompt_path("delta_ledger").parent / "delta_ledger_v2.md").exists()


@pytest.mark.parametrize("slug", ["mind_patterns", "delta_ledger"])
def test_the_v2_prompts_name_the_keyword_and_the_limits(slug):
    text = metadata_gen._prompt_path(slug).read_text(encoding="utf-8")
    assert "`keyword`" in text and "at most 100 characters" in text and "500 characters" in text


async def test_a_failed_retry_of_the_translations_leaves_none(monkeypatch):
    # Review r1, I-2 (noise, pinned): best-effort - no translations, video not blocked.
    long_local = {"fr": {"title": "é" * 101, "description": "d"}}

    class Failing(ScriptedLLM):
        async def generate_json(self, prompt, schema, **kwargs):
            if schema is metadata_gen.LOCALIZATION_SCHEMA and len([c for c in self.calls if c[0] == "local"]) == 1:
                self.calls.append(("local", prompt))
                raise RuntimeError("translation failed")
            return await super().generate_json(prompt, schema, **kwargs)

    video = _assembled_video()
    session = _FakeSession(video)
    _wire(monkeypatch, session)
    monkeypatch.setattr(metadata_gen, "LLMClient", Failing([GOOD], [long_local]))
    monkeypatch.setattr(metadata_gen, "_generate_localizations", REAL_LOCALIZATIONS)
    await metadata_gen.run_metadata_gen()
    assert video.localizations is None
    assert video.metadata_validation["status"] == "passed"


async def test_all_languages_dropped_leaves_none(monkeypatch):
    # Review r2, I-1(b): nothing usable left is stored as no translations, not {}.
    long_local = {"fr": {"title": "é" * 101, "description": "d"}}
    video, _, _ = await _run(monkeypatch, [GOOD], [long_local, long_local])
    assert video.localizations is None
    assert video.metadata_validation["status"] == "warnings"


def test_the_validation_column_never_stores_json_null():
    # Review r2, I-1(a): JSON null would hide a video from the uploader's claim.
    from shared.models import Video

    assert Video.metadata_validation.type.none_as_null is True
