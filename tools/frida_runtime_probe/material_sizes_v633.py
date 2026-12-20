"""Conserve every supplied MP4 record, then check other canvases for new silent layers.

The picture key describes an already-rendered MP4, not a transparency plane,
event, route, or complete audio performance. Never promote an alias to approval.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import slot_material_context_v632 as prev
from . import numbered_story_policy as tv

h, m, base, v, check = prev.prior, prev.m, prev.base, prev.v, prev.check
PINS = {i: prev.PINS[i] for i in (308, 631)}
OUT = "slot_material_sizes_v633_20261220"
CAT = "BAE8822BA3B4E9D3B7214FAF1C21E2403CB9FAE32F3644B26FC3DB251084C37E"
EDGE = "A386AB23E1CED4768AC173DF54CF012C1BA6139929E475ACC2479B6F836BD26A"
SUFFIXED = {4188, 4191, 4201, 7334}


def dims(x):
    return x["width"]+"x"+x["height"]


def key(x):
    return x["dims"].partition("/")[0], int(x["frames"]), x["frame_sequence"]


def origins(src):
    meta = src.doc(308, "SUMMARY")
    p = Path(meta["catalog"])
    check(p == src.root/"native416_static_source_universe_v219r5_20260824"/"ALL_COMPILED_CRI_MEDIA_PROBES.csv", p)
    all_rows = base.captions.read_csv(v.check(p, CAT))
    named = m.index(all_rows, "official_name")
    check(len(named) == 7801 and len({dims(x) for x in all_rows}) == 74, "catalogue shape")
    edges = base.captions.read_csv(v.check(p.with_name("EXACT_Z2D_DGM_EDGES.csv"), EDGE))
    removed = meta["removed_edge"]
    check(len(edges) == 11047 and edges.count(removed) == 1 and
          removed["compiled_table_present"] == "False", "legacy false reference")
    hits = defaultdict(list)
    for x in edges:
        if x == removed:
            continue
        name = x["dgm_name"]
        if x["compiled_table_present"] == "False":
            check(name not in named and not x["media_open_status"], "missing binding drift")
            continue
        y = named[name]
        check(x["media_open_status"] == y["media_open_status"] == "PASS" and
              all(y[k] == x[k] for k in ("width","height","frame_rate","frame_count")), name)
        hits[name].append(x["z2d_name"])
    check(sum(map(len,hits.values())) == 10052 and len(hits) == 7323, "references")
    return all_rows, hits


def restriction(owner, hosts, held):
    members = {owner} | {t.split("_")[0] for t in hosts}
    if members & h.s.prior.desk.ledger.QUARANTINE:
        return "QUARANTINE"
    if members & (tv.TV_ONLY | tv.HELD):
        return "TV_OR_STORY"
    if members & (set(held) | h.s.prior.desk.ledger.BANNED | h.s.prior.desk.ledger.DEFER):
        return "HOLD"
    return ""


def reference(root, i, x, names, prior, hosts, held):
    name, owner, pack = x["official_name"], x["group"], x["package"]
    suffix = "_idx"+str(i) if i in SUFFIXED else ""
    path = Path(x["durable_media_path"])
    check(name.split("_")[0] == owner and pack == ("main" if i < 5202 else "patch")
          and int(x["global_index"]) == i and int(x["package_index"]) == (i if i < 5202 else i-5202)
          and x["source_exists"] == "yes" and x["media_open_status"] == "PASS"
          and x["frame_rate"] == "30/1" and x["codec_name"] == "h264"
          and abs(float(x["duration_seconds"])*30-int(x["frame_count"])) < 0.021
          and int(x["frame_count"]) > 0 and path == root/pack/owner/(name+suffix+".mp4")
          and path.is_file() and not path.is_symlink() and path.resolve() == path, name)
    item = prior.get(name)
    identity = pack+":"+x["package_index"]
    n = int(x["frame_count"])
    size = dims(x)
    digest, picture, audio, label, old_id, scope = "", "", "", "", "", ""
    blocked = restriction(owner, hosts, held)
    if item:
        check(item["dims"] == size+"/yuv420p" and int(item["frames"]) == n, "old size")
        digest, picture, old_id = item["source_sha256"], item["frame_sequence"], item["id"]
        label = "OLD_REFERENCE" if item["batch"] == "old13" else "ON_SHELF"
        check(label != "ON_SHELF" or not blocked, ("blocked prior",name,blocked))
        scope = "PRIOR_RECEIPT"
    if size == "416x232":
        y = names[name]
        check((identity, str(path), str(n)) == (y["identity"], y["path"], y["frames"])
              and (not digest or digest == y["mp4_sha256"]), name)
        digest, audio = y["mp4_sha256"], y["embedded"]
        scope = "V631_BOUND"
        label = label or "NATIVE416_SEPARATE"
    elif blocked:
        label = label or "BLOCKED_ONLY"
    elif size == "512x288":
        label = label or "LOW_PRIORITY_512"
    if not label:
        scope = "CHECK_OTHER"
    return dict(identity=identity, index=i, name=name, owner=owner, path=str(path), dims=size, frames=n,
                serifu=x["is_serifu_resource"], hosts="|".join(hosts), named_hits=len(hosts),
                restriction=blocked, hash_binding=scope or "INDEX_PATH_ONLY", source_sha256=digest,
                frame_sequence=picture, audio=audio, prior=old_id, status=label, canonical="",
                prior_alias="", exact_file=False, event_credit=False, approved=False)


def measure(pair):
    digest, x = pair
    path = Path(x["path"])
    size = tuple(map(int,x["dims"].split("x")))
    try:
        detail = v.probe(path, x["frames"], digest, size, None)
    except ValueError as exc:
        # Never turn decoder or clock errors into silence. Evidence for each
        # exception is retained for follow-up, not used to auto-render.
        failure = str(exc)
        if failure.startswith("Embedded audio is not confirmed silent:"):
            audio = "PRESENT_OR_EMPTY"
        else:
            audio = "UNVERIFIED"
        return dict(audio=audio, frame_sequence="", payload_sequence="", extra="", pictures="",
                    first_frame="", last_frame="", failure=failure[:600])
    return dict(audio=detail["source_audio"].upper(),frame_sequence=detail["frame_sequence"],
                payload_sequence=detail["payload_sequence"],extra=detail["extra"],
                pictures=len(set(detail["images"])), first_frame=detail["images"][0].hex(),
                last_frame=detail["images"][-1].hex(),failure="")


def assign(x, seen):
    check(not x["restriction"] and not x["prior"] and x["hash_binding"] == "MEASURED", "scope")
    if not x["frame_sequence"]:
        x["status"] = "CHECK_AUDIO" if x["audio"] == "PRESENT_OR_EMPTY" else "CHECK_ENCODING"
        return
    check(x["audio"] in ("ABSENT", "ZERO"), "not silent")
    canonical = seen.setdefault(key(x), x)
    x["canonical"] = canonical["identity"]
    if canonical is not x:
        x["status"] = "MATCH_PRIOR_PICTURE" if canonical["prior"] else "MATCH_OTHER_PICTURE"
        x["prior_alias"] = canonical["prior"]
        x["exact_file"] = canonical["source_sha256"] == x["source_sha256"]
    elif not x["named_hits"]:
        x["status"] = "NO_DIRECT_EDGE"
    elif x["serifu"] == "yes":
        x["status"] = "CHECK_PORTRAIT_OR_FRAME"
    else:
        x["status"] = "CHECK_CONTEXT"


def audit(root):
    src = base.captions.Sources(root, PINS)
    old = m.index(src.rows(631,base.CUTS),"name")
    names = m.index(src.rows(631,base.SOURCES),"name")
    held = m.index(src.rows(631,base.HOLDS),"family")
    check(len(old) == 2102 and len(names) == 3040 and len(held) == 16, "prior sizes")
    records, edges = origins(src)
    media = root.parent/"magireco_bili_fulltest_20260603/cri_official_video_map/official_named_videos"
    data = [reference(media,i,x,names,old,edges.get(x["official_name"],[]),held) for i,x in enumerate(records)]
    check(len(m.index(data,"identity")) == len(m.index(data,"path")) == 7801
          and sum(bool(x["prior"]) for x in data) == len(old), "scope")
    checked = [x for x in data if x["hash_binding"] in ("PRIOR_RECEIPT","CHECK_OTHER")]
    selected = [x for x in checked if not x["prior"]]
    known = {key(x): x for x in data if x["prior"]}
    check(len(known) == len(old), "prior picture repeated")
    print("records",len(data),"recheck",len(checked),"other",len(selected),flush=True)
    by_hash = {}
    with ThreadPoolExecutor(max_workers=5) as pool:
        for x, digest in zip(checked,pool.map(v.sha, (Path(x["path"]) for x in checked)),strict=True):
            if x["prior"]:
                check(digest == x["source_sha256"], x["name"])
                x["hash_binding"] = "PRIOR_REHASHED"
            else:
                x.update(source_sha256=digest,hash_binding="MEASURED")
                y = by_hash.setdefault(digest,x)
                check((x["dims"],x["frames"]) == (y["dims"],y["frames"]),x["name"])
    print("distinct inputs",len(by_hash),flush=True)
    with ThreadPoolExecutor(max_workers=5) as pool:
        details = dict(zip(by_hash, pool.map(measure,by_hash.items()),strict=True))
    for x in sorted(selected,key=lambda x:(not x["named_hits"],x["index"])):
        x.update(details[x["source_sha256"]])
        assign(x,known)
    codes = Counter(x["status"] for x in data)
    check(sum(codes.values()) == 7801 and codes["ON_SHELF"] == 1973 and codes["OLD_REFERENCE"] == 129
          and all(x["status"] and not x["event_credit"] and not x["approved"] for x in data), "incomplete")
    groups = defaultdict(list)
    for x in data:
        groups[x["owner"],x["dims"]].append(x)
    fields = sorted(codes)
    summary = [dict(owner=f,dims=d,total=len(g),**{k:sum(x["status"]==k for x in g) for k in fields})
               for (f,d),g in sorted(groups.items())]
    stats = dict(version=633, sources=PINS,catalog_sha256=CAT,edges_sha256=EDGE,
                 sources_total=len(data),raw_groups=len({x["owner"] for x in data}),canvases=len({x["dims"] for x in data}),
                 named_refs=sum(x["named_hits"] for x in data), no_direct_edge=sum(not x["named_hits"] for x in data),
                 rehashed=len(checked),measured=len(selected),distinct_measured=len(by_hash),states=codes,
                 by_audio=Counter(x["audio"] for x in selected),restrictions=Counter(x["restriction"] for x in data),
                 matches=Counter(x["prior_alias"] for x in selected if x["prior_alias"]),
                 measured_frames=sum(x["frames"] for x in selected if x["frame_sequence"]),
                 new_media=0, human_approval=False, uploaded=False,
                 scope="local catalog identities, not event counts. prior and 416 receipts remain separate. "
                       "YUV full-sequence equality only; no event, alpha, mix, usage or source ownership inference.")
    index = [{k:x[k] for k in data[0]} for x in data]
    return stats, {"INDEX":index, "SIZES":summary, "OTHER":selected}


def publish(root, out, mode, stats, tables):
    text = json.dumps(stats,ensure_ascii=False,indent=2)+"\n"
    print(text, flush=True)
    if mode == "plan":
        return

    def verify(path):
        sums = v.read_manifest(path/"SHA256SUMS.txt")
        check(set(sums) == {name+".csv" for name in tables}|{"SUMMARY.json"} and
              {p.name for p in path.iterdir()} == set(sums)|{"SHA256SUMS.txt"}, "scope")
        for name,value in sums.items():
            v.check(path/name,value)
        for name,rows in tables.items():
            check(base.captions.read_csv(path/(name+".csv")) == [{k:str(val) for k,val in x.items()} for x in rows],name)
        check((path/"SUMMARY.json").read_text("utf-8")==text,"summary")

    target = root/out
    if mode=="build":
        with TemporaryDirectory(prefix=".evidence-",dir=root) as tmp:
            stage=Path(tmp)/"evidence"
            stage.mkdir()
            for name,rows in tables.items():
                v.save_rows(stage/(name+".csv"),rows)
            (stage/"SUMMARY.json").write_text(text,encoding="utf-8")
            files=sorted(stage.iterdir())
            with (stage/"SHA256SUMS.txt").open("x",encoding="utf-8") as f:
                f.writelines(f"{v.sha(p)}  {p.name}\n" for p in files)
            verify(stage)
            check(not target.exists(),target)
            stage.rename(target)
    verify(target)
    print(mode,"PASS",v.sha(target/"SHA256SUMS.txt"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--mode",choices=("plan","build","verify"),default="plan")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    if args.mode=="build":
        check(not (root/OUT).exists(),root/OUT)
    stats,tables = audit(root)
    publish(root,OUT,args.mode,stats,tables)


if __name__=="__main__":
    main()
