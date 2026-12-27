# v1.1.6 开发基线 · 2026-12-27

当前源码为 1.1.6 开发预览。PR01–02 从 main 的 `6d5cd9870a6d49df11c10b25b8e7bf6dc2b3ac19` 开始，tree 为 `6bb473552e19c5828fae9d3dcc74cef24ded2d8c`。任务书 `GLES_Rendering_Expert_Skill_v1.1.6_Development_Plan_2026-12-27.md` 的 SHA-256 为 `87725d032da35de16de5885ed6e760b15a0a35f14b1f93f7d2d95e7c0f322c71`。历史门禁从这个 Git 基线读取当时的 SKILL。v1.1.5 三包与 CI #59 属于 `8193854`，v1.1.3 候选包属于 `ced689b`。[历史证据与资源](../v1.1.5/final-audit-execution.md)

## 义务与预检

基线预检需要包含历史提交的完整 Git 仓库。Core 通过文档索引定位材料，Engineering 和 Lab 的 G04 复核另需原始项目 Git checkout。

~~~sh
python tools/check_v116_baseline.py
python tools/gles.py route G04
~~~

[义务清单](obligations.json) 绑定 25 个历史来源、146 条原映射、60 个 v1.1.3 ID、11 个 v1.1.4 ID、10 个 v1.1.5 ID 以及本版 9 个 PR。旧工作包关联沿用原台账，历史依赖未明确时记为 null。责任字段为原负责人或待分派角色。证据位置和正式逐项验证器缺失分别记为 null。V114-W01 有独立验证器，仍需签名原件；余下 235 项需补齐正式映射。v1.1.2 增强原文与 v1.1.5 独立审计原文待补。预检只报告缺项。五项正式门禁须分别复算，发布另需授权。

## G04 原件

使用 API 37 模拟器完整采集目录。以下占位符须替换为实际 Git 项目与外部归档路径，安装模式在 Engineering 或 Lab 根目录运行。

~~~sh
python tools/gles.py verify G04 --strict --project-root /path/to/project --evidence /path/to/evidence
python tools/check_v116_baseline.py --bundle /path/to/bundle --trust /path/to/trust.json
~~~

第二条在开发仓库运行。沿用 v1.1.5 的 gate.json、executor.sig、review.json、review.sig、撤回列表与外置信任文件。gate 为 engine_business_matrix，environment 仅含 platform=android-emulator-api37。单份签名清单绑定一个描述文件，使用原 artifact schema 和相同的 gate、environment、source_commit、source_tree，kind 为 g04-emulator-raw/v1。artifacts 为严格验证器输出的文件名到 SHA-256 映射，原件置于 bundle 下的 raw/。复算要求当前 Git HEAD 与采集提交、tree 一致。event_locations 给出 g04-emulator.log 的行号、单调时间、请求与资源代次。截图映射到场景事件，实际展示时刻尚待采集。该观察只覆盖固定模拟器资产，不能关闭真实业务矩阵。失败应保留原日志和 UI 树。

组装 raw/ 时只复制严格复核输出的 artifacts 所列文件。采集脚本额外生成的 g04-acceptance.json 是派生报告，应放在 raw/ 之外。复核时重新计算该报告中的事实。

## 首轮验证记录

2026-12-27 以工作树运行预检，历史来源和新增 ID 校验通过。四个旧 ZIP 按各自既有 SHA-256 执行安装预检均通过。新源码的三个 profile 依赖闭包已解析，正式 ZIP 与线上 CI 待绑定新提交。

G04 的 APK 构建和主机解码通过。原 AVD 的 package、window 服务不可用，安装报错 `Can't find service: package`。独立 API 37 AVD 在宿主 GPU 和 SwiftShader 路径均停留在 offline。完整回放为 BLOCKED。外部归档 `v1.1.6-pr01-02/g04` 保存本次构建身份、APK 和主机日志。对旧 `v1.1.5-final-audit/g04-retry` 的严格复核识别了 UI 树的 ANR 遮挡，并报告缺少 race.png、retained.png、provenance.json。有效回放、迟到请求、签名及撤回分支的本地测试使用合成原件。

## CI #61 与后续复验

