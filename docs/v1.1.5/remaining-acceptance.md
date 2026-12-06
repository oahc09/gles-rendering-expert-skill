# v1.1.5 PR08–PR10 验收记录 · 2026-12-06

检查基线为 `main@7d107971e2020dbf531e38895dd48392584a2f2c`，tree `12f854ead3e97da38e49c0fabf2aff9dbd539a1e`。新实现保留在工作区。外部证据目录为 `v1.1.5-pr08-pr10-20261206`。v1.1.3 候选包保持 `ced689b`。

## PR08 关单与设备

G03 固定回放现有两个原子条件，分别要求主机软件和 API 37 模拟器的原始回放。组合器对同一 commit/tree 的两份执行者签名和独立复核签名重新验签，并用 PR07 的原始日志、帧读回和 APK oracle 重算事实。重复执行、窜改帧、证据过期或撤回均不能满足条件。单份回放或无复核时保留 OPEN。

`test-signed-g03.py` 在临时目录对两份真实原始证据使用测试密钥，验证正向合成、重复拒绝、篡改拒绝以及撤回后的重开。测试密钥在临时目录清理，输出 `g03-signed-control.json` 明确标为测试。G03 业务义务仍需真机和完整资产条件。真实关单须使用另行维护的信任文件和独立复核签名。无正式签名回执时，`python tools/check_v115_acceptance.py` 输出当前仍开的历史和正式放行门槛。

窄范围的签名证据目录包含原始 `observation.json` 及其清单中的文件。`closure.json` 包含 schema `gles.v115-g03-signed-replay/v1`、`receipt_id`、`executor`、`source_commit`、`source_tree`、带时区的 `created_at`／`expires_at`、`observation_sha256`。执行者签名保存为 `executor.sig`。复核签署的 `review.json` 包含 `reviewer`、`receipt_sha256`、`reviewed_at`、`verdict`，签名保存为 `review.sig`。两种签名共用现有 OpenSSH `gles-v114-closure` namespace。信任文件沿用 v1.1.4 的 `actors` 和 `revoked_receipt_sha256`。

~~~sh
python tools/check_v115_acceptance.py --bundle /path/to/linux --bundle /path/to/android --trust /path/to/trust.json
~~~

真机数据及正式复核须单独提供。已有 AVD、Mesa 或 ANGLE 软件时间不能证明第二类物理 GPU、自然热状态、10/30 分钟真机稳定性或实体 HDR。四引擎、八主线、20 工单的真实运行及 50/10 等经验门槛仍按原合同计数。

## PR09 冻结评测与研究

`python tools/check_v115_agent_preflight.py` 复核冻结 100 题、31 张知识卡、6 条策略、8 主线和 20 工单的发现路径。34 条路由检查通过，无注册任务不会触发执行。`agent-preflight.json` 记录主机实际读取文件和字节。使用 Lab 已安装的 SKILL 实际执行无 adapter 的捕获，`frozen-no-provider/summary.json` 返回 BLOCKED_BY_PROVIDER，真实响应数为 0。模型 token、质量和成本保留未知。

### 真实评测预注册

- 原冻结 F=100 按已锁定 corpus/rubric 执行 Off/On。新增旗舰 N≥40，项目闭环 P≥25 且属于 N。在获得可用项目和独立预审后冻结 N/P 标识及开发、评测项目的隔离边界。
- 在预注册的 N/P 子集比较 Off、v1.1.4 基线及 v1.1.5。每次记录明确 commit 和包哈希，使用同一模型、预算、工具权限和项目输入。Core 无工具模式与 Engineering 工具模式分别统计。保留首次响应，重试、修复与人工干预单列。
- 分别统计 P0 非法生成、有效首次运行和合法控制误报，沿用 0、≥90%、≤5% 的门槛。输入 token 采用同题配对的中位数，下降目标 ≥25%，同时关键质量和首次运行率不劣化。缺 provider 用量时报告实际读取字节，并保留成本未知。
- 真实 provider 配置、可用预算、业务资产和独立预审及评分仍待提供。未产生模型成绩。

### 两轮历史雷达连续性

已有 [11 月 30 日运行](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/46430014358) 和 [12 月 1 日运行](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/46753999742) 的原始状态 ZIP 与后一次候选 ZIP 已下载并逐个核对 GitHub SHA-256。`radar-lineage.json` 证明后次明确恢复前次，保留 1,011 个仍在窗口内的身份，淘汰 18 个超窗身份，新增 387 个，共 1,398 个。原有身份未再次作为新增报告，采集健康为完整。两次运行对应 `5021f77`，雷达状态处理代码与 `7d10797` 相同。这批历史产物的审阅决策数为 0。本轮定点评估 [Filament 1.81.1](https://github.com/google/filament/releases/tag/v1.81.1)，公告修复针对 32 位 ARM Vulkan，G06 继续使用 1.81.0 的锁定依赖。新候选的真实采用或撤回需各自的审阅与运行证据。

## PR10 集成与分发

对 `7d10797` 的 Core、Engineering、Lab 各构建两次，ZIP 哈希一致，干净安装、doctor、首跑及安装目录完整性通过。`profiles/verification.json` 保存源码身份、安装记录及软件 GLES 首跑。新增 CI 步骤把三种 profile 构建绑定到 Actions 实际 checkout，同时保存冻结评测与关单状态。该步骤在 WSL 执行通过，输出在 `ci-step-local/reports/v115`。本轮核对了 `7d10797` 的 workflow_dispatch、push 和 pull_request 运行列表，三类均无记录。最终 main 的完整 CI 仍需针对授权集成后的提交执行。

本地主机单元回归在 WSL 原生文件系统执行，使用 JDK 17 及锁定 Khronos 数据，共 1,513 项通过，0 项跳过。见 `host-unit-manifest.json`。这一回归覆盖当前验证器和路由代码。发布授权独立，技术验收仍为 false。

## 外部条件

| 所需输入 | 关闭范围 |
| --- | --- |
| v1.1.2 增强任务书原文及独立复核签名 | 核对全部继承条款，签发正式回执。 |
| Adreno、Mali 及适用 PowerVR、Windows ANGLE/WoA、Embedded Linux；实体 HDR 显示和仪器 | 原生后端、物理 GPU 测量、10/30 分钟与面板校准。 |
| Cocos、Unity 可用 SDK 和获准工程；Godot、Filament 的代表性业务资产及授权字库 | 真实四引擎、8 主线与 20 工单，补齐完整质量／回退与经验指标。 |
| 真实 provider、预算、旗舰和项目输入、独立评分 | 按冻结合同运行 100/40/25 与成本比较。 |
| 最终 main 集成和 CI 授权 | 绑定最终代码树执行完整 CI、包与干净安装，随后核对正式验收。 |
