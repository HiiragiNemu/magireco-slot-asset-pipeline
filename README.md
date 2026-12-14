# Magireco Slot Asset Pipeline

基于游戏静态代码、资源引用和运行时证据，还原 MagiaReco Slot 的动画、对白、音效与字幕，
形成**原生分辨率、内容穷尽且不重复的场景长片／素材合集**。

这不是仅按文件名拼接视频的工具，也不以逐局触发全部演出为目标。代码分析用于确定内容全集、
分支、层级和调度规则；有限动态采样用于验证仍有疑问的时序与参数。

## 当前状态 · 2026-12-15

- **制作已暂停，最新交付仍为 v438。** 本地交付目录 `manual_review_native416_authoritative_longforms\DELIVERY_v438_30groups_20261214` 内有 30 组、62 个文件。打开 `00_每组只看一次.m3u8`，或从 `01_按组查找.csv` 选择语言。仓库仅同步代码、测试与研究记录，不包含媒体。
- [小丘比动作与大小轮盘 v441–443](docs/research/2026-12-14-ac0912-guide-edit.md)：已核 244 条选择记录，完成主体剪辑方案。日文试片未通过字幕清晰度检查，中文版未编码，不计入交付。
- **[人工首看 v438](docs/research/2026-12-14-native416-story-clock-review.md)**：打开 `manual_review_native416_authoritative_longforms\REVIEW_v438_30groups.m3u8`。30 组各选一份，56:54.867。已看 v435 的只复看第 09–15 组。自动检查不是人工批准。
- **[逐组说明 v439](docs/research/2026-12-14-native416-release-backlog.md)**：第 01、02、03、05、23–28 组暂缓。原生 416×232 的 116 个来源系列中，30 个首看、10 个暂缓、53 个待代码复核、18 个待分类、5 个隔离。不能把这些数字直接换算成剩余影片数。
- [高清来源检查](docs/research/2026-12-13-slot-native-resolution.md)：本地 main 与 patch 的 7,801 个视频条目没有 720p 或 1080p。结论不适用于其他发行版本或制作母版，不做放大。
- 唯一开发及默认分支：`codex/corrected-runtime-pipeline`。本项目不另开分支或 PR。后续变动以[项目状态](docs/PROJECT_STATUS.md)顶部为准。

### 历史检查点（数字与操作入口只对应当时版本）

- [v377 第 24 组《女王熊袭击》内部对照](docs/research/2026-12-13-ac6007-editorial-control.md)：开场补全 1034，三种胜利的共同音效只混入一次，保留不同结果。84.067 秒，三版；原生停声时点与效果仍有疑问，不替换验收片。

- [v376 全部 35 组的章节次序复核](docs/research/2026-12-13-native416-release-order.md)：对应 880 条选择表记录。第 03、23、26、27 组共 112 条可通过重排纠正，第 25 组另有 21 条回到片头。均已在暂缓名单中。首看的第 07、08 组只验已收录内容，不包括暂缓的玩法或 512 分支。

- 第 23–28 组的旧合成沿用了源视频解码时间戳的跳变，已逐段比对 324 个剪辑单元。第 23–27 组的[字幕边界复核](docs/research/2026-12-13-native416-ass-grid.md)另有 68 处需调整。暂缓这六组的所有版本，等叠层、底图和字幕一起核实后再交验，不覆盖旧片。

- [第 23 组《Magius 作战会议》](docs/research/2026-12-13-ac4903-editorial-control.md)：旧片 7 条路线倒序，修订对照 22/22 保序。三个轮盘入口共用一段音效，内部长片 125.500 秒。[第 24 组](docs/research/2026-12-13-native416-branch-edits.md)的 5 条路线没有逆序，但胜利画面与声音不能按同一点裁掉。两组都未替换验收版。

- [第 25–28 组按钮底图复核](docs/research/2026-12-13-native416-button-background.md)：32 次在入口重置剧情层，94 次未重置。第 27 组有 13 段仅在固定前段末帧时才重复；先确认前段是否仍在播放，不据此删片。

- [第 28 组《里见灯花演说》](docs/research/2026-12-13-ac0917-editorial-control.md)：内部对照由 91.133 秒缩至 67.100 秒。保留不同音轨的开头，合并重复尾段，补入源片的 50 帧。按钮底图与音尾尚待验证，不替换验收版。

