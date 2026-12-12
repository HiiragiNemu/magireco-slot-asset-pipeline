# 原生 416 审查 v17：万万岁漏音、普通待机和快门证据

## 人工先看什么

唯一入口：`D:\magia\MyProducts\casino\magireco_corrected_research_20260612\manual_review_native416_authoritative_longforms\CURRENT_REVIEW`。
打开 `ONE_PER_GROUP.csv`，每组先看一份，共 34 组，约 92 分 51 秒。组号以此清单为准。
22 组有三版，10 组仅 NONE，2 组纯素材。78 个文件均为硬链接，不要原地改写。
自动检查不代表人工批准或允许投稿。已看 v15 的用户只需优先看以下两处变化：

| 组 | 路径（相对当前入口） | 复看点 |
|---|---|---|
| 4 | `ZH/story/万万岁六种菜品_全入口全结局完整合集_ac0908__zh.mp4` | 1:47.900–1:53.900，1:48.100 应听到鹤乃「万々歳スペシャルセットだよ！」，同时保留音效。 |
| 34 | `MATERIAL/普通待机画面_五段素材全收录_ac4001.mp4` | 40.633 秒，五段，静音。约 16 秒、40 秒检查尾部。只收一份，不分语言。 |

v16 新增第 34 组，保留 v15 的 77 个哈希；v17 只替换 v16 的第 4 组三个版本，另 75 个哈希不变。
与 v12 相比有 68 个哈希沿用，第 22、26 组的变化见[上次复核](2026-12-12-native416-slot-overlaps-and-bgm.md)。
合集按内容收录不同选项和互斥结果，不模拟单局。现有“完整”文件名不是全游戏已穷尽的证明。

## 为什么补回 req3511

旧 PREMIA 渲染只取到 req426 的 SE 1012，遗漏了 req3511（sound 16784）。
父场景 Type20 运动键与留存的 v82 同一父场景运行记录一致：`[6,35,6,35,6,35,-1]`，
标志 `[0,1,1]`。切入、实例起点与子回调局部帧分别核对，非统一平移。第 13 章从
第 3237 帧开始，6 帧后播放语音，即第 3243 帧、48 kHz 第 5,188,800 个样本（从零计）。
原 SE 从第 5,179,200 个样本开始。两段 OGG 分别提供 93,865 和 183,999 个语音、音效样本。

v291 使用原增益混音。新语音的零延迟相关度从 0.013588 提升到 0.555301，SE 为 0.849704；
有声章节对照最低 0.993182。章节外**编码前 PCM** 相同，不宣称重编码后的 AAC 字节相同。
三版均为 3,915 帧、130.500 秒，保留各自的 H.264 码流、14 章边界及原游戏日文字层。
本次不新增译文；ZH 对嵌入文字的翻译、NONE 对游戏字层的处理仍待核对。新入口拒用旧 v265 版本。
中文成片 SHA-256：`93EC183CCEB3371722CB2BEE6787C12DA8D354DBC3F2321C73327FDB2E711D80`。

## 普通待机是素材，不是完整一局

Type2 组 105、键 `3NzQ!tFr`，Type3 默认区间 0–99，子 Z2D 2406 的范围为 0–1198。
按 MovieLayer 引用顺序核对官方索引 3834–3838，不用文件名推断先后。完整片长分别为
240、250、240、239、250 帧；第 2、5 段各多保留 10 帧，合计 1,219 帧，区别于 1,199 帧调度。
不猜游戏中的循环或停帧。五章用原 H.264 码流，逐帧解码和视频包摘要均对上输入序列，
静音 AAC 有效时长 1,950,400 样本。SHA-256：`688DF10989911C2D0FA14B05298BDDDDAFCD983D2864FA56FC98210F94DE7976`。

## 父场景时序与成片对照

- v288 依次解析 Type2、Type3 和对应 Type20 的命名记录、运动键数量及其边界；绑定 APK 成员、
  请求表、Z2D 和 OGG，不做浮点值盲搜。116 系列中 85 个有直接回调，共 2,317 事件、
  2,014 个命名块、1,547 个请求，2,992 条回调中 2,865 条为 VOICE，127 条为 SE。
  旧起点相同 2,941，起点不同 31，恢复 16，无内联键 4。无键不等于帧零。
  另列 182 条非直接记录，不把它们当作已验证可混音输入。19 个运动键有历史运行记录对照，
  另保留 2 条实测声音时刻；本次未操作设备。
