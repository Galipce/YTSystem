"""A truncated JSON object is an unrecoverable failure, so the token
budget has to fit the schema.

METADATA_SCHEMA asks for a lot in one object: several title variants
each with a rationale, a full description, a tag list, a chapter label
for every scene, plus a separate Shorts title and description.

Found live 2026-09-09 with max_tokens=4096: three models in a row
returned "Unterminated string starting at: line 36" and "line 44" - the
object cut off mid-string. Nothing downstream can repair that, so each
one counted as a failed attempt; the job walked the entire model chain
and then died on arq's 1800s timeout without producing metadata at all.

That matters more than one lost job: metadata_gen is the step a video
passes through on its way to the human review gate, so a video that
cannot get metadata never reaches a reviewer.
"""

import inspect
import re

from services.metadata_gen import generator

# Enough headroom for the whole object plus a model that reasons a
# little before answering. The other large-output call in this module
# already uses 16384.
MINIMUM_BUDGET = 8192


def _budget_for(call_source: str) -> int:
    match = re.search(r"max_tokens=(\d+)", call_source)
    assert match, f"no max_tokens in: {call_source[:120]}"
    return int(match.group(1))


def _metadata_call() -> str:
    """The generate_json call that carries METADATA_SCHEMA."""
    source = inspect.getsource(generator)
    start = source.index("schema=METADATA_SCHEMA")
    return source[start - 300:start + 300]


def test_the_metadata_call_has_room_for_the_whole_object():
    assert _budget_for(_metadata_call()) >= MINIMUM_BUDGET


def test_every_generate_json_call_in_this_module_has_a_budget():
    """A call that forgets max_tokens inherits whatever the client
    defaults to, which is how this class of failure goes unnoticed."""
    source = inspect.getsource(generator)

    for call in re.findall(r"generate_json\((?:[^()]|\([^()]*\))*\)", source, re.DOTALL):
        assert "max_tokens" in call, f"no explicit budget: {call[:100]}"


def test_the_schema_still_asks_for_everything_that_made_it_large():
    """If these are ever trimmed the budget can come down with them -
    this records what the number was sized for."""
    properties = generator.METADATA_SCHEMA["properties"]

    for field in ("title_variants", "description", "tags", "chapters"):
        assert field in properties, f"{field} gone - revisit the token budget"