- 第 1 组[四对新闻对白](docs/research/2026-12-13-ac7205-shared-dialogue.md)虽重复，音效却有差异。第 2、3、5 组[复活段接续](docs/research/2026-12-13-native416-request-policy.md)仍缺同次播放证据。以上均未换片。

- [v358 对照三组 12 个入口](docs/research/2026-12-13-native416-variant-entries.md)：牧场与香蕉船的短、长入口从首帧就不同，不能套用外送的剪法。

- **[v356 合并外送修行入口](docs/research/2026-12-13-ac1103-shared-entries.md)**：[逐层核查](docs/research/2026-12-13-ac1103-layer-coverage.md)覆盖 35 个已绑定来源。此前只找到 230 帧共用尾段，补查两段开头后共 290 帧。1 组 3 版内部对照，92.700 秒，未替换 v23。

- **[v354 两段历史设备录屏复核](docs/research/2026-12-13-ac1103-device-comparison.md)**：外送修行胜利标记出现后，516 个采集画面都更接近新版。录屏无音轨，仍待查普通胜利两句对白的共同时间基准。另见 [v353 影片名与实际打开的区别](docs/research/2026-12-13-native416-movie-lookup.md)。正式入口仍为 v23，不以内部对照替换。

- **[v352 外送修行整片对照](docs/research/2026-12-13-ac1103-dual-stream.md)**：31 条路径归入 13 章。修正了旧滤色造成的标题与胜利标记失真，查出四个入口有两段相同的音画字幕，合计 230 帧，起点在对白中间。三版仅供内部比对，不替换 v23。第 1、2、3、5 组暂缓验收与投稿。

- [v351 四组图层复核](docs/research/2026-12-13-native416-layer-geometry.md)：18 次小尺寸叠层应铺满整幅画布；阻止 18 个已确认的旧颜色文件再用于滤色。香蕉船对决两处上层完全不透明，不应按半透明效果混合。

- **[v350 外送修行：两段旧片长沿用了被排除的音乐](docs/research/2026-12-13-native416-retained-tails.md)**。ac1103_006、_013 的原混音排除了 request 229，但尾段仍随音乐计时。共 42 帧包含不同的叠层组合，不直接剪掉；旧流程已阻止再次放行。v23 未替换，第 1、2、3、5 组先跳过。

- **[v349 场景和影片分别循环](docs/research/2026-12-13-native416-player-loops.md)**：复核 32 章的 58 个场景键、150 处影片引用。13 章的剪辑计划与默认调度取帧不同。第 5 组复活段不再允许按旧方案保持末帧重制；四组 12 个文件的精确暂停清单见报告。

- **[v346–348 暂缓第 1、2、3、5 组验收](docs/research/2026-12-13-native416-overlay-cadence.md)**：旧叠层有帧取样错误，涉及 4 组、32 章。新合成器通过编号帧对照；v23 的 12 个关联文件尚未替换，请先跳过。第 5 组另有 18 帧超出源时长，需查明游戏如何处理。

- **[v345 场景查找修正](docs/research/2026-12-13-native416-archive-index.md)**：按原生组名查包而不是启动序号，找回 v344 未定位的 626 条引用。复核 9,082 处原生 416 电影层与当前 79 个文件，未发现由本次选组错误导致的换片需求。另有 125 个来源缺直接主场景引用，仍待查。

- **[v23 故事长片去重与复看位置](docs/research/2026-12-13-native416-story-dedup.md)**：当前 35 组、79 个文件，按组先看一版共 87:56.267。第 9–15 组更新 21 版，按原始画面和单事件音轨去掉 14 个重复尾段，每组一版共少 5:15.433。其他 58 个文件沿用。组数不等于库存已穷尽，全部仍待人工播放。

- **[v22 画面和字幕修订](docs/research/2026-12-13-native416-presentation-grid.md)**：原入口已更新。13 组换了 29 个文件，其余 50 个沿用。第 6 组恢复暗转和提示暗部，第 2、5、6 组去掉剪辑引入的 20 对字幕重叠。79 个文件均按 30 fps 逐帧回读，音频码流未改。仅供审看，不代表实机口型或所有层的时序都已证实。
- [修订前的设备 3 实测、透明度与字幕复查](docs/research/2026-12-13-native416-adb-alpha-and-pts.md)：v21 的时间戳、字幕及双流对照。

