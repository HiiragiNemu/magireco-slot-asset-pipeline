# v20 · 旧成片混音修正与公共尾段复核

审查入口仍是 `D:\magia\MyProducts\casino\magireco_corrected_research_20260612\manual_review_native416_authoritative_longforms\CURRENT_REVIEW`。
按 `ONE_PER_GROUP.csv` 数据行从 1 编号，**不是投稿 P 号**。35 组 79 文件中更新 3 组 7 文件，没有增加作品。
新旧 H.264 码流及章节表相同，另 72 个 MP4 的 SHA-256 不变。保留 v19，不继承旧批准，不作投稿。

## 建议先听两组

|组 / 系列|为何重做|复听位置|
|---|---|---|
|27 ac4901|旧版 220 个中间段有 201 个出现整数削波。重混后降低全片增益，不是对破音成片调低音量。|04:35.233、09:35.667、12:50.467，听叠加音效与对白。|
|24 ac6007|旧版 AAC 解码峰值超出满幅，不能据此断言中间 PCM 已截断。用原声重混并留出余量。|00:07.567 转场，01:15.700–01:20.000 对白。|
|19 ac7002|原为静音的 NONE，修正分包和时长，五段画面不变。|无需因音轨修正重看。|

本地 `native416_shared_endings_v315_20261212\复查定位.html` 相对上述 D 盘研究根。144 个链接已校验，指向 9 个本地文件。
只读页面锁定 v20，随附 66 组可展开的技术对照片段位置，不另存视频；SHA-256 单列，不改审计包：
`86B28927CE7119818C63BF361263786840B4D73C65038EEA7BFD2DC5134C7A68`。

## 怎样证明是混音问题

- v312 从绑定哈希的原始 OGG 重算，核对 SOUND_DIVIDE_TBL、已证明的父时间与具体请求。两组共 384 次 SE、76 次对白。
  事件毫秒时钟保留，已证实的帧时钟按 1,600 采样/帧计算。16 处毫秒舍入差最多 16 采样（约 0.33 毫秒），不是统一平移。
- ac4901 按旧位置在浮点域独立相加，按旧 16 位量化与截幅规则重算。**220/220 与旧 .nut 解出的 PCM 逐样本一致**。
  112,826 个声道采样值溢出，发生在 100,083 个采样时刻；不是 112,826 段。旧 PCM 只用于比对，不是重混输入。
- 每部只设一个增益 `min(1,0.8/peak)`。ac4901 / ac6007 混合峰值 1.83243 / 2.82681，增益 0.43658 / 0.28300。
  最终解码峰值 1.20810 → 0.80219、1.66898 → 0.80170；超过 1 的声道采样值 4,590 / 274 → 均为零。
  新 AAC 与目标 PCM 有声段最小零延迟余弦相似度 0.99333 / 0.99363。整体听感音量仍待人核。
- ac6007 沿用已核对的 001→002→003→005→006→004→007→008→009→010。001 的 req1034 在 req2192 对应的第 227 帧边界止，
  是保留旧版转场剪辑，不是实机停声证明。其余 40 次越界只有一个已核实的末尾零采样。未据此放宽其他截尾。
- v313 复测 79 文件的 35 条不同 AAC：六个已知音乐模板无命中，阳性对照 551/552 分数 0.973299/0.985953。
  这不证明未知曲目不存在。v315 核对 79 个源与入口硬链接及 684,222 个 AAC 包，起点、间隔、末尾均无时钟误差，**不等于口型正确**。

## 尾段复核不是直接删片

第 25、26、27 组对齐 286 个剪辑段、567 次声音和 111 个字幕区间。核对两端的层、声尾、字幕、底图和移动帧证据。
原 47 处中 37 处仍可比较，6 处是后镜底图，4 处缺画面证据。重新寻找较早且不参与裁剪的参照后增加 29 处。
原 82 处初筛最终为 66 处对照、11 处底图保护、5 处证据不足。扩展到 286 段的分类如下：

|处理|段数|
|---|---:|
|首次出现或不同|100|
|过短、仍有声音字幕或图层不同|58|
|作为后镜底图保留|13|
|仅源相同，待查|49|
|可比较，不授予剪切权|66|

