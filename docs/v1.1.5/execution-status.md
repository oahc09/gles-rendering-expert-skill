# v1.1.5 PR01–PR03 最小范围 · 2026-12-06

实施基线是 `main@9d7d6798149c702693bc66904eb25445600b8ec8`，Git tree `28d7ec60fd25678e8d2ad8e85f7e16df29585d5d`。本轮依据 2026-12-06 任务书，原文件 SHA-256 为 `2dbcc6c15676a3a6151fe79221bcc6db7846b4b3a7729c74e5a754425741364b`。历史来源和前版义务继续由 [v1.1.4 台账](../v1.1.4/obligations.json) 及原验证器核对。现有 v1.1.3 候选包绑定 `ced689b`。

| 范围 | 当前交付 |
| --- | --- |
| PR01 统一当前入口 | README 和 SKILL 指向当前台账。技能版本元数据和旧工具入口沿用已有值。 |
| PR02 高风险规则 | 登记顶点输入、后端证据、Windows 上下文、变换反馈与 compute 四条规则。冻结 Registry 可精确检查命令或枚举。主机使用 GLES 3.0 头文件编译通过通用顶点输入对照，拒绝桌面 `glVertex3f`。完整 31 卡和挂接片段审计待推进。 |
| PR03 任务路由 | 八类意图有入口，G04 首条路径从任务路由到实际证据复核。纯文档模式走相同索引，保留未知 API 和后端。 |
| 多证据关单合同 | 组合器验证多个可信 oracle 结果、AND/OR、重复 run、证据范围和失效重开。当前用于合同测试，v1.1.4 W01 正式验证器继续独立运行。 |

## G04 路径

~~~sh
python tools/gles.py route G04
python tools/gles.py diagnose "异步资源切换，迟到回调"
python tools/gles.py check --api 3.0 --symbol glVertexAttribPointer
python tools/gles.py verify G04 --evidence /path/to/replay-evidence
~~~

无工具时，从 [G04 业务手册](../../examples/android_cases/resource-switch/README.md) 定位症状、回退及复验条件。确认冷首帧、A 慢 B 快、旧纹理 fence 退休、warm/shared、过期 shader 缓存回退、坏资产、超预算、取消与退出。2026-12-06 使用相同提交源码构建调试 APK，在 API 37 x86_64 AVD 的 SwiftShader GLES 3.0 执行全部步骤。主机解码测试通过，实际 B 帧读回成功，旧纹理 wait 返回 `GL_ALREADY_SIGNALED`。外部目录 `v1.1.5-pr01-pr03-20261206` 保存 APK、装机哈希、原始日志、截图、运行脚本及 `g04-acceptance.json`。这一回放的资产和后端条件为固定夹具。

在日志副本移除 A 的迟到丢弃事件后，统一入口拒绝该回执。原始日志和变更副本的拒绝输出分开保存。

## 多证据关单合同

上层 oracle 各自校验原始产物和哈希、commit/tree、证据类型、审核状态、有效期和撤回，再在进程中构造 `VerifiedEvidence`。组合器不从外部 JSON 接收这些类型，且当前没有将其接入前版 `technical_ready`。每个 criterion 固定唯一 ID、允许 scope 和最少独立运行数。组内须同时满足，满足任一组即可关闭。一份已审核运行可证明多项 criterion，每项最多计一次。相同 receipt、execution 或原始清单哈希重复提交会被拒绝。过期、撤回或未复核的证据不参与计数。重新求值后，已关闭义务失去必要条件时标记重开。调用方负责持久化此前是否已关闭，并用可信撤回数据重新求值。

G04 可以先定义「主机解码负控」和「模拟器时序、画面与退休」两项范围，最后按原计划另行加入业务资产与要求的真机条件。本轮使用真实主机和模拟器产物完成 G04 回放，关单组合行为使用测试用 oracle 结果覆盖。正式关单需注册对应原始证据 oracle、接入可信签名链并取得独立复核。

## 外部资源

| 资源 | 对应验收 |
| --- | --- |
| v1.1.2 增强任务书原文、独立复核者与受信公钥 | 逐项核对原验收条件，复核正式 closure。 |
| 获准的 G04 业务项目、代表性资产和旧 shader binary 样本 | 业务转码、持久缓存、热切换与压力验证。 |
| 可安装调试 APK 并采集数据的 Adreno/Mali 真机、其他适用平台和测量设备 | 原生驱动、GPU 功耗、HDR 与长时、第二类物理 GPU。 |
| Cocos/Unity 工具链、获准引擎或 MAGE 业务输入、模型 provider 与预算 | 后续引擎和真实 Agent 验收。 |
