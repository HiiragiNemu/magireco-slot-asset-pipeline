# v19：AT 倒计时全结果合集与边界复核

## 人工验收，不是上传许可

在 `D:\magia\MyProducts\casino\magireco_corrected_research_20260612\manual_review_native416_authoritative_longforms\CURRENT_REVIEW`
打开 `ONE_PER_GROUP.csv`。35 组共 79 个同盘硬链接，每组选一版 5591.699 秒。
v18 的 78 个 SHA-256、语言分配及首选项全部保留，新文件只有第 35 组
`NONE\gameplay_effect\AT倒计时：发展、WIN与麻美告知 ac4913__none.mp4`。
原生 416×232，30 fps，619 帧，H.264 / AAC 48 kHz 双声道。无对白、无字幕，不分 JA/ZH。
没有把每个选项作为单独短片。建议人工检查：

|区间 (秒)|内容|重点|
|---|---|---|
|0–4|公共倒计时|倒计时只出现一次，接第一结果|
|4–8.667|发展|约 6.017 秒结果音，检查接下一个结果时的音尾|
|8.667–14.800|WIN|约 10.683 秒结果音，检查末尾的循环|
|14.800–20.633|麻美告知|约 16.817 秒结果音，确认结尾完整|

三个结果属于不同选项。安排按 DirInfo 行序，**不是一次实机演出**。
即使自动通过，仍须人工验收。未上传、未指定目标 BV；不要将旧版本重复加入审查。

## 来源与裁剪

- DirInfo kind 124 三行、每行 selector 0/4，共六格。按事件键绑定 EventInfo 5346–5351
  与父场景，主表的另一套行号不用作索引。每个父场景一个从 0 开始的 Type3 实例。
  selector 0 的三个父场景都是 250 帧：公共 Z2D 0–119，再接各自结果 120–249。
  对照的 selector 4 只有相同的结果 Z2D 0–129，宿主、源内容、关键字段与图层一一对应，
  无新增声音或字幕。保留六格记录，不重播三段别名。
- 核对二进制文件名表、7 个 DGM 引用、CRI 原始成员哈希、alpha 与内嵌静音。
  七段按图层时段取原始分辨率、垂直校正；不是按 CRI 索引顺序串联。
  公共段 120 帧，每个结果 MR 65 + LP 65 帧；510 帧是首次使用的源帧数，并非声称每一帧像素各异。
  另对旧的七段正常方向视频逐段比较，正向亮度 MAE 2.682–6.701，倒置则为 23.229–47.868。
- 验证三个父请求 1857–1859 的全部 9 条记录。总线判定剔除 551、553、556；
  使用 SE 8700 和 1005、1010、1027，不混入其他声音。8700 前 192000 个采样仅用一次；
  后段为每个不同结果复用的转场音。结果声与转场音在不同通道，交叠 380 个采样。
  采用 v299 正常 60 Hz 分支推算第 361 tick，**仅作编辑时间线**，
  不是实机输出相位或系统延迟的测量值。统一增益 0.55，仅编码一次。
- 保全三条结果音时需要额外 10、54、45 帧。只从已验证的 LP 循环点 65 续接，
  不重播 MR。延展到最后一条音效覆盖的整帧为编辑选择，未推定原生停留时长。
- 619 帧逐帧对照原始输入，亮度 MAE 均值 1.455、最高 2.655；四条音效在合成目标采样点上
  相关峰偏移均为 0，整轨左右声道相似度均 >0.995；末包时长误差 0 采样。
  v304 覆盖全部 79 个文件、35 条不同 AAC，旧阳性对照命中，六个 BGM 模板均无命中。
  这是限定模板的检查，非对未知曲目的保证。全入口 72 个 AAC 时间线精确，另七个
  ac7002、ac6007、ac4901 旧文件仍标记 LEGACY_NONUNIFORM_REVIEW_REQUIRED。

## 未进入审查的内容

