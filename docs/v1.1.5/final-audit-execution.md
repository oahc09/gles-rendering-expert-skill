# v1.1.5 最终收口实施与验收记录

本轮从 `main@2e9287e91b4e364af6c1a74b7700c5611f9dd87d` 快进至远端 `5c200d170802654e282f3c6b816de63904f4340c`（tree `f999053664d69804b653e9b7c02a40aae62da6eb`），复用 PR #20 的实现和原计划映射。新增修复、测试和台账于 `8193854f143eed93caf0e0dd86c31093c1080237`（tree `b700f1891ccc81e9eeed87addb06029c6d8b1ada`）提交并推送，完整 CI #59 通过。v1.1.5 三种验证包固定在该提交，v1.1.3 候选包固定在 `ced689b`。后续台账记录使用各自的固定包基线。正式验收回执仍需要原始证据及独立复核。

本轮外部原始产物根目录为 `E:/AIProMax/artifacts/gles-rendering-expert-skill/v1.1.5-final-audit`。历史产物在当前主机缺失，已记录的历史验收范围沿用 [执行台账](execution-status.md)、[剩余验收](remaining-acceptance.md)、[知识审计](knowledge-audit.md) 和 [历史指标盘点](final-closure-metrics.md)；后两份报告中的旧门禁和片段编译描述以本轮实测为准。原始 v1.1.2 增强任务书、2026-12-12 独立审计原文尚待提供。

## 审计修复及本轮回归

| ID | IMPLEMENTED | VERIFIED / BLOCKED |
| --- | --- | --- |
| F01 | PNG 内容、APK 结构与内嵌资产、构建安装日志、SHA-256、设备身份及运行 PID 绑定，保留请求与资源代次及 fence 退休检查 | 15 项验证器测试通过。实机载体为 API 37 x86_64 模拟器，实际构建、安装、Cold-A GLES 读回成功，完整回放 BLOCKED（System UI ANR、后续启动系统失去响应）。截图遮挡被正确拒绝。`g04/`、`g04-retry/` 保留两次运行的原始失败和环境记录。 |
| F02 | 统一 CLI 的多意图路由、诊断、检查、设计、优化、经验查询、验证和 doctor 复用既有模块；Windows UTF-8 和安装边界修复 | Windows 与 WSL 各 23 项 CLI 回归通过。经验查询为只读路径并排除 stale/retracted；未识别操作保持未执行。 |
| F03 | 可信安装 manifest、独立业务项目根目录、安装后完整性和输出目录边界 | 5 项 profile 回归通过。安装式 Engineering 工作树夹具实际接入外部 Git 项目，完成中文路由、API、Decision 和 doctor，运行后包完整性通过。`8193854` 的三 profile 验证包确定性构建、干净安装及首跑通过。 |
| F04 | 复用 PR #20 修正的 advisor 命令及活跃文档扫描 | 最终 WSL 实测 6 项测试通过，扫描 149 活跃文档、41 Shell 块、106 命令，执行 11 条安全 CLI 命令。33 个有条件复现块保留依赖声明。 |

## 知识验证

