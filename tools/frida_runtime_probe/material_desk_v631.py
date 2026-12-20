"""Carry forward v630 without copying or changing prior media. Add one silent comparison."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import quote, unquote

from . import material_plates_v631 as mat

desk, v, s, m, base, check = mat.desk, mat.v, mat.s, mat.m, mat.base, mat.check
OUT = desk.OUT.parent/"00_统一复看_v631_20261220"
FILE = mat.STEM+".mp4"
REL = "MATERIAL/"+FILE
GUIDE = """# 双击 00_复看台.html

- 看过 v630 → M151 一组，25.500 秒，十个定位点。单层字样背景为黑色，不代表游戏原本的背景。不是实机连播。标题卡 END 仅取一种排版。
- 看过 v629 → 新增素材 M151 和 M150 共 36.367 秒。另有「新片试审」S01，八千代七套造型，43.100 秒。点「听校 · 契约」可直接听尾句。三版同一时间切换，不用看三遍。
- 看过 v621 → 素材新增 7 组，06:15.700。全部素材 114 组（96:16.300），每组一份；另有原有 8 组长片，和独立试审 1 组。合计 123 组、141 个文件。第二辑分 P 建议只适用于纯素材。
- 原 113 个素材和三个试审文件沿用同一磁盘文件，勿就地编辑。老长片链接原位置。未新增人工验收，未上传，11 组暂缓、5 个系列隔离。无 BGM 尚未穷尽。可直接回看同级 00_统一复看_v630_20261220。