v305 分母 116 系列：35 个待人工播放，56 个待代码审计，20 个待分类，5 个隔离
（ac0921、ac6003、ac6004、ac6005、ac7204）。5412 路线行、15498 选择格、3966 事件码；
4425 条事件音频不含 Z2D 回调；不可将事件数当作待交视频数。with-BGM 尚未切换。

- **ac4006**：7 个场景含 9 段背景，6 段为 416×232，另外 3 段为 512×416。
  005、006 引用 ac9913 子场景。七个场景均包含 total / mai / g 等计数显示层。
  先确认数字输入、变换和叠放、子场景画布；不拿背景当完整结算动画。
- **ac6002_016**：v269 与 v305 的叶表和 OGG 表逐字节一致。858 个不同声音中，唯一超出
  2 ms 容差的是 2132 / SE 9515。序列 2134 在 0 ms 请求它，10000 ms 有控制记录，
  14520 ms 的 225 / BGM 550 必须排除。SMZ #4786 头部折算 824001 采样；完整 OGG #9900
  有单一 EOS，仅 499681 采样，含末尾 144417 个全零采样。两者相差 324320 采样；
  与请求标称的 17166 ms 相差 6755.979 ms，不能假设缺口也是静音。
  相同控制附加字段 (0,4000,1) 出现在 13 个父请求中，另 12 个有相符的 SE 时长。
  下一步核对控制对象、实际解码源与停止行为；不补零、不拉伸、不改投稿状态。
  v306 只读复核原包、现有文件和时序，没有连接模拟器。

## 可复核检查点

以下均相对耐久根，不需要再渲染；`--render` 与发布命令不可对已存在的版本重复执行。

```powershell
$r='D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
$p='tools/frida_runtime_probe/series_proposals/native416_authoritative_longform_review_hub_v19_20261212.json'
python -B -m tools.frida_runtime_probe.build_ac4913_countdown
python -B -m tools.frida_runtime_probe.build_native416_authoritative_longform_review_hub --plan $p --dry-run
python -B -m tools.frida_runtime_probe.audit_native416_v19_boundaries --root $r
python -B -m unittest test_ac4913_countdown test_build_native416_authoritative_longform_review_hub test_native416_evidence_coverage
```

|相对路径或条目|SHA-256|
|---|---|
|no_bgm_editions_v303_ac4913_countdown_native416_20261212/PRODUCTION_VERIFICATION.json|C518AD0A0ED1304386589D770C43F24A9733BE417F4BD13488E331B470CF6D0A|
|v303 唯一 MP4|67E10B6B390EA44D74CF99A885A2465E478A5341A7A4DC6A62A09D698530DB2F|
|native416_bgm_screen_v304_20261212/BGM_SCREEN.json|29BF2FF78A3EC6391803BB13689F8611D2B79A40DE814DE9C2F13983FEDFDD04|
|native416_review_coverage_v305_20261212/SUMMARY.json|DF1509EFF4C1E41212CF16E6E45C44D627F5CA930937CA94EB60DB45E26477F9|
|NATIVE416_PLAYBACK_V19_20261212.json|2FC7D96F57D484DECB14AE064F466AC0A4CA0E34332CEC29B69F2B788EC3E8D5|
|native416_v19_boundaries_v306_20261212/BOUNDARIES.json|BE7EEDBB37A073D4CFFF160AF02312DF176453CBDD5BFB878ABADDCBE790F278|
|v19 HUMAN_REVIEW_INDEX.json|AB414DBEA5613F9C685DEEBB0390E3AF3E4A178A22727FA1BA96DE5FBC35548C|

四份 SHA256SUMS 共 8 项全部复读。定向 145 项通过；全仓 1111 项，1107 通过、4 跳过、0 失败。
回退仅用 `manual_review_native416_authoritative_longforms/releases/authority_v19_35families_20261212/ROLLBACK.ps1`
核对目标后切换审查指针，不删任何版本或媒体。本次未执行回退。
