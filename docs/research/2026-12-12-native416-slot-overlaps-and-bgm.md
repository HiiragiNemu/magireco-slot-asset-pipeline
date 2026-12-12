# 2026-12-12 · 416 长片 v15：快门去重、背景音乐排除和对白校时

## 人工复听

唯一入口：`D:\magia\MyProducts\casino\magireco_corrected_research_20260612\manual_review_native416_authoritative_longforms\CURRENT_REVIEW`。
按 `ONE_PER_GROUP.csv` 一组先看一次，优先中文。v15 仍为 **33 组，77 个不同文件，首选版合计约 92:10**。
22 组有三版，10 组仅 NONE，1 组为无声素材。全部待人工播放，**本检查点不建议追加或替换投稿**。
下表是相对 [v12](2026-12-12-native416-review-and-sample-clock.md) 需重新打开的两组，另 71 个文件 SHA-256 不变。
若已看 v14，只需重新打开第 22 组。视频为同卷硬链接，不要原地编辑。

| 组 | ZH/story 下文件名 | 复听位置及目的 |
| --- | --- | --- |
| 22 | 黑江邀请彩羽前往神滨与挑战演出_全部14路线17事件完整合集_ac0911__zh.mp4 | 1:30.57–1:34.68 的开口、字幕、结果音效；0:39.57–0:56.57、1:13.57–1:30.57 的背景音乐残留 |
| 26 | 魔法少女们迎战神滨魔女群全路线穷尽合集_ac4902__zh.mp4 | 1:08.53、1:13.97、9:38.83 各约两秒，快门应单次播放，检查对白是否清楚 |

三版指 NONE、JP（ja）、ZH。两组均保留原 H.264 视频流（包括既有字幕）、章节和帧数，只更新声音，
每组共用同一条 AAC 48 kHz stereo。自动校时不代表口型、翻译、路线完整性已获人工确认。
旧版本和单事件保留作比对，不要使用旧版批准来批准新哈希。

## 为什么替换

- 第 26 组：v272 从 v265 的 115 条混音记录复现原 PCM。事件 ac4902_059、_060、_072 各同时
  请求 892 / 3123 和 894 / 3126。源 OGG 文件不同，但两者同通道 48（槽位 49），同起点，
  100,884 个双声道 f32 采样帧逐字节相同。只去掉这三处 894 的重复叠加，其他单独的 3126 不动。
  保留 112 条、48 章、19,079 帧；未改区间的编码前 PCM 相同，章节最低相似度 0.993694。v13 首次纳入。
- 第 22 组：v75 复用了 v35 的路线 003、005，旧 v69r2 修复只覆盖 006。v13 仍可检出 BGM 551、552。
  v276 按总线和来源将第 6、8 章 ac0911_009、_010 重建为 SE 1005/1008 和黑江 26042/26043，
  起点分别为事件帧 0 和 10。对应音乐局部相关值由 0.980925、0.991803 降到 0.002748、0。
  v14 首次纳入。历史路线的 6 个受影响文件摘要已禁止重新作为干净音轨输入。
- v279 交叉核对 v154 运行时父场景、IDA 无重映射证据、唯一子节点及其第 0 帧回调、
  当时实际使用的双语字幕与画面来源、v14 的 AAC 波形。第 9 章 ac0911_011 曾把运行时上下文的
  57 ms、418 ms 当成剪辑起点，叠加限制器延时；相对于父场景 SE 帧 0、对白帧 10 分别晚
  2,975、4,303 采样（约 62、90 ms）。另外 9 章有 239±16 采样偏差。字幕源起点都在父帧的 1 ms 内。
- v280 保留 v276 两章及另外 5 个无对白章节，其他 10 章从已绑定 OGG 和父帧重新混音。
  不按实测波形偏差平移，不截尾，不补造音源。12 条声音及 12 条 SE 在解码后相对目标位置的相关峰偏移均为 0，
  17 章、5,515 帧不变，章节最低相似度 0.996268。通用事件构建器对新混音补偿限制器预读，
  首尾脉冲回归已覆盖；没有对其他旧成片统一平移。