- 31 张卡片均有审核索引，知识审计的 8 项静态与负控测试通过。原文 GLSL 提取由 `tools/check_v115_card_shaders.py` 执行，包含卡 03 内嵌的两段 UBO/SSBO 声明、15 个 GLSL fence 编译单元及降级负控。16 个正向编译单元通过，PLS 单元被当前 glslang 编译器报告为扩展不支持，降级至 ES 3.00 的 compute 负控被拒绝。报告 `card-shaders.json` 保留原片段与编译单元哈希，初版失败报告也予以保留。
- 原文 C++ 检查由 `tools/check_v115_card_host_fragments.py` 执行，20 个 cpp fence 中 17 个通过 GLES 3.0/3.1 头文件 C++17 语法检查，一个是纯注释，Android 专属两段由 NDK r28.1 Clang 对 arm64 API 26/29 实际编译通过。前一次 NDK 编译暴露 `long long` 与 `AChoreographer_frameCallback64` 的类型不匹配，已在卡片和规则修正为 `int64_t`。报告 `card-host-fragments.json`、`card-host-android-initial.json`、`card-host-android.json`。语法检查不覆盖实际 API 返回、绘制结果或设备扩展支持。
- 修正 compute 粒子结构、原子归约共享变量、3D sampler 精度、geometry shader 输出、HDR metadata 扩展名称与亮度标度、mip 流送 PBO 错误和驻留边界、TBDR fence 等待分支。HDR 属性依据 [SMPTE2086 规范](https://github.com/KhronosGroup/EGL-Registry/blob/main/extensions/EXT/EGL_EXT_surface_SMPTE2086_metadata.txt) 与 [CTA861.3 规范](https://github.com/KhronosGroup/EGL-Registry/blob/main/extensions/EXT/EGL_EXT_surface_CTA861_3_metadata.txt)。
- Mesa 软件 GLES 实际运行 `formats-culling.json` 和 `shadow-card-core30.json`，分别通过格式/剔除正确性和 ES 3.0 阴影边界。仍缺厂商扩展、其他规范性片段的真实运行及物理环境验证。两个编译检查已加入 CI 工作流。

## GPU 与业务证据

本轮 WSL 使用 Mesa 和通过锁定清单核验的 ANGLE SwiftShader，六策略全部返回 HOST_PASS。字形反例返回预期 QUALITY_FAIL，discard/resolve 组合 HOST_PASS，实际 fence 七类故障回执测试通过。六条正向回执及字形反例均实际绑定 Advisor、评估并反馈至外部经验库，六条保持 PHYSICAL_EVIDENCE_REQUIRED，字形被 REJECTED_BY_QUALITY，均保持 baseline。经验库实际校验 7 个唯一活跃软件观察、1 个反例、0 stale、0 独立复核、0 物理观察。`strategies/` 保存原始回执、后端及观测。软件正确性不提供物理 GPU 性能、热状态及可归因功耗证明。

实际撤回控制在独立经验库副本执行，活跃案例降为 6，反例数降为 0。Advisor 的经验拦截消失，当前实测的 glyph 质量拒绝仍然有效。原始经验库保留完整七条观察。Advisor 的 4 项合同回归另在 Windows 通过。

| 业务及工单映射 | 已有观测与剩余条件 |
| --- | --- |
| G01 / B01 B14 B16 B20 | 已有壁纸夹具证据；多实例长时资源与能耗需真机。 |
| G02 / B02 B11 B17 | 已有路由和手册；需 Cocos native 导出模板、授权商城项目和素材。 |
| G03 / B03 B09 B10 B14 B15 | 既有 Godot 软件及 AVD 固定回放；需蒙皮、LOD 业务资产和真机。 |
| G04 / B04 B18 | 本轮实际安装及 Cold-A 局部成功，完整合法回放受 AVD 系统 ANR 阻塞；还需真实业务资产。 |
| G05 / B05 B16 B19 | 既有 Camera2/MediaCodec 模拟器双输出证据；需代表性媒体、真机 PTS/EOS/背压。 |
| G06 / B06 B10 B14 B17 B18 B19 B20 | 既有 Filament 固定 10 轮 AVD 回放；需真实 glTF/IBL、PBR 资产及长时真机。 |
| G07 / B07 B11 B12 B13 B16 B19 | 已有路由和手册；需 Unity URP 锁定 SDK、授权工程及原生 GLES 运行。 |
| G08 / B02 B08 B11 B17 | 已有路由和独立 Text3D 约束；需授权 CJK/Latin 字体、动态 atlas 和独立挤出网格验收。 |

## 三层验证包

### 历史基线 `5c200d1`

以下历史包均为已提交的 `5c200d1` 基线，各构建两次且完整 SHA-256 相同。Windows 干净安装、依赖闭包和 WSL doctor、首跑路由、Engineering/Lab Mesa discard 实验及安装后校验通过。Core 离线入口与依赖闭包通过。ZIP 内包含逐文件 manifest，外部目录保存原件与重复件。

| Profile | 文件数 | 源码字节 | ZIP 字节 | SHA-256 |
| --- | ---: | ---: | ---: | --- |
| Core | 138 | 1,001,194 | 1,051,376 | `e44a3862da47ed990421f95fcc8e0a650a786046a0fb70d0edb0e2ba63d330ff` |
| Engineering | 231 | 1,622,695 | 1,705,412 | `50a5f787b647a59bc52b7a07dff8b819f34817b57eca620fb06b8994f465d725` |
| Lab | 2,069 | 24,839,832 | 25,548,421 | `dba3574125b9f90f9107383379713f79bb7c08d53a108aefb2ea9940e8ad5f3b` |

Core、Engineering 分别满足 2、6 MiB 的源码及归档预算。升级/回退的历史证据见 [PR04](execution-status.md#pr04-三种分发包)，本轮未重新执行全量升级回退和每个工具入口。

最终工作树的只读依赖闭包计算已通过（尚非 ZIP）：Core 141 文件、Engineering 235 文件、Lab 2072 文件，前两者的源码字节约 1.05 MB 和 1.69 MB，均低于预算。

### 当前固定验证包 `8193854`（CI #59）

从 `8193854f143eed93caf0e0dd86c31093c1080237` 的 Git blob 各构建两次，两个本地 ZIP 之间及与 CI #59 日志的 SHA-256 均完全相同。包标记为 `DEVELOPMENT_PREVIEW`。Windows 干净安装和 WSL doctor、首跑、安装后 `PACKAGE_VERIFIED` 全部通过。Core 验证离线入口；Engineering/Lab 实际执行 Mesa discard 工作流返回 `HOST_PASS`；Lab 冻结题集完整性校验通过。

| 本地验证包 | 文件数 | 源码字节 | ZIP 字节 | SHA-256 |
| --- | ---: | ---: | ---: | --- |
| [Core ZIP](<E:/AIProMax/artifacts/gles-rendering-expert-skill/v1.1.5-8193854-ci59/v1.1.5-core-8193854.zip>) | 141 | 1,046,054 | 1,097,265 | `bca46022e8a25b95503bbec9f43bf6f93036218ade38d2d0c674fad5ab3d8ae5` |
| [Engineering ZIP](<E:/AIProMax/artifacts/gles-rendering-expert-skill/v1.1.5-8193854-ci59/v1.1.5-engineering-8193854.zip>) | 235 | 1,689,279 | 1,773,288 | `af3f1c66e612a48a31b4d2817701fc7de2f7a6980bd7a82840e044165b775e89` |
| [Lab ZIP](<E:/AIProMax/artifacts/gles-rendering-expert-skill/v1.1.5-8193854-ci59/v1.1.5-lab-8193854.zip>) | 2,072 | 24,878,759 | 25,588,390 | `07f7d4479eee2d9fabca61f4a2c0bd8500f070c32da87e6f8c7ed1f21fc78a4e` |

本地 [验证回执 verification.json](<E:/AIProMax/artifacts/gles-rendering-expert-skill/v1.1.5-8193854-ci59/verification.json>) 保存同源指纹、CI 日志比对、安装与首跑状态。三个 ZIP 保存在本机外部目录 `E:/AIProMax/artifacts/gles-rendering-expert-skill/v1.1.5-8193854-ci59`，CI 的原始报告另见 [GitHub Actions 报告产物 #17349165262](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/50583461439/artifacts/17349165262)。

历史 v1.1.3 候选 ZIP 从固定 `ced689bcfb1c74c720e30a4192da87a3c0d60f83` 重建到独立外部目录，得到原记录完全一致的 `fe46f7cf285724cf907e355cb1611c2877d6216a0378765d07a7308f6b7a8d57`。本次台账更新前重新核对四份归档 SHA-256，均与回执相符。[v1.1.3 重建归档](<E:/AIProMax/artifacts/gles-rendering-expert-skill/v1.1.5-final-audit/ced689b-rebuilt.zip>)

## W00–W09 关闭状态与资源

| 工作包 | IMPLEMENTED / VERIFIED | 未关闭条件 |
| --- | --- | --- |
| W00 | 25/146/60/11 历史映射及 10 个 V115 ID，合计 227 义务 ID 保留 | 原 v1.1.2 增强任务书对照及独立复核 |
| W01 | 31 卡索引、F04、原文 GLSL/C++ 真编译（含 NDK）与局部软件运行 | PLS、其余规范性片段与扩展运行 |
| W02 | 8 命令与 8/20/6 路由，Windows/WSL 回归 | 真实项目和 Provider 的产品效果验证 |
| W03 | `8193854` 三 profile 同源验证包、CI 指纹一致、Windows 干净安装、WSL 首跑与完整性复核及安装式外部工程夹具 | 完整升级回退及全部工具入口首跑的补验 |
| W04 | 8 主线、20 工单入口与固定回放证据 | 见业务矩阵，逐工单真实质量和运行验收 |
| W05 | 六软件策略、质量负控、组合和既有 Advisor 链 | 两类物理 GPU 的配对计时、资源、热、能效和采用条件 |
| W06 | 既有工程经验分级与撤回 | 50 个唯一案例与 10 个反例的证据数量尚不足 |
| W07 | 门禁拒绝仅签名摘要关单，CI 原始报告与 GitHub 运行身份核对，支持正式 W114 W01 oracle | 缺剩余正式 oracle、物理设备原始证据和生产信任/独立签名 |
| W08 | 冻结 100 题的本轮离线预检通过 | 真实模型响应 0，待 Provider、预算、旗舰 ≥40/项目闭环 ≥25 数据及独立评分 |
| W09 | 已验证历史雷达连续性，`8193854` 完整 CI #59 及三 profile 指纹比对通过 | 候选审阅/采用/拒绝/撤回尚未闭环，正式 CI 原始证据 bundle 待独立复核签名 |

最低指标延续原计划。`final-closure-metrics.md` 的 defined/evidence-graded 计数保留其基线和口径。复合情境 ≥20、权衡 ≥12、A/B 协议 ≥30、唯一案例 ≥50、反例 ≥10 等仍未满足真实证据要求。物理 GPU 类别 0/2，四引擎已有固定运行观察 2/4，完整业务线 0/8、独立工单正式验收 0/20。模型 P0、首次运行率、误报率、token 下降均无真实响应成绩。

需外部提供可装调试 APK 的 Adreno、Mali 及适用 PowerVR 设备、厂商计数器与电源轨/功耗仪，10/30 分钟热状态、实体 HDR 显示与校准仪，Windows ANGLE/WoA 与 Embedded Linux 目标平台，前述引擎 SDK/资产，可运行真实模型的 Provider 与预算，原任务书/原始证据和独立复核信任公钥。普通模拟器继续用于明确标注的功能验证。

| 剩余正式验收 | 状态 | 所需资源与验收条件 |
| --- | --- | --- |
| 历史义务 W00/W07 | OPEN，227 项待正式 oracle 闭合 | v1.1.2 增强任务书原文、2026-12-12 审计原文、历史原始产物、对应 oracle、外部 trust 与独立签名复核者；逐 ID 校验证据并处理过期/撤回。 |
| 知识与分发 W01/W03 | OPEN | 支持 PLS 的编译与运行环境、必要目标扩展、完整规范片段运行；使用独立安装目录补验全量工具入口、升级与回退。 |
| 物理 GPU、平台与显示 W05/W07 | OPEN，0/2 物理类别 | Adreno/Mali 真机（适用旧义务另需 PowerVR）、厂商计时/计数器、可归因电源轨/功耗仪、HDR 面板与信号源/校准仪、Windows ANGLE/WoA 和 Embedded Linux 目标；每类六策略配对测量、≥1800 秒长时热状态与真实 HDR 显示证据。 |
| 引擎、业务与工单 W04/W07 | OPEN，2/4 引擎有固定观察，0/8 完整业务、0/20 正式工单 | 稳定 API 37 AVD 复跑 G04；可装调试 APK 的目标真机；Cocos/Unity 锁定 SDK、授权工程，以及前述 Godot、Filament、壁纸、异步资源、媒体、字体与 Text3D 资产；覆盖全部 G01–G08、B01–B20 和至少两条完整失败/降级回退路径。 |
| 决策与经验 W05/W06 | OPEN | 真实工作负载、可重复质量/性能 oracle、目标驱动和独立复核；补足复合情境 ≥20、质量性能权衡 ≥12、A/B 协议 ≥30、唯一经验 ≥50、反例 ≥10 等原计划门槛。 |
| Agent 产品评测 W02/W08 | BLOCKED，真实响应 0 | 真实 Provider 和预算、锁定模型及工具权限、冻结 100 题、旗舰 ≥40/项目闭环 ≥25 的真实输入及独立预审和评分；P0=0、首次运行率 ≥90%、误报率 ≤5%，复核 token 中位数下降 ≥25% 的目标及质量。 |
| 研究与正式 CI 关单 W09 | OPEN | 雷达候选对应原始来源、可复现实验及审阅者；CI #59 报告 ZIP、GitHub 运行及产物身份、完整回归和三个 profile 实际回执，按 `8193854` commit/tree 绑定并提交受信签名及独立复核。 |

## CI 和正式状态

远端 `5c200d1` 的 [GitHub Actions 49106293093](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/49106293093) 和 [报告产物 16672404288](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/49106293093/artifacts/16672404288) 保留为历史基线记录。

`8193854` 的 [完整 CI #59](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/50583461439) 于 2026-12-20 完成，`host-contracts`（job `156081508830`）成功。主机单元回归清单记录 1,252 项测试、0 项跳过，新增原文 GLSL/C++ 编译、六策略、fence 故障、继承义务预检及三 profile 构建/首跑步骤成功。[CI 原始报告产物 #17349165262](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/50583461439/artifacts/17349165262) 的 GitHub 声明 SHA-256 为 `4eecd1306abc1b7d5f4f9832f77fc7a466f9c5e63994cf623c7dad4f861c9dde`，台账更新时查询显示尚未过期。ZIP 指纹比对依据 GitHub job 日志及本地归档实际哈希。

本轮固定基线 [acceptance.json](<E:/AIProMax/artifacts/gles-rendering-expert-skill/v1.1.5-8193854-ci59/acceptance.json>) 为未提交正式签名 bundle 的验收器输出。历史、物理矩阵、引擎业务、正式 CI 关单均 OPEN，Provider BLOCKED。CI 执行和分发验证已通过，正式 CI 门禁仍缺受信原始报告 bundle 与独立复核。`technical_ready=false`，`release_authorized=false`。本次文档更新采用新提交，归档及其验收证据继续绑定 `8193854` 和 `ced689b`。
