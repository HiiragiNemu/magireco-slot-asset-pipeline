# 设备 3 实测、透明度、字幕和逐帧时间戳 · 2026-12-13

**没有换片或新增投稿项。** 唯一人工入口仍是
`manual_review_native416_authoritative_longforms/CURRENT_REVIEW/ONE_PER_GROUP.csv`。
35 组共 79 文件（NONE 33、JA 22、ZH 22、素材 2），全部待人工播放。
此轮检查的是这 35 组的画面时钟和其中 7 组的字幕，不是整个资源库均已查完。
第 2、5、6 组先不要定稿，P16–18 保持隔离。下文的内部对照不在入口内。

## 设备 3：只用 ADB

操作前后核验活动包、焦点、PID、逻辑屏和物理屏，操作时为 127.0.0.1:16480、
PID 35147、逻辑 13、物理 4619827106603731468。仅针对已确认的 Slot：
打开 MENU，向左滑菜单，查看「音量調整」，点「キャンセル」，菜单滑回并关闭。
看到 BGM、SE、ボイス各亮 3 格；这是界面显示，不是实测增益或声道映射。
TOTAL 0、MEDAL 50 前后不变；不操作电脑输入、不切其他游戏、不启动自动游戏。
录屏与菜单操作是不同窗口，采集记录中的 inputs_sent=0 不包含上述六次 ADB 输入。

待机片头有重复画面，原先仅比正向与镜像相关度会高估精确定位的把握。
本轮第一段 13 个方向对照末端出现 3652→3643 倒跳，两张参考图在取样区域的相关度约 0.99985。
保留未决结果，不更改采样顺序。新检验还要求最强点比 ±3 帧之外的竞争点高至少 0.01，
至少 70% 样点可区分，且原方向检测中的倒跳仍会使结果未决。第二段只有 5/13 个稳定点；
第三段 12/12 个稳定点从 4243 到 4326 正向通过。只证实待机取样区间，非第 6 组实机播放或音频。

## v328–329：沙奈猫锅的原始双流对照

ADB 复核安装的 ARM64 split 与本地同一份 APK 的 SHA-256，核对两份库与 ZIP 内成员。
v328 的 SITES.csv 固定 32 个 ARM64 调用或指令点。匹配本机同版游戏的平面 YUV 分支中，
第二流存在时，空查找表路径将每个原始 Y 字节直接写入颜色缓冲区的第 4 字节。
不对 alpha 做 16–235 拉伸。复用同一 Slot 库的 IDA 结果：状态 1 的 RGB 是
`src * alpha + dst * (1-alpha)`，不是滤色；不外推至其他状态或固件。
设备时钟与主机检查互不替代，v329 的离线复验不需要连接模拟器。

按 v21 的 ac1101 章节与 v316 音频，在 13 章中回查父键、GDP 视口和 MovieLayer。
51 次使用、35 个独立源，34 次不透明底图、17 次透明叠层。源表中另有 10 个
未绑定的 add 槽，未以相似名字猜素材。颜色与透明度各翻转一次，按 1024×576 著录矩形投射到
416×232 画布。小层用双线性采样，画布不放大。SCHEDULE.csv 的 role 列沿用旧清单分类，
screen_overlay 只标明旧用途，不代表此次仍用滤色。相同宿主内部按逆标签序处理。

- 第 8 章 41.533–45.533 秒：同位置暗色高 alpha 掩膜中，旧片的 9,438 + 11,028 个亮像素次
  在重做后降至 0（亮度阈值 155）。掩膜用于对照，不参与渲染。
- 第 10 章 53.700–54.700 秒：黑层后 15 帧原始 alpha=153，NONE 的平均灰度由 156.47 降至 62.67。
- 2,851 帧，95.033 秒，三版 H.264、30 fps、AAC 48 kHz 双声道。NONE 相对内存输入
  的逐帧平均亮度绝对误差均值 1.034，最大 2.386。三个 AAC 码流与 v316 同 SHA，保留 29 VOICE、
  20 SE，不加 BGM。原日中字幕各 31 页，284 个探针中 212 个有字、72 个无字对照。
- 这是第一轮图层的内部试片，沿用旧字幕方便对照。未证实 11 章共 482 帧的底图停留、
  4 处 27 帧底图重叠的实际切换、循环、GPU 采样或真实出点。947 和 1040 的声效仍待判定；
  1040 若全放会超出该画面 54,197 个样本。保留现有音轨不代表确认游戏中没有这些声音。

## v330、333：区分重叠来源和已烧录画面

在 98 章、日中各 181 页中，170 页有父键（142 个运行时同名、1 个精确编号实例、
27 个静态键），4 页使用独立运行毫秒，7 页为既有听写草案。ac1104_017 的 2677 仅按
明确的 .z2d1 实例和帧 302–318 绑定，不普遍去除后缀。保留 ac1103_013 的 4058/4059 合句。
按同一组的时间相交计 44 对：22 对父键本来就相交，2 对独立时钟保留，20 对只在旧剪辑里重叠。
例如 ac1101_012 的第 24 页延长后同时碰到第 25、26 页，故 **20 对涉及 19 个需检查的结束点**。
这不是 20 条已证实错音或漏字。

|组|系列|旧剪辑独有重叠对数|试改页数/每种语言|
|---|---|---:|---:|
|2|ac1103|2|2|
|5|ac1104|13|13|
|6|ac1101|5|4|

