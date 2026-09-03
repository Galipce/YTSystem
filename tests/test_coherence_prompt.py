"""The edit-coherence check was judging every channel as a psychology video.

The shared prompt opens by telling the model it is watching "a
psychology-explainer". Delta Ledger's business/tech videos were graded
against that brief, and a server hall genuinely is unrelated to a
psychology explainer - so on 2026-09-03 five consecutive Delta videos
were blocked with "frames are generic and unrelated" while scoring
85.9-89.6 on VidPulse and sitting well under the AI-visual ceiling.

Exactly the defect already fixed in asset_gen's relevance check, which
carried the identical hardcoded brief.
"""

import inspect

from services.quality_gate.generator import _check_edit_coherence, _coherence_system_prompt


def _flat(text: str) -> str:
    return " ".join(text.lower().split())


def test_delta_is_told_what_it_is_actually_watching():
    body = _flat(_coherence_system_prompt("delta_ledger"))

    assert "investigative business/technology video" in body
    assert "psychology-explainer" not in body


def test_mind_patterns_keeps_its_own_brief():
    body = _flat(_coherence_system_prompt("mind_patterns"))

    assert "psychology-explainer" in body


def test_an_unknown_channel_falls_back_to_the_shared_file():
    """A new channel must not crash the gate before it has its own."""
    assert "coherent" in _flat(_coherence_system_prompt("brand_new_channel"))
    assert "coherent" in _flat(_coherence_system_prompt(""))


def test_delta_is_told_an_industry_setting_counts_as_related():
    """The verdict that blocked those five videos. Stock libraries hold no
    footage of Meta or Nvidia, so the industry setting is the correct
    visual, not filler."""
    body = _flat(_coherence_system_prompt("delta_ledger"))

    assert "a real industry setting counts as relating" in body
    assert "server hall for a data-centre claim" in body


def test_delta_still_has_to_hang_together():
    """Naming the niche must not turn into an amnesty - the gate exists to
    catch interchangeable filler."""
    body = _flat(_coherence_system_prompt("delta_ledger"))

    assert "interchangeable filler" in body
    assert "templated/interchangeable" in body


def test_the_slug_actually_reaches_the_check():
    """A per-channel prompt nothing passes a slug to is dead code."""
    source = inspect.getsource(_check_edit_coherence)

    assert "_coherence_system_prompt(slug)" in source