- v289 对 7 组核对双语 SRT 时间和中文成片的 AAC。181 条中 169 条按父场景、5 条按
  ac1103_013 实测时钟比对，均在成片中找到。ac7210 的 6 条属于非本批组件，牧场
  ac1102_008 的 req4034 在静态与运行快照中均无运动键，不按缺音处理。
- 第 3 组牧场在 **1:28.933、1:51.500、1:52.534、1:58.800** 已有语音但无独立游戏字幕，
  分别为 req4036、4043、4044、4046。最后一条约 9.74 秒，需核准全文再译，不能用时长猜台词。
- v294 合计 22 组中文成片的 409 条直接 VOICE 记录。扣除上述 6+1，ac4901_091 的 18 种底图
  展开后增加 17 次匹配；ac0915、ac4902 的 3+14 条别名折回。共匹配 419 次，按系列、请求、
  位置去重为 **402 个位置**，不是 402 个独立录音或影片。ac6007 同时发声的 4094、4358
  通过分离对照得到 0.941080、0.963275。相关检测排除近静音伪峰，再对原信号窗口归一化。
  参照点分别来自现有清单、实测时刻或静态帧，不能据此认定口型、译文、非直接回调均无误。

## 快门：有残声证据，暂不裁剪

v283 追踪到序列 464 在 700 ms 的 STOP（掩码 0x39c、位 2）。**若命令被调度**，
通配序列停止可到达槽 3 的正常/流缓冲清除路径。465–467 没有同一 STOP，要看 719 ms
的下一次 PLAY 是否成功。这不证明实际终止样本或所有状态的淡出方式。
v16 的 29 个窗口在 719–1200 ms 去除同时发声成分后仍测得 1035 尾音，相关度
0.400028–0.620454。涉及 ac4901 19 处、ac0908 和 ac0911 各 4 处、ac0915 和 ac4902 各 1 处。
v17 的补音不改变这些快门的源混音。不得给 29 处统一切尾。

v287 将相关序列映射至 22 个系列的 109 个事件键。34 个当前引用中有 26 个单独窗口、
6 个共用 3 个切点及 2 个别名，即 29 个独立窗口；其余 75 个键不在此次成片对照中。
下一步先区分显式停止与后续重播，再验证实际派发、占槽及停声。只在现有证据不足时定向采样。

## 范围、门禁与复现

v293 的 116 系列中，34 个有待审候选、57 个待代码审计、20 个待分类、5 个隔离。
未进入入口的 82 个系列不是 82 部影片。5,412 条路线、15,498 个选择单元、3,966 个事件码；
4,425 个事件音频组件（4,033 SE、378 BGM、14 VOICE）不含上述 Z2D 回调。
ac6002_016 的 req2132 时长差 6,755.979167 ms，仍阻断。ac2001_001 的 req2818（36 帧）
和 ac2002_001 的 req8085（45 帧）尚需核对图层与别名，不能仅按回调合成。

ac0921、ac7204、P16、P17、P18 不进入审查入口。P16 ac6003_009 req5843 为 29 帧而非 0，
P17 ac6004_006 漏掉的 req3260 为 124 帧，P18 ac6005_010 req5409 为 96 帧、req5612 为 27 帧。
**这些是父场景键，不是整片对齐许可**。需逐实例绑定实际切入、子时钟、完整请求集合及字幕后再复查。
512 系列暂缓；with-BGM 等待全量 no-BGM 和曲目、相位、响度、淡入淡出、压低、停止证据。

v17 回读 78 个同卷硬链接及 34 份来源证据，SHA-256、文件集合和分组均一致。
视频 416×232、30 fps，AAC 48 kHz 双声道。71 文件的音频时钟精确，
ac7002、ac6007、ac4901 共 7 个历史文件保留例外。24 处转场的亮度平均绝对误差最大 3.6775。
76 个 no-BGM 文件有意排除 BGM，保留已验证对白和 SE；另 2 个静音。
v292 对 78 个文件、34 种不同 AAC 进行模板检查，阳性对照 0.973299、0.985953，
未命中受测背景音乐模板，不代表所有可能曲目都已排除。

