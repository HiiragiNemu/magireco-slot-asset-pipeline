"""Index the undecided 416 sources by exact decoded sequence and independent audio context.

Read-only QA. Do not silently drop layers, choose a mix, cut a scene or render a collection.
"""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import uuid

from . import material_shared_v621 as current
from . import material_supplement_v613 as v
from . import slot_caption_review_v618 as captions
from . import slot_evidence_ledger_v620 as ledger

check = v.require
OUT = "material_coverage_v623_20261220"
PINS = {621:(current.OUT.as_posix(),"B53FB4B46119A4A64A2A33825811D318226A895CC5CB5AEE6DCFC9CF8688F4C4")}


def inspect(row):
    q = v.inspect(dict(row, frames=int(row["frames"])))
    check(q["source_audio"].upper()==row["embedded"] and row["embedded"] in ("ABSENT","ZERO"),row["identity"])
    return dict(sequence=q["frame_sequence"],packets=q["payload_sequence"],
                distinct_frames=len(set(q["images"])),first=q["images"][0].hex(),last=q["images"][-1].hex())


def context(row, events):
    sites = row["events"].split("|")
    check(all(ev in events and row["identity"] in events[ev]["sources"].split("|") for ev in sites),
          "incorrect context")
    counts = {k:sum(int(events[ev][k]) > 0 for ev in sites) for k in ("voice","se","bgm_excluded")}
    # local counts are not a statement about global sound or standalone suitability
    decision = ("HAS_VOICE_CONTEXT" if counts["voice"] else "HAS_SE_CONTEXT" if counts["se"]
                else "NO_LOCAL_VOICE_OR_SE")
    return dict(sites=len(sites), context=decision, **counts,
                plan_sites=sum(events[ev]["condition"]=="PLANNED" for ev in sites),
                conditions="|".join(sorted({events[ev]["condition"] for ev in sites})))


def identify(rows, prior):
    current_seq = {}
    groups = defaultdict(list)
    for x in rows:
        key = (x["frames"],x["sequence"])
        first = current_seq.setdefault(key,x)
        groups[key].append(x)
        x.update(first_id=first["identity"], other_source=first is not x,
                 same_alpha_as_first=first["alpha_sha256"]==x["alpha_sha256"],
                 prior_catalogue=prior.get(key,""), render_allowed=False, automatic_merge=False)
    return groups


def audit(root):
    src = captions.Sources(root,PINS)
    rows = src.rows(621,"记录/原生416来源")
    cuts = src.rows(621,"记录/全部素材段含第一辑")
    prior = {(x["frames"],x["frame_sequence"]): x["id"] for x in cuts if x["dims"]=="416x232/yuv420p"}
    events = current.m.index(src.rows(621,"记录/事件条件2966项"),"event")
    selected = [x for x in rows if x["material_state"]=="CHECK_MATERIAL_VS_SCENE"]
    by_hash = {x["mp4_sha256"]:x for x in selected}
    check(len(selected)==836 and len(by_hash)==832 and len(prior)==922, "scope")
    check({x["owner"] for x in selected}.isdisjoint(ledger.BANNED) and
          all(x["events"] and not x["catalogue_id"] and x["embedded"] in ("ZERO","ABSENT") for x in selected),
          "check upstream decision")
    with ThreadPoolExecutor(max_workers=5) as pool:
        scans = dict(zip(by_hash, pool.map(inspect,by_hash.values()), strict=True))
    data = []
    for row in selected:
        h = row["mp4_sha256"]
        if row is not by_hash[h]:
            v.check(Path(row["path"]),h)
        data.append(dict(**row, **scans[h], **context(row,events)))
    groups = identify(data, prior)
    contexts = Counter(x["context"] for x in data)
    collision = [x for x in data if x["other_source"] or x["prior_catalogue"]]
    summary = dict(source=PINS, version=623, identities=len(data), input_files=len(scans), families=len({x["owner"] for x in data}),
                   all_frames=sum(int(x["frames"]) for x in data), decoded_frames=sum(int(x["frames"]) for x in by_hash.values()),
                   unique_sequences=len(groups), shared_by_ids=sum(len(g)>1 for g in groups.values()),
                   current_or_reference_hits=sum(bool(x["prior_catalogue"]) for x in data),
                   differing_alpha=sum(not x["same_alpha_as_first"] for x in data),
                   distinct_mp4_same_picture=sum(len({x["mp4_sha256"] for x in g})>1 for g in groups.values()),
                   contexts=contexts, human_approval=False, render=False, claim_whole_event=False,
                   scope="exact 416x232 YUV420p full sequences only; names and alpha stay separate;"
                         " local voice/SE markers may omit inherited or parent sound")
    check(contexts=={"HAS_VOICE_CONTEXT":640,"HAS_SE_CONTEXT":186,"NO_LOCAL_VOICE_OR_SE":10},contexts)
    families = []
    for f in sorted({x["owner"] for x in data}):
        scoped = [x for x in data if x["owner"]==f]
        families.append(dict(family=f,sources=len(scoped),distinct=len({x["sequence"] for x in scoped}),
                             named_rows_with_voice=sum(bool(x["voice"]) for x in scoped),
                             se_without_voice=sum(x["context"]=="HAS_SE_CONTEXT" for x in scoped),
                             no_local_audio=sum(x["context"]=="NO_LOCAL_VOICE_OR_SE" for x in scoped),
                             event_plans=sum(bool(x["plan_sites"]) for x in scoped),render_allowed=False))
    return summary, {"CHECKS":data,"GROUPS":families,"PICTURE_REFERENCES":collision,
                     "CHECK_PARENT_FIRST":[x for x in data if x["context"]=="NO_LOCAL_VOICE_OR_SE"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    target = root/OUT
    if args.write:
        check(not target.exists(),target)
    summary,tables = audit(root)
    docs = {"SUMMARY.json":json.dumps(summary,ensure_ascii=False,indent=2)+"\n"}
    print(docs["SUMMARY.json"],flush=True)
    if args.write:
        stage = target.with_name(".v623-"+uuid.uuid4().hex)
        stage.mkdir()
        (stage/"SUMMARY.json").write_text(docs["SUMMARY.json"],encoding="utf-8")
        for name,rows in tables.items():
            v.save_rows(stage/(name+".csv"),rows)
        lines = [f"{v.sha(p)}  {p.name}\n" for p in sorted(stage.iterdir())]
        (stage/"SHA256SUMS.txt").write_text("".join(lines),encoding="utf-8")
        ledger.verify(stage,tables,docs)
        check(not target.exists(),target)
        stage.rename(target)
    ledger.verify(target,tables,docs)
    print("verified",v.sha(target/"SHA256SUMS.txt"),target)


if __name__=="__main__":
    main()
