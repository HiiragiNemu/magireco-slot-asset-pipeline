# v350 · 外送修行：音乐从混音中排除了，章节仍沿用了它的结束点

**第 2 组 ac1103（外送修行）继续暂停定稿。** v23 保留原貌，不要把旧 18 秒片段单列为新成果。现在的目标是恢复各事件有效画面和声音，再按不重复的内容合并，而非把实际游玩时长或旧片时长当作目标。

## 结论与边界

[上一轮](2026-12-13-native416-player-loops.md)的 32 章里，2 章的 content_end_ms 晚于画面首次播完、保留音频和字幕三者的最晚时间。复核 2 份原清单、安装包对应的 SOUND_DIVIDE_TBL 和 14 个请求记录：音效与对白共保留 12 次，另 2 次 request 229 / sound 554 的总线值均为 0（BGM），不在 no-BGM 的保留清单中。两次均为同一来源，均核对原始 OGG 哈希。旧生成器文字误写成 _012 和 _013，已改为逐事件核验 **_006 和 _013**。没有把无字幕、未识别声音当作音效。

|章节|画面各层首次播完|保留音频结束|排除的音乐结束|旧章长|静态片段长|旧章超出首次播放的区间|
|---|---:|---:|---:|---:|---:|---|
|ac1103_006|359 帧|9.646 s|8.254 + 4.654 = 12.908 s|388 帧|400 帧|全片 [2284,2313)，01:16.133–01:17.100|
|ac1103_013|527 帧|14.733 s|13.333 + 4.654 = 17.987 s|540 帧|518 帧|全片 [3101,3114)，01:43.367–01:43.800|

两条旧章长都等于排除音轨的结束时间向上取整到 30 fps。修订来源记录明确标注删除 BGM 后保留帧数。上述 29 + 13 = 42 帧（1.4 秒）不是 42 个应删除的重复帧：

- 这些计划位置上，各层所用单个源帧都出现过；但它们同时出现的组合不同于首次播放，NONE 成片解码后 42 帧的 YUV 也各自在整片只出现一次。叠层自身仍有 [v346 时钟问题](2026-12-13-native416-overlay-cadence.md)，不能凭片中像素不同就说有新镜头。
- _006 的 388 帧比静态片段短 12 帧。_013 的 540 帧比静态片段长 22 帧，但胜利标记首轮到第 527 帧才完整。按静态片段直接切到 518 帧会少 9 帧初次画面，按已删除音频补到 540 帧也缺少独立理由。按单局能否播放、素材首轮覆盖和长片可读性分别核验。
- NONE、JP、ZH 的解码 PCM 完全相同。按每帧 1,600 个双声道采样位置取 3,114 帧；排除解码尾部 384 个采样位置。_006 在保留音轨结束后，157,792 个采样位置中前 157,666 个为零，最后 126 个峰值为 93/32768；_013 在保留音轨结束后 156,816 个采样位置均为零。这个检查不判断混音中低电平信号的来源，也不把静音等同于漏对白。

## 防止旧方案再次进入生产

旧输入仍可读，31 条路线、13 个事件和 35 个独立画面源的记录均保留。新建的旧流程诊断清单把两个事件和整个合辑标为 HOLD_EXCLUDED_BGM_ENDPOINT；生成器禁止旧整片再渲染。通用渲染和底图复用检查拒绝这两个继承旧片长的方案。历史技术复查不再改写原报告，不授予人工通过。原素材、原文件及 v23 入口不动；回退时仅撤销对应代码与文档改动，并保留证据和暂停状态。

下一步在 416 长片修订中，独立比较各源首轮覆盖、完整场景调度与声音、字幕的边界，随后验证透明度、播放时钟及章节切换；不直接砍掉 1.4 秒。第 1、3、5 组以及 P16–18 均不因本次核查放行。

## 复核

~~~powershell
$r = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
python -B -m tools.frida_runtime_probe.audit_native416_retained_tails "$r"
python -B -m tools.frida_runtime_probe.build_ac1103_exhaustive_authoritative_longform --verify-existing-production --production-root "$r\no_bgm_editions_v121r1_ac1103_exhaustive_authoritative_20260823"
python -B -m unittest test_native416_player_loops test_build_ac1104_exhaustive_authoritative_longform test_timed_overlay_clock test_clean_visual_render test_native416_cadence_evidence test_native416_archive_index test_native416_scene_clocks test_build_audio_base_masters test_native416_retained_tails test_build_ac1103_exhaustive_authoritative_longform test_build_ac1103_event_global_route_inputs test_verify_strict_no_bgm_sound_bus_checkpoint
python -B -m unittest
~~~

- 耐久根下 native416_retained_tails_v350_20261213。AUDIO.csv 逐请求，ENDPOINTS.csv 逐章节，LAYERS.csv 逐时刻，INPUTS.json 为哈希引用。5 份证据重算相同，SHA256SUMS.txt = C32CD86A06629D852194C9422A212F649FF644CBA957DE728AB82DDDFF2E8401。
- v121r1 三版技术复查各 3,114 帧，退出 0，HOLD_EXCLUDED_BGM_ENDPOINT，旧验证记录哈希未变。两事件共四次无字及普通 dry-run 均按预期退出 1，无输出目录。定向 83 项通过；全仓 Ran 1264 tests，OK (skipped=4)。
- 入口仍为 manual_review_native416_authoritative_longforms/CURRENT_REVIEW，35 组 79 文件。按 ONE_PER_GROUP.csv 顺序，先跳过第 1、2、3、5 组；本轮暂停的 12 项精确路径和 SHA 见 native416_player_loops_v349_20261213/HOLD_FILES.csv。其他 31 组不因本轮复核自动批准。
