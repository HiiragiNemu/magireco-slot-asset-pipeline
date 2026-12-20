# 416 待查系列：什么可以去重，什么还要留？（v491–496）

**本轮没有替换成片。** [首看 v483](2026-12-16-native416-first-watch-and-cat.md)仍是 30 组、64 文件。另有 [11 组暂缓、5 个系列隔离](2026-12-14-native416-release-backlog.md)。以下数据既不扩大人工待看量，也不为旧文件补发批准。

## 第 06 组《猫锅挑战》

[上次复核](2026-12-16-native416-cat-and-branch-clocks.md)发现 7 段比主画面时钟多出 318 帧。v491 按旧剪辑逐帧对照画面、分轨样本和字幕。**底图停住不等于这一段可以删掉。**

- 266 帧底图保持不动。87 帧有对白，111 帧有音效，88 帧有字幕，80 帧还有独立 NEXT 层。各列可重叠。
- `ac1101_013` 的第 471–557 帧仍有 req4330 和字幕，其中 77 帧还绘制旧胜利叠层。按主画面一刀切，7 段会合计损失 183 种只出现在延伸段的 RGB 画面。
- 排除音效内部间隙并留保护帧后，只有 `_009` 的 [207,210) 3 帧符合末端冗余条件。这是剪辑推演，不是实机退场证据。音效 947、1040 的实际触发、增益、停止及叠层关系仍未定，继续暂缓。

## 68 个待查系列和旧合集

1. **v492 历史核验**：按 v483 待查系列筛选 v309 的原生 416 静音合集，共 12 个系列、16 个文件。221 个片段、18,525 帧（10:17.500）核过来源、画面顺序及包时间，最大时间差 3.90625 ms。历史状态 14 份仅索引、1 份待审、1 份已批，均不外推。ac0504 的 main:575 和 576 导出 MP4 相同，原透明层不同；复看文件可以去重，合成引用不可以互换。
2. **v493 范围**：51 个待核代码、17 个待分类，合计 68。2,966 个事件、3,940 行选择表、10,825 个非空位置，不代表依次播放。ac7111 只找到两份名下来源，当前表没有事件；保留这一行，不判定无内容。
3. **按引用算，不按文件名猜**：5,743 次 416 层引用涉及 1,697 个来源 ID、1,686 个画面哈希。按归属收集 1,782 个来源，其中 97 个没有当前直接引用，另有 12 个外部来源，共 1,794 条记录。1,697 个被引用来源中有 1,476 个没出现在这 16 个旧合集里，**不是还差 1,476 个视频**。还有 1,373 处无表名、14 处时长不符、583 个其他 cut，均未擅自排除。
4. **v496 去重边界**：仅比较已解析的场景、图层、主次切点、音频、控制及指令，得到 2,632 种组合。逐条核验 3,404 次原始 cut 引用的长度、原哈希、名称和两个表头校验字；主 cut 比较时仅遮去已验证的名称字符与校验字，副 cut 保留完整。19 组表面相同的记录实际不同（ac0903 12、ac0904 2、ac4905 4、ac5401 1）。未知字段差异不直接解释为可见差异。
5. 最终 2,651 种记录签名中，104 组签名各有多个事件，共 419 个事件。其中 93 组选择位置或同行搭配不完全相同，5 组含对白。97 行中同一事件出现在多个位置，不证明播放多次。无一据此自动合并或删除。原始表头校验限定于这份源数据，未推定其他版本通用。

例如 ac4904 有 37 事件、764 个非空位置。旧三卷覆盖 46 份自有来源，但不是完整剧情。`_021/_022`、`_034/_035` 各自比较时主 cut 仅标签不同；前者中的 021 和后者中的 034 可以与 028–030 之一及 032 同行，022 和 035 则没有这些同行项。合并前要分别核对底图、按钮、结果层及音效，不可整行删除或把所有同行项串起来。

## 声音：避免截断或重复叠加

