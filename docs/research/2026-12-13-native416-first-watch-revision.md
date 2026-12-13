# v401 · 首看清单，仍是 25 组

**现在只需打开** `D:\magia\MyProducts\casino\magireco_corrected_research_20260612\manual_review_native416_authoritative_longforms\REVIEW_v401_25groups.m3u8`。对应 12 ZH、11 NONE、2 MATERIAL，每组只看一个文件，合计 74,416 帧（41:20.533）。旧版 v23 保留为可追溯的机器基线。要核实本次改动直接看 18、19、20 组即可，其他 22 项仍指向同一个文件。此清单不是上传清单。

|组|改动|建议检查|
|---|---|---|
|18 游乐园追逐|按 [v398](2026-12-13-native416-silent-sources.md) 复用已有 1,301 帧文件；非单局重放|最后 1 秒。原片 1,300 帧均不变，补回父时限外的独特尾帧，非延长定格。|
|19 夜空魔女|[v400](2026-12-13-native416-patch-fidelity.md) 直接取源画面；1:27.300|开头 3.767 秒与 01:03.300 起的战斗细节。|
|20 Magius 提示|同上；1:26.467|22.43、29.00、30.37、31.27 秒附近和 66.00 秒起的胜利动效。未将待判用途的素材算作已复原。|

三项均为无需语言副本、全零声轨的 NONE。SHA-256、替换前后绝对路径、成片总帧与准入状态见 `D:\magia\MyProducts\casino\magireco_corrected_research_20260612\native416_first_watch_revision_v401_20261213\FIRST_WATCH.csv` 及同级 REVISIONS.csv。三项为清单直接引用，不再复制视频。没有修改 v23 的 CURRENT_REVIEW、旧清单、原件或既有人工状态。原 1/2/3/5 及 23–28 组的 30 个文件仍暂缓。P16、P17、P18 与新清单中的**组号**不是一个编号体系；P16–18 仍隔离。未进入上传、人工批准或 with-BGM。

v23 的 35 组、79 个入口及原始哈希、硬链接，和新清单 25 个实际文件分别核验。清单 SHA-256 `D9F8E613B9BF64556A208AC7FCA18C4A62D36A1469BAECD834A3122CD0E1E050`；记录的 SHA256SUMS.txt `64C6045836EE9319003F96064295A3AC1558923C59B7336122DC6B81BB9DDACB`，5 个成员、98 项输入。执行 `python -B -m tools.frida_runtime_probe.build_native416_first_watch_revision <研究根> --mode verify`，预检、首次写入及复核摘要相同。定向 413 通过；全仓 `Ran 1544 tests in 67.585s`、`OK (skipped=4)`。

清单写入采用同目录临时文件和不覆盖已有名称的硬链接发布，不改影音。回退直接使用同目录 `REVIEW_v23_25groups_skip_01_02_03_05_23_to_28.m3u8`，无需还原媒体。
