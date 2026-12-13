# v431 · 有高清候选后，如何查漏镜头、帧序与重复帧

本地清点和候选核对是两个问题。已复核 [v421](2026-12-13-slot-native-resolution.md) 的 7,801 条索引和 [v425](2026-12-13-slot-hd-comparison.md)、[v428](2026-12-14-slot-hd-locator.md) 的清单哈希。main 5,202 条、patch 2,599 条，两个视频包合计 6,158,320,800 字节，均未达到 720p。牧场 37 条、万万岁 17 条均为 416×232。设备输出尺寸不是源分辨率。

## 实际来源与范围

- [原手游制作名单](https://magireco.com/staff/)区分开发和变身动画制作。[Exedra 官方存档说明](https://faq.games.madoka-exedra.com/hc/en-us/articles/58572496861465-Where-can-I-access-the-Magia-Record-Archive-feature)确认可以查看已获得的原手游变身动画，未公布分辨率或是否与 Slot 同剪辑。[Aniplex 原存档公告](https://www.aniplex.co.jp/news/detail/?id=65420)给出的存档应用公开期限已过。优先使用已有的本地原手游视频，不需要给本项目账号、引继 ID 或任何登录资料。
- [ミズホ机型](https://www.universal-777.com/product/slot/magireco/)和 [Universal 模拟器](https://www.universal-777.co.jp/news/20260415002485/)另查。发行公告、[日区 iOS](https://apps.apple.com/jp/app/id6752765295)及 [Android](https://play.google.com/store/apps/details?id=com.universal777.magireco&hl=ja&gl=JP)商品说明未列高清动画包。未检验 iOS 文件或实体机画面。抽卡的光卡、线条、结果等是[独立叠层](2026-12-14-ac5101-card-composition.md)；变身主片如有更清晰的一版，也不代表取得整段 Slot 演出。
- 本地 `reference_bilibili` 中《我炒锅都抡冒烟了》2,248 帧（SHA-256 `D53A636F4BAE759DFC7534AE2C8F401490A9AD39860A4D5F4392F8F7B0D0166C`）与《鹤乃闪送》3,187 帧（`1797856F70966574AF104541B3250F1E629BBDE729D367E797093FB10D18BF09`）都是 **640×326**。只指已保存的两份参考件，不推断平台其他版本。仅查看容器和校验和，均不作为替换源。未访问私有服务器、未操作模拟器，未下载或生成媒体。

## 逐时点复核

[五点匹配](2026-12-14-slot-hd-locator.md)只用于定位。对每个已定位的主片，用其自身显示时间戳（PTS）对齐到 30 Hz 时间轴。每格左闭右开，允许时间戳取整误差 1 ms；60 Hz 的第二帧也核对，不只取第一帧。每格记录所有候选帧中差异最大的内部亮度指纹，缺格或超过 56 位差异均输出局部区间。不把 24 帧转制、字幕、偏色、裁边引入的差异直接判为删减。

- 正对照 v422 的 10 段主动画均检出，6,381 个时点没有缺格，最大差异 15 位。负对照 v427 无字幕双章未定位到任何一段。编辑尾循环及声音从来不在主片比对范围内。
- **反例**：每章在五个定位点之间，找一段连续 30 帧，将其指纹在内存中置零，不改任何文件。五点初筛 10/10 仍命中；逐时点检查 10/10 提示画面差异，共定位 300 个时点。另测跳帧、换序、末帧差异、60 Hz 和时间戳精度。是受控试验，不是发现实际成品缺画面。
- 这个检查对细小变化不敏感，也不测试色度、边缘或细节是否来自放大。通过检查只表示存在完整亮度对照，绝不自动认定同剪辑或原生高清。原生 HD 需有来源证据及实物细节复核，最终替换另需核实音画、叠层、授权与人工结论。**外部高清候选实测 0，自动替换 0。**

## 复现路径

研究根 `D:\magia\MyProducts\casino\magireco_corrected_research_20260612` 下的 `slot_hd_cut_coverage_v431_20261214`。报告 3 份、12 个输入绑定，清单 SHA-256 `9AEACC86B81BB9737A957136CF8D2917459ADC413CC46FE7C196E00351D8E70A`。定向 567 通过；全仓 1,698 项，1,694 通过，4 跳过。compare 命令用两份对照另测，退出 0。无媒体、播放清单或人工状态变更；无须撤换 v427。

```powershell
$r = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
$py = Join-Path $env:LOCALAPPDATA 'Python\pythoncore-3.14-64\python.exe'
& $py -B -m tools.frida_runtime_probe.audit_slot_hd_cut_coverage $r --mode verify
# 如有可使用的本地参照片段，$candidate 为绝对路径，$expectedSHA 为事先核实的 SHA-256：
# & $py -B -m tools.frida_runtime_probe.audit_slot_hd_cut_coverage $r --mode compare --candidate $candidate --sha256 $expectedSHA
```
