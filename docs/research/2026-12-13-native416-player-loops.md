# v349 · 416 长片的场景循环与影片循环

第 1、2、3、5 组继续暂停定稿。以 v23 硬链接、路径和 SHA-256 绑定 12 个文件，列入 HOLD_FILES.csv；未覆盖入口或任何媒体。**查出旧方案与游戏取帧有差异，并不意味着所有差异都应该照单局顺序恢复**。合集以独有内容为目标，不要求保留每一次空转。

## 两个不同的时钟

以同一 arm64 安装包中的 libGameProc.so 和 libAMAIN.so 为准。前者与现有静态样本逐字节哈希相同。NATIVE.csv 记录共 72 个指令、虚表和调用目标核对点。

1. 场景：MotionZ2D::Calc 通过虚表选择 GetKey 和 SetKeyTime。GetKey 的 +0x1e 位 0 可越过第一次结束点；场景起点不同于循环点时，SetKeyTime 走模式 3，先播引入，随后回到循环点。绑定每个 GDB 的 Type20 键以及位置、计数、字段、标志、所属事件、片段哈希。只推算无中断、从零开始、无续播的情况。
2. 影片：Z2D 走 HardPlayer 创建路径，构造器以 0x7e 设置属性，OpenMovie 取第 5 位作为 Play 的循环参数。Play 传入 SetLoop，跨到 libAMAIN 的 criManaPlayer_Loop 和 SetLoopFlag；重供数据时读取同一标志。不能因文件名含 LP 或无 LP 下结论。此路径不外推到直接的 MotionMovie 节点。
3. 实际上屏：状态 6 分支检查循环选择；DecodeMovie 在状态 0 还有 Play(false) 分支；GetCurrentFrameData 依赖状态、当前帧可用和准时条件。请求第几帧不等于已成功刷新第几帧，尤其是在回跳和等待解码时。

### 第 5 组复活段 ac1104_016

- 初始场景长 144 帧，片段总长 260 帧。第 121 帧开始的 5 帧源 main:2604 每帧 Alpha 均为 255，原始 RGB 哈希各不相同。Z2D 循环点 121，场景每 23 帧回跳。旧计划从第 126 帧起延用末帧。
- 在完整播放 260 帧的条件下，[121,260) 是六轮 23 帧加一帧。共 139 次请求，其中 108 次超过源长度（每轮 18 次）；首次 18 次正是 v348 所述，并非又发现 108 个新镜头。第 260 帧是旧剪辑额外的第 261 帧，不纳入游戏请求。
- 在事件帧 144（全片第 3572 帧，01:59.067），“每轮重启”与“连续循环”首次分别预测源帧 0 和 3；旧保持策略取 4。这是**可区分的验证点**，不是选定的播放方案。后续核对是否有重启、播放状态变化和真实纹理序号，另核特效透明度。没有足够证据时不替换。
- v126 旧合成器的生成、复用与直接渲染停止放行；通用渲染器和音频母版绑定也按事件、源名或精确源哈希阻断。审计仍可读取历史投影和技术参数，不改写历史报告。恢复需提供有原始依据的帧映射并更新合成合同和负例，不接受手改 READY。

## 四组比较范围

32 章，58 个带影片的场景键，150 处影片引用。比较旧剪辑计划（只按整数帧解释，排除 v346 的 FFmpeg 取样误差）与默认原生调度时，使用两者时长交集。未把超出源的请求视为已知帧。

|组|章节|请求有差异的章节 / 层|说明|
|---|---:|---:|---|
|1 ac7205|10|2 / 6|_001、_002 的画面、边框在计划中比键值早一帧；须查是否刻意去空帧。|
|2 ac1103|7|0 / 0|交集内的来源请求一致，不能排除旧画面时钟、混合和边界问题。|
|3 ac1102|7|3 / 7|_007、_014、_015 有循环与静止、撤层差异。|
|5 ac1104|8|8 / 11|背景循环与胜利标记持续时间等差异，_016 还需要解码器证据。|

合计 1,930 个层请求位置不同，不是 1,930 帧丢失，也不可与 v346 的像素差异相加。26 章剪辑长于静态片段，1 章短于片段，5 章等长。5 处整数帧先换算毫秒再向上取整，可能多出一帧；其中 ac1102_009、_011 刚好等于片段长度，不能据此删除。先分别核对保留的音效、字幕、画面、末帧和剪辑目的。

## 复现

~~~powershell
$r = 'D:\magia\MyProducts\casino\magireco_corrected_research_20260612'
python -B -m tools.frida_runtime_probe.audit_native416_player_loops "$r"
$old = Join-Path $r no_bgm_editions_v126_ac1104_exhaustive_authoritative_20260824
python -B -m tools.frida_runtime_probe.build_ac1104_exhaustive_authoritative_longform --production-root "$old" --verify-existing-production
python -B -m unittest test_native416_player_loops test_build_ac1104_exhaustive_authoritative_longform test_timed_overlay_clock test_clean_visual_render test_native416_cadence_evidence test_native416_archive_index test_native416_scene_clocks test_build_audio_base_masters
python -B -m unittest
~~~

- 耐久根下 native416_player_loops_v349_20261213；SHA256SUMS.txt = 4BC69CB1323F7680D06C5B2B3516A9321A984E2226B693D8DEB27B8D3ED012C9。8 项二次计算完全相同。CHAPTERS、LAYERS、AC1104_016、SOURCE 为核对表，不是生产计划。
- v126 三版各 4,221 帧，读取返回 TECHNICAL_CHECK_ONLY_HOLD_DECODER_LOOP_PHASE；PRODUCTION_VERIFICATION.json 哈希保持 FEF62754245EBB6BE2659E8376C9642E632842CF745DC4D72B4D2F3A6DCE8F0C。旧事件无字 dry-run 在阻断前返回 0；现在无字及常规 dry-run 和复用旧输入均返回 1，HOLD_DECODER_LOOP_PHASE，未创建输出目录。
- 定向 64 项通过；全仓 Ran 1259 tests，OK (skipped=4)。回退仅涉及本次代码和文档，不更改入口，保留待核清单及证据。
