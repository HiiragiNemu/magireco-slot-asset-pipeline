"""Exact-file exclusions only. Never transfer an approval or a failure by family."""
from collections import Counter
import csv
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re


REGISTRY = Path(__file__).with_name("final_media_holds_v309.json")
SOURCE = "3094DE86224F8E57896ACBB8814F80B59B48BC1C986433A08F03E899543E3A0B"


def build_registry(media_csv):
    if hashlib.sha256(media_csv.read_bytes()).hexdigest().upper() != SOURCE:
        raise ValueError("wrong v309 audit input")
    with media_csv.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    held = {}
    for row in rows:
        if row["bgm_screen_ids"]:
            reason = "BGM_REFERENCE_HOLD"
        elif abs(int(row["aac_end_error_samples"] or 0)) > 1600:
            reason = "AAC_DURATION_HOLD"
        elif row["family"] == "ac5301" and row["frames"] == "4479":
            # Only the three siblings in the immutable historical input, not new edits.
            reason = "P14_DUPLICATE_HOLD"
        else:
            continue
        if row["current_v19"] != "False":
            raise ValueError("review release overlaps historical holds")
        held[row["sha256"]] = reason
    return {"source_media_csv_sha256": SOURCE, "holds": held}


def validate(registry):
    held = registry["holds"]
    if (registry["source_media_csv_sha256"] != SOURCE
            or Counter(held.values()) != {"BGM_REFERENCE_HOLD": 91, "AAC_DURATION_HOLD": 12,
                                          "P14_DUPLICATE_HOLD": 3}
            or not all(re.fullmatch(r"[A-F0-9]{64}", h) for h in held)):
        raise ValueError("v309 hold registry drift")
    return held


@lru_cache(maxsize=1)
def holds():
    text = REGISTRY.read_text(encoding="utf8")
    if hashlib.sha256(text.encode()).hexdigest().upper() != (
            "6F21D52145D2F3B98F03424CAD30899F43BA375DDA555BB0813D60DF8A621038"):
        raise ValueError("v309 registry content changed")
    return validate(json.loads(text))


def reason(digest):
    return holds().get(str(digest).strip().upper())


if __name__ == "__main__":
    import sys

    observed = build_registry(Path(sys.argv[1]))
    validate(observed)
    if REGISTRY.exists():
        if observed["holds"] != holds():
            raise ValueError("existing registry differs")
    else:
        with REGISTRY.open("x", encoding="utf8", newline="\n") as f:
            json.dump(observed, f, sort_keys=True, indent=2)
            f.write("\n")
    print("verified", len(holds()), "historical holds")
