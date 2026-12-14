"""Source-bound *editorial* guide collection, not a trace of a single game.

Keep every panel's flash entrance and each distinct result once. A 3on
prefix and a result body are two different deduplication domains.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_ac0912_guide_coverage as base
from .audit_final_media_history import check, sha

story, geo, history = base.story, base.geo, base.history
V441 = "A05B1B1CAC83AC95CEDA2A555974369552C62DACC0C5AA4430A642AE46958E2C"
OUT = "native416_guide_edit_v442_20261214"
SPF = 1600
H, W = 232, 416
FRAME = W*H*3//2
TABLES = "routes guides hosts layers audio recordings sources actions action_audio deferred".split()
# These seven representatives in each size are actual selectable triples.
# The others use a flash cut into the next panel. No synthetic result is added.
CHOICES = {"02": "cz", "05": "hat", "08": "haz", "11": "chance", "14": "geki",
           "17": "uwa", "22": "win"}
NAMES = {"chance": "机会", "hat": "发展", "geki": "激热", "cz": "CZ", "win": "胜利",
         "haz": "落空", "uwa": "追加"}
ACTIONS = ["从左向右", "从左跑近", "从右向左", "从右跑近", "从上方跑近", "从后方消失"]
# Editorial call transcriptions. The JA stem name, not an inferred speaker,
# binds each voice recording. Neither language has owner approval here.
CALLS = {
    "8227": ("ッキュ", "啾"), "8219": ("モッキュー", "莫啾——"),
    "8228": ("モキュモキュー", "莫啾莫啾——"), "8211": ("キュッキュ", "啾啾"),
    "8229": ("モキュッ", "莫啾"), "8243": ("キュ", "啾"),
    "8244": ("モキュモッキュ", "莫啾莫啾"), "8245": ("モキュモキュモキュー", "莫啾莫啾莫啾——"),
}
# Retain all 270,129 samples of 795 before the presentation of a result.
WHEEL = 169
PREFIX = 15
FULL = 255
N = 573 + 44*(300+WHEEL+PREFIX) + 14*(FULL-PREFIX)


def inputs(root, pins):
    tables = dict(zip(TABLES, geo.readback(root, pins, base.OUT, V441,
                      [k.upper()+".csv" for k in TABLES]), strict=True))
    check([int(x["row"]) for x in tables["routes"]] == list(range(244)) and
          len(tables["deferred"]) == 5 and len(tables["guides"]) == 186, "incomplete audit")
    return tables


def bucket(items, key="event"):
    table = defaultdict(list)
    for x in items:
        table[x[key]].append(x)
    return dict(table)


def partition(routes):
    """One chapter per panel. The body aliases only within its size."""
    panels = bucket(routes, "panel")
    selected, body = {}, {}
    for panel, rows in panels.items():
        size, num, _ = panel.split("_", 2)
        choice = CHOICES.get(num)
        check(size in ("S", "L") and len({(x["entry"], x["wheel"]) for x in rows}) == 1,
              "ambiguous panel host")
        if choice is not None:
            title = size+"_"+choice
            playable = [x for x in rows if x["title"] == title]
            check(playable and title not in body and len({x["result"] for x in playable}) == 1,
                  "requested pairing is not a selector")
            body[title] = playable[0]
            selected[panel] = playable[0]
    check(list(p[:4] for p in panels) == [f"{s}_{j:02d}" for s in "SL" for j in range(1, 23)] and
          len(selected) == len(body) == 14 and set(body) == {x["title"] for x in routes},
          "incomplete panel or title catalogue")
    return panels, selected, body


def active(x):
    if x["bus"] == "BGM":
        check(x["action"] == "EXCLUDE_BGM" and x["request"] in {"226", "227", "228"}, "unbound music")
        return False
    check(x["action"] == "INCLUDE" and x["bus"] in {"SE", "VOICE"} and
          x["request"] not in {"226", "227", "228"} and (x["bus"] == "VOICE") == (x["request"] in CALLS),
          "unsafe cue")
    return True


def sound_key(cues):
    return tuple(sorted(tuple(x[k] for k in ("bus", "parent", "request", "sound_id", "start_sample",
                                            "samples", "sha256", "clock", "host", "code")) for x in cues))


def validate_pairs(t):
    """Prove independent visual+sound factors for every represented combination."""
    hosts = bucket([x for x in t["hosts"] if x["slot"] == "5"])
    layers, sounds = bucket(t["layers"]), bucket(t["audio"])
    panel_keys, title_keys, events = {}, {}, {}
    for x in t["routes"]:
        a, w, c = (x[k] for k in ("entry", "wheel", "result"))
        p, label = x["panel"], x["title"]
        prior, = hosts[w]
        head, title, actor, flash = hosts[c]
        check([h["order"] for h in hosts[c]] == list("0123") and
              all(head[k] == prior[k] for k in ("host", "host_sha256", "resource", "fields", "flags")) and
              (prior["node_tail_flag"], head["node_tail_flag"]) == ("0", "1"), "phase context mismatch")
        check(len(layers[a]) == 2 and len(layers[w]) == 3 and len(layers[c]) == 8, "missing layer")
        def signature(rows):
            return tuple(tuple(y[k] for k in ("identity", "first", "end", "opacity", "blend", "child", "authored"))
                         for y in rows)
        check(signature(layers[c][:3]) == signature(layers[w]), "unmatched wheel")
        pkey = (a, w, signature(layers[c][:3]), flash["host_sha256"])
        tkey = (signature(layers[c][3:]), tuple((z["host_sha256"], z["flags"], z["fields"])
                                                for z in (title, actor, flash)), sound_key(sounds[c]), x["lock_frame"])
        check(panel_keys.setdefault(p, pkey) == pkey and title_keys.setdefault(label, tkey) == tkey and
              events.setdefault(c, (p, label)) == (p, label), "different alias content or timing")
    check(len(events) == len(set(events.values())) == 98 and len(set(panel_keys.values())) == 44 and
          len(set(title_keys.values())) == 14, "component domain mismatch")
    return layers, hosts


def frames_for(n):
    return (n+SPF-1)//SPF


def timing(t, panels, selected):
    raw = t["action_audio"]+t["audio"]
    by_event = bucket([x for x in raw if active(x)])
    chapters, times, tracks = [], {}, []
    def take(e, start, end):
        check(e not in times and e in by_event, "duplicate or silent edit")
        times[e] = start
        for y in by_event[e]:
            sample = start*SPF+int(y["start_sample"])
            stop = sample+int(y["samples"])
            check(start*SPF <= sample < stop <= end*SPF, "truncated sound "+e)
            tracks.append(dict(event=e, request=y["request"], sample=sample, stop=stop,
                               parent=y["parent"], local=int(y["start_sample"]), bus=y["bus"],
                               clock=y["clock"], code=y["code"], sha256=y["sha256"]))
    n = 0
    for action, label in zip(t["actions"], ACTIONS, strict=True):
        e = action["event"]
        m = max(int(action["frames"]), int(action["cut"]),
                max(frames_for(int(x["samples"])+int(x["start_sample"])) for x in by_event[e]))
        take(e, n, n+m)
        chapters.append(dict(title="小丘比 · "+label, start_frame=n, end_frame_exclusive=n+m,
                             event=e, wheel="", panel="", result="", title_key="", transition=""))
        n += m
    check(n == 573, "action tail drift")
    for panel, rows in panels.items():
        entry, wheel = rows[0]["entry"], rows[0]["wheel"]
        k = selected.get(panel)
        trans = n+300+WHEEL
        end = trans+(FULL if k else PREFIX)
        take(entry, n, n+300)
        take(wheel, n+300, trans)
        label = ("小型" if panel[0] == "S" else "大型")+"轮盘 "+panel[2:4]
        if k:
            take(k["result"], trans, end)
            label += " · "+NAMES[k["title"][2:]]
        chapters.append(dict(title=label, start_frame=n, end_frame_exclusive=end, event=entry,
                             wheel=wheel, panel=panel, result=k["result"] if k else "",
                             title_key=k["title"] if k else "", transition=trans))
        n = end
    check(n == N and len(chapters) == 50 and len(times) == 108 and
          Counter(q["bus"] for q in tracks) == {"VOICE": 66, "SE": 136} and
          {q["request"] for q in tracks} == {q["request"] for q in raw if active(q)}, "missing edit")
    return chapters, tracks


def subtitles(tracks, chapters):
    pages = []
    for x in sorted(tracks, key=lambda x: x["sample"]):
        if x["bus"] != "VOICE":
            continue
        ja, zh = CALLS[x["request"]]
        check(x["clock"] == "parent_frame" and x["sample"] % SPF == 0 and
              x["code"].endswith("_"+ja), "non-parent or changed call")
        a = x["sample"]//SPF
        b = max(a+30, frames_for(x["stop"]))
        check((not pages or pages[-1]["end_frame_exclusive"] <= a) and
              any(ch["start_frame"] <= a < b <= ch["end_frame_exclusive"] for ch in chapters),
              "overlapping call or outside scene")
        pages.append(dict(event=x["event"], request=x["request"], start_frame=a, end_frame_exclusive=b,
                          ja=ja+"！", zh="小丘比："+zh+"！", source=x["code"], approved=False))
    check(len(pages) == 66 and {x["request"] for x in pages} == set(CALLS), "missing call")
    return pages, {k: [dict(start_ms=x["start_frame"]*1000//30, end_ms=x["end_frame_exclusive"]*1000//30,
                           text=x[k]) for x in pages] for k in ("ja", "zh")}


def mix(t, pins, tracks):
    rec = geo.keyed(t["recordings"], "request")
    bank = {}
    for x in t["action_audio"]+t["audio"]:
        req, digest = x["request"], x["sha256"]
        if not active(x):
            continue
        if req in bank:
            check(bank[req][0] == digest and len(bank[req][1]) == int(x["samples"]), "recording drift")
            continue
        path = Path(x["path"])
        history.link(pins, path, digest)
        ref = rec.get(req, x)
        wave = base.ogg.exact(path, digest, int(x["samples"]))
        check(ref["sha256"] == digest and ref["bus"] == x["bus"] and sha(wave) == ref["pcm_sha256"] and
              wave.shape == (int(x["samples"]), 2) and np.isfinite(wave).all(), "wrong PCM")
        bank[req] = digest, wave
    check(len(bank) == 26 and {x["request"] for x in tracks} == set(bank), "sound coverage")
    pcm = np.zeros((N*SPF, 2), dtype="<f4")
    for x in tracks:
        digest, wave = bank[x["request"]]
        check(x["sha256"] == digest and x["stop"]-x["sample"] == len(wave), "wrong source")
        pcm[x["sample"]:x["stop"]] += wave
    peak = max(float(pcm.max()), -float(pcm.min()))
    check(np.isfinite(peak) and peak > 0, "empty mix")
    gain = np.float32(.78/peak)
    pcm *= gain
    return pcm, {k: v[1]*gain for k, v in bank.items()}, float(gain)


def decode(root, pins, t):
    _, db, packs = base.render_inputs(root, pins)
    refs = geo.keyed(t["sources"], "identity")
    check({x["identity"] for x in t["actions"]} ==
          {k for k, y in refs.items() if y["family"] == base.ACT}, "unbound action sources")

    def load_one(key):
        image, alpha, _, stats = base.decode_one(packs, db[key])
        check(all(str(v) == refs[key][k] for k, v in stats.items()), "different native planes")
        check(image.shape == (stats["frames"], FRAME) and alpha.shape == (len(image), W*H), "wrong dimensions")
        return key, (image, None if stats["alpha_min"] == 255 else alpha.reshape(-1, H, W))

    with ThreadPoolExecutor(max_workers=4) as pool:
        return dict(pool.map(load_one, refs))


def rgb(x):
    return base.rumor.food.rev.convert(x, "yuv420p", "rgb24", (H, W, 3))


def yuv(x):
    return base.rumor.food.rev.convert(x, "rgb24", "yuv420p", (FRAME,))


def add(dst, src, mask=None):
    """GL_SRC_ALPHA, GL_ONE. Wheel spark has 0.8 opacity; full flash uses opaque alpha."""
    check(dst.shape == src.shape and dst.dtype == src.dtype == np.uint8, "additive layer mismatch")
    if mask is not None:
        check(mask.shape == src.shape[:-1] and mask.dtype == np.uint8, "bad opacity dimensions")
        src = (src.astype(np.uint32)*mask[..., None]*4 + 637)//1275
    return np.minimum(255, dst.astype(np.uint16)+src).astype(np.uint8)


def clock(host, period, count, n):
    return base.action.cz.br.movie_clock(json.loads(host["fields"]), json.loads(host["flags"]), count, period, n)


def actor_clock(host):
    seq = clock(host, 79, 158, FULL)
    check(seq[:15] == [None]*15 and seq[15:94] == list(range(79)) and
          seq[94:] == [79+(i-94) % 79 for i in range(94, FULL)], "actor loop")
    return np.array(seq[15:])


def wheel_clock(host, period, frames):
    check(period in (96, 144), "non-wheel period")
    seq = clock(host, period, period*2, frames)
    check(all(s is not None and s % period == i % period for i, s in enumerate(seq)), "wheel loop")
    return np.array(seq)


def branches(wheel, host, effect, opacity, flash):
    """Compare reset, carry after a 200f parent, and carry after the editorial wheel."""
    period = len(wheel)
    seq = wheel_clock(host, period, 200+PREFIX)
    starts = (0, 200, WHEEL)
    windows = [seq[i:i+PREFIX] for i in starts]
    check(all(x[0] >= period for x in windows[1:]) and len(set(w[0] % period for w in windows)) == 3,
          "phase controls collapsed")
    raw = rgb(wheel[np.concatenate(windows) % period]).reshape(3, PREFIX, H, W, 3).copy()
    raw[0] = add(raw[0], effect[:PREFIX], opacity[:PREFIX])
    for row in raw:
        row[:] = add(row, flash[:PREFIX])
    reset, full, edit = yuv(raw.reshape(3*PREFIX, H, W, 3)).reshape(3, PREFIX, FRAME)
    diff = lambda a, b: int(np.count_nonzero((a != b).any(1)))
    return edit, dict(period=period, reset_frame=0, after_200=200 % period, after_edit=WHEEL % period,
                      reset_sha256=sha(reset), full_carry_sha256=sha(full), edit_sha256=sha(edit),
                      reset_vs_full=diff(reset, full), reset_vs_edit=diff(reset, edit),
                      full_vs_edit=diff(full, edit), measured_device=False)


def pictures(root, pins, t, chapters, layers, hosts):
    bank = decode(root, pins, t)
    used, phases, outcomes = set(), [], {}

    def get(x, transparent=False):
        key = x["identity"]
        used.add(key)
        c, mask = bank[key]
        check((mask is not None) == transparent, "wrong alpha model")
        return (rgb(c), mask) if transparent else c

    actions = geo.keyed(t["actions"], "event")
    guides = geo.keyed(t["guides"], "event")
    reps = {guides[x["event"]]["title"]: x["event"] for x in t["layers"] if x["child"] == "1"}
    flash = {}
    for size in "SL":
        e = reps[size+"_chance"]
        flash[size] = rgb(get(layers[e][7]))
        check(np.array_equal(np.flatnonzero(flash[size].max((1, 2, 3))), np.arange(11, 29)) and
              clock(hosts[e][3], 0, 90, FULL) == [*range(90)]+[None]*(FULL-90), "flash lifetime")
    check(np.array_equal(flash["S"], flash["L"]), "flash alias changed")
    sample = reps["S_chance"]
    effect, opacity = get(layers[sample][0], True)
    check(np.array_equal(np.flatnonzero(opacity.max((1, 2))), np.arange(12)), "wheel spark")
    actor = [get(x, True) for x in layers[sample][5:7]]
    color, alpha = (np.concatenate(z) for z in zip(*actor))
    film = np.empty((N, FRAME), dtype=np.uint8)
    cuts = []
    for ch in chapters:
        e = ch["event"]
        a, b = ch["start_frame"], ch["end_frame_exclusive"]
        if not ch["panel"]:
            action = actions[e]
            check(action["background"] == "NO_UNDERLAY_IN_THIS_EVENT", "unexpected action background")
            pix, mask = get(action, True)
            # No invented game background. Keep the matte after the authored frames for sound tails.
            matte = np.full((b-a, H, W, 3), 48, dtype=np.uint8)
            matte[:len(pix)] = geo.duo.source_over(matte[:len(pix)], pix, mask)
            film[a:b] = yuv(matte)
        else:
            w, panel, transition = ch["wheel"], ch["panel"], ch["transition"]
            check(clock(hosts[e][0], 60, 300, 300) == list(range(300)), "entry clock")
            film[a:a+300] = np.concatenate([get(x) for x in layers[e]])
            spark, wheel, second = layers[w]
            check(wheel["identity"] == second["identity"] and spark["identity"] == layers[sample][0]["identity"],
                  "wheel identity")
            lp = get(wheel)
            frames = wheel_clock(hosts[w][0], len(lp), WHEEL)
            dest = film[a+300:transition]
            dest[:] = lp[frames % len(lp)]
            dest[:12] = yuv(add(rgb(dest[:12]), effect[:12], opacity[:12]))
            # No raw phase is lost behind the spark: the second authored interval covers its first 12 frames.
            check(set(frames[12:] % len(lp)) == set(range(len(lp))), "wheel cropped")
            prefix, proof = branches(lp, hosts[w][0], effect, opacity, flash[panel[0]])
            film[transition:transition+PREFIX] = prefix
            phases.append(dict(panel=panel, wheel=w, start=transition, entry_sha256=sha(film[a:a+300]),
                               wheel_sha256=sha(dest), **proof))
            if ch["result"]:
                result = ch["result"]
                _, title, qb, _ = hosts[result]
                check(clock(title, 120, 240, FULL) == [None]*15+list(range(240)), "title clock")
                source = layers[result]
                check([x["identity"] for x in source[5:7]] == [x["identity"] for x in layers[sample][5:7]] and
                      source[7]["identity"] == layers[reps[panel[0]+"_chance"]][7]["identity"], "overlay drift")
                body = rgb(np.concatenate([get(x) for x in source[3:5]]))
                pos = actor_clock(qb)
                out = geo.duo.source_over(body, color[pos], alpha[pos])
                out[:75] = add(out[:75], flash[panel[0]][15:90])
                film[transition+PREFIX:b] = yuv(out)
                outcomes[ch["title_key"]] = sha(film[transition+PREFIX:b])
        cuts.append(dict(ch, picture_sha256=sha(film[a:b])))
    check(len(used) == len(bank) == 171 and len({x["picture_sha256"] for x in cuts}) == 50 and
          len(set(outcomes.values())) == 14, "uncovered source, duplicate chapter or duplicate result")
    for key in ("entry_sha256", "wheel_sha256", "reset_sha256", "full_carry_sha256", "edit_sha256"):
        check(len({x[key] for x in phases}) == len(phases) == 44, "panel identity loss: "+key)
    return film, phases, cuts, outcomes


def route_index(t, cuts, phases, outcomes):
    prefixes = geo.keyed(phases, "panel")
    bodies = geo.keyed([x for x in cuts if x["result"]], "title_key")
    pairs = {}
    for row in t["routes"]:
        p, title, c = row["panel"], row["title"], row["result"]
        x, y = prefixes[p], bodies[title]
        check(x["wheel"] == row["wheel"] and y["panel"][0] == p[0], "crossed result")
        key = sha(bytes.fromhex(x["edit_sha256"]+outcomes[title]))
        check(pairs.setdefault(c, key) == key, "ambiguous presentation")
    check(len(pairs) == len(set(pairs.values())) == 98, "coalesced distinct pair")
    return [dict(row, prefix_start=prefixes[row["panel"]]["start"], body_start=bodies[row["title"]]["transition"]+PREFIX,
                 representative=bodies[row["title"]]["result"], pair_key=pairs[row["result"]],
                 contiguous=row["result"] == bodies[row["title"]]["result"],
                 variant_state="SECONDARY_UNRESOLVED" if row["deferred"] else "PRIMARY_ONLY")
            for row in t["routes"]]


def build(root):
    pins = {}
    t = inputs(root, pins)
    layers, hosts = validate_pairs(t)
    panels, selected, _ = partition(t["routes"])
    chapters, tracks = timing(t, panels, selected)
    pages, cues = subtitles(tracks, chapters)
    pcm, bank, gain = mix(t, pins, tracks)
    binary, _ = geo.native(root, pins)
    refs = story.audit.story.templates(root, pins, binary=binary)
    screen = story.audit.story.screen(pcm, refs)
    film, phases, cuts, outcomes = pictures(root, pins, t, chapters, layers, hosts)
    routes = route_index(t, cuts, phases, outcomes)
    summary = dict(status="EDITORIAL_COMPONENT_REVIEW_ONLY", human_approved=False, upload=False,
                   device_verified=False, source_media_modified=False, music=False, sample_rate=48000, fps=30,
                   width=W, height=H, frames=N, pcm_sha256=sha(pcm), gain=gain, film_sha256=sha(film),
                   selector_rows=len(routes), unique_combinations=98, distinct_panels=len(phases),
                   distinct_bodies=outcomes, direct_pairs=14, factored_pairs=84,
                   deferred=[x["event"] for x in t["deferred"]], chapters=len(cuts), signals=len(tracks),
                   source_recordings=len(bank), screened=screen, calls=len(pages), music_triggers_excluded=38,
                   edit_assumptions=["neutral matte behind six foreground actions, no game background assumed",
                                     "300f entries and 255f result clocks include complete media beyond 200f",
                                     "carry after 169f wheel; other phases and optional draw order unresolved",
                                     "30 flash cuts do not start another result sound; 14 full results carry all sounds",
                                     "primary titles only: no inference from LockFrame, buttons or counters",
                                     "retain full recording tails; no claim that the game plays through the edit",
                                     "JA call labels and translated ZH interjections are not approved subtitles"])
    out = base.policy.outputs(summary, pins, CHAPTERS=cuts, ROUTES=routes, PHASES=phases, CUES=pages,
                              MIX=tracks, DEFERRED=t["deferred"])
    return out, film, pcm, bank, refs, cues, tracks, cuts


def run(root, mode):
    out = build(root)[0]
    target = root/OUT
    if mode == "save" and not target.exists():
        with TemporaryDirectory(dir=root, prefix="guide_edit_") as tmp:
            stage = Path(tmp)/OUT
            stage.mkdir()
            history.save(stage, out)
            stage.rename(target)
    if mode != "preflight":
        check(target.resolve(strict=True) == target and set(target.iterdir()) == {target/k for k in out} and
              all(not (target/k).is_symlink() and (target/k).read_bytes() == v for k, v in out.items()),
              "edit differs")
    print(sha(out["SHA256SUMS.txt"]), json.loads(out["SUMMARY.json"])["film_sha256"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("preflight", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
