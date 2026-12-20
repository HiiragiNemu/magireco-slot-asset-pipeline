# 第 38 组：Magia 攻击的抽卡导入、十人变身与光卡结果

本地根为 `D:\magia\MyProducts\casino\magireco_corrected_research_20260612`。
**验收只看** `manual_review_native416_authoritative_longforms\DELIVERY_v450_31groups_20261215`。
打开 `00_每组只看一次.m3u8`，共 31 组、128,732 帧。看过 v443 的只需复看下面两处。
不是新增一组；其余 30 组的 64 个文件不换片。保留 v443 入口作为回退，不修改硬链接内容。

| 首看时间 | 检查内容 |
|---|---|
| 0:00–0:15 | 报幕与两种字幕的起落，飞牌转入第一人变身。字幕区间为第 33 至 65 帧（从 0 起）。 |
| 8:10–8:38.133 | 8:13.933 从最后一人转入无声慢放，核对花色、属性和人物差异是否易读。不重复播放报幕。 |

## 剪辑依据与边界

- 原音效表将 1512 标为「マギアタ_ガチャ導入」，其后有光卡出现、变身确定、十位角色变身和结果提示。与 ac5101 共用的 patch:128 是背景，不是整个镜头。将 ac5001 放在十章之前是主题编排，不是把两组选表按编号配对。
- [飞牌投影与编码复查](2026-12-15-ac5001-projection-and-codec.md)确定了 36 × 430 个时间位置。首周期 331 帧，折叠重复的 99 帧。按同相位比较共 609 个不同样本：主体 331 帧，另 278 帧拆成 18 段，按 2、3 或 4 倍保持为 726 帧，无插帧。逐位置映射在 `FLYING_MAP.csv`。这里的不同样本不是 609 条视频。
- 原 45 段十章共 14,487 帧；时间平移 331 帧，压缩视频逐包内容和解码像素一致。原始混音在 AAC 编码前复核；新增一次 1512 和环彩羽报幕 2833，共 56 条音效、1 条语音。三个版本均为 416×232、30 fps、H.264、AAC 48 kHz 双声道，15,544 帧、24,870,400 个时间采样点。有意排除 BGM，保留已验证对白与 SE。
- 不主张信号接收方、实际运行时混合、36 行与 45 段的联合调度已经确定。无证据的其他台词和音效未混入。仍是人工候选，不是全系列穷尽证明。

## 版本与投稿限制

**现在不投稿**。唯有逐版本批准并核对已投清单后才决定替换或追加，不按组号猜分 P。既有目标只作索引；不可用旧版批准替代新哈希。以下相对于上述验收目录。

| 文件 | 既有目标 | 建议分 P 名 |
|---|---|---|
| `ZH/gameplay_effect/38_Magia攻击：抽卡导入、十人变身与光卡结果_ac5001_ac5101__zh.mp4` | BV13bKN6nEsd | Magia攻击：抽卡导入、十人变身与光卡结果 ac5001/ac5101 中文版 |
| `JP/gameplay_effect/38_Magia攻击：抽卡导入、十人变身与光卡结果_ac5001_ac5101__ja.mp4` | BV1zQKN6eEC6 | Magia攻击：抽卡导入、十人变身与光卡结果 ac5001/ac5101__ja |
| `NONE/gameplay_effect/38_Magia攻击：抽卡导入、十人变身与光卡结果_ac5001_ac5101__none.mp4` | BV1rUKN6iEcj | Magia攻击：抽卡导入、十人变身与光卡结果 ac5001/ac5101 |

首看 18 中文、11 无字幕、2 单份素材。全部 67 个文件的原件路径、交付路径及 SHA-256 见 `02_全部67个版本.csv`。暂缓 10 组 30 份不列入，隔离 ac0921、ac6003、ac6004、ac6005、ac7204。116 个来源不等于 116 部长片。

## 复验

在原工作树运行。已有产物使用 verify，避免重做成片。空白输出位置才使用 dry-run、save 再 verify。

```powershell
$r = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
python -B -m tools.frida_runtime_probe.build_ac5001_draw_collection $r --mode verify
python -B -m tools.frida_runtime_probe.build_native416_draw_delivery $r --mode verify
python -B -m unittest -q test_ac5001_draw_collection test_native416_guide_delivery
```

| 本地文件 | SHA-256 |
|---|---|
| `no_bgm_editions_v450_magia_draw_native416_20261215/SHA256SUMS.txt` | `B6086BA7E846E2240907DC50A4C1C3744C6BA2D4B50B7B33C861A72721DB9C85` |
| 同目录 `PRODUCTION_VERIFICATION.json` | `49F71A8D4ECD50AB73B5C4C47CFFBD959F51A17BF4F50B02F4B9E24E514012BB` |
| `native416_draw_inventory_v451_20261215/SHA256SUMS.txt` | `7CE08E3DD9F32CE36C30509A92176C44BFCF382C27C77F7E4211CACF2D92E346` |
| 首看播放列表 | `EA3236CB08123659B62F515945E56F77BA0D9981BDB1CD8D8FA4A0CEF4FB9B4D` |

两项构建及旧版复验通过。相关 89 项通过；全仓 1,815 项，1,811 通过、4 跳过。设备未参与。
