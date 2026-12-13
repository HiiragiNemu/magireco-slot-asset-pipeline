# v367 · 第 28 组里见灯花演说：短版是同源前缀，不是新增演说

## 人工首看

在研究根 `D:\magia\MyProducts\casino\magireco_corrected_research_20260612` 打开
`manual_review_native416_authoritative_longforms\REVIEW_v23_30groups_skip_01_02_03_05_28.m3u8`。
按原组号选 30 份（17 ZH、11 NONE、2 素材），140,301 帧，共 1:17:56.700。
v23 仍有 35 组 79 个文件；跳过 01 丘比新闻、02 外送、03 牧场、05 香蕉船与 28 演说的全部 15 个文件。
其余 64 个文件并非 64 部内容。首看清单只是减少首次播放次数，不是人工通过或投稿许可。
旧版 31 组列表仅为历史记录。无需移动、删除、重命名或复制 MP4。

## 第 28 组为何暂缓

|颜色|短版在旧片起点|保留的长版起点|相同来源与逐帧请求|旧合辑短版另加尾帧|配音 / 音效|
|---|---|---|---:|---:|---|
|白|002，11.200 s|004，20.167 s|240 帧|29 帧|5370 / 864|
|红|011，40.167 s|003，30.167 s|100 帧|128 帧|5371 / 865|

沿 v23 → v334 直拷记录 → 逐采样混音 → 原始制作与事件清单追溯。两对分别核对了三个原生播放宿主、
来源 SHA-256、帧号、播放范围、语音与音效的采样位置及长度、日中字幕页。全片 25 条保留声音均核对，
每个语言的 ASS 有 18 条。三版完整解码，PCM 哈希相同；短版和长版相应区间的音频余弦相似度分别约
0.99952 和 0.99683。解码回放是交叉检查，非归并依据，也不表示两个 MP4 片段字节相同。

从已绑定的游戏库读取 DirInfo kind 42 的 22 行、198 格，75 个有效引用覆盖 12 个事件。
短版剪切时长和长版确实不同，末帧延展属于旧合辑，不据此声称游戏也停顿了这些帧。
在内容索引中将 002 映射到 004、011 映射到 003 后，22 行的内容顺序均可保留，原始事件和原始剪切长度仍单列。
草案从 12 章减为 10 个内容单元，可能省去 340 个同源画面帧和 157 个延展帧，
即由 2,734 帧（91.133 秒）变为 2,237 帧（74.567 秒）。**没有替换成片**。
重新放行前需核对保留的长版及新接点的最终音画、字幕、尾帧和路径覆盖。

## 复现与撤回

```powershell
$r = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
python -B -m tools.frida_runtime_probe.audit_ac0917_longform_prefixes "$r" --mode preflight
python -B -m tools.frida_runtime_probe.audit_ac0917_longform_prefixes "$r" --mode save
python -B -m tools.frida_runtime_probe.audit_ac0917_longform_prefixes "$r" --mode verify
```

仅在 v23 和已绑定的 v359 存在时重放，CURRENT 指向或源哈希有变则停止。报告位于
`native416_ac0917_prefixes_v367_20261213`，记录 127 个输入绑定；`PAIRS.csv`、`PLAYBACK.csv`、
`COVERAGE.csv`、`FIRST_WATCH.csv`、`HOLDS.csv`、`SUMMARY.json`、`INPUTS.json` 已逐项回读。
清单 SHA-256：`A17654B8AB37B34976D9F8965D1F49E02F81CBE7A4D3307AD420F6E489E77CA4`。
报告 SHA256SUMS.txt 的 SHA-256：`284576ED5CA523BD77E1F678D348A74A8D2F55D9FD0F33C63D9C567D548B8C7A`。

定向 217 项通过。全仓 `python -B -m unittest`：1,348 项，1,344 通过、4 跳过。
如需撤回列表，仅停止使用该 M3U8。v23、旧列表和原始证据均未变；撤回列表不会解除任何暂缓项。
