# v427 · 时间停止与鹤乃的异变：一个新的审查组

首看：`D:\magia\MyProducts\casino\magireco_corrected_research_20260612\manual_review_native416_authoritative_longforms\REVIEW_v427_29groups.m3u8`。
[上轮](2026-12-13-ac5101-transformation-collection.md)的 28 组路径和 SHA-256 均未调整。看过上轮只看最后一项（编号 39），无需重新播放 29 组 50:23.633。ZH 15、NONE 12、纯素材 2。

## 新增审查

`D:\magia\MyProducts\casino\magireco_corrected_research_20260612\native416_ac7108_story_review_v427_20261214`

- `焰的时间停止与鹤乃的异变（双章合集）_ac7108-ac7109__zh.mp4` 是首看；同目录另有 `__ja.mp4` 和 `__none.mp4`、两份 SRT。原生 416×232、30 fps、H.264、AAC 48 kHz 双声道。4,012 帧，2:13.733。原声无字幕版不是静音版。
- [v426 依据](2026-12-14-ac7108-story-coverage.md)：调度名 ac7108 和素材名 ac7109 只占一个系列。七条源片合为两章和一秒结尾；仅跳过精确重复且混音为零的第二份尾部。保留首圈独有部分、对白完整尾音和两个 SE，有意排除 BGM。播放到文件结束是本次剪辑选择，不冒充实机停止点。未新增短片。
- 请查开头两声招式的中文译法及 5.400 秒交叠、1:06.967 转章、1:09.933–1:21.967 鹤乃与八千代的声音、字幕与画面、2:12.733 尾卡。10 组父层时间窗，JA、ZH 各 580 个有字帧；中文字幕仍是草案。静态父层已绑定，实际 @MSR 接收方、停止条件未实测。
- **不投稿、不替换任何已发分 P**。目标仅作识别：ZH BV13bKN6nEsd、JA BV1zQKN6eEC6、NONE BV1rUKN6iEcj；候选标题“焰的时间停止与鹤乃的异变 ac7108 / ac7109”。自动通过，尚未人工验收。保留 10 组暂停和 5 组隔离，ac5101 仍只涵盖变身，不计 35 个待核对光卡事件。

## 回读

`python -B -m tools.frida_runtime_probe.build_ac7108_story_review $r --mode verify`；新环境先 preflight，生成使用 save。源输入与 28 组审查记录均签名核对。退回时重新打开 v422 的 REVIEW_v422_28groups.m3u8，原清单和媒体都在原处。

- 第一轮均匀 CRF 15 使 NONE 第 2286 帧与上一帧相同，未发布。仅保护 2272–2303 帧并在 2286 帧加关键帧。三版最终逐帧变动丢失 0、强变化歧义 0，7 段边界逐项核验，3 个书签均可精确定位。
- AAC 数据和显示时间戳分别跨三版一致；章节最低音频相关度 0.999407，对白所在混音窗口最低 0.998955；六个已知 BGM 模板最高 0.119681（阈值 0.35），只是辅助检查。原始对白、音效请求集合由 v426 复算。
- 84 个绑定输入、14 项输出；SHA256SUMS.txt `B446478912DD0ADBE09E154A5D6E9EBD6AA82AE1CCF4E4DC99FA61CB9119DF43`；播放表 `A986E440ABEF6EDA45AAF77B2918FEECAB9CD7E6FA2C94286973A0138C2DE003`。定向 539 通过，全仓 1,670 项，1,666 通过、4 跳过。
