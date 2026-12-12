# 2026-12-13 · v21 七组音轨复查与设备 3 观察

后续 [ADB 显示屏配对与第二场景核查](2026-12-13-native416-scene-clocks-and-adb.md) 已取得可判读的片头画面。下文黑屏只描述第一次观察。

只用 `D:\magia\MyProducts\casino\magireco_corrected_research_20260612\manual_review_native416_authoritative_longforms\CURRENT_REVIEW`。
按 `ONE_PER_GROUP.csv` 数据行从 1 编号，非投稿 P 号。35 组 79 文件；22 组首看 ZH，另 11 个 NONE 和 2 个素材。
每组选一个共 5,591.7 秒。没有新增作品、分支短片、上传或继承人工批准。

## 新旧对照

重混七组的 NONE/JA/ZH；21 份 H.264 码流保持不变，ac1102 仍绑定 v296 的两份修订字幕。
另 58 份继续指向相同原件。下表列的是旧 AAC 解码峰值所在时间，不表示发生了相同时长的听感故障。

|组|系列|旧最大峰值时间（秒）|解码峰值：旧 → 新|旧越界声道采样值|
|---|---|---:|---:|---:|
|1|ac7205 丘比新闻与抉择|25.679|1.06602 → 0.78471|8|
|2|ac1103 外送修行|8.813|1.02092 → 0.79467|4|
|3|ac1102 菲莉希亚牧场|42.714|1.03762 → 0.76492|24|
|5|ac1104 香蕉船对决|125.122|1.06690 → 0.77156|18|
|6|ac1101 沙奈猫锅挑战|1.607|1.10194 → 0.76451|12|
|7|ac7206 阿莉娜绘画|0.014|1.42785 → 0.78502|8|
|8|ac7210 火箭突击|10.151|1.05668 → 0.79523|21|

1. **复现旧过程。** 98/98 段和 7/7 整片旧浮点 PCM 哈希与历史 QA 一致。旧限幅器的前瞻带来 239 个采样、约 4.98 ms 的延迟，
   不是 239 帧，也不是 P16 的父子偏移。旧 AAC 浮点解码有 95 个声道采样值超过满幅，转成 16 位时到达上下限。
   这与 [v20 的中间段整数削波](2026-12-12-native416-v20-audio-and-endings.md)不同；不是 95 个事件或 95 次可听故障。
2. **修订与门禁。** 实际重混从 193 份不同 OGG 重建，按每片统一增益 `min(1,0.8/peak)` 留出余量，不对已有成片衰减。
   11 份常规解码比源终点少 128 采样、1 份多 987，按原始终点、前导长度及波形前缀校验；其他差异一律报错。
   另在通用制作器补偿限幅器前瞻并取消自动增益；在 `volumedetect` 的 16 位转换前检查浮点峰值、NaN 和 Inf。
3. **时间依据。** 175 次对白中 170 次取已证明的父帧（30 fps、每帧 1,600 采样），5 次取 ac1103_013 同次运行毫秒。
   后者另外保留 2 次 SE，排除音乐 229/554。七组共 145 次 SE，13 个 BGM 引用不入混音。
   ac1104_017 的 req6214、req2677 分别是第 159 和 302 帧，不能互换。未把 child-local 当全局时间。
4. **从入口反查。** 79/79 源文件与审查硬链接匹配，帧长与分包时钟复核通过，35 条不同 AAC 解码无越界，最高 0.982131 以下。
   v317 六个已知音乐模板无命中，阳性对照 551/552 为 0.973299/0.985953。这不排除未知音乐。
   v319 按制作时间表重建目标 PCM、逐次扣除其他声源并检查相关峰。320 次中 9 次为全静音 SE，
   311 次非静音的最佳匹配均为 0 采样偏移。其中 307 次相关度不低于 0.95，以下四次低于该值，保留人工判断。
   这是 AAC 与制作时间表相符的证据，不是游戏实际触发、响度或口型正确的证明。

