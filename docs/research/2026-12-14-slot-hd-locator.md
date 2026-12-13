# v428 · 用十段已知变身动画定位外部片段

**外部候选实测仍是 0，已确认原生高清替代源 0。** 没有访问私有服务器、调用其他游戏、下载视频、改变原片或上传。此工具仅在本地查找相似片段，没有任何自动换片功能。

## 去哪里找

- [官方机型资料](https://www.universal-777.com/product/slot/magireco/)列出ミズホ，[模拟器发行说明](https://www.universal-777.co.jp/news/20260415002485/)说明这款应用重现 2025 年的实体机。[原手游制作名单](https://magireco.com/staff/)区分 f4samurai 与负责变身动画的 SHAFT。三者均未说明由谁保管 Slot 原创演出的高清成片。不能由原手游的开发商推断数据库归属。
- 对十人变身，优先核对有权使用的原手游旧存档或素材。[Exedra 官方 FAQ](https://faq.games.madoka-exedra.com/hc/en-us/articles/58572496861465-Where-can-I-access-the-Magia-Record-Archive-feature)确认可凭原手游引继 ID 查看曾取得的变身动画，但未承诺文件下载、具体尺寸或与 Slot 剪辑相同。请勿提交引继 ID。
- 对牧场、菜品等机型原创，官方 PV 或实体机录屏仅供画面比对。[厂商 FAQ](https://universal-777.com/contact/)的影像投稿与官网转载条目说明，不向个人作单独许可，也不接受对官网、机型站或官方社交账号内容的转载转用。公开可看不等于授权拿来做片源，个人询问授权也不是可靠的取片渠道。
- [本地清点](2026-12-13-slot-native-resolution.md)只覆盖两个已绑定数据包；[主片与循环拆分](2026-12-13-slot-hd-comparison.md)列出十人主片及 50 个参照点。当前审查入口沿用 [v427](2026-12-14-ac7108-story-review.md)，本次不新增审查项。

## 方法与判读

只接受本地文件和匹配的 SHA-256。单一视频流、方形像素、接近 16:9、无旋转、逐行、至多 10 分钟且不超 30,000 帧。按原始显示时间戳匹配，不依赖固定帧率、文件名、章节标记或片长。只在内存里将亮度缩到 416×232 做比较，不写出媒体、不放大。诊断模式输出到 stdout。

每人分五个区间，找出与每个原始指纹相差不超过 56 位的帧，用最少匹配的参照点对齐。五点都要先后有序，五个时间偏移之差在 2/30 秒内。多个明显相隔的位置均匹配时标 AMBIGUOUS，不擅选一个。起止超出片段范围时标 PARTIAL_WINDOW_ONLY。无结果不排除重剪、字幕遮挡、节奏变化或画幅不同。阈值只是初筛，不是一般性识别精度承诺。

即使五点全对，也仅标 REVIEW_ALIGNMENT_ONLY。还需核对完整帧序、首尾、裁切、颗粒与线条细节，排除二次放大和降噪锐化。raster_at_least_720p 只表示像素矩阵达到 1280×720，不表示原生 HD。即使真有高清原画面，原有 Slot 音效、循环和字幕时钟也要另核。控制组和所有输入的 native_hd_verified、same_cut_verified、replacement_approved 均不自动置真。

## 本地控制回放

- `D:\magia\MyProducts\casino\magireco_corrected_research_20260612\slot_hd_locator_v428_20261214`：CONTROLS.json 含参照文件、PTS 摘要、每段的 5 个候选帧序号及其时间、差异位数、估计边界。3 项输出、9 个输入绑定。SHA256SUMS.txt：`F0CE358004AA9014A03866D4AE02EB6D601D5C25563370C01AACF1E845F0F41B`。
- 正对照 v422 合集：从 6,934 帧中找回全部十段主片，50 个参照点最大差异 6 位，十个起点换回 30 fps 四舍五入后与实值完全相符。负对照 v427 无字幕双章：十人均无五点匹配。只验证这两个同规格样本，不是对外部高清素材的实测。
- PowerShell 如命中 Microsoft Store 占位程序，直接使用已有解释器，不修改系统配置：

```powershell
$r = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
$py = Join-Path $env:LOCALAPPDATA 'Python\pythoncore-3.14-64\python.exe'
& $py -B -m tools.frida_runtime_probe.audit_slot_hd_locator $r --mode verify
# 另行比对时，$candidate 是本地视频绝对路径，$expectedSHA 是已记录的 SHA-256：
# & $py -B -m tools.frida_runtime_probe.audit_slot_hd_locator $r --mode compare --candidate $candidate --sha256 $expectedSHA
```

定向 546 项通过。compare 的正对照输出与已绑定 CONTROLS.json 一致。全仓 1,677 项，1,673 通过，4 跳过。
