"""Which topic rules a video's stored metadata validation was made under (specs 0013, 0017).

Only metadata validated under topic discipline names a concept, and only metadata validated under
Delta Ledger's actor rules carries "topic": "0017" - videos already in review or approved before
those specs keep their metadata. The uploader checks these rules again before sending; the
dashboard checks them again when the owner's note changes the description (spec 0019).
"""

from shared.actors import load_actor_rules
from shared.concepts import find as find_concept
from shared.concepts import load_concepts
from shared.youtube_metadata import MARK_0017, OFF, Topic


def stored_concept(video, slug: str):
    """The concept whose topic rules this video must still meet, or OFF."""
    stored = video.metadata_validation or {}
    if "concept" not in stored:
        return OFF
    concepts = load_concepts(slug)
    if concepts is None:
        return OFF
    return find_concept(concepts, stored["concept"])


def stored_topic(video, slug: str) -> Topic | None:
    """Spec 0017's actor and sources rules this video must still meet, or None. The 15-title
    window is not re-checked: newer videos enter it after review (plan 0017, R-5)."""
    stored = video.metadata_validation or {}
    if stored.get("topic") != MARK_0017:
        return None
    return Topic(actor=video.main_actor, sources=tuple(video.sources or ()), rules=load_actor_rules(slug))
