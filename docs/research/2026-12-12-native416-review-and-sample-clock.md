# 2026-12-12 · 原生 416 长片审查与采样时钟复核

> **v12 历史快照**。同一入口现指向 [v15](2026-12-12-native416-slot-overlaps-and-bgm.md)。
> 第 22、26 组在此之后发现实际音频问题。旧版仅用于复现差异，勿用于播放验收或投稿。

## 先看哪里

唯一面向人的目录：
`D:\magia\MyProducts\casino\magireco_corrected_research_20260612\manual_review_native416_authoritative_longforms\CURRENT_REVIEW`。
打开 `00_START_HERE.md` 看具体时间点，或按 `ONE_PER_GROUP.csv` 一组先看一次（优先 ZH）。
此处记录的是当时联接目标 `releases\authority_v12_33families_20261212`。视频是硬链接，只读播放。
77 个不同文件：22 ZH、22 JP、32 NONE、1 MATERIAL。按内容算 30 story、1 routes、1 gameplay_effect、1 material。
全看首选版 5,530.43 秒。旧 v144 的 20 组已包含在 v9 的 24 组内，不要重复验收或相加。

- v10 在 v9 上加第 25–33 组（9 组 17 文件，38:04）。含 ac0915、ac4902、ac4901、ac0917 和 ac0001–ac0005。
- v11 在 v10 上替换第 4、22、23、25、26、28 组（6 组 18 文件，21:53）。保留章节和语言入口。
- v12 在 v11 上替换第 9–15 组（7 组 21 文件，19:57）。第 33 组标题音效从 v10 起已修复。
- **已看 v9**：看 4、9–15、22、23、25–33。**已看 v10**：看 4、9–15、22、23、25、26、28。
  **已看 v11**：只补 9–15。若只检查本轮修过媒体的 14 组，共 42:33。
  计时不包括重复检查其他语言版本。不同文件的人工确认不得互相代替。
- 投稿：本批 `HUMAN_PLAYBACK_REQUIRED / DO_NOT_UPLOAD_UNTIL_OWNER_APPROVES`。
  不建议追加或替换任何 BV。旧已投稿哈希、老人工批准均不自动迁移；没有进行站点操作。

## 变更和判据

**标题 SE（v261）**：ac0005 原 v252 全静音。由事件码、请求 679、sound 2300、SE 总线和
236,471 个 48 kHz 采样核对；音效起点为 0，跨第 100 帧保留衰减，随后静音。
标题与正片合计 1,300 帧，画面、时间戳和两章元数据未改。其余单版本组的事件音表无命中，
这不是所有子回调都无声的证明。

**结局（v264 仅作画面输入，v265 才是验收版）**：ac0908 的旧 v102 将 CZ / ZENCHOU 源接反。
从父 Z2D 键、子层、编译表和声音请求重建：HATTEN=6974/SE1005，CZ=6975/1008，
WIN=6970/1010，ZENCHOU=6972/1004。结果从相对帧 18 出现，门层为 [0,30)，保留 12 帧重叠。
ac0911 的结局引用了同一组文件，按两个场景各自的 SE 记录交叉核对。实际渲染层序仍据同级顺序和
透明度推定，未取得独立绘制序列。ac0908 是 17 事件、14 个独特呈现的编辑合集，不宣称单局。
对两组 × 四转场 × 三版，复核相对 26–29 帧与对应源 8–11 帧，96 帧逐帧亮度平均绝对误差最大 3.6775。
像素只用来发现回归，不据此选源或猜时间。

**AAC**：v264 初次重编码与旧 AAC 不同而中止；尝试保留原轨后，逐包复核推翻了“字节相同即可”的假设。
v102 ac0908 视频 130.500 秒，AAC 只到 117.521 秒，有 1,844 个单采样时长的包。
ac0911、ac4903、ac0915、ac0917 亦有单采样包；ac4902 片尾短约 5.286 秒。
v265 按 30 fps 与 48 kHz 每帧 1,600 采样独立重建。四组按有父级证据或事件表的 VOICE/SE 混音，
两组按已绑定的分段 PCM 和结局 OGG 重组，按组等比例衰减防削波。四组 H.264 未变，
ac0908 仅取 v264 修正后的画面，ac0911 从原切点和修正结局重装。125 个章节，三版内 AAC 一致，
每个可听章节零延时相似度最低 0.986853。拒绝不连续时间戳、猜测起点和未解释的尾音。
短 Vorbis 片仅在原始 EOS 位置支持时承认解码器少输出的 128 采样。长音频用整数时基，
避免浮点换算产生 ±1 采样抖动。v10、v11 是审计和回滚基线，不再作为新发布输入直接放行。

