# v1.1.5 PR08–PR10 验收记录 · 2026-12-06

最新固定验证包基线为 `8193854`，2026-12-20 [完整 CI #59](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/50583461439) 通过。主机单元回归清单为 1,252 项、0 项跳过，三个同源验证包与 CI 日志 SHA-256 一致。完整逐包哈希、本机 ZIP 路径、[CI 报告产物 #17349165262](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/50583461439/artifacts/17349165262) 与正式关闭条件及所需资源见 [最终收口实施与验收记录](final-audit-execution.md)。v1.1.3 候选包继续绑定 `ced689b`。以下保留 PR08–PR10 的历史阶段证据。

PR08–PR10 的初始检查使用 `main@7d107971e2020dbf531e38895dd48392584a2f2c`，tree `12f854ead3e97da38e49c0fabf2aff9dbd539a1e`。该阶段外部证据保存在 `v1.1.5-pr08-pr10-20261206`。当时验证包和完整 CI 使用 `main@1532ab20ec07b629f636463668c9e9c4a40471e0`，tree `daaa9395bbe5b90464aa24243b63015218428c24`。v1.1.3 候选包保持 `ced689b`。

## PR08 关单与设备

G03 固定回放现有两个原子条件，分别要求主机软件和 API 37 模拟器的原始回放。组合器对同一 commit/tree 的两份执行者签名和独立复核签名重新验签，并用 PR07 的原始日志、帧读回和 APK oracle 重算事实。重复执行、窜改帧、证据过期或撤回均不能满足条件。单份回放或无复核时保留 OPEN。

`test-signed-g03.py` 在临时目录对两份真实原始证据使用测试密钥，验证正向合成、重复拒绝、篡改拒绝以及撤回后的重开。测试密钥在临时目录清理，输出 `g03-signed-control.json` 明确标为测试。G03 业务义务仍需真机和完整资产条件。真实关单须使用另行维护的信任文件和独立复核签名。无正式签名回执时，`python tools/check_v115_acceptance.py` 输出当前仍开的历史和正式放行门槛。

窄范围的签名证据目录包含原始 `observation.json` 及其清单中的文件。`closure.json` 包含 schema `gles.v115-g03-signed-replay/v1`、`receipt_id`、`executor`、`source_commit`、`source_tree`、带时区的 `created_at`／`expires_at`、`observation_sha256`。执行者签名保存为 `executor.sig`。复核签署的 `review.json` 包含 `reviewer`、`receipt_sha256`、`reviewed_at`、`verdict`，签名保存为 `review.sig`。两种签名共用现有 OpenSSH `gles-v114-closure` namespace。信任文件沿用 v1.1.4 的 `actors` 和 `revoked_receipt_sha256`。

下例 `/path/to/...` 为占位符，替换为实际的签名证据 bundle 与另行维护的信任文件路径；无正式签名回执时该命令保持 OPEN（见上）。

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

在 `1532ab2` 推送后，[完整 CI #53](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/47656003057) 成功，`host-contracts` 的主机单元回归为 **1,513 项通过、0 项跳过**。Core、Engineering、Lab 均通过两次构建、干净安装、doctor、首跑及安装后校验。CI 回执的 `technical_ready` 仍为 `false`。[GitHub Actions 产物 #15990362371](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/47656003057/artifacts/15990362371)

从同一提交的 Git blob 各构建两次，三个本地 ZIP 的 SHA-256 分别与 CI #53 的构建回执一致。本地复跑干净安装和首跑，报告保存于外部目录 `v1.1.5-1532ab2-ci53/profiles/verification.json`，与 CI 的逐包比对见 `v1.1.5-1532ab2-ci53/ci-profile-match.json`。

| 验证包 | 文件数 | 未压缩源码字节数 | 本地首跑 |
| --- | ---: | ---: | --- |
| `v1.1.5-core-1532ab2.zip` | 138 | 958,350 | 离线文档路由及 API 查询通过 |
| `v1.1.5-engineering-1532ab2.zip` | 231 | 1,488,733 | CLI 和 Mesa 软件 GLES 实验通过 |
| `v1.1.5-lab-1532ab2.zip` | 2,061 | 24,539,164 | Mesa 软件 GLES 首跑和冻结题集完整性检查通过 |

三个 ZIP 都标记为 `DEVELOPMENT_PREVIEW`。此前 `7d10797` 的分发验证和本地主机回归仍存放在 `v1.1.5-pr08-pr10-20261206`。v1.1.3 候选包仍为 `ced689b`，原 ZIP 的 SHA-256 为 `fe46f7cf285724cf907e355cb1611c2877d6216a0378765d07a7308f6b7a8d57`。

## 剩余正式验收

| 验收项 | 尚需完成 | 所需资源 |
| --- | --- | --- |
| 继承义务、规则与关闭回执 | 逐项核实旧条款，补齐活跃规范片段的编译与实际运行验证。注册余下正式 oracle，并复核可关闭回执。G03 窄范围签名控制已验证测试流程。 | v1.1.2 增强任务书原文、原始产物、独立复核者和受信公钥 |
| 物理 GPU、平台与显示 | 实测至少两类物理 GPU 的六策略、10/30 分钟与热状态、真实功耗与实体 HDR，覆盖适用的 Windows ANGLE/WoA 和 Embedded Linux 场景。 | Adreno、Mali 及历史义务适用的 PowerVR，目标系统和厂商计数器工具，可归因的电源轨或功耗仪，HDR 面板、可信信号源及校准仪 |
| 四引擎、8 条主线、20 工单 | 完成 Cocos/Unity 的原生 GLES 业务和 G03/G06 完整资产，补齐 G01/G04/G05 的业务及真机范围、G08 字形和 Text3D。逐工单核验质量、运行与至少两条完整失败／降级回退。 | Cocos 与 Unity SDK、获准工程或最小业务输入，代表性 Godot、glTF、IBL、壁纸、媒体、字库和轮廓资产，目标真机 |
| 决策、A/B 与经验治理 | 维持 ≥20 决策场景、≥20 正负复合情境、≥12 质量／性能权衡，补齐 ≥30 可重放 A/B 协议及 ≥10 负控，累计 ≥50 个经过证据分级的唯一案例及 ≥10 个冲突或反例。 | 真实工作负载、可复现采集和质量 oracle、目标驱动、独立复核 |
| 真实 Agent 评测 | 冻结 100、旗舰 ≥40、项目闭环 ≥25，记录真实模型响应、首次运行、误报及输入成本，按原门槛独立评分。 | 真实 provider 与预算、项目输入、独立预审和评分人 |
| 雷达与最终放行 | 两轮历史雷达连续性已核实。补齐候选采用／拒绝／撤回的审阅与运行证据，正式发布前重新对齐最终接受的 commit/tree、完整 CI、分发包及独立复核。 | 审阅者及候选对应的运行环境，最终集成与发布授权 |
