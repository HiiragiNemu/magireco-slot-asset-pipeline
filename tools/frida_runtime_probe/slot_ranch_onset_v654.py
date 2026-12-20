"""Ranch v361 bilingual sidecar delta only; do not promote the held family."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

import numpy as np

from . import audit_native416_ranch_voice_windows as z
from . import material_desk_v653 as desk

OUT="native416_ranch_onset_sidecars_v654_20261220"
PINS={361:(z.recut.OUT,"131BF7DC7846D59D15D248544F894E8C2B975BF355535DD38389EBE62161AD34"),
      543:(z.OUT,"5F5413FC96E911147705E3B0F0EDDE4D9064CA2D9AC30CE94AB87BE5E942C51A"),
      653:(desk.OUT.as_posix(),"4FE88401C5A519BE7E30224BDBC1B5EF86495718AB856666ECD0363DDF554A82")}
first,check,v = z.first,desk.check,desk.v
DRAFT={25,28,29,30,31,32,33}
WEAK=(3166,3170,3171,3172,3174,3175)
STYLE="FontSize=17,Outline=1,Shadow=0,MarginV=12"


def corrected(buf,old,proposal):
    check(proposal["page"]=="29" and proposal["event"]=="ac1102_014" and proposal["request"]=="4044"
          and proposal["applied"]=="False" and proposal["audio_sample"]=="4499200","binding")
    a,b=old[28]
    start=z.nearest_start(old,28,2812)
    check((a,b)==(93734,95841) and start==93733 and proposal["proposed_ms"]==str(start)
          and proposal["keep_end_ms"]==str(b) and first(a)==2813 and first(start)==2812,"timing")
    before=b"00:01:33,734 --> 00:01:35,841"
    check(buf.count(before)==1 and buf.split(b"\r\n\r\n")[28].startswith(b"29\r\n"+before+b"\r\n"),"wrong SRT")
    return buf.replace(before,b"00:01:33,733 --> 00:01:35,841")


def visible_map(clock):
    out=np.zeros(z.FRAMES,dtype=np.int16)
    last=0
    for i,(a,b) in enumerate(clock,1):
        check(last<=a and first(a)<first(b)<=len(out),"invalid subtitle interval")
        out[first(a):first(b)]=i
        last=b
    return out


def render_counts(movie,subtitle):
    # Decode the no-subtitle edition once for each sidecar. Discard frames after measuring
    # luma differences. Nothing in this probe writes a video file or changes the old release.
    graph=("[0:v]select='between(n,2811,2814)+between(n,3166,3175)',split[a][b];"
           f"[a]subtitles={subtitle.name}:force_style='{STYLE}'[c];[c][b]blend=all_mode=difference,extractplanes=y")
    buf=subprocess.check_output(["ffmpeg","-v","error","-nostdin","-xerror","-i",str(movie),
        "-filter_complex",graph,"-an","-fps_mode","passthrough","-pix_fmt","gray","-f","rawvideo","-"],
        cwd=subtitle.parent)
    band=np.frombuffer(buf,np.uint8).reshape(14,232,416)
    return dict(zip([*range(2811,2815),*range(3166,3176)],map(int,(band>55).sum((1,2))),strict=True))


def audit(src,folder):
    hold,=[x for x in src.rows(653,desk.base.HOLDS) if x["family"]=="ac1102"]
    check(hold["status"]=="HOLD" and hold["publish"]==hold["review"]=="False","not held")
    check(not any("ac1102" in x["family"] for x in src.rows(653,desk.base.ROSTER)),"on shelf")
    pages=src.rows(543,"PAGES")
    requests={(x["event"],x["request"]):x for x in src.rows(543,"VOICES")}
    prior=[x for x in src.rows(361,"PAGES") if x["alias"]=="False"]
    proposals=desk.index(src.rows(543,"PROPOSAL"),"edition")
    check(len(requests)==31 and len(pages)==len(prior)==34 and
          {int(x["page"])for x in pages if x["listening_draft"]=="True"}==DRAFT and
          tuple(int(x["frame"])for x in src.rows(543,"WEAK"))==WEAK,"scope mismatch")
    movie=src.path(361,"ac1102_v361_comparison__none.mp4")
    read=z.recut.dual.cap.parse_srt
    log,measure,outputs=[],[],{}
    for lang in ("ja","zh"):
        old=src.path(361,f"ac1102__{lang}.srt")
        cues=read(old)
        clock=[(q["start_ms"],q["end_ms"])for q in cues]
        check(clock==[(int(x["start_ms"]),int(x["end_ms"])) for x in pages],"original timing")
        new=folder/f"HOLD_ac1102_v361_4044__{lang}.srt"
        raw=old.read_bytes()
        new.write_bytes(corrected(raw,clock,proposals[lang]))
        out=read(new)
        after=[(q["start_ms"],q["end_ms"])for q in out]
        check(out==[dict(q,start_ms=93733) if i==28 else q for i,q in enumerate(cues)] and
              np.flatnonzero(visible_map(clock)!=visible_map(after)).tolist()==[2812],"unrelated change")
        keyed=set()
        for i,(x,y,item) in enumerate(zip(pages,prior,out,strict=True),1):
            event,req=x["event"],x["request"]
            audio=requests[event,req]
            sample=int(audio["sample"])
            check((event,req,x["previous_page"],x["visible"],x["end"])==
                   (y["event"],y["requests"],y["page"],y["new_first"],y["new_stop"]) and
                  int(x["page"])==i and sample==int(x["audio_frame"])*1600,"page identity")
            start=first(item["start_ms"])
            if x["internal_break"]=="True":
                check(req=="4046" and i in {31,32,33} and (event,req) in keyed,"unexpected page")
            else:
                check((event,req) not in keyed and start*1600==sample,"unmatched attack")
                keyed.add((event,req))
            log.append(dict(edition=lang,page=i,request=req,event=event,host_sha256=x["host_sha256"],
                            audio_sha256=audio["audio_sha256"],audio_sample=sample,old_start=x["start_ms"],
                            new_start=item["start_ms"],end_ms=item["end_ms"],new_first=start,
                            internal=x["internal_break"],listening_draft=x["listening_draft"],
                            text_same=True,approved=False,upload=False))
        check(keyed==requests.keys(),"omission")
        before,now=render_counts(movie,old),render_counts(movie,new)
        check(before[2811]==now[2811]==before[2812]==0 and now[2812]>45 and now[2813]>45 and
              [i for i in now if before[i]!=now[i]]==[2812] and all(now[i]>45 for i in WEAK),"subtitle probe")
        for frame,count in now.items():
            measure.append(dict(edition=lang,frame=frame,before=before[frame],after=count,
                                historical_review=lang=="zh" and frame in WEAK,test_style_only=True))
        outputs[lang]=dict(path=new.name,sha256=v.sha(new),baseline=str(old),baseline_sha256=v.sha(old))
    stats=dict(version=654,pins=PINS,subtitle_pair=outputs,media=str(movie),media_sha256=v.sha(movie),
               status="HOLD",pages=34,authored_starts=31,internal_breaks=3,changed_frames=[2812],
               unverified_pages=sorted(DRAFT),test_style=STYLE,needs_readability_check=list(WEAK),
               video_written=False,master_changed=False,original_audio_changed=False,runtime_verified=False,
               human_approved=False,upload=False)
    return stats,log,measure


def run(root,mode):
    src=desk.m.old.m.sub.prev.captions.Sources(root,PINS)
    dest=root/OUT
    if mode=="build":
        check(not dest.exists(),"immutable")
    with TemporaryDirectory(dir=root,prefix=".ranch-page-") as tmp:
        stage=Path(tmp)/"check"
        stage.mkdir()
        stats,log,measure=audit(src,stage)
        v.save_rows(stage/"PAGES.csv",log)
        v.save_rows(stage/"POSITION_PROBE.csv",measure)
        (stage/"SUMMARY.json").write_text(json.dumps(stats,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        files=sorted(stage.iterdir())
        sums=stage/"SHA256SUMS.txt"
        sums.write_text("".join(f"{v.sha(x)}  {x.name}\n"for x in files),encoding="utf-8")
        digest=v.sha(sums)
        if mode=="plan":
            print(stats)
            return
        if mode=="build":
            stage.rename(dest)
        v.check(dest/sums.name,digest)
        check({x.name for x in dest.iterdir()}=={sums.name}|{x.name for x in files},"extra file")
        for name,value in v.read_manifest(dest/sums.name).items():
            v.check(dest/name,value)
        print(mode,"PASS",digest,flush=True)


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root",type=Path)
    cli.add_argument("--mode",choices=("plan","build","verify"),default="plan")
    args=cli.parse_args()
    run(args.root.resolve(strict=True),args.mode)
