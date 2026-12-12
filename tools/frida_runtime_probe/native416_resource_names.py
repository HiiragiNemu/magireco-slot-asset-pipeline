"""Exact local string spans, including a printable one-byte length prefix."""
import re


Z2D = re.compile(rb"([A-Za-z0-9_-]+)\.z2d\x00")


def z2d_sites(blob, *, motion):
    """Emit (filename stem, first byte of name, first byte of regex match).

    A 52-character stem has a size byte 0x39 ('9') including '.z2d' and
    NUL. Avoid lstrip: a digit can also be the real first character.
    Type-3 cuts additionally carry a little-endian 20 before the size.
    """
    matches = list(Z2D.finditer(blob))
    if len(matches) != blob.count(b".z2d\x00"):
        raise ValueError("unparsed Z2D reference")
    for match in matches:
        i, end = match.span()
        candidates = [p for p in (i, i+1) if p > 0 and p < end-5 and blob[p-1] == end-p
                      and (not motion or (p >= 5 and blob[p-5:p-1] == b"\x14\0\0\0"))]
        if len(candidates) != 1:
            raise ValueError(f"ambiguous or missing Z2D size/type at {i}")
        start, = candidates
        yield blob[start:end-5].decode("ascii"), start, i


def motion_hosts(blob):
    return [name for name, _, _ in z2d_sites(blob, motion=True)]