|建议复听|内容|相关度|
|---|---|---:|
|第 6 组 00:00–00:07|ac1101_001 开场 SE 1035、对白 4310（00:00.033–00:00.822）是否彼此遮盖|0.942247 / 0.949719|
|第 6 组 00:32.500–00:37.181|ac1101_007 SE 1047 与效果、对白的层次|0.948540|
|第 3 组 01:49.867–01:58.533|ac1102_014 SE 1068 与三次对白、听写字幕衔接|0.931414|

## 动态观察的边界

设备 3 后续只用 ADB；每次核对设备、包、PID 和显示屏，若其他游戏前台或画面无有效信息则不盲点。
本次 `127.0.0.1:16480`、`com.universal777.magireco/.SlotMainActivity`、PID 35147、逻辑屏 13 均为当次观测值，禁止下次直接复用。
SurfaceFlinger 排队约 59.94 Hz，不等于成片帧率；AudioFlinger 有 48 kHz 立体声活动记录，随后处于待机。
定向 ADB 截图 2160×3840 的 RGB 各通道均为 0，录屏没有可用帧。没有由此判断已进入哪条演出。
第 1、8 组停声时刻，第 25–27 组 66 处共享尾段对照，P16–18、仅子时钟的事件均不因本次结果放行。
v318 原生 416 仍是 116 个系列：35 待审，56 待代码审计，20 待分类，5 隔离。其他尺寸和 with-BGM 独立计算。

## 复核与回退

以下命令使用既有输入和输出，不重编码、不重新发布；v318 已有结果按校验清单核对。
定向 `Ran 237 tests … OK`；全仓 `Ran 1158 tests in 78.625s`、`OK (skipped=4)`。
实际发布前 `PASS_DRY_RUN groups=35 editions=79`，随后 `PASS_PUBLISHED groups=35 editions=79`、`current_updated=True`。
已保留 v20 及旧联接。`ROLLBACK.ps1` 用隔离目录及空白联接替换根路径演练，
输出 `ROLLBACK_CURRENT_LINK_COMPLETE`。未在线回退，当前仍指向 `authority_v21_35families_20261213`。

```powershell
$r = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
python -B -m tools.frida_runtime_probe.repair_native416_mix_headroom "$r" --mode verify
python -B -m tools.frida_runtime_probe.repair_native416_limiter_clock "$r" --mode verify
python -B -m tools.frida_runtime_probe.audit_native416_limiter_release "$r"
python -B -m unittest test_native416_limiter_clock test_native416_mix_headroom
python -B -m unittest
```

|D 盘研究根下目录或仓库计划| SHA-256 |
|---|---|
|v21 计划 `native416_authoritative_longform_review_hub_v21_20261213.json`|`E0A3CE5CD6AD0A9352BF03B401AF405432FECECAB082A9297176572F003EEE8A`|
|v21 `HUMAN_REVIEW_INDEX.json`|`748A23F3769B3C5F87E732861E41082DA0B10C7B9BD12E15B455BEFFC0E74F93`|
|`native416_bgm_screen_v317_20261213/BGM_SCREEN.json`|`E06A13C3DAD7F1569192D492BCD5BB846BBE7D835104CB85E725777968354BEE`|
|`native416_review_coverage_v318_20261213/SHA256SUMS.txt`|`F0E52A70972606F3B4C5C2CB18BB9AB04E04603407C600DAAC72D6B600A7BB9E`|
|`native416_final_audio_recheck_v319_20261213/SHA256SUMS.txt`|`FC47368A0A3F9CFBB6E9472B58EA27746899D016D0B4491BA39FD7339445D134`|
|`native416_device3_av_observation_20261213/SLOT_AV.json`|`C18D7524F88796C96F3C7A615C961A2A19EE08FE2977CE3AA8FD83E96393A68C`|

七份 `no_bgm_editions_v316_native416_limiter_clock_20261213/<系列>/PRODUCTION_VERIFICATION.json` 的哈希由 v21 计划逐一指定。
每个目录包含独立 `SHA256SUMS.txt`；v319 的 `RELEASE.csv`、`TRACKS.csv`、`CUE_CHECK.csv` 分别列出文件、声轨和采样位置。