**章尾填充（v267）**：ac7101–ac7107 原轨在 85、170 秒有分包时长修正，顺序解码时第二章比
分段原声多 640 采样的前缀（13.33 ms），播放器按 PTS 播放不一定能听出。现在逐段裁解码填充
640、640、128 采样，再接成 8,208,000 采样，保留 5,130 帧 H.264 和每版原字幕。
第 2 段零偏移相似度均 >0.9987。70/77 文件为均匀采样时钟。余下 7 个原文件未重做：
ac7002 解码为零；ac6007 的 10 段与 ac4901 的 220 段按帧切点核对，各组 AAC 跨版一致，
有声段零偏移相似度分别 ≥0.9928 和 ≥0.9915。包间距仍不均，片尾与帧网格相差 ≤1 ms。
这些指标证明与输入对齐，不证明说话者、字幕翻译、剧情完整性或玩家实际看到的层序。

## 来源覆盖与下一步

- v268 以 v219r5 的 116 个原生 416 来源系列为当前范围，不是全游戏作品总量。33 已进审查、
  58 待代码核查、20 待分类、5 隔离。5,412 行路线、15,498 个选择格、3,966 个事件码。
  4,425 个事件表声音组件含 4,033 SE、14 VOICE、378 BGM；不含 Z2D 回调，亦非独立声音总数。
- v269 从安装包重读声源 ID、OGG 偏移/数据和请求表，对照 OnDemand 的 SMZ 表头。
  858 个不同叶请求均能对到原包和已提取 OGG。唯一明显长度冲突 ac6002_016：
  父 2134 在 0 ms 请求 2132 / SE9515，14,520 ms 请求 225 / BGM550（排除）。
  请求长 17,166 ms；SMZ 4786 头按 PCM 字节推算 824,001 采样，仅作旁证；OGG 9900
  实有 499,681 采样（10.410021 秒）。本包 9,952 个 OGG 里没有长度在 824,001 ±96 之内的对象。
  下一步核对实际播放来源及停止点。禁止拉伸、补空白或据长度替换。该问题不阻塞其他系列。
- ac0101 v262：33 行、80 格、31 事件、66 个宿主实例，59 组可读取画面；2 个 premia_add
  在当前编译表中没有可加载的精确名称，不作为缺失剧情或独立产量。
  候选 39 SE、30 VOICE；6 BGM 排除；18 个事件的声音越过最长已知 cut，9 个有 request 75。
  先核持续/循环、跨切点停止与叠层，再核文字和对白。当前无可提交的 ac0101 成片。详见 v270。
- ac6003、ac6004 后续取证已覆盖早期 child-local 问题，ac6004 的 req3260 已找回。
  ac6005 的已有证据针对 CU 成功线；上述三个旧版及 ac0921、ac7204 保持隔离。
  查到修复依据不等于替代品覆盖全部路线，更不代表通过播放验收。
- MuMu 设备 3 仅读取 Slot 包身份和静态输入。ARM64 游戏库 SHA-256
  `5A0AE3CE7F25B89A3B9A13D11BF36AAA1DE04FACEB612357FA04F42426F17EBF`，
  Z2D `146BC4016362A3924FFF921DCF4662F282368A9FD8DD554C2343B4F67031E94C`。
  与既有本地证据样本匹配，不视为新的运行时调度捕获。

## ac0101 · 首遍画面边界（v270）

- 先校验 v262 指纹。FFmpeg 直接读部分共享 USM 到结尾会报告 demux 错误；
  改为按容器的偏移和填充字段只读 SFV、ALP 数据包，分别严格解码，并用层表的宽、高和帧数核对。
  59 个输入形成 62 次层引用（门层在四结局中复用）。把全透明像素的隐藏色归零后，
  未检出完全相同的整段画面层，也未检出相同的整套输入区间。这不排除相同片段、遮蔽或语义重复。
- 027–030 各有一个 100 帧、无节点的同名场景，另有一个带画面的 SHUTTER 场景。
  029 的门层 [0,30)，WIN [18,78)。不能用空场景长度代替画面截止点，也不能顺接两个场景。
  026 中首遍 PREMIA 效果按父 cut 取 [0,60) 和 [60,180)，不擅自把 200 帧的后段全放完。
  31 个事件的**首遍画面**共 3,843 帧，不是最终成片时长，也不是 31 部片。