在仓库根执行以下只读核对（需既有耐久输入、ffmpeg、ffprobe、Node 及 Python 依赖）：

```powershell
python -B -m tools.frida_runtime_probe.build_ac4001_standby_material --mode verify
python -B -m tools.frida_runtime_probe.repair_ac0908_premia_voice --mode verify
python -B -m tools.frida_runtime_probe.build_native416_authoritative_longform_review_hub --plan tools/frida_runtime_probe/series_proposals/native416_authoritative_longform_review_hub_v17_20261212.json --dry-run
python -B -m unittest test_ac4001_standby_material test_native416_shutter_stops test_native416_direct_callbacks
python -B -m unittest
```

v288、v289、v294 的 `build(root)` 重放与存档 JSON 逐项相等，v291 重验通过。
定向 12 模块 117 项通过；全仓运行 1,083 项，跳过 4 项，失败和错误为 0。
v16、v17 先预检再发布。各自的 `ROLLBACK.ps1` 仅在隔离联接上演练，
结果 `ROLLBACK_CURRENT_LINK_COMPLETE REPEAT_BLOCKED LIVE_UNTOUCHED`。回滚只换入口，不改源文件；
回到 v16 会恢复缺少 req3511 的旧音轨，不能用作修复版。

### 耐久记录

下列路径相对 `D:\magia\MyProducts\casino\magireco_corrected_research_20260612`。与历史结果比对时使用固定版本目录，不用可变联接。

| 文件 | SHA-256 |
|---|---|
| `native416_shutter_stops_v283_20261212/STOP_AUDIT.json` | `0E16E244742341FDDA941CD6D5FA0B4231E0623E6A8CA6B9A9786689DDC0C00D` |
| `no_bgm_editions_v284_ac4001_standby_material_20261212/ac4001/PRODUCTION_VERIFICATION.json` | `CB60A161277CCDCED2C1F77F6A790520BEE15A21B209F7296490DB4F4ED3FD44` |
| `native416_shutter_event_map_v287_20261212/EVENT_MAP.json` | `B8C93CA32E078266DC17F77B0B67246880BCA728A4FB9D7940BDE6856EACC23A` |
| `native416_direct_callbacks_v288_20261212/DIRECT.json` | `67265A1D3E37E381C6CB8663BD75D83E633D2D3953B5E006025C9C8D17E95985` |
| `native416_review_voice_grid_v289_20261212/VOICE_GRID.json` | `87D1434C8A3196BFA4DA07BC3D7405CC74C63BE9808CDB5BE55804B7B5A11CF2` |
| `no_bgm_editions_v291_ac0908_premia_voice_20261212/ac0908/PRODUCTION_VERIFICATION.json` | `BBDFAB89F819C9AC1BD090CD2EAB11E37E7C5D7CACBAD49864A0B53940531CC2` |
| `native416_bgm_screen_v292_20261212/BGM_SCREEN.json` | `C080D199EC3C10FFEB594B0CDB28B0686BDFC380DD1B8961DD7625753BD7A850` |
| `native416_review_coverage_v293_20261212/SUMMARY.json` | `C575C9EABCA650CCA894A6CDC4A4FFEAFC35ABFE2D214ACD782AF52F65D4159A` |
| `native416_voice_coverage_v294_20261212/CHECKS.json` | `E846C6D53710DC8ECE4996D96779EB1A5ABFC6AEC75D76838CE315DFA0E28AE5` |
| `NATIVE416_PLAYBACK_V17_20261212.json` | `0EE74ACC03ACA3D2E6D596EB989A923D0F2584302611EFF843DFAE10DB47AAD0` |
| `manual_review_native416_authoritative_longforms/releases/authority_v17_34families_20261212/HUMAN_REVIEW_INDEX.json` | `431478983DF717A2CF0993554B33FA92771F0CD95653211FFD06C4434A8602AF` |
