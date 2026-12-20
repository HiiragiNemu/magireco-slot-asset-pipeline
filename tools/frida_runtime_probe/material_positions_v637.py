"""Identify the different roles of LP files by host, not by suffix alone."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import material_sound_v635 as sound

w, v, check = sound.w, sound.v, sound.check
PINS = {i:sound.PINS[i] for i in (320,633,634)}
OUT = "slot_material_positions_v637_20261220"
STANDALONE = "LEFT_FIRST"
FOLLOW = "AFTER_INTRO"
TAG = ("event","host","cut","cut_offset","address")


def binding(source, entries):
    result = {}
    for x in entries:
        key = tuple(x[k] for k in TAG)
        check(key not in result and x["host"] in source["hosts"].split("|")
              and x["source"]==x["authored"]==source["name"] and x["identity"]==source["identity"]
              and x["family"]=="ac0902" and x["role"]=="primary" and x["scene"]==x["cut"]==x["event"]
              and x["status"]=="STRUCTURAL_KEY" and x["cut_offset"]==x["blend"]=="0"
              and x["width"]+"x"+x["height"]==source["size"] and x["opacity"]=="1.0"
              and x["source_frames"]==x["layout_frames"]==source["frames"]
              and int(x["end"])-int(x["first"])==int(source["frames"])
              and 0<=int(x["first"])<int(x["end"])<=int(x["cut_frames"]), "unbound placement")
        result[key] = x
    return result


def decide(start,loop):
    if start is None:
        check(loop["first"]=="0" and loop["element"]=="0x70000000"
              and loop["host"].startswith("ac0902_serifu_3on_L_"),"missing introduction")
        return STANDALONE
    check(all(start[k]==loop[k] for k in TAG+("cut_frames",)) and start["element"]=="0x70000000"
          and start["first"]=="0" and start["end"]==loop["first"] and loop["element"]=="0x70000001",
          "incorrect succession")
    return FOLLOW


def reason(n_before, n_left, named):
    check(0<=n_left and 0<=n_before and (named or n_before+n_left==0),"missing name")
    if n_left:
        return "ALSO_FIRST" if n_before else "FIRST_ONLY"
    if n_before:
        return "FOLLOW_ONLY_IN_TABLE"
    return "NAMED_NOT_TIMED" if named else "UNPLACED"


def file_check(pair):
    x, y = pair
    check(x["size"]==y["dims"] and x["frames"]==y["frames"] and x["identity"]==y["canonical"]
          and x["source_sha256"]==y["source_sha256"] and x["sequence"]==y["frame_sequence"]
          and x["audio"]==y["audio"]=="ABSENT" and x["story_credit"]=="False"
          and x["name"]==y["name"] and x["path"]==y["path"] and not y["restriction"]
          and y["owner"] in ("ac0902","ac0909") and x["callers"] in ("","ac0902"), "source binding")
    path = Path(x["path"])
    check(not path.is_symlink() and path.resolve()==path and path.stem==x["name"],"unexpected path")
    v.check(path,x["source_sha256"])


def audit(root):
    src = sound.desk.base.captions.Sources(root,PINS)
    items = w.m.index(src.rows(634,w.LEDGER),"name")
    others = w.m.index(src.rows(633,"OTHER"),"identity")
    extra = src.rows(634,w.VARIANTS)
    loops = [x for x in extra if x["name"].lower().endswith("_lp")]
    intros = [items[x["name"][:-3]] for x in loops]
    rows = loops+intros
    ids = w.m.index(rows,"identity")
    check(len(extra)==320 and len(loops)==309 and len({x["source_sha256"] for x in rows})==618
          and all(x==items[x["name"]] and x["identity"] in ids for x in extra), "variant coverage")
    check({x["identity"] for x in src.rows(634,w.TABLE) if x["group"] in ("M156","M157","M158")}
          =={x["identity"] for x in intros if x["reference"]},"prior cuts")
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(file_check,[(x,others[x["identity"]]) for x in rows]))
    calls = defaultdict(list)
    for x in src.rows(320,"LAYERS"):
        if x["identity"] in ids:
            calls[x["identity"]].append(x)
    pairs, placed = [], []
    for intro,loop in zip(intros,loops,strict=True):
        check(intro["size"]==loop["size"] and intro["callers"]==loop["callers"]
              and intro["disposition"] in ("SHOWN","WIDE_ORIGINAL")
              and set(intro["hosts"].split("|"))<=set(loop["hosts"].split("|")), "placement mismatch")
        start = binding(intro,calls[intro["identity"]])
        ends = binding(loop,calls[loop["identity"]])
        check(start.keys()<=ends.keys(),"orphan entry")
        types = Counter()
        for key,z in ends.items():
            first = start.get(key)
            mode = decide(first,z)
            types[mode]+=1
            placed.append(dict(event=z["event"],host=z["host"],cut_address=z["address"],
                          source_entry=first["identity"] if first else "",source_lp=z["identity"],
                          kind=mode,first=z["first"],end=z["end"],cut_frames=z["cut_frames"],
                          element=z["element"],span_only=True,play_count_proven=False))
        left,follow = types[STANDALONE],types[FOLLOW]
        kind = reason(follow,left,bool(loop["hosts"]))
        pairs.append(dict(group=intro["reference"] or "WIDE", name=intro["name"], dims=loop["size"],
                          base=intro["identity"], loop=loop["identity"], first_frames=intro["frames"],
                          loop_frames=loop["frames"], independent_left=left, following=follow,
                          state=kind, intro_path=intro["path"], intro_sha256=intro["source_sha256"],
                          loop_path=loop["path"], loop_sha256=loop["source_sha256"],
                          auto_merge=False, event_proven=False, separate_product=False))
    left = [x for x in placed if x["kind"]==STANDALONE]
    stats = dict(version=637,pins=PINS,files=len(ids),pairs=len(pairs),prior=Counter(x["group"] for x in pairs),
                 states=Counter(x["state"] for x in pairs),left_events=len({x["event"] for x in left}),
                 as_first=Counter(x["group"] for x in pairs if x["independent_left"]),
                 layer_rows=sum(map(len,calls.values())),positions=Counter(x["kind"] for x in placed),
                 total_lp_frames=sum(int(x["loop_frames"]) for x in pairs),media_added=0,uploaded=False,
                 scope="v320 layer placements only, not a session timeline or a loop count. Non-use not inferred.")
    check(stats["states"]=={"ALSO_FIRST":88,"FOLLOW_ONLY_IN_TABLE":61,"NAMED_NOT_TIMED":157,"UNPLACED":3}
          and stats["positions"]=={STANDALONE:684,FOLLOW:1798} and stats["left_events"]==684
          and stats["layer_rows"]==4280 and stats["as_first"]=={"WIDE":5,"M156":83},"changed evidence")
    return stats,{"PAIRS":pairs,"POSITIONS":placed}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--mode",choices=("plan","build","verify"),default="plan")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    if args.mode=="build":
        check(not (root/OUT).exists(),root/OUT)
    stats,tables = audit(root)
    w.z.publish(root,OUT,args.mode,stats,tables)


if __name__=="__main__":
    main()