2026-12-27，[main@cdf8d60](https://github.com/oahc09/gles-rendering-expert-skill/commit/cdf8d602c3ee03547cae3a881ec70c4d6f16a19a) 的 [CI #61](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/52096902802) 成功。v109、v110 两份主机回归清单分别记录 1,256、1,584 项，均零跳过，覆盖范围有重叠。[GitHub 报告 17971202317](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/52096902802/artifacts/17971202317) 的服务端摘要为 `d05763394e250623e3da6e59458bf831eae85a68f64944b909dd1e3e5f7ff6d6`。该运行仅覆盖 tree `ab17f3ac60ab877a4882ad0fd1d7aab0f66d29d5`。后续新增的验证逻辑和采集脚本在本地运行。

外部归档标识 `v1.1.6-cdf8d60`，本机存放于 `E:/AIProMax/artifacts/gles-rendering-expert-skill/`。三个 ZIP 从此提交单独构建，干净安装与 doctor 通过。下列 SHA-256 已对照该次 job 日志，详见归档 profiles.json。

| 包 | 文件数 | SHA-256 |
| --- | ---: | --- |
| Core | 143 | `c2c69ee69b59b3053d5d1dddbe1f23b1d07b4cc4e669c5c2e5023c4c11b80065` |
| Engineering | 237 | `76041c9d5f073df7486b7afe66904096aa4ca1e0dae848227b36c33dbc0f4fe9` |
| Lab | 2075 | `1aaa71e6757061680cef9fb2e83b451429e9259050d465cea1880a1acd6d5c58` |

独立 API 37 x86_64 模拟器恢复后，使用宿主 GPU 转译后端完成两项复验。

- G04 固定资源回放 FULL，通过全部十个场景。Engineering 和 Lab 均通过外部项目严格复核和运行后完整性检查。g04/g04-emulator.log 第 45 行显示 B 请求 3，第 49 行确认旧资源退休，第 51 行丢弃迟到的请求 2。g04/g04-acceptance.json 的 SHA-256 为 `f67ee5fffdb769bd52ae1596c535ec482667497a0630fe87c31df1ff7986d20e`。
- G06 Filament 1.81.0 跑通模型切换、拒载、亮度、拾取及十轮 SwapChain 恢复。g06/ 首次边缘拾取仍命中模型。g06-retry/ 改用角落后拾取通过，第一轮 FD 119、随后 118，未通过一致性检查。g06-warm/ 单独记录预热 FD 119，随后十轮均为 118，保留每轮清单及首帧行号。四张缩略图通过，拒载前后最大通道差为 2。g06-warm/observation.json 的 SHA-256 为 `656e1e5e4aae362c8658ab4a69600ea884f40d4cedb971f0bf04434535dcd0c2`。外部经验库中该条为 ENGINE_EMULATOR_OBSERVATION / CANDIDATE。首帧记录对应渲染提交，实际屏幕呈现时间仍待采集。
- raw-controls.json 记录两组实际原件在临时测试密钥下的签名复核、撤回和篡改拒绝。正式复核签名仍缺。该次复验没有物理 GPU 或模型成绩。

## 原始数据适配进度

开发仓库中的预检支持重复传入 --bundle，另以 --gate-bundle、--historical-bundle 读取原门禁回执。五项正式状态与观察结果分别输出。沿用上文签名格式，G03 Linux、G03 Android、G06 的 kind 分别为 g03-linux-raw/v1、g03-android-raw/v1、g06-emulator-raw/v1。对应 platform 为 linux 或 android-emulator-api37。G06 需严格回放输出的原件清单。

- PR03 的 gpu-trial-raw/v1 签名清单绑定 raw/trial.json（gles.gpu-trial/v1），environment 须等于 measurement_profile。每个实验按 AA、ABBA、ABBA 顺序采集，唯一 run_id，有序不重叠，保留每帧时间戳、温度、频率、内存、丢帧与精确 RGBA ROI。沿用 v1.1.4 计数器口径，sampled_power 支持瓦特值按纳秒时间戳梯形积分，采样间隙超过预注册 max_sample_gap_ns 则拒绝。当前仅复算短窗，物理身份、热稳定性、HDR、真实回退和采用仍须复核。
- PR05 的 paired-eval-raw/v1 读取 raw/trial.json（gles.paired-eval/v1）。每个任务 ID、原文、组别、项目标志、可执行与负例标注绑定响应明细。原冻结集 Off/On 共 200 份，新增旗舰按 Off、v114、v115、On 至少 160 份。配对缺失显式返回 INCOMPLETE，零分母返回 UNVERIFIED_DENOMINATOR。计算逐臂统计、总 token 节省比例及同题降幅中位数。真实调用凭证和独立评分的来源认证仍待接入。

## CI #62 和离线移交

[ba24066](https://github.com/oahc09/gles-rendering-expert-skill/commit/ba24066c7991211b3fd5fd4c5858cb92bdb67366) 的 [完整 CI #62](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/52104291085) 通过，tree 为 `16b6786390a44903037c1163d2cdb0c2b4965332`。v109、v110 回归清单分别为 1,263、1,591 项，均零跳过。已下载 [原始报告](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/52104291085/artifacts/17974416463)，按 GitHub 给出的 SHA-256 校验。后续离线复算工具和门禁提示在工作树验证。

外部归档 `v1.1.6-ba24066-ci62` 内的 verification.json 保存重复构建、Windows 独立安装和回退检查，offline.json 保存本地复算。各包两次构建的哈希均与报告相符。尝试覆盖旧目录均遭拒绝，新目录安装及首跑后校验通过，旧版 cdf8d60 安装目录重新校验通过。Engineering 与 Lab 的严格复核均通过，输入沿用 cdf8d60 的 G04、G06 原件，原件身份仍指向原采集提交。

| 文件 | 源码字节 | ZIP 字节 | SHA-256 |
| --- | ---: | ---: | --- |
| core.zip | 1,144,988 | 1,196,812 | `1ec2a8702c1ab6ab54cb8412b9cd3b86fa31305658ac010d9f7dd6abe9e7acb6` |
| engineering.zip | 1,830,173 | 1,918,389 | `43e57a3342bdd894d50e37dc8b932926dd13e06147871d5304fd38f9d9d1ab5a` |
| lab.zip | 25,031,005 | 25,742,496 | `d1e8216d946105dcbc29a27bb32f17f6e8c2e403c178a2528b1077379c11d1f4` |

在含该提交的 Git 仓库中运行。将占位符替换为包含 reports.zip 和上述三包的目录。使用对应提交的实验输入，复核器会检查这些输入的哈希。

~~~sh
python tools/verify_v116_distribution.py /path/to/archive --commit ba24066c7991211b3fd5fd4c5858cb92bdb67366 --reports-sha256 e851c6de7768af059460e0ea739096a867ae4e82c3892b01cac1d6f234556ba1
~~~

CI #61 和 #62 原件均通过离线复算。#62 报告副本中删除基线身份、错配 Engineering doctor、清空 Lab GLES 观测均被拒绝。GitHub 连接器已核实运行和产物，验收器在线 API 请求遇到 403 限流。离线结果只覆盖报告内容和三包一致性，正式签名、独立复核及物理和业务条件仍待补齐。

审查补验逐一比对包内文件与目标提交的 Git blob，并要求 Lab 覆盖完整源码树。CI #61、#62 的原件均通过。对 #62 的临时副本修改 Core 的 LICENSE 并同步更新清单及报告摘要后，复算仍因与 Git 不符而拒绝。另一个副本删除 agent-preflight.json 后因缺件被拒绝。门禁提示的 SCOPED_REPLAY 表示只复核单次观察，FORMAL 表示对应已注册正式验证器的输入格式。

## 后续合同

- PR03 按设备、驱动、场景、策略分别保存 A/A 噪声、交错 AB/BA、可归因能耗时间轴和画质。每类六策略分别保留 10 分钟观察与连续 30 分钟记录。扩展缺失单列回退，计时、热状态或采样不足时保留 baseline。配对次数和噪声阈值须在采集前冻结。
- PR04/07 先复核 G04，再做 G06 展示链。逐工单绑定帧断言，四引擎、八主线、二十工单和两条真实降级路径各自验收。PR08 补齐决策 ≥20、复合 ≥20、权衡 ≥12、协议 ≥30（负控 ≥10）、唯一经验 ≥50（冲突或反例 ≥10）与撤回重算。
- PR05 保留原冻结 100 题 Off/On，新增 ≥40 旗舰含 ≥25 项目闭环。保留旧版对照与配对中位数，另报 1−ΣOn/ΣOff。质量与首次运行不得退化。真实 Provider、预算与独立评分待提供。
- PR06/09 接入正式门禁和 CI 原件。CI 生成 reports/v116，历史 v115 报告保持可读。版本化包须从同一已提交的 Git 树构建，验证外部工程、升级回退及安装后完整性。
