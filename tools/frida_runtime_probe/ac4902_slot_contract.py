"""Narrow P12 shutter correction contract, shared by mixer and review validator."""
from __future__ import annotations

BASE_SHA = "DB672A86D029713D10564E6A9DF700B0ED91831B376E49A4DFD7BC148E78245C"
PCM_SHA = "CCBA63BA7ED1DCB8982E7552AA9ED4C4420B246EFE819F4C2EB7ADAC62A44E06"
SOURCES = {
    3123: (892, "392D2BC997867A11F0403E1F7D110193A6915748C9688484C3AB7E6DBC4DD5C3"),
    3126: (894, "9C64108E5E9A0CFFC0703A666913DB97A5F1791D205DAE09A82A35100B1B55E0"),
}
WINDOWS = {11: ("ac4902_059", 3289600), 12: ("ac4902_060", 3550400), 42: ("ac4902_072", 27784000)}
LENGTH = 100884
SCHEMA = "native416_exact_slot_alias_v1"


def partition(rows, chapters):
    """Match both lanes by *occurrence*; a standalone 3126 is never an alias."""
    kept, aliases = [], []
    for n, (event, start) in WINDOWS.items():
        chapter = chapters[n-1]
        pair = [r for r in rows if r["chapter"] == n and r["sound_id"] in SOURCES]
        if (chapter["event"] != event or chapter["start_frame"]*1600 != start or
                chapter["end_frame_exclusive"]*1600 < start+LENGTH or
                [r["sound_id"] for r in pair] != [3123, 3126]):
            raise ValueError(f"chapter or shutter pair changed: {n}")
        for row in pair:
            if ((row["request_id"], row["source"]["sha256"]) != SOURCES[row["sound_id"]] or
                    (row["bus"], row["destination_sample"], row["samples"]) != ("SE", start, LENGTH)):
                raise ValueError(f"unverified duplicate at chapter {n}")
        aliases.append(dict(event=event, chapter=n, destination_sample=start, samples=LENGTH,
                            channel=48, csl_slot=49, kept=pair[0], omitted=pair[1],
                            decoded_f32le_stereo_sha256=PCM_SHA))
    kept.extend(row for row in rows if row not in [a["omitted"] for a in aliases])
    if len(kept) != len(rows)-3:
        raise ValueError("unexpected alias multiplicity")
    return kept, aliases


def check_revision(prior, revised):
    kept, aliases = partition(prior["mix"]["cues"], prior["chapters"])
    mix = revised["mix"]
    qa = mix["window_qa"]
    if not (revised["source_evidence"]["sha256"] == BASE_SHA and
            revised["supersedes"] == "ac4902_exhaustive_native416_v265" and
            revised["chapters"] == prior["chapters"] and len(kept) == 112 and
            mix["cues"] == kept and mix["exact_pcm_aliases"] == aliases and
            mix["gain"] == prior["mix"]["gain"] and
            mix["previous_pcm_sha256"] == prior["mix"]["pcm_sha256"] != mix["pcm_sha256"] and
            len(mix["unchanged_regions_sha256"]) == 64 and
            [row["chapter"] for row in qa] == list(WINDOWS) and
            all(0 <= row["new_relative_error"] < .15 and
                row["new_relative_error"] < row["old_relative_error"]*.5 for row in qa) and
            all(revised["checks"][ed]["h264_sha256"] == prior["checks"][ed]["h264_sha256"] and
                revised["checks"][ed]["aac_sha256"] != prior["checks"][ed]["aac_sha256"]
                for ed in ("none", "ja", "zh"))):
        raise ValueError("invalid P12 same-slot repair")