66 处共 11,489 帧：ac0915 2 处 210 帧、ac4902 6 处 3,991 帧、ac4901 58 处 7,288 帧。
**不是可节省 383 秒的结论**。例如 ac4902_065/066/068 的早期候选会侵入主画面，069 的 SE 要保护到第 137 帧边界。
共享循环源不等于该循环内部帧重复。`ENDING_REVIEW.csv` 为零起点、结束帧不含。未切画面。

## 证据与重放

以下为首次生成顺序（仓库根，PowerShell）。已有正式产物时不重复构建、不再发布；核验用 `--mode verify` 不附 `--write-plan`，
尾段计算省略 `--save`。完整复现需要 D 盘原输入，Git 中没有媒体。回退仅用版本目录的 `ROLLBACK.ps1`，需先核对当前与前一联接；
本次未在线执行回退。

```powershell
$r = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
$p = 'tools/frida_runtime_probe/series_proposals/native416_authoritative_longform_review_hub_v20_20261212.json'
python -B -m tools.frida_runtime_probe.repair_native416_mix_headroom "$r" --mode preflight
python -B -m tools.frida_runtime_probe.repair_native416_mix_headroom "$r" --mode build
python -B -m tools.frida_runtime_probe.repair_native416_mix_headroom "$r" --mode verify --write-plan
python -B -m tools.frida_runtime_probe.screen_native416_bgm_residue --plan $p --out "$r\native416_bgm_screen_v313_20261212"
python -B -m tools.frida_runtime_probe.build_native416_authoritative_longform_review_hub --plan $p --dry-run
python -B -m tools.frida_runtime_probe.build_native416_authoritative_longform_review_hub --plan $p --publish-current
python -B -m tools.frida_runtime_probe.build_native416_review_coverage --root "$r" --plan $p --out "$r\native416_review_coverage_v314_20261212"
python -B -m tools.frida_runtime_probe.audit_native416_shared_endings "$r" --save
python -B -m unittest test_native416_mix_headroom
python -B -m unittest
```

专项回归 228 项通过；全仓 `Ran 1149 tests in 89.948s`，`OK (skipped=4)`。v20 实际版本 `releases\authority_v20_35families_20261212`。
`no_bgm_editions_v312_native416_audio_headroom_20261212` 各系列的 `PRODUCTION_VERIFICATION.json` 与其他检查点 SHA-256：

|对象|SHA-256|
|---|---|
|ac4901|`70F1A60B3437C68B2706A8EBAEE57DB785379E91C9FF620F12DB96C1FB8B3483`|
|ac6007|`4955C2363C67D0CAA72D8452EC5F3F88253DDA1F4AC8F7E4D78BB69111C1190A`|
|ac7002|`C8C0872ED4FC8F9A13C0C95456A33817D000A8A28426F1DE5F3BCF58828C7813`|
|计划 v20|`B67D6913E11641C90C72C8EF8BA20165A18FAA664B549603A4FD628BFB309069`|
|HUMAN_REVIEW_INDEX.json|`274EF3257E4585BDA50C6FFDE92D11DF5CA9D2B84EFF514B7F9EF40AC4A42FBA`|
|v313 BGM_SCREEN.json|`5A33648F3A8C96C809D2345BDEA24FB7106E55A53D394B76A1B0C4488D5E6EF3`|
|v314 SHA256SUMS.txt|`15F6EDF6DD5074C714F1E6572379A846B28F1BBFF12913EB3386432E17FA305C`|
|v315 SHA256SUMS.txt|`F6A1BAFA78D11796E3210EF8E989C566D8CB27299306DF84B9EA5637CC4A3B83`|

## 下一边界

v314：原生 416 的 116 系列中 35 组待播放、56 待代码审计、20 待分类、5 隔离（ac0921、ac6003/4/5、ac7204）。
5,412 条路线、15,498 个选择位、3,966 个事件代码、4,425 个组件、858 个不同 OGG，不是按这些数量分别出片。
[历史五个不合格版本及其替换建议](2026-12-12-final-media-recheck.md)保留。P16–18 与仅有子时钟的内容不得放行。

按完整 MP4 哈希复用 v309 的 TECHNICAL.jsonl，未变的 ac7206、ac1101、ac1104、ac7205、ac7210、ac1102、ac1103 共 21 文件解码峰值超过 1。
先追 ac7206（1.427853）的原始混音和时钟，区分 AAC 过冲、既有截幅与效果重叠，不因解码峰值直接判废。
快门停止实测、其他尺寸、全部来源穷尽和 with-BGM 尚未完成。