[打开复看台](00_复看台.html)　[纯素材全部](MATERIAL/)　[只看新增七组](01_新增7组.m3u8)　[第二辑文案](第二辑投稿文案.txt)
"""


def content(src, cuts, patch, sha):
    tables = {name[:-4]:src.rows(630,name[:-4]) for name in src.indices[630] if name.endswith(".csv")}
    tables.update(patch)
    added = m.index(cuts,"identity")
    check(len(added)==10 and {q["owner"] for q in cuts} == set(mat.FAMILY.split("+")), "material scope")
    tables[base.FAMS] = [dict(x,material_groups=x["material_groups"]+"|"+mat.KEY)
                         if x["family"] in mat.FAMILY.split("+") else x for x in tables[base.FAMS]]
    extra = {x["identity"] for x in tables[mat.SEC]}
    def update(x):
        if x["identity"] not in extra:
            return x
        if x["identity"] in added:
            return dict(x,material_state="OUTSIDE_MATERIAL_SHOWN",catalogue_id=mat.KEY,batch="v631",embedded="ABSENT")
        return dict(x,material_state="OUTSIDE_VARIANT_INDEX",embedded="ABSENT")
    tables[base.SOURCES] = [update(x) for x in tables[base.SOURCES]]
    check(len(m.index(tables[base.SOURCES],"identity")) == 3040 and
          sum(x["material_state"]=="OUTSIDE_PENDING_MATRIX" for x in tables[base.SOURCES])==372, "coverage")
    tables[base.CUTS] = tables[base.CUTS]+[
        dict(id=mat.KEY, batch="v631", name=x["name"], source_sha256=x["mp4_sha256"], first=x["start_frame"],
             frames=x["frames"], dims="416x232/yuv420p", frame_sequence=x["sequence"]) for x in cuts]
    check(len(m.index(tables[base.CUTS], "source_sha256")) ==
          len({(x["dims"],int(x["frames"]),x["frame_sequence"]) for x in tables[base.CUTS]}) == 2102,
          "duplicate cut")
    materials = [dict(分P名=mat.STEM, 分P简介=mat.DESC, 文件名=FILE, 系列=mat.FAMILY, 批次="v631 补遗",
                      帧数=765, 时长=v.stamp(765), 原生画幅="416x232", 来源=mat.SEC+".csv",
                      方法="stream_copy", SHA256=sha, 状态=desk.REVIEW, 上一入口="")]
    for x in tables[base.MATERIAL]:
        prev = src.folders[630]/"MATERIAL"/x["文件名"]
        check(prev.name==x["文件名"] and prev.is_file() and not prev.is_symlink() and
              src.indices[630]["MATERIAL/"+prev.name] == x["SHA256"], prev)
        materials.append(dict(x, 方法="hardlink", 上一入口=str(prev)))
    check(len(materials) == 114 and sum(int(x["帧数"]) for x in materials) == 173289, "material totals")
    tables[base.MATERIAL] = materials
    target = src.root/OUT
    roster = [dict(group=mat.KEY, family=mat.FAMILY, category="material", title=mat.STEM, edition="material",
                   frames=765, dimensions="416x232", description=mat.DESC, path=str(target/REL),
                   sha256=sha, url=quote(REL), technical_qa="PASS", human_record=desk.REVIEW, auto_upload="False")]
    for x in tables[base.ROSTER]:
        path = Path(x["path"])
        location = unquote(x["url"])
        check((src.folders[630]/location).resolve() == path.resolve(), "previous route")
        if x["category"] == "material" or x["group"]=="S01":
            check(location in src.indices[630] and x["sha256"] == src.indices[630][location]
                  and path.is_file() and not path.is_symlink() and path.parent.is_relative_to(src.folders[630]), path)
            x = dict(x, path=str(target/location))
        else:
            check(path.resolve().is_relative_to(src.folders[618]), "unexpected prior film")
            v.check(path, x["sha256"])
        check((target/location).resolve() == Path(x["path"]).resolve(), "relative path")
        roster.append(x)
    text = src.path(630,"00_复看台.html").read_text("utf-8")
    top,sep,body = text.partition('<script id="data" type="application/json">')
    raw,end,tail = body.partition("</script>")
    groups = json.loads(raw)
    desk.validate_catalog(groups,roster[1:],tables[base.HOLDS])
    groups.insert(0,dict(key=mat.KEY,family=mat.FAMILY,title=mat.TITLE,kind="material",description=mat.DESC,
                         focus="无声素材对照，不是连续剧情。可与 M144 的金色提示、U207 的胜利背景对照。",
                         links={"material":quote(REL)},duration=v.stamp(765),dims="416x232",filter="new",
                         jp_change=False,seek=[[x["start"],x["heading"]] for x in tables[mat.JUMP]]))
    check(len(m.index(roster,"url")) == len(m.index(roster,"sha256")) == 141
          and len(m.index(groups,"key")) == 123 and roster[0]["auto_upload"]=="False", "catalog")
    tables[base.ROSTER] = roster
    for old,new in (("纯素材 113 组","纯素材 114 组"),("全部素材 113","全部素材 114"),
                    ("新增素材 6","新增素材 7"),("标题后 5 组","标题后 6 组")):
        check(top.count(old)==1,old)
        top=top.replace(old,new)
    html = top+sep+json.dumps(groups,ensure_ascii=False).replace("<","\\u003c")+end+tail
    oldcopy = src.path(630,"第二辑投稿文案.txt").read_text("utf-8")
    _, marker, timeline = oldcopy.partition("【置顶评论 · 以下时间按各自分 P 计算】")
    anchors,label,descriptions = timeline.partition("【全部分P名与简介】")
    check(marker and label and descriptions.count(mat.STEM)==0, "missing copy")
    copy = f"""魔法纪录 街机版 动画整合 纯素材 第二辑｜解包重投

同样是一次「机会」提示，去掉背后的星光，还剩下什么？这一辑把《魔法纪录》街机版里平时来不及看清的演出拆开来放。可以从 M151 的 CC 和 CHANCE 看起，再翻到 M144，对照另一套金色字样。

除了角色动作和武器演出，也收了门扉、羽翼、传闻标题、街口的彩色光束，还有从＋5G一路跳到＋300G的加算数字。想看画面是怎么叠起来的，可以把 M127 和 M147 连着看。

保留原始画幅，不加音乐或配音。部分图层单独看很短、很暗，叠回背景才会显出完整效果。分 P 按用途整理，不是一次游戏实录。剧情和电视动画回顾不混入本辑。

