"""Reconcile each voice with its own delivered caption pages, including sub-10ms remainders."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import uuid

import numpy as np

from . import audit_native416_vorbis_origin as ogg
from . import material_supplement_v613 as v
from . import slot_evidence_ledger_v620 as ledger
from . import slot_caption_review_v618 as c

check = v.require
OUT = "slot_caption_tail_v622_20261220"
PINS = {545:c.PINS[545], 618:ledger.PINS[618]}
PINS[547] = ("native416_review_page_bindings_v547_20261216", "DBE882D0FC1713CA2D39E884A1A960902F8342DC70E211209821930E8D2F3353")
PINS[548] = ("native416_review_audio_residuals_v548_20261216", "8C1E06B67AD94E0BE4084858D351FBCBF3A18E0D739E92887D8658C3609B5EE4")


def complement(start, samples, windows):
    stop = start + samples
    check(start >= 0 and samples > 0 and windows, "missing voice or page")
    prev = None
    cursor = start
    for i, (a, b) in enumerate(windows):
        check((prev is None or prev <= a) and a < b and min(b,stop) > max(a,start), "voice/page overlap")
        if cursor < a:
            yield ("GAP" if i else "LEAD"), cursor, a
        cursor = min(stop,b)
        prev = b
    if cursor < stop:
        yield "TAIL", cursor, stop


def strength(samples):
    check(samples.ndim == 2 and samples.shape[1] == 2 and len(samples) and
          np.isfinite(samples).all(), "bad samples")
    n, tail = divmod(len(samples),480)
    wave = samples.astype("f8")
    grid = (wave[:n*480].reshape((n,960))**2).mean(axis=1)
    peak = float(np.max(np.abs(wave)))
    db = lambda x: round(10*np.log10(x),3) if x else None
    return dict(blocks=n, active=int(np.sum(grid>=10**-4.8)), strong=int(np.sum(grid>=10**-3.6)),
                remainder=tail, remainder_db=db(np.mean(wave[-tail:]**2)) if tail else None,
                peak_db=db(peak*peak), rms_db=db(np.mean(wave**2)))


def links(src, k):
    if k in (4,22):
        for x in src.rows(545,"VOICES"):
            if int(x["group"]) == k:
                yield (x["event"],x["request"],"v545:"+x["page"],int(x["sample"]),int(x["audio_samples"]),
                       x["sound_sha256"],[int(x["page"])])
        return
    stems = src.rows(547,"STEMS")
    for x in src.rows(547,"VOICES"):
        if int(x["group"]) != k:
            continue
        key = dict(group=k,ordinal=x["ordinal"])
        stem = c.one(stems,**key)
        fit = c.one(src.rows(548,"FIT"),**key)
        check(stem["bus"]=="VOICE" and all(x[t] == stem[t] == fit[t]
              for t in ("event","request","sha256","sample")) and x["samples"] == stem["samples"]
              and int(fit["stop"]) == int(x["sample"])+int(x["samples"]), "stem drift")
        pages = [p for p in src.rows(547,"PAGES") if all(p[t]==x[t] for t in ("group","ordinal"))]
        check(all(p["event"]==x["event"] and p["request"]==x["request"] and int(p["part"])==i
                  for i,p in enumerate(pages,1)) and len(pages)==int(fit["pages"]), "page link drift")
        yield (x["event"],x["request"],"v547:"+x["ordinal"],int(x["sample"]),int(x["samples"]),
               x["sha256"],[int(p["page"]) for p in pages])


def audit(root):
    src = c.Sources(root,PINS)
    files = {h:Path(p) for n in (545,548) for p,h in src.doc(n,"INPUTS").items() if p.endswith(".ogg")}
    pairs = src.rows(618,"记录/双语逐页对照")
    changes = src.rows(618,"记录/日字改动")
    voices, gaps, pool = [], [], {}
    for item in src.doc(618,"记录/MANIFEST")["programmes"]:
        k, seq = item["key"],item["seq"]
        check(item["family"]==c.SCOPE[k][0], seq)
        for lang in c.EDITIONS:
            path = src.path(618,item["files"][lang])
            check(c.film.audio_hash(path)==item["aac_sha256"],"different audio track")
        rows = [x for x in pairs if x["序号"]==seq]
        check(len(rows)==c.SCOPE[k][1] and all(x["系列"]==item["family"] and int(x["页"])==i
              and x["日字SHA256"]==item["sha256"]["ja"] and x["中文SHA256"]==item["sha256"]["zh"]
              for i,x in enumerate(rows,1)),seq)
        windows = {int(x["页"]):(int(x["起帧"])*1600,int(x["止帧不含"])*1600) for x in rows}
        prior = dict(windows)
        for x in changes:
            if x["序号"]==seq:
                prior[int(x["页"])] = (int(x["原起帧"])*1600,int(x["原止帧不含"])*1600)
        seen = []
        for event,req,role,start,n,h,refs in links(src,k):
            seen.extend(refs)
            if h not in pool:
                pool[h] = ogg.exact(files[h],h,n)
            pcm = pool[h]
            check(len(pcm)==n and start+n <= item["native"]["frames"]*1600,req)
            rec = dict(sequence=seq,family=item["family"],event=event,request=req,binding=role,
                       pages="|".join(map(str,refs)),first_sample=start,end_sample=start+n,ogg_sha256=h,
                       pcm_sha256=hashlib.sha256(pcm.tobytes()).hexdigest().upper(),aac_sha256=item["aac_sha256"])
            counts = Counter()
            for version, tracks in (("before",prior),("current",windows)):
                for kind,a,b in complement(start,n,[tracks[i] for i in refs]):
                    metrics = strength(pcm[a-start:b-start])
                    counts[version+"_gap"] += b-a
                    counts[version+"_strong"] += metrics["strong"]
                    counts[version+"_active"] += metrics["active"]
                    gaps.append(dict(**rec,version=version,zone=kind,first=a,end_exclusive=b,
                                     duration_ms=round((b-a)/48,3),**metrics))
            voices.append(dict(**rec,**{z:counts[z] for z in ("before_gap","current_gap","before_active",
                               "current_active","before_strong","current_strong")}))
        check(sorted(seen)==list(range(1,len(rows)+1)), "orphan or multiply credited page")
    check((len(voices),len(pool),len(pairs))==(136,62,157),"voice sources")
    measures = {z:sum(x[z] for x in voices) for z in
                ("before_active","current_active","before_strong","current_strong")}
    remainder = [x for x in gaps if x["version"]=="current" and x["remainder_db"] is not None
                 and x["remainder_db"]>=-48]
    stats = dict(version=622,groups=8, voice_sites=len(voices),reference_recordings=len(pool),
                 paired_pages=len(pairs),current_windows=sum(x["version"]=="current" for x in gaps),
                 current_remainder_above_threshold=len(remainder), **measures,
                 units="Per-voice complete 10 ms source blocks outside its own caption. Active >= -48 dBFS, strong >= -36. "
                       "Partial blocks reported separately. No speech, completeness of wording or runtime approval inferred.",
                 inputs=PINS, media_modified=False, approved=False)
    return stats,voices,gaps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--mode",choices=("report","write","verify"),default="report")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    stats, voices, gaps = audit(root)
    print({k:x for k,x in stats.items() if isinstance(x,int)})
    print("review",[(x["event"],x["request"],x["zone"],x["active"],x["strong"],x["remainder_db"])
                    for x in gaps if x["version"]=="current" and
                    (x["active"] or (x["remainder_db"] is not None and x["remainder_db"]>=-48))][:15])
    if args.mode=="report":
        return
    target = root/OUT
    docs = {"SUMMARY.json":json.dumps(stats,ensure_ascii=False,indent=2)+"\n"}
    tables = {"VOICES":voices,"WINDOWS":gaps}
    if args.mode=="write":
        check(not target.exists(),target)
        stage = target.with_name(".v622-"+uuid.uuid4().hex)
        stage.mkdir()
        (stage/"SUMMARY.json").write_text(docs["SUMMARY.json"],encoding="utf-8")
        for name, data in tables.items():
            v.save_rows(stage/(name+".csv"),data)
        lines = [f"{v.sha(p)}  {p.name}\n" for p in sorted(stage.iterdir())]
        (stage/"SHA256SUMS.txt").write_text("".join(lines),encoding="utf-8")
        verify(stage,tables,docs)
        check(not target.exists(),target)
        stage.rename(target)
    verify(target,tables,docs)
    print("PASS",v.sha(target/"SHA256SUMS.txt"),target)


def verify(path,tables,docs):
    ledger.verify(path,{name:[{k:"" if value is None else value for k,value in row.items()} for row in rows]
                        for name,rows in tables.items()},docs)


if __name__=="__main__":
    main()
