"""Frozen v610 layout classification plus the owner's subsequent production exclusions."""
import re

# v458 dispatch -> v483 owner. ac7108 dispatches the double chapter attributed to ac7109.
STORIES = {**{f"{n+8:02}": (f"ac710{n}", f"ac710{n}") for n in range(1, 8)},
           "39": ("ac7108", "ac7109")}
HELD = frozenset(f for pair in STORIES.values() for f in pair)
DEFERRED = "DEFERRED_NUMBERED_STORY"
PENDING = "CHECK_NUMBERED_STORY_LAYOUT"
TV_ONLY = frozenset({"ac0931", *(f"ac71{i}" for i in range(12, 18))})
TV_HOLD = "EXCLUDED_OWNER_CONFIRMED_TV_EDIT"


def classify(family, *, title_card="", intro_and_inset=None):
    """Call before resolution ranking. A name match alone never proves this layout."""
    if family in HELD:
        return DEFERRED
    if re.search(r"(?<![a-z])story[\s_#-]*[0-9]+(?![0-9])", title_card, re.I):
        if intro_and_inset is True:
            return DEFERRED
        if intro_and_inset is None:
            return PENDING
    if family == "ac7111" and intro_and_inset is None:
        return PENDING  # AT_story11 is only source evidence; not another delivery.
    return None


def require_schedulable(family, **evidence):
    # Keep classify() reproducible for the dated v610 inventory. New work also
    # checks owner decisions, irrespective of resolution or chapter-card style.
    if family in TV_ONLY:
        raise ValueError(f"{family}: {TV_HOLD}")
    decision = classify(family, **evidence)
    if decision:
        raise ValueError(f"{family}: {decision}; production on hold by owner, 2026-12-17")
