"""Identify cross-layer handoffs on actual selector paths, without assuming a live owner survives."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from . import audit_native416_branch_sound_grid as mix
from . import audit_native416_request_policy as pp
from .audit_final_media_history import check, sha

bc, br, ass, geo, history = mix.bc, mix.br, mix.ass, mix.geo, mix.history
bg = bc.bg
OUT = "native416_layer_handoffs_v380_20261213"
BUTTON, SHUTTER, RETURN = "BUTTON", "SHUTTER", "RETURN_REFERENCE"
# Exact ARM64 words and PLT calls. These are control-flow constraints, not a trace.
WORDS = {
    0x429b484: ("1f990071", "cmp w8, #0x26"),
    0x429b488: ("c1feff54", "b.ne #0x429b460"),
    0x429b49c: ("20feff34", "cbz w0, #0x429b460"),
    0x429b4ac: ("022140f9", "ldr x2, [x8, #0x40]"),
    0x429b4b0: ("0041601e", "fmov d0, d8"),
    0x429b4c4: ("40001fd6", "br x2"),
    0x429c9b0: ("280100b5", "cbnz x8, #0x429c9d4"),
    0x429cb50: ("00800491", "add x0, x0, #0x120"),
    0x429cc30: ("017801b9", "str w1, [x0, #0x178]"),
    0x42b0060: ("088840b9", "ldr w8, [x0, #0x88]"),
    0x42b0064: ("c8060034", "cbz w8, #0x42b013c"),
    0x42b008c: ("0928681e", "fadd d9, d0, d8"),
    0x42b0090: ("099800fd", "str d9, [x0, #0x130]"),
    0x42b00a0: ("65020054", "b.pl #0x42b00ec"),
    0x42b0108: ("0041601e", "fmov d0, d8"),
    0x42b0110: ("082140f9", "ldr x8, [x8, #0x40]"),
    0x42b0114: ("00013fd6", "blr x8"),
    0x42c3030: ("081040b9", "ldr w8, [x0, #0x10]"),
    0x42c3034: ("e8feff34", "cbz w8, #0x42c3010"),
    0x42c4ae4: ("0041601e", "fmov d0, d8"),
    0x42c4b04: ("abfeff54", "b.lt #0x42c4ad8"),
    0x42c8e50: ("080840f9", "ldr x8, [x0, #0x10]"),
    0x42c8e54: ("002040fd", "ldr d0, [x0, #0x40]"),
    0x42c8e58: ("08a001a9", "stp x8, x8, [x0, #0x18]"),
    0x42c8e5c: ("002400fd", "str d0, [x0, #0x48]"),
    0x42c8f0c: ("080c40f9", "ldr x8, [x0, #0x18]"),
    0x42c8f14: ("002440fd", "ldr d0, [x0, #0x48]"),
    0x42c8f1c: ("a4010054", "b.mi #0x42c8f50"),
    0x42c8f24: ("3f090071", "cmp w9, #2"),
    0x42c90a4: ("170840f9", "ldr x23, [x0, #0x10]"),
    0x42c90ac: ("970900b4", "cbz x23, #0x42c91dc"),
    0x42c90b0: ("695a40b9", "ldr w9, [x19, #0x58]"),
    0x42c90b4: ("49090035", "cbnz w9, #0x42c91dc"),
    0x42c90bc: ("602240fd", "ldr d0, [x19, #0x40]"),
    0x42c90c0: ("0b102e1e", "fmov s11, #1.00000000"),
    0x42c90d8: ("0128681e", "fadd d1, d0, d8"),
    0x42c90e4: ("094c611e", "fcsel d9, d0, d1, mi"),
    0x42c9124: ("2183432d", "ldp s1, s0, [x25, #0x1c]"),
    0x42c9128: ("0038211e", "fsub s0, s0, s1"),
    0x42c912c: ("00282b1e", "fadd s0, s0, s11"),
    0x42c9134: ("4029601e", "fadd d0, d10, d0"),
    0x42c9138: ("2021601e", "fcmp d9, d0"),
    0x42c913c: ("e5000054", "b.pl #0x42c9158"),
    0x42c9158: ("080f40f9", "ldr x8, [x24, #0x18]"),
    0x42c915c: ("68fcffb5", "cbnz x8, #0x42c90e8"),
    0x42c9164: ("780a00f9", "str x24, [x19, #0x10]"),
    0x42c9168: ("1f090071", "cmp w8, #2"),
    0x42c916c: ("61030054", "b.ne #0x42c91d8"),
    0x42c9178: ("1f0317eb", "cmp x24, x23"),
    0x42c917c: ("60020054", "b.eq #0x42c91c8"),
    0x42c91c8: ("0041601e", "fmov d0, d8"),
    0x42c91d8: ("692200fd", "str d9, [x19, #0x40]"),
    0x437f4bc: ("00106e1e", "fmov d0, #1.00000000"),
    0x437f8e8: ("88e24039", "ldrb w8, [x20, #0x38]"),
    0x437f8ec: ("08ffff35", "cbnz w8, #0x437f8cc"),
    0x437f8f0: ("21008052", "mov w1, #1"),
    0x437f8f4: ("1f1000b9", "str wzr, [x0, #0x10]"),
    0x437fce0: ("166c40f9", "ldr x22, [x0, #0xd8]"),
    0x437fcf4: ("37008052", "mov w23, #1"),
    0x437fd1c: ("c8e24039", "ldrb w8, [x22, #0x38]"),
    0x437fd20: ("e8feff35", "cbnz w8, #0x437fcfc"),
    0x437fd30: ("22008052", "mov w2, #1"),
    0x437fd3c: ("e1031f2a", "mov w1, wzr"),
    0x437fd40: ("971200b9", "str w23, [x20, #0x10]"),
    0x4380650: ("681a40f9", "ldr x8, [x19, #0x30]"),
    0x4380654: ("880300b4", "cbz x8, #0x43806c4"),
    0x43806c4: ("d86e40f9", "ldr x24, [x22, #0xd8]"),
    0x43806f8: ("20ffff35", "cbnz w0, #0x43806dc"),
    0x4380704: ("080500d1", "sub x8, x8, #1"),
    0x438070c: ("c87200f9", "str x8, [x22, #0xe0]"),
    0x4380714: ("e90200f9", "str x9, [x23]"),
    0x4380b08: ("08b04339", "ldrb w8, [x0, #0xec]"),
    0x4380b0c: ("c8010034", "cbz w8, #0x4380b44"),
    0x4380b80: ("080500d1", "sub x8, x8, #1"),
    0x4380b84: ("481b00f9", "str x8, [x26, #0x30]"),
    0x4380b94: ("481b40f9", "ldr x8, [x26, #0x30]"),
    0x4380b98: ("a80200b4", "cbz x8, #0x4380bec"),
    0x4380bd4: ("7f0115eb", "cmp x11, x21"),
    0x4380bd8: ("20fdff54", "b.eq #0x4380b7c"),
    0x4380c18: ("49e34039", "ldrb w9, [x26, #0x38]"),
    0x4380cac: ("e8e20039", "strb w8, [x23, #0x38]"),
    0x4380cd0: ("497100f9", "str x9, [x10, #0xe0]"),
    0x43b4920: ("1f0d0071", "cmp w8, #3"),
    0x43b4924: ("60010054", "b.eq #0x43b4950"),
}
CALLS = {
    0x429b498: "CGFDirectionHasheq",
    0x429c318: "CGFDirectionPlaylist4Draw",
    0x429cb58: "CGFDirectionPlaylist11AdvanceTime",
    0x42c305c: "CGFDirectionLayer4Draw",
    0x42c4158: "CGFDirectionPlaylist5Clear",
    0x42c49dc: "CGFDirectionLayer4Play",
    0x42c4ae8: "CGFDirectionLayer11AdvanceTime",
    0x42c8f4c: "CGFDirectionCut4Draw",
    0x42c9198: "CGFDirectionCut7SetTime",
    0x42c91d4: "CGFDirectionCut12AdvancedTime",
    0x437f47c: "CGFDirectionPlayer4Calc",
    0x437f490: "CGFDirectionPlayer6Update",
    0x437f49c: "CGFDirectionPlayer18InvokeUserCallback",
    0x437f4ac: "CGFDirectionPlayer4Draw",
    0x437f4b4: "CGFDirectionPlayer11InvokeSound",
    0x437f4c4: "CGFDirectionPlayer11AdvanceTime",
    0x437f8e0: "CGFDirectionPlayer16GetLayerFromName",
    0x437f8f8: "CGFDirectionLayer8SetPause",
    0x437f988: "C_Scene15fnCtrlLayerProc",
    0x437fd14: "CGFDirectionPlayer16GetLayerFromName",
    0x437fd34: "CGFDirectionPlayer10ClearLayer",
    0x437fd44: "CGFDirectionLayer8SetPause",
    0x43805d0: "C_Scene13fnGetUseLayer",
    0x43806f0: "strcmp",
    0x4380920: "CGFDirectionScene13GetLayerArray",
    0x4380ee8: "C_Scene10fnClrLayerEPvPKc",
    0x4386498: "C_Scene13fnClrObjLayer",
    0x438b31c: "C_Scene13fnSetUseLayer",
    0x438b6a0: "C_Scene13fnSetUseLayer",
    0x43b495c: "C_Scene10fnClrLayerEPvy",
    0x43b499c: "C_Scene10fnClrLayerEPvy",
    **{0x43b499c + 0x60*i: "C_Scene10fnClrLayerEPvy" for i in range(1, 9)},
}


def verify_path(record, codes, named):
    positions = [j for j, code in enumerate(codes) if code]
    check(positions and positions == json.loads(record["selectors"]) and
          record["native_session_proven"] == "False", "selector path or evidence changed")
    seq = [named[j] for j in positions]
    check(seq == record["events"].split(">"), "event substitution")
    return list(zip(positions, seq))


def replay(path, touched, movies):
    """Track the most recent possible movie per layer. Never carry across rows.

    A layer listed in the new scene, even with no child, supersedes the prior
    definition for this test. An unlisted layer is a question, not proof of draw.
    """
    previous = {}
    for j, (selector, event) in enumerate(path):
        check(event in touched and event in movies and movies[event] <= touched[event],
              "unmapped movie layer")
        for layer in touched[event]:
            previous.pop(layer, None)
        for layer, (source_pos, source) in sorted(previous.items()):
            yield dict(position=j, selector=selector, event=event, prior_layer=layer,
                       prior_position=source_pos, previous=source)
        for layer in movies[event]:
            previous[layer] = j, event


def classify(edge, incoming, last):
    pair = edge["prior_layer"], tuple(sorted(incoming))
    if pair == (5, (47,)):
        return BUTTON
    if pair == (5, (11,)):
        return SHUTTER
    check(pair == (11, (5,)) and edge["event"] == "ac0915_001" and edge["selector"] == 8
          and edge["position"] == last, "unclassified layer transition")
    return RETURN


def selector_ledger(table, grids, routes, roots, hosts, buttons):
    catalog = {(int(q["kind"]), int(q["row_index"]), int(q["selector_raw"])): q["scene_name"]
               for q in table if int(q["kind"]) in grids}
    index = {(int(z["group"]), int(z["row"])): z for z in routes if int(z["group"]) in bg.TARGETS}
    check(len(index) == sum(int(z["group"]) in bg.TARGETS for z in routes), "duplicate route")
    touched, movies, flags = defaultdict(set), defaultdict(set), defaultdict(list)
    for z in roots:
        touched[z["event"]].add(int(z["layer"]))
    for z in hosts:
        e, k = z["event"], int(z["layer"])
        movies[e].add(k)
        flags[e, k].append(json.loads(z["flags"]))
    checks = {(int(z["group"]), int(z["route"]), int(z["position"])): z for z in buttons}
    check(len(checks) == len(buttons), "duplicate button")
    edges, by_group, visited = [], [], set()
    for n, (kind, count, size) in bg.TARGETS.items():
        check(len(grids[kind]) == count, "route count")
        seen, resets, nonempty = set(), 0, 0
        for i, codes in enumerate(grids[kind]):
            record = index.pop((n, i))
            check(len(codes) == 9 and int(record["kind"]) == kind and
                  record["family"] == bc.FAMILIES[n], "wrong family or width")
            named = {s: catalog.pop((kind, i, s)) for s, code in enumerate(codes) if code}
            path = verify_path(record, codes, named)
            nonempty += len(path)
            seen.update(e for _, e in path)
            carry = list(replay(path, touched, movies))
            for j, (selector, e) in enumerate(path):
                if 47 not in movies[e]:
                    continue
                b = checks.pop((n, i, j))
                prev = path[j-1][1] if j else ""
                check((b["button"], b["previous"], int(b["selector"])) == (e, prev, selector),
                      "button evidence disagrees")
                if not j:
                    check(5 in touched[e] and 5 not in movies[e], "opening button reset")
                    resets += 1
                else:
                    check(any(x["position"] == j and x["prior_layer"] == 5 and
                              x["previous"] == prev for x in carry), "lost predecessor")
            for x in carry:
                e, p, k = x["event"], x["previous"], x["prior_layer"]
                cls = classify(x, movies[e], len(path)-1)
                check(x["prior_position"] == x["position"]-1 and
                      (k != 5 or flags[p, k] == [[0, 3, 1]]), "different predecessor model")
                edges.append(dict(group=n, family=bc.FAMILIES[n], row=i, **x, case=cls,
                                  previous_flags=flags[p, k], requested_roots=sorted(touched[e]),
                                  new_movie_layers=sorted(movies[e]), old_owner_verified=False,
                                  switch_tick_verified=False, release=False))
        check(len(seen) == size and seen == {x["event"] for x in roots if int(x["group"]) == n},
              "unaccounted event")
        visited.update(seen)
        stats = dict(group=n, family=bc.FAMILIES[n], rows=count, source_cells=count*9, events=size,
                     populated=nonempty, opening_button_resets=resets)
        for label in (BUTTON, SHUTTER, RETURN):
            rows = [x for x in edges if x["group"] == n and x["case"] == label]
            stats[label] = len(rows)
            stats[label+"_pairs"] = len({(x["previous"], x["event"]) for x in rows})
        by_group.append(stats)
    check(not index and not catalog and not checks and set(movies) == visited == set(touched),
          "leftover inputs")
    return edges, by_group


def coverage(top, base, offset):
    """Normal alpha-over, same viewport. More distant layers matter iff both alpha values are <255."""
    check(top.ndim == base.ndim == 3 and top.shape[1:] == base.shape[1:] and
          top.dtype == base.dtype == np.uint8 and 0 <= offset < len(top) <= offset+len(base),
          "unsupported shutter layout")
    holes, hidden = [], []
    for t, face in enumerate(top):
        gap = face != 255
        if t >= offset:
            if not gap.any():
                hidden.append(t-offset)
            gap &= base[t-offset] != 255
        if gap.any():
            holes.append((t, int(gap.sum())))
    check(np.all(base[len(top)-offset:] == 255), "unexamined base exposure")
    return holes, hidden


def shutters(root, pins, edges, layers):
    primary, index = ass.indexes(root, pins)
    rows, = geo.readback(root, pins, br.old.OUT, bg.states.V370, ["SOURCE_CLOCKS.csv"])
    clocks = geo.keyed(rows, "sha256")
    sources, wanted, owners = {}, defaultdict(set), defaultdict(list)
    for x in edges:
        if x["case"] == SHUTTER:
            wanted[x["group"]].add(x["event"])
            owners[x["event"]].append(x["previous"])
    result = []
    for n, events in sorted(wanted.items()):
        scripts = ass.evidence(primary, index, n, pins)[4]
        path = scripts["ja"].parent/"PRODUCTION_MANIFEST.json"
        doc = geo.pinned(pins, path, pins[str(path)])
        visual = geo.keyed(ass.ref(pins, doc["inputs"]["visual_authority"])["events"], "event")
        for e in sorted(events):
            scene = visual[e]
            stack = scene[bc.VISIBLE]
            top = 2432 if n == 25 else 2417
            check(scene["presentation_frame_count"] == 498 and len(stack) == 2, "different shutter")
            bound = geo.keyed([x for x in layers if x["event"] == e], "source")
            for part, (key, t, end) in zip(stack, [(6974, 18, 498), (top, 0, 30)]):
                src = part["source"]
                item = bound.pop(part["source_name"])
                check(part["owning_gdp_layer_index"] == 11 and part["authored_blend_enum"] == 0 and
                      part["output_rect_xywh"] == [0, 0, 416, 232] and src["global_index"] == key and
                      src["frame_count"] == end-t and [src["width"], src["height"]] == [416, 232] and
                      (part["event_start_frame"], part["event_end_frame_inclusive"]+1) == (t, end) and
                      (int(item["start"]), int(item["end"]), item["sha256"]) == (t, end, src["sha256"]),
                      "unbound shutter plane")
                if key not in sources:
                    _, alpha = bg.unpack(src, clocks, pins, alpha_only=True)
                    sources[key] = src["sha256"], alpha
                check(sources[key][0] == src["sha256"], "different shutter source")
            check(not bound, "extra shutter layer")
            base_hash, base = sources[6974]
            top_hash, alpha = sources[top]
            holes, hidden = coverage(alpha, base, 18)
            transparent = np.flatnonzero(alpha.max(axis=(1, 2)) == 0).tolist()
            check([x[0] for x in holes] == list(range(5)) and hidden == [0, 1, 2] and
                  transparent == ([0] if n == 25 else []) and np.all(base == 255),
                  "shutter coverage drift")
            result.append(dict(group=n, event=e, rows=len(owners[e]), prior_candidates=sorted(set(owners[e])),
                               top=top, top_sha256=top_hash, base=6974, base_sha256=base_hash,
                               top_full_clear=transparent, exposure_t_pixels=holes, hidden_base_ordinals=hidden,
                               actual_prior_verified=False, release=False))
    return result


def audit(root):
    pins = {}
    binary = Path(geo.pinned(pins, mix.PLAN, mix.slots.V265)["binary"]["path"])
    history.link(pins, binary, geo.duo.abi.GAME)
    anchors = geo.parent.native(binary.read_bytes(), geo.duo.abi.GAME, "libGameProc", WORDS, CALLS,
                                {0x44b81f0: (0x42b0060, "CGFDirectionNodeLayer11AdvanceTime")})
    buttons, hosts, layers = geo.readback(root, pins, bc.OUT, mix.V378,
                                         ["BUTTONS.csv", "HOSTS.csv", "BINDINGS.csv"])
    roots, = geo.readback(root, pins, bg.OUT, bc.ctl.V372, ["TYPE38.csv"])
    edits, = geo.readback(root, pins, bc.rel.OUT, bc.V376, ["ROUTES.csv"])
    table = geo.pinned(pins, root/"native_dirinfo_event_tables_v255_20260824"/"dirinfo_event_routes.csv",
                       bg.TABLE)
    grids = pp.grids(binary, {kind: [x for x in table if int(x["kind"]) == kind]
                              for kind, _, _ in bg.TARGETS.values()})
    edges, families = selector_ledger(table, grids, edits, roots, hosts, buttons)
    alpha = shutters(root, pins, edges, layers)
    occurrences = Counter(x["case"] for x in edges)
    pairs = {label: sum(x[label+"_pairs"] for x in families) for label in occurrences}
    resets = sum(x["opening_button_resets"] for x in families)
    check(occurrences == {BUTTON: 94, SHUTTER: 32, RETURN: 6} and
          pairs == {BUTTON: 84, SHUTTER: 25, RETURN: 4} and resets == 32 and
          len(alpha) == 5 and sum(x["rows"] for x in alpha) == 32, "handoff denominator")
    summary = dict(status="HOLD_OWNER_LIFETIME", selector_cells=sum(x["source_cells"] for x in families),
                   routes=sum(x["rows"] for x in families), populated=sum(x["populated"] for x in families),
                   events=sum(x["events"] for x in families), layer_roots=len(roots), movie_hosts=len(hosts),
                   bindings=len(layers), native_anchors=len(anchors), opening_button_resets=resets,
                   possible_handoffs=len(edges), occurrences=dict(occurrences), distinct_pairs=pairs,
                   shutter_prior_window="[0,5)", opaque_top_hides_base="[18,21)",
                   model="Unpaused terminal cut without override advances; owner loss can queue hide/pause/clear.",
                   limits="Selector edges are not measured transitions. Need owner, exit, seek and draw phase.",
                   playback_verified=False, publishable=False, merge_permitted=False, media_changes=0,
                   review_changes=0)
    return br.speech.previous.policy.outputs(summary, pins, HANDOFFS=edges, FAMILIES=families,
                                             NATIVE=anchors, SHUTTERS=alpha)


def run(root, mode):
    out = audit(root)
    folder = root/OUT
    if mode == "save":
        folder.mkdir(exist_ok=True)
        history.save(folder, out)
    if mode != "preflight":
        check(all((folder/k).read_bytes() == v for k, v in out.items()), "audit drift")
    print(out["SUMMARY.json"].decode(), sha(out["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
