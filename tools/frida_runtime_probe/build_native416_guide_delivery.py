"""Reconcile all native416 review editions and link the current queue without duplicating media."""
import argparse
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from . import build_ac0912_guide_review as guide
from .audit_final_media_history import check, file_sha256, sha

geo, history, watch = guide.geo, guide.history, guide.watch
base = guide.edit.base
old = base.backlog
V439 = "D23EC3C64F27DD282EAB773516935E31C346B0962438C336FE4D52A17E58F455"
V443 = "02503DC62B5B322C219068C36DA632D5EF85FD5BC7E926DF2900C2F5676D2133"
OUT = "native416_guide_inventory_v444_20261215"
NAME = "DELIVERY_v443_31groups_20261215"
PLAYLIST = "00_每组只看一次.m3u8"
TYPES = dict(story="剧情", routes="路线", gameplay_effect="玩法演出", material="素材")
LANG = dict(none="NONE", zh="ZH", ja="JP", material="MATERIAL")


def guide_checks(report):
    timings = report["audio"]["timings"]
    checks = report["checks"]
    check(report["strict_no_bgm"] and report["edit_digest"] == guide.V442 and
          report["caption_revision"] == "sqb_speaker_r3" and
          not any(report[k] for k in ("publishable", "human_approved", "runtime_exact", "exhaustive")) and
          report["frames"] == guide.edit.N and len(report["chapters"]) == 50 and
          len(timings) == 202 and all(x["lag_samples"] == 0 for x in timings) and
          set(checks) == set(guide.FILES) and len({x["aac"] for x in checks.values()}) == 1 and
          len({x["pts"]["pts_sha256"] for x in checks.values()}) == 1 and
          all(checks[k]["signals"]["visible"] == 2350 and not checks[k]["signals"]["weak"]
              for k in ("ja", "zh")), "unverified guide")
    for name, digest in report["sidecars"].items():
        check(name in ("ac0912__ja.srt", "ac0912__zh.srt") and len(digest) == 64, "bad sidecar")
    check(len(report["sidecars"]) == 2, "missing sidecar")


def relative(g, edition):
    n, title, kind = int(g["group"]), g["title"], g["content_type"]
    check(n in set(range(1, 42))-watch.HOLD and g["family"] not in set(old.HOLD) | set(old.QUARANTINE)
          and title and all(ord(ch) >= 32 and ch not in '<>:"/\\|?*' for ch in title)
          and kind in TYPES and edition in LANG and (edition == "material") == (kind == "material"),
          "invalid review path or blocked group")
    name = f"{n:02}_{title}"
    if kind == "material":
        return Path("MATERIAL")/(name+".mp4")
    return Path(LANG[edition])/kind/(name+"__"+edition+".mp4")


def select(first, media, *, sizes=(17, 17, 29, 2), total_frames=127675):
    """v444 defaults stay frozen. Later non-expanding edits can change edition counts."""
    active = [x for x in media if x["status"] == "FIRST_WATCH"]
    groups = {int(g["group"]): g for g in first}
    expected = dict(zip(("zh", "ja", "none", "material"), sizes, strict=True))
    check(len(groups) == len(first) == 31 and list(groups) == sorted(set(range(1, 42))-watch.HOLD)
          and len({x["sha256"] for x in media}) == len(media) == sum(sizes)+30 and
          len(active) == sum(sizes) and Counter(x["edition"] for x in active) == expected and
          sum(int(g["frame_count"]) for g in first) == total_frames, "missing group, edition or duplicate")
    for n, g in groups.items():
        items = [x for x in active if x["group"] == n]
        target = set(guide.FILES) if g["edition"] == "zh" else {g["edition"]}
        check(len(items) == len(target) and {x["edition"] for x in items} == target
              and g["human_status"] == guide.HUMAN and g["publish_status"] == guide.STOP and
              g["automatic_qa"] == "PASSED" and g["audio_profile"] == ("silent" if target == {"material"} else "no_bgm")
              and all(not x["upload"] and not x["approved"] and x["family"] == g["family"]
                      and x["frames"] == int(g["frame_count"]) and not watch.gate.history_hold(x["sha256"])
                      and x["primary"] == (x["edition"] == g["edition"]) == (x["sha256"] == g["sha256"])
                      for x in items), f"bad membership: {n}")
    return groups, active


