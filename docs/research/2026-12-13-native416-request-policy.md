# v364 · 切场景时，前一个播放项会不会消失？

范围仅为 v23 暂缓复查的牧场、外送、香蕉船复活段。对相同的前后资源，**由哪条路径请求播放会改变结果**。这里的 DevicePlayEvent 是游戏内部的函数名，不是指用模拟器还是实机。没有据此重做、放行或撤回别的视频。

## 从表格到请求

从与 v362 一致的 ARM64 文件直接校验 DirInfoTable、EventInfo 两个符号、重定位和 693 格索引。kind 54/55 的第 30 行、56 的第 14 行（从 0 开始）都是 A、0、B。fnGetActiveTrg 在空格向左找非零值；fnGetActiveEventCode 按找到的格取码；fnGetEventCode 按指定格取码。前者用于 ChangeAnimationData 的当前格，后者用于后续格。PlayAnimation 的非初始扫描也会倒查非零。**0 不是自动插一段空白，也不保证 A 被再次请求**，状态相等可跳过请求。

- PlayAnimation 在 0x43B5104 请求的清理标志是 0。先前格的 fnReqSceneOnly 也传 0。Macro_EVENT_PLAY 写入另一套设备槽；DevicePlayEvent 的十个请求点均传 1。Pre 可以先调用后者再走 PlayAnimation，两者不是按游戏设备互斥的设置。
- 即时登记成功后，fnReqScene 传递原始字节。排队分支核对了有容量时写入记录 +8 以及重试成功时读出的位置，不断言具体请求成功或多久出队。场景入口把该字节转为布尔值，向 SetScene 传入首段延时 0。六个对象都是一个场景、一个零偏移 cut，匹配层 5；没有在这条路径中因 selector 空格或实例偏移插入空白的依据。
- 0x42C87D8 Clear(0) 保留 +0x20 的上次计算项，不保留正在播的队列。Clear(1) 额外清掉 +0x20。旧项进待回收链，新项从池中分配。fnProcScene 中 Play 在处理 seek 前；Layer::Play 只给尚未活动的列表选择首项并置零时间。这不会自动抹掉 +0x20。
- Playlist::Calc 对不同序号、不同 cut 的正常路径，先清掉新 cut 的旧续播实例，再把前后 cut 交给 Resume，随后才计算并按条件回收。若中间计算过空白，+0x20 已不是 A；无当前项时计算，也会回收待释放的 A。加入过空白但 seek 跳过、未计算它，是另一种情形。末项无后继时 AdvanceTime 仍可选择原项并调用 AdvancedTime，不能据此把播放器时间固定为 259。

## 可复查范围

`python -B -m tools.frida_runtime_probe.audit_native416_request_policy "$r" --save`，其中 `$r` 为 D: 研究根，Capstone 5.0.7。目录 `native416_request_policy_v364_20261213`，SHA256SUMS.txt 为 `D04F5FE6198A8C1BAD4C49181E4F5EAD04D80F6C38A661DB581AA5BE30054577`。7 份内容已回读，14 个输入绑定。28 个函数共 3,080 条指令、139 个选定锚点。8 个条件分支示例与 261 种旧位置假设是离线模型，不是实测。

仍需同一层前后请求的实际入口、是否有中间计算/跳转、前段最后播放器位置以及后段首个有效样本。只有确实续接且旧位置为 259 时才预测从 60 开始。v363 旧录像缺少前段；本次 ADB 只核对 MuMu 3 的 Slot 身份及显示映射，没有传入操作。定向 195 通过；全仓 1,333 通过、4 跳过。回退只需停用本审计和其输出，不涉及媒体。