- **[旧片叠层与隔离对照](docs/research/2026-12-13-native416-adb-and-overlay-recheck.md)**：第 6 组 00:41.533 的提示丢失暗部，00:53.700 的暗转未生效。已阻止旧渲染器按同一方式重做这两章，暂缓定稿。第 1、2、3、5 组同类叠层待核。P16 隔离对照已补 3 个续句；P16–18 均未放行。设备 3 再次用 ADB 验证待机片段，不算剧情验收。
- **[实机采集、第二场景与隔离片复查](docs/research/2026-12-13-native416-scene-clocks-and-adb.md)**：已用 ADB 验证设备 3 的片头播放顺序与方向。当前第 2、3、5、6、8 组有 12 处效果取舍待核，特别是第 6 组 00:41.533、00:53.700。P16 后期修订仍漏 3 条续句，P16–18 继续隔离。未换片。
- **[v21 七组旧长片音轨复查](docs/research/2026-12-13-native416-limiter-and-runtime.md)**：第 1、2、3、5、6、7、8 组共 21 版只换音轨。其余 58 个文件沿用原件。优先复听第 6 组开头、00:32.500 和第 3 组 01:49.867。
- **[旧成片复查及处置表](docs/research/2026-12-12-final-media-recheck.md)**：旧 P11、P13、P24 和外送修行混入 BGM，旧 P14 有整段重复。不要按历史批准直接复用。
- **[v20 音轨修订与公共尾段复核](docs/research/2026-12-12-native416-v20-audio-and-endings.md)**：第 27 组旧混音有 201/220 段发生削波。第 24、27 组从原声重混，第 19 组修正静音轨。仅替换 7 个文件，画面与章节未改。第 25–27 组暂不定剪。
- v23 历史入口有 35 组、79 个文件。后续暂缓 10 组，替换 6 组的首看片，新增 3 组。其他尺寸及 with-BGM 不在此统计中。
- [v308 全量片源复核](docs/research/2026-12-12-native416-source-bindings.md)：3040 个名称，2939 种原包。
  长名称解析修正恢复 48 个片源的父引用。外送修行与香蕉船相关 11 段已在长片中；
  另有五个候选系列的 24 项待核对，尚不能判为漏片。
- v19 仅新增第 35 组 [ac4913 倒计时三结果合集](docs/research/2026-12-12-native416-countdown-and-boundaries.md)。
  无对白；公共倒计时一次，发展、WIN、麻美告知各一次。保留完整音效的剪辑时长不代表游戏实机时长。