- 改看实际有画面的 cut 后，有 19 条 SE、8 条 VOICE 越过首遍画面末尾。
  029 的 req439 多出 16,817 采样，req424 多出 106,764 采样。
  008–015 的 req8343 都在帧 6 起，超过 45 帧画面。先验证尾音是否续播、LP 是否继续；
  不能只看文件长短推断保持时长。
- 016、022、025、026 各有一对对白的原始区间相交。022 两人均从第 1 帧开始。
  未确定总线是否允许叠播或打断。17 个不同语音请求有 9 个仍缺当前目录的日语正文依据，
  请求标签不可直接充当字幕。现有采集只读取场景定义，未记录这些分支的真实播放过程。

## 复核（仓库根运行，已配置本机输入）

以下只读核对既有介质，不会改 CURRENT 或重建媒体。FFmpeg 8.1.2、NumPy 2.5.1、pyelftools 0.33。
首次构建必须用新版本根；不要把校验改成覆盖旧输出。计划 v12 → v11 → v10 用 SHA-256 串联。
已发布/已验证的历史文件须保留。历史 v264 是本地绑定的画面中间输入，不能拿它的音轨直接交付。

```powershell
$r = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
$p = 'tools/frida_runtime_probe/series_proposals'
$v11 = "$p/native416_authoritative_longform_review_hub_v11_20261212.json"
$v12 = "$p/native416_authoritative_longform_review_hub_v12_20261212.json"
python -B -m tools.frida_runtime_probe.build_ac0005_title_audio_revision --plan "$p/ac0005_title_audio_v261_20261212.json" --verify
python -B -m tools.frida_runtime_probe.rebuild_native416_sample_clock --plan "$p/native416_sample_clock_v265_20261212.json" --mode verify
python -B -m tools.frida_runtime_probe.repair_native416_chapter_padding --base $v11 --out "$r/no_bgm_editions_v267_ac7101_ac7107_chapter_padding_20261212" --verify
python -B -m tools.frida_runtime_probe.audit_native416_playback --plan $v12
python -B -m tools.frida_runtime_probe.build_native416_authoritative_longform_review_hub --plan $v12 --dry-run
python -B -m tools.frida_runtime_probe.build_native416_review_coverage --root $r --plan $v12
python -B -m tools.frida_runtime_probe.audit_native416_audio_sources --root $r --ledger "$r/native416_review_coverage_v268_20261212"
python -B -m tools.frida_runtime_probe.audit_ac0101_cut_coverage --evidence "$r/ac0101_native416_evidence_v262_20261212/AC0101_EVIDENCE.json"
python -B -m unittest
```

v270 检查点 103 个定向测试通过；全仓 1,047 项，1,043 通过、4 跳过。验收入口对 77 项逐一校验哈希、同文件身份与媒体参数；
沿用已锁定的历史索引计帧仅限同一文件、同哈希、同探测结果，替换品重新解码计帧。
已在隔离联接对演练 `ROLLBACK.ps1`，一次回退成功，重复执行被拒绝；当时真实 CURRENT 保持 v12。
回退仅用于恢复指针，不能恢复旧片的审查资格。

| 本地文件（相对于上述 $r） | SHA-256 |
| --- | --- |
| manual_review_native416_authoritative_longforms/releases/authority_v12_33families_20261212/HUMAN_REVIEW_INDEX.json | 06DF407191204CB86C3C0EF97B0C99AC615D2D42129FDCFCEF85A07DBBAF42CB |
| manual_review_native416_authoritative_longforms/releases/authority_v12_33families_20261212/VERIFICATION_RECORD.json | 56079B0ADF45ACE8AD7AB393F58553FCFBF031A9D9796EF7DA182CD7D6A293F2 |
| no_bgm_editions_v267_ac7101_ac7107_chapter_padding_20261212/PLAYBACK_AUDIT.json | 83FCDE29A9791C03ABDDBA5C2E9C8014B225548092CB50C12F5BC1D8DBB71BE2 |
| native416_review_coverage_v268_20261212/SUMMARY.json | 93040FE1BA7CFA03726AC3BCB984029459492073641FCA8A8822EEA9774E9736 |
| native416_package_audio_v269_20261212/PACKAGE_AUDIO_AUDIT.json | 55C0E17AAF74F94B6DBA4EE5FF9BED9AFFA27B18383291911D3E776351D2E068 |
| ac0101_native416_evidence_v262_20261212/AC0101_EVIDENCE.json | ABAA8220A344F9D7A41758A05A672A96FE67D01E90162C5A08A2710DAA75A3FB |
| ac0101_cut_coverage_v270_20261212/CUT_COVERAGE.json | 9469D8599D3880AFABE128D3AFA37D5E0FD045B877417270059743F736251AE5 |