- v281 逐文件校验 77 项及其 AAC，按声音流去重为 33 条。以当前组件表 550、551、552、553、554、556
  各前 2 秒为模板，单声道 6 kHz 在全轨搜索，阈值 0.35。v13 阳性对照 0.973299、0.985953，
  v15 最高 0.164828、零命中。这不能排除其他曲目、从中段进入的曲目或很弱的混音。
- 回读 77/77 同文件、77 个不同 SHA、隔离三组泄漏 0、with-BGM 项 0。播放审计 70/77 采样时钟均匀；
  其余 7 个为前述 v12 已记录的 ac7002、ac6007、ac4901 例外。24 个转场检查，亮度最大 MAE 3.6775。

## 证据范围及下一步

1. v282 对应的 116 个 416 系列：33 待播放、58 待代码审计、20 待分类、5 隔离。83 是未入此入口的系列差额，
   不是影片数。ac6003、ac6004（含已找回的 req3260）、ac6005（仅 CU 成功线证据）、ac0921、ac7204
   保留隔离；发现替代证据不等于已验收。512 和 with-BGM 不在此分母内。
2. v273 从原包 11,083 个请求行、9,951 个声音行及代码校对通道和队列。
   既有运行记录能证明同槽待播放项可能被替换，不能推出已开始播放的声音必然被截断。
   4,425 个事件声音组件的 340 个相邻同槽名义重叠，不等于成片的重复数。v12 另查 1,076 条声音记录
   和 23 个路线窗口。76 处同槽疑点减去 P12 三处，余 73 处在 v275 的 FOCUS.csv（13 系列）。
   32 处支持两声源同时存在、35 处关联很弱或不唯一、2 处源为零、4 处源峰低于 −80 dBFS。
   下一步区分序列 464 的 700 ms 停止指令（掩码 0x39c）和 719 ms 开启，共 23 处；
   465–467 不适用同一停止结论。先查停止是否立即生效及衰减，不直接裁剪。
3. ac0101 的 30 次对白对应 17 个源，8 个有显示文字，6 个仅为标签与两套离线 ASR 相符的草稿；
   4501、4705、4903 仍待核实。_016、_022 是不同槽，_025、_026 同槽重叠 5,558 和 3,327 采样。
   请求 8343 超出第 45 帧的 8,343 个采样仍有信号。需核对停止、持续、叠层和字幕后再制作。
   ac6002_016 的 9515 仍有时长冲突。只在现有证据不足时定向采样，未要求人工逐局触发。

## 本地复核（从代码库根目录）

以下命令使用已有哈希绑定的本地输入。复核不重新生成 ASR，不切换 CURRENT，不写入原片。
v271 离线 ASR 的模型、参数、源 SHA 见 VOICE_ASR.json，仅作候选。音轨修复的 build 模式只接受不存在的输出；
发布前须 dry-run、独立音乐筛查和版本计划校验。每版只改变声明的组，禁止回退到污染源。

```powershell
$r = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
$p = 'tools/frida_runtime_probe/series_proposals/native416_authoritative_longform_review_hub_v15_20261212.json'
python -B -m tools.frida_runtime_probe.repair_ac4902_exact_slot_aliases --mode verify
python -B -m tools.frida_runtime_probe.audit_native416_slot_collisions --root $r
python -B -m tools.frida_runtime_probe.measure_native416_overlap_audio --root $r
python -B -m tools.frida_runtime_probe.repair_ac0911_bus_leaks --mode verify
python -B -m tools.frida_runtime_probe.audit_ac0911_release_clocks --root $r
python -B -m tools.frida_runtime_probe.repair_ac0911_release_clocks --mode verify
python -B -m tools.frida_runtime_probe.screen_native416_bgm_residue --plan $p
python -B -m tools.frida_runtime_probe.audit_native416_playback --plan $p
python -B -m tools.frida_runtime_probe.build_native416_authoritative_longform_review_hub --plan $p --dry-run
python -B -m tools.frida_runtime_probe.build_native416_review_coverage --root $r --plan $p
python -B -m unittest
```