- v18 只替换第 3 组菲莉希亚牧场的 JA、ZH，给 4 处已有语音补听写字幕。未改音轨或 NONE。
  请复看 1:28.933、1:51.500–1:54.641 和 1:58.800–2:10.087，尤其是最后两句的衔接。
  见[牧场字幕来源与验收限制](docs/research/2026-12-12-native416-standby-and-shutter.md#v18-牧场听写字幕)。
- v17 修复第 4 组 ac0908 的 PREMIA 漏音：1:48.100 鹤乃的语音已加回三版，未重编码画面。
  v16 比 v15 只新增第 34 组普通待机素材 ac4001。五段完整源片共 1,219 帧，不代表单局时长。
  29 处快门和另 9 处同声道音效中，36 处在预计切换后仍检出旧声，另 2 处待核。
  [60 Hz 音效时钟和 v18 实测边界](docs/research/2026-12-12-native416-dispatch-clock.md)；未按推算切尾。
  见[父场景时序、成片语音复核和待验区间](docs/research/2026-12-12-native416-standby-and-shutter.md)。
- 已修复 ac0005 标题音效、ac0908 / ac0911 的结局画面与重叠区，以及 13 组的音频时间轴。
  [前期时钟复核](docs/research/2026-12-12-native416-review-and-sample-clock.md)。
- v12 至 v15 修订第 22 组 ac0911 和第 26 组 ac4902。前者移除两处 BGM 并校准对白、
  音效起点，后者移除三处重复快门。详见[复听时间与验证范围](docs/research/2026-12-12-native416-slot-overlaps-and-bgm.md)。
- P16／ac6003、P17／ac6004、P18／ac6005，以及未闭合的 child-local → event-global 时序继续隔离。
  旧 v24/v25 的 QA、旧 READY 数字或历史人工批准不能自动外推到后续重建版本。

详细状态以 [PROJECT_STATUS](docs/PROJECT_STATUS.md) 顶部为准；
整合范围与原始资源保留理由见 [2026-10-03 整合记录](docs/research/2026-10-03-backlog-integration-and-source-retention.md)。

## 内容与验收标准

1. **穷尽独立内容，而非累加文件数量。** 同一场景／剧情的入口、选项、互斥结果均需纳入覆盖表。
   互斥分支可按可理解的顺序整合为一部长片，但不冒充游戏原生单局；同一内容只出现一次，
   保留其所有事件／来源映射。音频、字幕或有效画面不同的版本不应误判成重复。
2. **长片优先。** 事件短片用于来源、QA 和复现，不默认作为独立剧情产品交付。
   分离路线版须有项目所有者的具体需求；纯素材按其真实组件用途保留，不因短或叠加后才可见而丢弃。
3. **原生画布。** 优先 416×232 的 Slot 演出；512×288 等较低优先级记录后排队。
   不 upscale，不按尺寸强行拉伸或机械拼接；多层组件必须有 composition plan。
4. **音画字幕证据。** 层区间、父子实例化偏移、循环、尾帧、对白、SE、字幕和累计时间轴必须对应。
   child Z2D 的局部帧号不等于父事件全局时间；缺少依据时保持阻断，不靠目测统一平移。
5. **语言与音频轨分开管理。** 剧情按实际内容提供 NONE／JA／ZH；无语言差异的纯视觉／无声素材
   只保留一个无语言后缀的文件，不制造三份 `__none`／`__ja`／`__zh` 包装。
   同哈希审查一次，确需跨目标使用时以可追溯别名处理。
6. **人工批准绑定精确文件。** 自动 QA、人工播放通过、可投稿、已投稿、隔离是不同状态；
   批准必须绑定具体文件和 SHA-256，不因同 family 或相同字幕轨名称而扩展。

### no-BGM 与 with-BGM

- **no-BGM**：有意排除 BGM，保留已证明的对白与 SE。使用代码导出的音频总线／请求身份，
  不把未知声音猜成 SE，也不声称游戏原本无 BGM。
- **with-BGM**：独立证据门控轨。曲目身份、入口相位、音量、fade／duck／stop、来源哈希和
  事件／路线时间线闭合后再进入正式生产，不用猜测音轨填补缺口。
- 保持原生分辨率与合理码率，交付视频 30 fps、H.264；有声输出使用 AAC 48 kHz stereo。
  无声纯素材不为凑规格添加无意义语言音轨。

### 人物身份与翻译

黑羽（黒羽）、黑（黒）、黑江（黒江）是三个角色。`speaker_code=kuro` 有上下文歧义，
不得全局映射；`kuroe` 是黑江。使用
[精确身份覆盖表](tools/frida_runtime_probe/speaker_identity_overrides_v1.json)，未闭合的 `kuro` 不加人物名前缀。
黑江及八千代对环彩羽的对应「環さん」称呼按已确认规则译为“环同学”。

## 人工审查入口（本地 D:）

用支持本地 M3U8 的播放器直接打开以下文件。播放清单指向已校验的 MP4，不复制媒体：

```text
D:\magia\MyProducts\casino\magireco_corrected_research_20260612\manual_review_native416_authoritative_longforms\REVIEW_v422_28groups.m3u8
```

研究根下 `native416_ac5101_transformation_collection_v422_20261213\FIRST_WATCH.csv` 可查每组文件、哈希与证据位置。
同级的 `manual_review_native416_authoritative_longforms\CURRENT_REVIEW` 是 v23 历史目录。内含已暂缓和已修订旧版，也不含新增的三个组。其布局如下：
按 `ZH`／`JP`／`NONE` 查看 `story`、`routes`、
`gameplay_effect`；纯素材集中在 `MATERIAL`。MP4 平铺，不要求人类逐个进入 family/event 目录。
该批次使用同盘 NTFS 硬链接，不另复制媒体。`JP` 是目录显示名，对应计划中的 `ja`。

同一硬链接请只读播放；原地修改会改到生产源。GitHub 不携带这些本地视频。
旧 `CURRENT_NATIVE416_EXHAUSTIVE.json`（v144）、`CURRENT_PRODUCTION.json`、`00_BILIBILI_统一入口` 只保留来源意义，
不应与本页入口混用。新增内容先更新绑定清单与统一索引，不另造零碎人类审查入口。

## 仓库与本地数据的边界

| 保存位置 | 内容 |
| --- | --- |
| Git / GitHub | 分析与构建脚本、测试、轻量研究文档、composition / production plans、精确覆盖和来源指纹 |
| D: 原始资源目录 | 官方 APK／OBB、CRI、native SO、解包表与源媒体；不作为 Git 大文件上传 |
| D: 版本化研究／生产根 | runtime 证据、manifest、QA、原始单事件及候选成片；保留来源关系与隔离状态 |
| D: 集中审查入口 | 以首看清单引用成品，历史硬链接视图保留；不另复制媒体 |

本机工作树：

```text
D:\Codex\State\worktrees\2fe8\com.universal777.magireco-Ga9DaxEd9F9Lqn9OVKVSfw==
```

旧主目录仍包含原始输入和共享 `.git`，不是可整体删除的过时仓库。
旧拼接成片／分类结论可以失去当前权威性，但原始 OBB／CRI／SO 不因目录日期早而失效。
A: RAMDISK 不作为当前输入、生产或证据保存位置。不自动创建整仓／整盘备份，也不自动上传 Bilibili。

## 开发与复现

先看 [输入与复现指南](reproducibility/README.md) 和
[核心交接](docs/HANDOFF_NEXT_AI_MAGIRECO.md)，确认具体计划、源指纹和隔离边界。
[字体依赖](reproducibility/fonts/README.md) 独立锁定；本地字体缓存不是无用媒体副本。
历史工具链锁和输入指纹是对应检查点的记录，不应覆盖当前已经验证的环境。

在已配置依赖的工作树中运行全仓回归：

```powershell
$env:PYTHONDONTWRITEBYTECODE = '1'
python -B -m unittest
```

生产实现及探针位于 [tools/frida_runtime_probe](tools/frida_runtime_probe/)。
运行时操作只验证静态预测的具体问题。设备 3 只用 ADB，先核对序列号、前台包和显示屏；不操作电脑桌面，不盲点。
先核对 Slot 的 exact-hash SO／IDA 会话和实际进程，
使用 ADB 确认的数字 PID、单会话、不显式 unload 的策略。旧 `--usb`／进程枚举／双会话示例
不作为当前操作入口，也不操作其他正在运行的游戏。

## 研究导航与历史边界

- [v23 原生 416 审查计划](tools/frida_runtime_probe/series_proposals/native416_authoritative_longform_review_hub_v23_20261213.json)
- [ac0908 历史复核（结局映射已被 12 月记录纠正）](docs/research/2026-08-24-ac0908-exhaustive-authority-after-reverse.md)
- [ac1102 旧长片与新内容全集复核](docs/research/2026-08-24-ac1102-legacy-longform-code-authority.md)
- [ac7205 代码权威与长片重建](docs/research/2026-08-24-ac7205-code-authority-and-v150-production.md)
- [原生 416 静态来源全集构建器](tools/frida_runtime_probe/build_native416_static_source_universe.py)
- [ac0005 标题 SE 修正计划](tools/frida_runtime_probe/series_proposals/ac0005_title_audio_v261_20261212.json)
- [研究记录目录](docs/research/)

带日期的报告保留其当时观察，不因本页更新而重写成今天的结论。
旧 `main_video_NNNN_candidatesX` 拼接、motion/static 分类、1080p upscale、旧全局人物映射，
以及早期 `NEXT_STEPS`／`OFFICIAL_EVENT_PIPELINE`／`BILIBILI_PRODUCTION_WORKFLOW` 的命令
均不作为当前生产指令。需要复现历史实验时，应使用该检查点的完整来源合同，而不是从旧说明中摘一条命令直接运行。
