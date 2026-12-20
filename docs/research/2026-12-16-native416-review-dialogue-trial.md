# 17 组双语长片的对白与字幕覆盖复核

## 直接对照，不动原片

首看仍是 `manual_review_native416_authoritative_longforms/DELIVERY_v483_30groups_20261216` 下的 30 组、64 个版本。这里只试校日中字幕，**不新增影片、改变音画或批准投稿**。在耐久根的 `native416_review_dialogue_trial_v550_20261216/00_先看这里.md` 查原 NONE 绝对路径与逐页对照，打开对应 NONE 后拖入同一组的一份 SRT，关闭外挂即可还原。不要往已烧录的 JP、ZH 上再叠一层。硬链接共享内容，请勿原地编辑。

| 优先听 | 原页消失时间 → 试校结束时间 | 要判断什么 |
| --- | --- | --- |
| 11，8520 | 00:08.500 → 00:08.967 | 鹤乃说“难道说”时，尾字是否更好读 |
| 12，8547 | 00:04.400 → 00:04.567 | 菲莉希亚开头的感叹是否过早消失 |
| 39，9173 | 00:14.233 → 00:14.533 | 焰的句尾是否跟上声音 |
| 40，8330 | 01:46.900 → 01:47.467 | 同一段录音跨两页时，保留前页直到下页是否自然 |

## 范围和验证

- [v545–546](2026-12-16-native416-review-voice-sidecars.md) 已查 04、22 共 24 对。v547–549 补查余下 15 组、244 对。合计 268 对，并非 268 次不同录音，也不是逐字对口型认证。
- v547 从原脚本和成片清单重建 183 次对白播放、109 条不同录音、217 次配套音效。61 个续页中，11 项原请求留空，按同一事件唯一在播录音绑定；听写稿 29 个续页和第 40 组 21 个无新指令的续页也不新建声源。08 两人同帧开口保留两条，41 中 16 章各有两次对白。38 只分析有对白的前 331 帧，不对后续玩法音效作完整性背书。
- v548 重算相应混音，扣除其他声源，将已解码的 AAC 与每次录音在指定采样处匹配，整条最低余弦相似度 0.969589。整条及活跃尾段另用延后一帧的对照。104 处本条字幕未显示的区间中，活跃的是 24/44 个尾段（18 条不同录音）、42/54 个页间空隙、3/6 个起始段。以完整 10 ms 双声道块的 RMS 判定活跃（−48 dBFS）和较强（−36 dBFS），不是语音识别或漏字数。
- v549 回读 45 个文件、249771 帧。核对硬链接、原件 SHA、字幕区解码值、AAC、音画包、416×232 / 30 fps 和日中在屏页集合。5 个尾段的时间窗与其他页相交，其中 4 个窗内存在活跃块；这不表示这些块本身都重叠。其他人的字幕不能当作此人的字幕。v481 在本批中记录的 88 帧未达旧版强像素数阈值，不等于缺字。
- v550 试延长 18 个尾段、衔接 21 处同录音翻页，共 39 处、378 帧显示时间。十组原起点、文本、片长、音轨均不动。与 v546 的 5 处合并为 12 组 44 处、24 份外挂（4 份原 SRT 硬链接）。新增 20 份用灰底逐帧对照 v480 字形及空白，共 71690 帧。允许同一句在不同场景重复出现，不按像素哈希删台词。
- 保守筛选：至少 5 个较强块，局部拟合至少 0.90。37 的同一句在六种不同混音中有一致的声源、包络、增益与偏移对照，限本组六次共同复核，局部拟合下限 0.70。尾段只到最后活跃块对应帧，不跨下一页或章界；40 的 8315 截在第 302 帧。翻页只衔接同一录音，且一半以上（含一半）的完整块活跃、首活跃块不迟于第二块。6 个起点不变，58 个弱或短窗不变，38 的 2833 局部拟合仅 0.564342，保留旧时间。试听可能否决试校，不自动改入成片。
- 对照表：`DECISIONS.csv` 为本次 104 个判定，`CHANGES.csv` 为累计 44 处，`BINDINGS.csv` 以 SHA 绑定 24 份字幕与对应 NONE。无设备采样，无游戏原生调度声明；隔离和暂缓清单均不变。

## 本地复核

在仓库根执行，需原有 D: 输入、字体、ffmpeg / ffprobe 和 Python 环境。先 `dry-run`；`save` 仅创建缺失的不可变输出；已有数据用 `verify`。本地输出每行列出 SHA256SUMS.txt 摘要。

```powershell
$root = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
$modules = @(
    'audit_native416_review_page_bindings',
    'audit_native416_review_audio_residuals',
    'audit_native416_review_burn_coverage',
    'audit_native416_review_dialogue_trial'
)
foreach ($name in $modules) {
    python -B -m "tools.frida_runtime_probe.$name" $root --mode verify
    if ($LASTEXITCODE) { throw $name }
}
python -B -m unittest -q test_native416_review_page_bindings test_native416_review_audio_residuals test_native416_review_burn_coverage test_native416_review_dialogue_trial
```

- `native416_review_page_bindings_v547_20261216`：`DBE882D0FC1713CA2D39E884A1A960902F8342DC70E211209821930E8D2F3353`
- `native416_review_audio_residuals_v548_20261216`：`8C1E06B67AD94E0BE4084858D351FBCBF3A18E0D739E92887D8658C3609B5EE4`
- `native416_review_burn_coverage_v549_20261216`：`9DC8A84CA4D89DA5391924EA35C738976CE57E6913B438DB745A0801A13D3366`
- `native416_review_dialogue_trial_v550_20261216`：`B97BFAA89E42934159CD6FB19BD1356EB372710F6F362AB79182CFF577E11E4E`