六份独立 SRT 只改结束点，保留文字、起点、音频、真实并发与听写草案。对照时使用 NONE，
不要叠在已烧字幕的片上。第 6 组对照底片是 v329 NONE。试验按每秒 30 帧的整数网格评估，
打印字幕前加 1/30000 秒避免整毫秒浮点向下取整，渲染后恢复帧号；仅管道内验证，无新输出视频。
共 20,372 个帧次通过有字/无字检查，不能据此判断句子正确或同屏每行都可读。
旧 SRT 中有 44 页按严格 30 fps 的第一可见帧比父键晚一帧，另列，未将音轨整体前移。

v333 独立对比**实际** 14 个旧烧录版本与同组 NONE 共 42,156 帧次下方区域。
双语在相同 12 个边界有单帧信号差（9 次开始未见、3 次末端残留），见 FLAGS.json。
涉及 ac7205、ac1103、ac1102、ac7206。另 24 帧次为牧场的低对比度提示，
抽查 ZH 第 3719 帧仍有字，不能据阈值直接报漏句。修正 MP4 时间戳不会移除已烧录的字。

## v331–332：全入口复核

核验 v21 索引、来源哈希和同盘文件身份，检查 437,827 个显示时间戳。先按 DTS 确认解码顺序，
再按 PTS 核对每帧 n/30，区分视频末长和内部跳变。65 文件完全一致；10 文件仅末长有差；
另 4 个 NONE 在 5 个位置后偏离整数网格，共 4,630 帧。全体最大绝对差 0.9765625 毫秒，
不解释 P16–18 的明显口型错位。只读结论不等于重做全部 79 个文件。

|NONE|首次变化帧（零起）|1/15360 秒刻度的变化后偏移|
|---|---|---|
|ac7205|2685|−5|
|ac1103|1925|−10|
|ac1102|2658|−10|
|ac7210|488、918|−10、−15|

对上述 14 文件逐个临时封装。4 个跳变文件按各自的 PTS、DTS 分别取就近 512 刻度，
其他 10 个只改封装时间基准。14/14 保持 H.264 和 AAC 码流哈希、精确 30/1、末端采样误差零。
696 个章节项按标题和有理数时刻逐项核对，不把章节时间基准变化当成章节变化。
仅验证可行性，不保留试封装副本，不直接替换旧片。

## 证据路径与复现

D 盘研究根下的相对路径。目录行的摘要均指 SHA256SUMS.txt。

|相对路径|SHA-256|
|---|---|
|native416_device3_adb_live_v328_20261213/idle_reference.json|9F71591333C350DD0BFC0F96C73863F75888F8463C7FEE0E9BF96E835B3FFF6F|
|native416_device3_adb_live_v328_20261213/phase_checked.json|EF576C55CA5DB7B6E0DC2E231228189700BEB5CB024B0A8981F88749476DE73E|
|native416_device3_adb_live_v328_20261213/moving_control.json|48696337AB9C9D890E95765A9A276B510FBB8980C3DC6497A3F115840930E665|
|native416_slot_abi_v328_20261213|02911435D6AE0EB2F7F572F94795BF8320964C51ECC905079AB466429AC43D46|
|native416_ac1101_dual_stream_comparison_v329_20261213|FC2C60AF0BA07D3E7DDC4BBE12DE942CE2367D9389AA127162269C7D076FBC55|
|native416_caption_exits_v330_20261213|29B537FEC2B11C4F4BE043D367E5271EDC7E856C597FED9BD023BAFFBF091F75|
|native416_picture_pts_v331_20261213|ECA0B87CC8041DE4EA3BB6494160F00258005F718605833A827386C3962D09A8|
|native416_mux_clock_trial_v332_20261213|E9FEBCF22580DD6EB7B9118F5C11567C046A05E64A023B577BEDC6B1E064E7E7|
|native416_caption_pixels_v333_20261213|2D605F88E6B37D48EB4C0642D681DE81D0A5B308FF8AB5A145F40DC870A61087|

```powershell
$r = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
# 仅在设备 3 可用时运行以下两条；设备不需要重新启动。
python -B -m tools.frida_runtime_probe.verify_slot_idle_sequence $r
python -B -m tools.frida_runtime_probe.verify_slot_alpha_transfer $r --save
# 新环境先 preflight，再 build 一次。已生成的目录只 verify，拒绝覆盖。
python -B -m tools.frida_runtime_probe.repair_ac1101_dual_stream $r --mode verify
foreach ($audit in 'audit_native416_caption_exits','audit_native416_picture_pts','verify_native416_mux_clock','audit_native416_subtitle_pixels') {
    python -B -m "tools.frida_runtime_probe.$audit" $r --save
    if ($LASTEXITCODE) { throw $audit }
}
python -B -m unittest test_quarantined_edit_clocks test_native416_scene_clocks test_native416_limiter_clock test_ac1102_voice_captions test_native416_sample_clock test_build_no_bgm_story_family_editions test_build_native416_authoritative_longform_review_hub test_clean_visual_render test_build_ac1101_exhaustive_authoritative_longform test_runtime_pipeline test_slot_dual_stream
python -B -m unittest
```

离线依赖含 pyelftools、Capstone、NumPy、Pillow、FFmpeg/ffprobe 和原项目的字体、精确二进制与素材。
回退无需切换 CURRENT：保留 v21，忽略实验目录即可。v327 再验与原 SHA 清单完全一致。
定向 210 项通过。全仓 1,202 项，1,198 通过、4 跳过、0 失败。六份校验清单合计 37 项逐一回读通过。