定向测试 97 项通过；全仓 1,063 项，1,059 通过、4 跳过。隔离目录用相同内容、替换根路径的
`ROLLBACK.ps1` 演练 v15 → v14 联接回退成功，重复执行被拒绝，真实入口保持 v15。
回退只换目录联接，不删除源、旧版或当前版，不恢复任何旧版人工批准。

## 本轮关键证据（相对 $r，SHA-256）

| 文件 | SHA-256 |
| --- | --- |
| ac0101_asr_v271_20261212/VOICE_ASR.json | 56707158B270ACC8C1AB256F4CDCCDD0BB5DD7C6A80FAF0E38E547BBDB40A723 |
| no_bgm_editions_v272_ac4902_exact_slot_aliases_20261212/ac4902/PRODUCTION_VERIFICATION.json | C322DCB64DCC078B098F23B1F80F22ACFA72B23EDA97C12C36219881F646FBD5 |
| native416_slot_screen_v273_20261212/SLOT_SCREEN.json | D0396AB654379CBBE47FDB9FE94D48894D81998F9C8A90B4BDE510AEB6C47E20 |
| native416_overlap_audit_v275_20261212/OVERLAP_AUDIT.json | F3D09BCBA8E782F6C51FB202976B113241229FDA085B6AF6E3FFE2515F432522 |
| native416_overlap_audit_v275_20261212/FOCUS.csv | 91CAA56C45D00A65DA5E96C945293C4E079383816DD01C468E926147357333C8 |
| no_bgm_editions_v276_ac0911_remove_bus_leaks_20261212/ac0911/PRODUCTION_VERIFICATION.json | 21D96368C9AE5D4A066FD223165BFF8280E4CE9941A04D6E6516264884B0B051 |
| native416_bgm_screen_v277_20261212/BGM_SCREEN.json | F2A04E13254580D589934762303B7684ED51BFA1D146BC454893B3AA4A736713 |
| native416_review_coverage_v278_20261212/SUMMARY.json | 3B856BA561A388EEA33A4E85E406626121001B5C212D40D123F521D66EA739EC |
| ac0911_release_clocks_v279_20261212/CLOCKS.json | F429CA9E84D1FA6BD607D3449C0C4023A1AC1BD5DCB734206BA72B1D403A31BA |
| no_bgm_editions_v280_ac0911_parent_clock_20261212/ac0911/PRODUCTION_VERIFICATION.json | F815FDB7FBB620173D36306B7A558DDE543D7E99ACE9AB5DD6097E9FB8FA46A6 |
| native416_bgm_screen_v281_20261212/BGM_SCREEN.json | 914B1FB263050E8817692BBC5D1FA32B87A3BDF4E5028EBDB8ADC75A33CE73D3 |
| native416_review_coverage_v282_20261212/SUMMARY.json | FD398611D7B12548AC09B73DC49120E3CE4EBFFAC3A885F0070F07E32C50A29B |
| native416_review_coverage_v282_20261212/FAMILIES.csv | 4237B2A19979667343E7F86864BCF98077BB4588B4E33262EC10E73ACB3ECFCF |
| NATIVE416_PLAYBACK_V15_20261212.json | 658EF13B9669D2582F21F05CF7A5892A1AE96321070A05FC14EDE6F37A63DA52 |
| manual_review_native416_authoritative_longforms/releases/authority_v15_33families_20261212/HUMAN_REVIEW_INDEX.json | 1D548B95768C3715C593EE96827ED78DDECB2027BCB37064CC47F0C89FA45B82 |
| manual_review_native416_authoritative_longforms/releases/authority_v15_33families_20261212/ONE_PER_GROUP.csv | 7050DFA14A2F7156A6B42248DA91E7DF741F0AF447853AE3F42EFF24CF2B917A |
| manual_review_native416_authoritative_longforms/releases/authority_v15_33families_20261212/VERIFICATION_RECORD.json | 5B97293370DF293FC6E92EF547DBFAF66C41B8259F9ED2D085DBD1F0BD071B1D |