- v493 按总线分开 2,117 次对白、3,036 次 SE、264 次排除的 BGM。v494 对 59 个系列、1,138 个事件中 1,557 次越界引用核对 479 份音源。主画面和音源所在 cut 是两条边界，1,579 条测量不能相加当作出现次数。
- 主画面结束后仍有 250 次对白留有非零样本，229 次至少一个 10 ms 窗口达到 −48 dBFS，23 次至少一半能量在界外。1,276 次 SE 中 712 次达到该阈值、152 次界外全零。音量阈值只排查截断风险，不能据此推定游戏是否停声。
- v495 将 43 处 947/1040 与同场音效核对，23 对无一 PCM 完全相同。ac2101_002、ac2201_002、ac4911_002 波形高度相关，最后一处忽略 10 帧差才相关。不按相关性增删音轨。
- 旧静音合集引用的 5 个带音轨源中 4 个全零。黑江 `ac2201_006` 的 main:3170 有有效声音，与 8 个候选中 req8055 最相关（最佳 1,573 样本，名义 1,600，相关度 0.599）；不是完全相同的 PCM。若以后恢复独立对白，先核实是否已有混音，不能将拟合差值作为校时依据。旧静音成品本身未混入这条声音。
- 下一步先查含对白的 5 组重复记录及同行差异，再核对 3 个缺失父级起点（ac0401_021、ac4911_003、ac7211_018）及 ac6002_016 的 req2132 时长冲突。旧拒收项、未确定子时钟、未闭合 BGM 调度均不自动送审。

## 复核

在仓库根执行；仅核验已有证据，要求本地源文件和清单齐全。下列摘要为各目录 `SHA256SUMS.txt` 的 SHA-256。输出为内部索引，不含媒体。

```powershell
$r = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
python -B -m tools.frida_runtime_probe.audit_ac1101_extension_evidence $r --mode verify
if ($LASTEXITCODE) { throw '核验失败：ac1101_extension_evidence' }
python -B -m tools.frida_runtime_probe.audit_native416_pending_collections $r --mode verify
if ($LASTEXITCODE) { throw '核验失败：native416_pending_collections' }
python -B -m tools.frida_runtime_probe.audit_native416_pending_source_matrix $r --mode verify
if ($LASTEXITCODE) { throw '核验失败：native416_pending_source_matrix' }
python -B -m tools.frida_runtime_probe.audit_native416_pending_tail_energy $r --mode verify
if ($LASTEXITCODE) { throw '核验失败：native416_pending_tail_energy' }
python -B -m tools.frida_runtime_probe.audit_native416_effect_overlap $r --mode verify
if ($LASTEXITCODE) { throw '核验失败：native416_effect_overlap' }
python -B -m tools.frida_runtime_probe.audit_native416_pending_equivalence $r --mode verify
if ($LASTEXITCODE) { throw '核验失败：native416_pending_equivalence' }
python -B -m unittest -q test_ac1101_extension_evidence test_native416_pending_collections test_native416_pending_source_matrix test_native416_pending_tail_energy test_native416_effect_overlap test_native416_pending_equivalence
```

- `ac1101_extension_evidence_v491_20261216`：`4E8AE87A3045BBA226E9B4CC0A8C3D71C427D9CAAB839DBE041686183B48C9D6`
- `native416_pending_collections_v492_20261216`：`74E3CD099E646DE5B133680C2E439FBE7AC4619AEEA665D1E3E0FF26C130EEE8`
- `native416_pending_source_matrix_v493_20261216`：`894E75CF810599414CB086D1957C591E4658BEE282F8729108C84A509F0C9E6A`
- `native416_pending_tail_energy_v494_20261216`：`935EBCB8CC4D362CE91A93BD24D453762144EB373C3B3243696313B0CA55FE2A`
- `native416_effect_overlap_v495_20261216`：`509BA9E421B2CBFACA6C55EA26FCB69AAA47B5E0E9212E5C5EFD2ED7EF66708F`
- `native416_pending_equivalence_v496_20261216`：`EDE58035D2901F867EE1CDF798E13DE720A20E7E3039598A46E6F94D28790DB4`
