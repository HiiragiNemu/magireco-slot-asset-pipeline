# 设备 3 与 v22 审查入口 · 2026-12-13

在 D 盘研究根下，唯一人工入口是 `manual_review_native416_authoritative_longforms/CURRENT_REVIEW`。
首看 `ONE_PER_GROUP.csv`：35 组各一版，167,751 帧，93 分 11.7 秒。22 组三版、11 组仅 NONE、2 组素材。
总计 79 个链接。下文数字是此表数据行号，不是投稿编号。全部待审，禁止据此自动投稿。

## 从现有文件复查

- 第 1–3、5–8 组：以 v21 的无字画面为输入，不在旧烧录版上叠字。第 6 组例外：
  从原始素材重新计算 51 个图层实例的合成，2,851 帧 RGB 与 v329 重放指纹一致，检查实际解码的
  NEXT 暗部、暗转和全片亮度误差后，复用同一无字文件的硬链接。**没有**直接复用两版旧字幕。
  提示在 41.533–45.533 秒，暗转在 53.700–54.700 秒。482 帧停留、108 帧底图重叠、947 和 1040 待判。
- 每语种 181 页，44 个页首从向上取整的毫秒值恢复到对应父键，19 个页尾按同事件不相交的运行时键缩短。
  相交对数从 44 变为 26：移除 20 对剪辑引入的重叠，保留 24 对，加回第 5 组第 440、650 帧的两次
  同时在场。没有改对白内容。7 页听写草案和 4 页独立毫秒时间线不前移。第 3 组听写仍不是游戏原文。
- 在视频过滤器中按整数帧计算字幕，编码前撤回数值偏移。14 版共 42,156 帧次复查下部字区，
  原 12 个单帧问题（日中合计 24 处）均满足修订后的可见性要求。仍有牧场 24 个低对比度帧次有字；
  请检查 2:03.867–2:04.767。像素信号和字区重建误差不判定语言、可读性或口型是否正确。
- 第 1、2、3、8 组的 NONE 以及第 21、27–31 组共 14 个文件只改封装，H.264/AAC 两条码流和
  章节时间不变。全集 **29 处替换** = 14 个封装 + 14 个字幕成片 + 1 个重用双流对照底片。
  其余 50 个与旧版同一文件。组 1、2、3、5 的旧叠层仍需查证。未变动任何源文件。
- v335 用 550–554 和 556 六个 BGM 模板检查 35 条不同 AAC，旧 551、552 阳性对照可检出，
  新片无命中，不宣称未测试音源也不存在。v337 从入口读回 79 个文件、437,827 个时间戳，视频 n/30、
  片尾及 AAC 窗口均对齐，音频包内容与 v21 一致。v336：416 范围 116 系列，35 待看，56 待代码审查，
  20 待分类，5 隔离。不把 P16–18、ac0921 或 ac7204 放入入口。更大尺寸与带 BGM 成片不计入此分母。

## ADB 定向观察

只通过设备 3 的 ADB、Slot 前台焦点和对应显示屏，操作前后复核。采样时 PID 35147，逻辑 13、
物理 4619827106603731468，仅为当次绑定。SurfaceFlinger 127 个有效呈现点，均值 59.881 Hz。
另取 3 秒待机画面，181 个录屏帧，13 次取样中 11 次可独立定位，顺序与方向匹配原片 2748–2837 帧。
不把显示回调或录屏帧当 30 fps 源画面的帧号，亦无具体剧情音轨、停止或口型实测。
同根 `native416_device3_adb_live_v334_20261213` 的 surface.json 与 content.json 是无输入观测摘要。

在采样外另有 10 个定向 ADB 输入：展开菜单、左滑、设置、操作说明、下一页、两次返回、两次右滑、
关闭菜单。设置中 CHANCE 按钮显示为演出发生时、操作为按键点击。说明图把该按钮与画面尺寸、
转轮区域分开；上屏交互不得当剧情输入。所查两页中未见直接任选故事回放功能。没有触碰游戏区、
购买或强制触发；前后 TOTAL 0、MEDAL 50，未改设置。未操作电脑键鼠，未切其他游戏。

## 复核与回退

本地输出相对于 `$r`，计划在仓库 `tools/frida_runtime_probe/series_proposals`。
验证已存在的产物不需要模拟器或重新发布：

```powershell
$r = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
$p = 'tools/frida_runtime_probe/series_proposals/native416_authoritative_longform_review_hub_v22_20261213.json'
python -B -m tools.frida_runtime_probe.repair_native416_presentation_grid "$r" --mode verify
python -B -m tools.frida_runtime_probe.screen_native416_bgm_residue --plan $p
python -B -m tools.frida_runtime_probe.build_native416_authoritative_longform_review_hub --plan $p --dry-run
python -B -m tools.frida_runtime_probe.audit_native416_presentation_release "$r"
python -B -m unittest test_native416_presentation_grid test_slot_dual_stream
```

生产按 v334 build → 独立 verify → v335 screen → dry-run → 本地发布 → v336 coverage → v337 回读。
本地定向回归 229 项通过；全仓 `python -B -m unittest`：Ran 1213 tests in 85.574s，
OK (skipped=4)，退出 0。技术回归不等于已验证每部合集的内部去重或用户批准。
v334 初次在 ac0917 停止：旧 v265 组未写 audio_profile。仅该组从固定 v21 索引核对三份原哈希后
继承 no_bgm。已验的 9 组未重新编码。回退脚本在 v22 的 ROLLBACK.ps1；只切换入口指向 v21，
不删版本。临时测试目录用同一生成器创建两版链接，实际执行脚本并复核指向，未在线回退。

|文件|SHA-256|
|---|---|
|v22 JSON 计划|C3F8F4A6F85BFA011E239414FBC5063D313B7802166BE2E492A1E66DC5B66AB0|
|v22 HUMAN_REVIEW_INDEX.json|2B22D4BE53B0FD89D6A16A0084E36B08F86B29D946C2ABEDA2317B2BECEF545F|
|native416_bgm_screen_v335_20261213/BGM_SCREEN.json|22AD925F484CBB0208BDD08E488296039C499E5F53BF4B7DB389E7F601C38BF3|
|native416_review_coverage_v336_20261213/SHA256SUMS.txt|0D537DFCAE13B3454D41444564804205BD9A5A744188DF8CBAA5641A3EFC860A|
|native416_presentation_audit_v337_20261213/SHA256SUMS.txt|A438D51CDD22F8009B053976CEEFAE2A148F392DD7C11FD1528EF6B4CD84E2C5|
|surface.json|58E9EAF88D87B8046C4A827E13C4E25F088C90649E6AE73B293E4F83E6AED500|
|content.json|2D6A0C491FCA4656D7B294968D17D73A008B4FF37DBD0866632069CCFC357D6E|