def render(final, groups, active, *, message=None):
    links, by_group, versions = {}, [], []
    lines = ["#EXTM3U"]
    for n, g in groups.items():
        mm, ss = divmod((int(g["frame_count"])*1000+15)//30, 60000)
        duration = f"{mm:02}:{ss//1000:02}.{ss%1000:03}"
        row = dict(组号=f"{n:02}", 标题=g["title"], 类别=TYPES[g["content_type"]], 时长=duration,
                   状态="待人工验收", 首看="", NONE="", ZH="", JP="", MATERIAL="")
        for x in (z for z in active if z["group"] == n):
            lang = x["edition"]
            rel = relative(g, lang)
            check(rel not in links, "delivery collision")
            links[rel] = Path(x["path"])
            row[LANG[lang]] = str(final/rel)
            if x["primary"]:
                row["首看"] = str(final/rel)
                lines.extend([f'#EXTINF:{x["frames"]/30:.6f},{n:02} {g["title"]} [{LANG[lang]}]', str(rel)])
            versions.append(dict(组号=row["组号"], 标题=g["title"], 类别=row["类别"], 版本=LANG[lang],
                                 首看=x["primary"], 时长=duration, 帧数=x["frames"], 分辨率="416x232",
                                 自动检查=g["automatic_qa"], 人工状态=g["human_status"], 投稿=g["publish_status"],
                                 交付路径=str(final/rel), 原始路径=x["path"], SHA256=x["sha256"], 方式="hardlink"))
        check(row["首看"], "no primary")
        by_group.append(row)
    check(len({str(p).casefold() for p in links}) == len(active) and len(lines) == 1+2*len(groups),
          "duplicate name or primary")
    notice = (
        "原生 416×232 待审：31 组、65 份；打开 00_每组只看一次.m3u8，共 1:10:55.833。\n"
        "已看完 v438 的只需看第 41 组（14:00.967）：小丘比的六种动作与大小轮盘。\n"
        "前六段用浅灰底展示动作，之后是大小轮盘；检查叫声字幕、轮盘切换和结果尾声。\n"
        "38 仅卡片合成、40 仅前景、41 仅主体演出，不代表这些系列完整或实机单局。\n"
        "首看优先中文 17 组，另有无字幕 12 组、单份素材 2 组。按组查找可切换版本。\n"
        "10 组暂缓、5 系列隔离，未放入此目录。自动检查不代表已验收，暂不投稿。\n"
        "文件为原件硬链接，请勿原位修改。旧交付仍保留，不必重复观看。\n")
    check(message or len(versions) == 65, "new delivery requires a notice")
    docs = {PLAYLIST: ("\r\n".join(lines)+"\r\n").encode(), "01_按组查找.csv": history.csv_bytes(by_group),
            f"02_全部{len(versions)}个版本.csv": history.csv_bytes(versions),
            "00_交付说明.txt": (message or notice).encode("utf-8-sig")}
    return docs, links


def build(root):
    pins = {}
    before, previous, blockers = geo.readback(root, pins, old.OUT, V439,
        ["PENDING_SCOPE.csv", "GROUPS_BY_EDITION.csv", "BLOCKERS.csv"])
    first, held, rev, families, report, bridge, prior = geo.readback(root, pins, guide.OUT, V443,
        ["FIRST_WATCH.csv", "HOLDS.csv", "REVISIONS.csv", "FAMILY_SCOPE.csv", guide.META,
         "GROUP_FAMILIES.csv", "SUMMARY.json"])
    guide_checks(report)
    for name, digest in report["sidecars"].items():
        history.link(pins, root/guide.OUT/name, digest)
    hub = root/watch.hub.HUB
    check(hub.resolve(strict=True) == hub and not hub.is_symlink(), "redirected hub")
    playlist = watch.hub.playlist([dict(x, group=int(x["group"])) for x in first])
    history.link(pins, hub/guide.NAME, prior["sha256"])
    check(sha(playlist) == prior["sha256"] and prior["technical_qa_passed"] and
          not prior["human_approved"] and not prior["upload"], "first watch receipt")
    scope = geo.keyed(families, "family")
    member = {x["family"] for x in bridge}
    check(len(scope) == 116 and member == {"ac0906", "ac0912"} and len(bridge) == 2 and
          all(x["group"] == "41" and x["sha256"] == first[-1]["sha256"] == scope[x["family"]]["sha256"]
              and x["path"] == first[-1]["review_file"] == scope[x["family"]]["path"]
              and x["human_approved"] == x["publish"] == "False" for x in bridge) and
          {f for f, s in scope.items() if s["status"].startswith("FIRST_WATCH")} ==
          {x["family"] for x in first} | member, "shared film drift")
    issues = old.reasons(scope, held)
    check(history.csv_bytes(issues) == history.csv_bytes(blockers), "blocker changed")
    todo = [x for x in before if x["family"] not in member]
    check(len(todo) == 69 and Counter(x["state"] for x in todo) ==
          dict(AUDIENCE_CODE_AUDIT=51, CLASSIFICATION_PENDING=18) and
          {x["family"]: x["state"] for x in todo} == {f: s["status"] for f, s in scope.items()
                                                     if s["status"] in old.UNKNOWN}, "backlog drift")
    media = old.products(pins, first, held, rev, expected_count=95)
    baseline = [x for x in media if x["group"] != 41]
    summary = old.summarize(baseline)
    check(history.csv_bytes(baseline) == history.csv_bytes(previous), "older editions or headers changed")
    groups, active = select(first, media)
    final = hub/NAME
    docs, links = render(final, groups, active)
    summary.update(sources=len(scope), watch_families=32, watch_groups=len(groups), watch_mp4=len(active),
                   watch_frames=sum(x["frames"] for x in active if x["primary"]), pending=len(todo),
                   counts=Counter(s["status"] for s in families), editions=Counter(x["edition"] for x in active),
                   first_watch_types=Counter(g["content_type"] for g in first), quarantine=sorted(old.QUARANTINE),
                   historical_silent_files=sum(int(x["old_silent_material_files"]) for x in todo),
                   pending_with_historical_silent_assets=sum(int(x["old_silent_material_files"]) > 0 for x in todo),
                   delivery=str(final), index_sha256={k: sha(v) for k, v in docs.items()},
                   human_approved=False, upload=False, exhaustive=False, remaining_film_count=None,
                   scope="Native 416x232. #41 is a single primary-component group, not two completed families.")
    artifacts = base.policy.outputs(summary, pins, GROUPS_BY_EDITION=media, PENDING_SCOPE=todo, BLOCKERS=issues,
                                    GROUP_FAMILIES=bridge, FAMILY_SCOPE=families)
    return final, docs, links, artifacts


def verify(folder, docs, links):
    check(folder.resolve(strict=True) == folder and not folder.is_symlink(), "redirected release")
    expected = {Path(k) for k in docs} | set(links)
    directories = {a for p in expected for a in p.parents if a != Path(".")}
    for directory in sorted(directories, key=lambda a: len(a.parts)):
        p = folder/directory
        check(p.is_dir() and not p.is_symlink() and p.resolve(strict=True) == p, "redirected directory")
    for directory in directories | {Path(".")}:
        check({p.relative_to(folder) for p in (folder/directory).iterdir()} ==
              {p for p in directories | expected if p.parent == directory}, "unexpected files")
    for name, blob in docs.items():
        p = folder/name
        check(not p.is_symlink() and p.is_file() and p.read_bytes() == blob, "index mismatch")
    for rel, src in links.items():
        p = folder/rel
        check(not p.is_symlink() and p.is_file() and p.samefile(src), "wrong hardlink")


def publish(folder, docs, links, mode):
    if mode == "save" and not folder.exists():
        with TemporaryDirectory(dir=folder.parent, prefix=".delivery-") as tmp:
            stage = Path(tmp)/folder.name
            stage.mkdir()
            history.save(stage, docs)
            for rel, src in links.items():
                dst = stage/rel
                dst.parent.mkdir(exist_ok=True, parents=True)
                dst.hardlink_to(src)
            verify(stage, docs, links)
            check(not folder.exists(), "release race")
            stage.rename(folder)
    if mode != "dry-run" or folder.exists():
        verify(folder, docs, links)


def run(root, mode):
    final, docs, links, artifacts = build(root)
    publish(root/OUT, artifacts, {}, mode)
    publish(final, docs, links, mode)
    print(mode, "95 probed; 31 first-watch groups / 65 files; 10 holds / 5 quarantines / 69 pending")
    print(final, sha(docs[PLAYLIST]), sha(artifacts["SHA256SUMS.txt"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--mode", required=True, choices=("dry-run", "save", "verify"))
    args = parser.parse_args()
    run(args.root.resolve(strict=True), args.mode)