【只发新增七组时】
从街口三个角度看彩色光束落下，接着比较有无星光的 CC 和 CHANCE。其余五组收了传闻标题、门扉提示、白色与蓝色的羽翼、加算数字，以及鹤乃的火焰和彩羽的绿色瞄准条。共七组无声素材，保留原始画幅。

{marker}

{mat.STEM}
"""+ "".join(x["stamp"]+" "+x["heading"]+"\n" for x in tables[mat.JUMP])+anchors+label+"\n\n"+mat.STEM+"\n"+mat.DESC+"\n"+descriptions
    check(all(copy.count(x["分P名"])>=1 for x in materials), "missing description")
    meta=src.doc(630,"记录/SUMMARY")
    meta.update(version=631,prior=630,groups=123,files=141,material_groups=114,material_frames=173289,
                material_cuts=1973,prior_material_hardlinks=113,prior_trial_hardlinks=3,added_material=mat.KEY,
                added_material_sha256=sha,unplaced_scope="v629 pending matrix only; separate outside counts",
                outside_unplaced=21,outside_shown=10,outside_index_only=11,outside_named=372,
                no_local_audio_sources=10,no_local_audio_events=5,selectors_with_other_voice=76,pins=mat.PINS)
    docs = {"00_复看台.html":html, "00_进度.md":GUIDE, "第二辑投稿文案.txt":copy,
            "记录/SUMMARY.json":json.dumps(meta,ensure_ascii=False,indent=2)+"\n"}
    for lang in ("zh","ja"):
        name=f"记录/试审__{lang}.srt"
        docs[name]=src.path(630,name).read_text("utf-8")
    for title,n in (("01_新增7组",7),("02_标题后6组",6),("03_纯素材114组",114),("04_只看M151和M150",2)):
        docs[title+".m3u8"]="#EXTM3U\n"+"".join("MATERIAL/"+x["文件名"]+"\n" for x in materials[:n])
    return tables, docs


def verify(stage, src, tables, docs):
    desk.verify(stage,tables,docs)
    for rel in s.PATHS.values():
        check((stage/rel).samefile(src.path(630,rel)), "trial changed")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--mode",choices=("plan","build","verify"),default="plan")
    args=parser.parse_args()
    root=args.root.resolve(strict=True)
    target=root/OUT
    build=args.mode=="build"
    if build:
        check(not target.exists(),target)
    src,scans,parts,patch=mat.plan(root)
    content(src,parts,patch,"PLAN_ONLY")
    print("plan",len(scans),"matched",len(parts),"included",parts[-1]["end_exclusive"],"frames",flush=True)
    if args.mode=="plan":
        return

    def inspect(stage):
        video=v.probe(stage/REL,765)
        v.verify_cuts(video,parts,scans)
        return content(src,parts,patch,video["sha256"])
    if build:
        with TemporaryDirectory(prefix=".v631-",dir=target.parent) as tmp:
            stage=Path(tmp)/"candidate"
            (stage/"MATERIAL").mkdir(parents=True)
            v.remux(stage/REL,parts)
            tables,docs=inspect(stage)
            (stage/"记录").mkdir()
            for row in tables[base.MATERIAL][1:]:
                (stage/"MATERIAL"/row["文件名"]).hardlink_to(row["上一入口"])
            for rel in s.PATHS.values():
                (stage/rel).parent.mkdir(parents=True)
                (stage/rel).hardlink_to(src.path(630,rel))
            for name,rows in tables.items():
                v.save_rows(stage/(name+".csv"),rows)
            for name,text in docs.items():
                with (stage/name).open("x",encoding="utf-8") as f:
                    f.write(text)
            files=sorted(p for p in stage.rglob("*") if p.is_file())
            with (stage/"SHA256SUMS.txt").open("x",encoding="utf-8") as f:
                f.writelines(f"{v.sha(p)}  {p.relative_to(stage).as_posix()}\n" for p in files)
            verify(stage,src,tables,docs)
            check(not target.exists(),target)
            stage.rename(target)
    else:
        tables,docs=inspect(target)
    verify(target,src,tables,docs)
    print(args.mode,"PASS",target,v.sha(target/"SHA256SUMS.txt"))


if __name__=="__main__":
    main()
