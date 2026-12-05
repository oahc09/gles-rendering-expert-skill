# GLES Rendering Expert Skill v1.1.4 开发任务书

## 真实硬件验证、GPU 能效决策与完整验收闭环版

  项目       内容
  ---------- -------------------------------------------------------
  制定日期   2026-11-30（Asia/Shanghai）
  仓库       https://github.com/oahc09/gles-rendering-expert-skill
  规划版本   v1.1.4
  最新基线   `main@5021f77b6c2616739565d537f04e41a610bdf9b9`
  Git tree   `6b6ec1f8b91b4d1ae97e6ca36668bbeeb962a549`
  建议周期   2026-12-01 至 2027-02-28（90 天）
  文档性质   规划建议；未实施、未提交、未推送、未发布

## 0. 版本结论

**建议 v1.1.4 定位为"真实硬件验证、GPU 能效决策与完整验收闭环版"。**

本版不再增加第七、第八条 GPU 策略，也不新建第二套 DeviceLab、Advisor
或渲染执行器。现有六条策略、项目快照、实验工作流、经验治理和四引擎工程已经形成基础，下一阶段真正缺失的是：

1.  在真实 Mali、Adreno 等 GPU 上证明优化是否有效。
2.  把性能、画质、能耗、热状态和资源预算纳入同一决策过程。
3.  补齐四引擎和八条业务主线的实际业务验收。
4.  让 closure receipt 和独立复核真正能够关闭义务。
5.  完成真实 Agent 的冻结评测和项目闭环评测。

完整继承 v1.1.2 的 W0---W16、B01---B20、G01---G08、25 个历史来源文件和
146 项义务，以及 v1.1.3 的所有适用验收要求。新版本号不豁免旧义务。

### 不做的事情

-   不增加 GPU 优化策略族。
-   不将软件 GLES、模拟器、Vulkan 或 WebGL2 结果冒充原生物理 GLES 验收。
-   不将 GPU 频率、温度、电池电流或 CPU frame time 直接改名为 GPU 功耗或
    GPU 时间。
-   不删除历史 FAIL/BLOCKED，不手工填写 PASS。
-   不将未授权的 MAGE 项目接入描述成已经完成。

## 1. 最新基线与遗留问题

最新 main 为 `5021f77b6c2616739565d537f04e41a610bdf9b9`，新增 G04
异步资源切换和取消的主机及 Android API 37 模拟器验收材料。

当前 v1.1.3 仍为 PARTIAL：

  范围                  状态
  --------------------- -------------------------------------------------
  六条策略              已有软件 GLES 实验回执
  项目/证据绑定         主机验证已有，跨业务和设备仍需补齐
  经验系统              已有导入、反例和撤回基础，50/10 未达标
  G01                   部分真机预览及模拟器验证，多实例/长时仍待验收
  G03                   Linux 软件 GLES 和 Android 模拟器基础回放通过
  G04                   固定资产切换/取消模拟器专项通过，业务集成待完成
  G02/G05/G06/G07/G08   完整业务验收仍有缺口
  真实 Agent            BLOCKED
  最终验收              未完成

最新完整主机 CI 仍绑定 `ced689b`，不是当前最新
`5021f77`。必须重新绑定最终集成代码树。

### RR-01 / P1：Fence 创建失败仍会丢失已完成观察

`strategy_render.py` 在 `glFenceSync` 返回空值时抛出普通
`RuntimeError`，上层只捕获 `FenceWaitError`。因此 candidate 创建 fence
失败时，之前完成的 baseline 观察没有进入产品 receipt。

修复要求：

-   创建失败、等待超时、`WAIT_FAILED`、渲染错误和清理错误统一进入结构化终止路径。
-   先保存所有已完成观察，再处理回退。
-   明确记录停止帧、slot、错误码、等待结果和回退状态。
-   回退成功、回退失败、无法安全回退分别记录。
-   清理异常不得覆盖原始错误。
-   注入 `glFenceSync -> null` 时，必须产生 FAIL receipt，保留此前四条
    baseline 观察。
-   正常 ring、timeout、`WAIT_FAILED` 和 generation 变化不得回归。

### RR-02 / P1：当前验收验证器不能真正关闭义务

当前 `check_v113_acceptance.py` 固定输出
`closure=OPEN`，`independent_review_ref=None`，导致 `technical_ready`
无法通过真实证据正常关闭。

必须增加 closure receipt schema
和独立验证路径；不能通过删除旧检查器、放宽历史义务或手工填写 PASS 解决。

### RR-03 / P1：最新完整代码树缺少绿色 CI

对最终提交的实际 commit/tree 重新运行完整主机 CI、候选包构建、clean
install 和首跑。不得把 `ced689b` 的成功结果移植到新 commit。

## 2. 新增技术研究结论

### 2.1 Android Performance Analyzer 的正确使用方式

Android 官方于 2026-05-19 发布 Android Performance Analyzer（APA）。其
System Profiler 基于 Perfetto，可观察
CPU、GPU、内存、系统功耗/电池等信息。

但有一个必须写进技能包的边界：

-   APA System Profiler：适合 Android 系统级 CPU/GPU/Memory/Power
    时间线。
-   APA Frame Profiler：主要支持 Vulkan；原生 OpenGL ES
    目前不应默认视为支持，GLES 需要通过 ANGLE 转译到 Vulkan 的兼容路径。
-   APA 不能直接替代原生 GLES 的所有 AGI 和厂商 profiling 工作。
-   GPU counters 是否可用取决于设备、GPU 和驱动。

建议组合：

  --------------------------------------------------------------------------------------------
  目标                                    工具                    边界
  --------------------------------------- ----------------------- ----------------------------
  系统时间线、FrameTimeline、PowerStats   APA System Profiler /   系统级关联，不自动证明某个
                                          Perfetto                GPU 命令的能耗

  原生 GLES GPU counters                  AGI / 厂商工具          以设备实际提供的 counter
                                                                  为准

  Mali 深度分析                           Arm Performance Studio  绑定 GPU
                                          / Streamline / Frame    型号、driver、工具版本
                                          Advisor / Mali Offline  
                                          Compiler                

  Adreno 深度分析                         Qualcomm Profiler /     绑定 SoC、driver、counter
                                          Snapdragon Profiler     能力

  PowerVR 深度分析                        PVRTune / PVRPerfServer 驱动必须启用硬件 profiling
                                          / PVRScope              

  帧资源和 draw 检查                      RenderDoc               不自动提供功耗归因
  --------------------------------------------------------------------------------------------

### 2.2 GPU 能效证据分级

新增 `EnergyEvidence`，但不要求每台设备都提供相同数据。

  -----------------------------------------------------------------------------------------------------
  等级                    证据                               允许得出的结论
  ----------------------- ---------------------------------- ------------------------------------------
  E0                      无功耗数据                         仅报告正确性、性能和资源

  E1                      GPU 频率、利用率、硬件             分析负载，不声称测得功耗
                          counters、热状态                   

  E2                      电池电流、整机电量、固定窗口能耗   受控窗口的整机能耗趋势，不自动归因 GPU

  E3                      GPU/SoC 电源轨或硬件能量计数器     满足单位、采样和归因条件后报告子系统能耗

  E4                      校准仪器和可复现实验               更高置信度的能耗证据，仍需报告测量边界
  -----------------------------------------------------------------------------------------------------

禁止以下推断：

-   GPU 频率下降不等于功耗必然下降。
-   GPU busy 下降不等于每帧能量下降。
-   温度下降不等于 GPU 功耗下降。
-   整机电流下降不等于 GPU 单独节能。
-   CPU frame time 不等于 GPU execution time。
-   无 GPU rail 时不生成伪精确的 GPU watts/joules。

Android PowerStats 数据可能是累积值或事件触发采样，并非保证固定频率的
GPU
功耗流。必须记录来源、单位、采样方式、时间戳、计数器差分、回绕和归因范围。USB
连接可能改变设备充电状态，功耗测试必须明确供电边界。

### 2.3 能效决策优先级

1.  API、扩展、同步和生命周期合法。
2.  业务正确性、画质 oracle 通过。
3.  内存、延迟、帧节奏和热状态硬约束满足。
4.  对目标 workload 取得有效性能/能耗测量。
5.  A/A 噪声评估和配对 A/B。
6.  检查温控、降频、后台和长时表现。
7.  形成带适用范围的经验。

建议状态：`BLOCKED`、`EXPERIMENT_REQUIRED`、`QUALITY_FAIL`、`NO_GAIN`、`INCONCLUSIVE`、`PERFORMANCE_GAIN`、`ENERGY_GAIN`、`BALANCED_GAIN`、`REGRESSION`、`FALLBACK_APPLIED`。

性能改善但能耗增加时，不能自动采用；必须按业务目标和硬约束决策。

## 3. 新增数据合同

### 3.1 `GpuCapabilityProfile`

记录真实设备能力，不允许只根据 GPU 商标推断。

核心字段：

-   Device：SoC、GPU vendor/model、driver、OS、API level、ABI。
-   Graphics：GLES/GLSL/EGL version、renderer、实际 backend。
-   Capabilities：extensions、limits、formats、timer query、framebuffer
    fetch、PLS、multisampled render-to-texture。
-   Probes：实际入口点和功能 probe 的结果。
-   Captured time、环境哈希。

扩展被报告，不等于入口点可用；入口点可用，也不等于功能在目标配置正确。关键扩展需要正向
probe 和负控。

### 3.2 `PerformanceEvidence`

统一记录：

-   `cpu_submit_ns`
-   `gpu_execution_ns`
-   `present_latency_ns`
-   `frame_interval_ns`
-   `p50/p95/p99`
-   `gpu_frequency_hz`
-   `gpu_busy_percent`
-   `memory_bytes`
-   profiler、版本、counter source、sampling period、valid
    samples、disjoint、thermal state。

若使用 `GL_EXT_disjoint_timer_query`，必须异步读取结果并检查
disjoint；结果未 ready 时不能同步阻塞正常渲染。

### 3.3 `EnergyEvidence`

建议字段：

-   `grade`
-   `source`
-   `scope`（GPU / SoC / Device / Battery / External Meter）
-   `unit`
-   `energy_joules`
-   `current_ma`
-   `voltage_mv`
-   `start_timestamp_ns` / `end_timestamp_ns`
-   `sample_count`
-   `sampling_method`
-   `calibration_ref`
-   `charging`
-   `screen_brightness`
-   `refresh_rate_hz`
-   `thermal_state`
-   `attribution`
-   `limitations`

整机测量不能改名为 GPU 能耗。

### 3.4 `ExperimentReceipt`

在旧 receipt 上增量增加：

-   `performance_evidence_ref`
-   `energy_evidence_ref`
-   `measurement_profile`
-   `quality_profile`
-   `thermal_profile`
-   `power_state_profile`
-   `baseline_candidate_pair`
-   `aa_noise_profile`
-   `decision_outcome`
-   `fallback_outcome`

旧 CLI、Schema 和 receipt 保持兼容；新增字段采用版本化 schema。

## 4. 工作包与优先级

  ------------------------------------------------------------------------------------------------------------------------------------------------------
  工作包               优先级            内容                                                        退出条件
  -------------------- ----------------- ----------------------------------------------------------- ---------------------------------------------------
  V114-W00             P0                固定最新 commit/tree，映射                                  无丢失、无豁免、无重复计数
  基线与义务继承                         W0---W16、B01---B20、G01---G08、历史来源                    

  V114-W01 Fence       P0                修复 RR-01，覆盖创建、等待、清理、回退失败                  已完成观察全部保存；失败 receipt 和负控通过
  故障闭环                                                                                           

  V114-W02             P0                closure receipt、依赖哈希、原始产物、独立复核和撤回         有效证据能关闭；伪造/过期/错版本证据被拒
  当前验收验证器                                                                                     

  V114-W03 GPU         P0                GpuCapabilityProfile、计时能力、Perfetto/APA/AGI/厂商工具   真实设备可探测，未知值保留
  能力与测量适配                                                                                     

  V114-W04             P0                EnergyEvidence、PowerStats、GPU rail、整机电量、热状态      E0---E4 分级正确，性能/能效/质量不互相冒充
  能效测量与决策                                                                                     

  V114-W05             P0                六策略物理设备 A/A、A/B、组合、预算和回退                   每条适用策略有真实设备回执、质量 oracle 和经验反馈
  六策略真实硬件验证                                                                                 

  V114-W06 Android     P0                G01/G04/G05：壁纸、资源切换、Camera2/MediaCodec             生命周期、PTS/EOS、背压、资源退休和回退有实际证据
  业务主线                                                                                           

  V114-W07             P0                Cocos G02、Godot G03、Filament G06、Unity G07、G08          四引擎锁定版本、原生 GLES、业务 oracle 和负控齐备
  四引擎业务主线                                                                                     

  V114-W08             P0                50/10 经验、20 复合情境、12 质量/性能权衡                   唯一案例计数合格，失效和撤回影响决策
  经验和组合决策                                                                                     

  V114-W09 Agent       P0/P1             100 冻结、40 旗舰、25 项目闭环；研究雷达采用/拒绝/撤回      真实响应和独立复核；跨批次状态连续
  与研究雷达                                                                                         

  V114-W10             P0                最终 main CI、完整包、clean install、外部 receipt           所有适用义务关闭或明确 BLOCKED
  安装与最终验收                                                                                     
  ------------------------------------------------------------------------------------------------------------------------------------------------------

### 4.1 Profiler adapter

统一证据格式，不强行统一底层工具：

-   `perfetto-system`
-   `android-performance-analyzer`
-   `agi-gpu-counters`
-   `arm-streamline`
-   `qualcomm-profiler`
-   `pvrtune`
-   `renderdoc`

每个 adapter 声明支持 GPU/OS/driver/API、权限、原生 GLES
支持、采集字段、采样周期、开销、归因能力和失败状态。

### 4.2 能效实验模板

1.  固定 workload、commit、设备、分辨率、刷新率和画质。
2.  记录亮度、充电、热状态、网络和后台负载。
3.  先运行 A/A 估计噪声。
4.  按 AB/BA 或 ABBA 配对运行。
5.  分开记录冷启动、预热、稳定运行和恢复。
6.  记录 p50/p95/p99、GPU timer、频率、counter 和能耗等级。
7.  检查候选是否节能且不违反画质、帧节奏、内存和热约束。
8.  无法归因的能耗只形成趋势结论，不进入 GPU 专属经验。

最少四类
workload：GPU-bound、Bandwidth-bound、CPU/driver-bound、Mixed（UI+3D+粒子+后处理+动态资源）。

### 4.3 六策略实机矩阵

  --------------------------------------------------------------------------------------
  策略                    重点指标                     负控
  ----------------------- ---------------------------- ---------------------------------
  discard                 带宽、GPU                    后续消费者存在、附件代际错
                          busy、帧时间、能耗等级       

  fence ring              等待、CPU submit、GPU        null
                          time、slot、资源退休         fence、timeout、WAIT_FAILED、旧
                                                       generation

  texture/mip             纹理带宽、缓存、GPU          字体失真、mip 不完整、超预算
                          time、画质、内存             

  resolve once            resolve 次数、带宽、GPU      中间消费者、format/sample 不兼容
                          time、画质                   

  compute-to-fragment     compute                      API 不支持、缺
                          time、barrier、消费者、GPU   barrier、非法消费者
                          time                         

  coherent fetch          tile-local 路径、带宽、GPU   扩展缺失、coherent/non-coherent
                          time、颜色语义               混用
  --------------------------------------------------------------------------------------

软件 GLES 只验证软件路径正确性，不计物理
GPU。组合实验重新测量，不能把单项收益相加。GPU
时间或能耗缺失时可以通过正确性检查，但必须降低结论等级。

### 4.4 业务验收

Android： - G01：真机多实例、WallpaperService 生命周期、Surface/context
分离、隐藏停止提交、恢复首帧、资源/FD 曲线。 -
G04：真实资产、解码/转码、上传、shader
首用、取消、共享、热切换、缓存失效和回退。 - G05：Camera2 与 MediaCodec
解码输入分别验证；外部纹理→特效→屏幕+编码；PTS、EOS、背压、录制文件重解码。

四引擎： - Cocos native GLES：G02 商城/UI+3D，验证
Batcher、mask、透明、点击、状态缓存。 - Godot Compatibility：G03
战斗，验证蒙皮、粒子、bounds、LOD、负缩放、picking。 - Filament Android
OpenGL：G06 PBR，验证 glTF、IBL、材质、颜色、alpha、资源释放、1.81.0
真机资源。 - Unity URP GLES：G07 后处理，验证
URP/RenderGraph/RendererFeature/native texture/状态恢复/resize。 - G08
字体/Text3D：CJK/Latin、glyph atlas、淘汰再入、孔洞、挤出、法线、UV
和退化轮廓；继续禁止直接 vendoring 或翻译重写 `earcut.hpp`。

### 4.5 经验、Agent 和研究雷达

继承最低门槛：

  指标                         门槛
  -------------------------- ------
  唯一逻辑经验案例              ≥50
  冲突/反例                     ≥10
  复合决策情境                  ≥20
  质量/性能权衡                 ≥12
  可重放 A/B 协议               ≥30
  其中无收益/退化/混淆控制      ≥10
  端到端主线                      8
  完整失败/降级回退              ≥2

真实 Agent： - 冻结 F：100 个任务，保持原题和 rubric。 - 新增 N：至少 40
个旗舰任务。 - 项目闭环 P：至少 25 个，属于 N 的子集。 - Off/On
使用相同模型、预算、工具能力和项目输入，仅改变技能条件。 -
保留请求、响应、usage、重试、patch、构建、运行和回退证据。 - P0 非法生成
0；有效首次运行率 ≥90%；合法控制误报率 ≤5%。 -
独立评判者不能由执行者自审代替。

研究雷达： - 保留 90 天滚动窗口。 - 来源覆盖
Khronos、Android、ANGLE、Mesa、Arm、Qualcomm、Imagination、Cocos、Godot、Filament、Unity
Graphics。 - X 作为线索来源，规则采用需要一手来源或复现。 -
两次实际成功的线上批次证明状态连续。 -
采用、拒绝、待验证、撤回分别保存；无高价值变化允许 `SUCCESS_EMPTY`。

## 5. 统一验收门禁

### 5.1 Closure Receipt

每条义务记录：

`receipt_id / obligation_ids / case_ids / source_commit / source_tree / critical_inputs_manifest / environment_manifest / validator_version / execution_id / timestamps / raw_artifact_manifest / computed_result / failure_reason / independent_review_ref / review_verdict`

验证器必须拒绝：

-   commit/tree 或关键输入哈希不匹配。
-   设备、driver、ABI、backend、API 不一致。
-   原始产物缺失、哈希不匹配、过期或撤回。
-   重复计数。
-   软件/模拟器冒充物理设备。
-   mock 冒充真实 provider。
-   执行者自审冒充独立复核。
-   未执行却手填 PASS。
-   负控因环境未启动而被计为通过。

### 5.2 状态机

`OPEN → EVIDENCE_READY → INDEPENDENT_REVIEW_PENDING → CLOSED`

异常状态：`BLOCKED`、`FAILED`、`RETRACTED`、`EXPIRED`。

只有 `CLOSED` 才能计入正式关闭。`EVIDENCE_READY` 不能等同完成。

### 5.3 最终就绪条件

`technical_ready=true` 由 validator 计算，不能手工翻转。必须同时满足：

1.  历史义务完整保留且适用项有合格关闭证据。
2.  v1.1.3 继承义务和 v1.1.4 新增义务达到退出条件。
3.  物理 GPU、引擎、业务和 Agent 验收合格。
4.  无未处理 P0/P1 缺陷。
5.  最终 main commit/tree 有完整 CI。
6.  最终候选包与该 tree 一致。
7.  clean install 和首跑通过。
8.  独立复核通过。

技术就绪和发布授权仍是两个独立状态。

## 6. 90 天实施安排

  -------------------------------------------------------------------------------------------------------
  阶段              日期              工作重点                               阶段出口
  ----------------- ----------------- -------------------------------------- ----------------------------
  S0 基线与故障收口 12/01---12/07     RR-01、最终 main CI、validator         P1 修复；基线可复现
                                      设计、义务冻结                         

  S1 测量底座       12/08---12/21     Capability/Performance/Energy          Adreno 和 Mali
                                      合同，APA/Perfetto/AGI/厂商 adapter    建立真实测量档案

  S2 实机策略验证   12/22---01/18     六策略                                 适用策略有物理 GPU 回执
                                      A/A、A/B、画质、能效、热状态和经验     

  S3 业务和四引擎   01/19---02/08     G01/G04/G05、G02/G03/G06/G07/G08、20   四引擎和八主线有可复现入口
                                      工单                                   

  S4 Agent          02/09---02/21     100/40/25、50/10、研究雷达             真实评测与独立复核齐备
  与独立复核                                                                 

  S5 最终验收       02/22---02/28     closure verifier、最终                 义务关闭或明确 BLOCKED
                                      CI、安装包、报告                       
  -------------------------------------------------------------------------------------------------------

日期是建议执行窗口，不是对设备、Provider 或团队资源可用性的保证。

### 并行分工

-   工具组：RR-01、validator、Profiler adapter、证据合同。
-   Android 组：G01/G04/G05 和物理设备。
-   引擎组：Cocos/Godot/Filament/Unity。
-   评测组：Provider、冻结集和独立评审准备。
-   集成组：唯一主计划、schema、最终 CI 和安装包。

建议 PR： 1. RR-01 fence failure receipt。 2. closure receipt schema /
validator。 3. GPU capability profile。 4. Perfetto/APA/AGI/厂商
adapter。 5. EnergyEvidence 与能效决策。 6. 六策略真实硬件测量。 7.
Android G01/G04/G05。 8. 四引擎与 G08。 9. 经验、Agent、研究雷达。 10.
最终集成 CI、候选包和报告。

## 7. 资源与外部条件

  ----------------------------------------------------------------------------------
  资源                    用途                          缺失时处理
  ----------------------- ----------------------------- ----------------------------
  Adreno 真机             六策略、Android 业务、Adreno  软件验证继续，物理验收
                          counters                      BLOCKED

  Mali 真机               第二类                        不用第二台 Adreno 替代
                          GPU、TBDR/counters/能效对照   

  PowerVR（按历史义务）   PowerVR 规则与适用场景        不自动豁免旧义务

  Arm Performance Studio  Mali counter、shader 分析     记录工具/权限阻塞

  Qualcomm Profiler       Adreno                        按设备支持范围决定证据等级
                          GPU、系统、功耗和热数据       

  APA / Perfetto          Android                       无 producer 保留 UNKNOWN
                          时间线、PowerStats、GPU       
                          frequency                     

  PVRTune                 PowerVR counters              驱动未启用 profiling 时
                                                        BLOCKED

  Cocos SDK / Unity       原生引擎业务工程              无法构建时不计引擎通过
  Editor                                                

  Provider 与预算         100/40/25 真实评测            只准备数据，不生成虚假成绩

  独立复核者              经验、Agent、closure receipt  不允许执行者自审
  ----------------------------------------------------------------------------------

## 8. 验收指标汇总

  类别         指标                                                                最低要求
  ------------ --------------------------------------------- ------------------------------
  Fence        创建失败回执和回退状态                                              全部覆盖
  Closure      有效证据能关闭、伪造证据被拒                                            通过
  物理 GPU     不同物理 GPU 类别                                 ≥2，历史更严格要求继续适用
  策略         六策略真实适用路径、失败路径、Advisor、经验                           全覆盖
  复合决策     业务复合情境                                                             ≥20
  A/B          可重放协议 / 负控                                                  ≥30 / ≥10
  经验         唯一案例 / 冲突反例                                                ≥50 / ≥10
  质量权衡     业务场景                                                                 ≥12
  业务         G01---G08                                       8 条，至少 2 条完整失败/回退
  工单         B01---B20                                                           逐项验收
  引擎         原生 GLES                                                               4 个
  Agent        冻结 / 旗舰 / 项目闭环                                       100 / ≥40 / ≥25
  Agent 质量   P0 非法 / 首次运行 / 误报                                     0 / ≥90% / ≤5%
  研究雷达     新版本线上成功批次                                                        ≥2
  CI           最终集成 tree                                                   完整 CI 通过
  安装         候选包                                            确定性构建 + clean install

## 9. 风险与范围控制

P0： - fence 创建失败丢失观察。 - validator 无法关闭义务。 - 最终 CI
与代码树不一致。 - 软件 GLES 冒充物理性能。 - 无 Provider/独立复核却报告
Agent 完成。

P1： - 能耗受充电、亮度、刷新率和热状态干扰。 - APA Frame Profiler
不支持原生 GLES，工具路径选错。 - 厂商 counter
不同型号/驱动不可直接比较。 - G05 的时钟、PTS、EOS、背压不完整。 - 引擎
shader demo 冒充业务工程通过。

范围停止规则：某条业务线满足原验收后就停止扩展，不增加不必要的新玩法、资产格式和框架。设备、SDK、Provider
或复核资源不可用时，继续完成主机端工作，并明确保留 BLOCKED，不以模拟器和
fixture 替代。

设备和权限约束： - Android 优先 Java，图形代码 C++17。 - 保留旧
CLI、Schema、模型路由和触发条件。 - 增量修改，编辑前检查工作区差异。 -
未经批准不得通过 USB push 超过 250 MB；不拆分规避。 - APK
安装/卸载和设备操作遵循授权。 - 未获授权不提交、推送、合并、部署或发布。

## 10. 最终交付目录建议

``` text
docs/v1.1.4/
  development-plan.md
  execution-status.md
  acceptance-matrix.json
  obligations.json
  energy-measurement.md
  profiler-compatibility.md
  closure-receipt.schema.json
  final-acceptance-report.md

benchmarks/device_lab/
  capability_profile.py
  performance_evidence.py
  energy_evidence.py
  adapters/perfetto/
  adapters/apa/
  adapters/agi/
  adapters/arm_streamline/
  adapters/qualcomm/
  adapters/pvrtune/

benchmarks/energy/
  workloads/
  protocols/
  fixtures/
  analysis/

tools/
  check_v114_acceptance.py
  validate_closure_receipt.py
  gpu_capability_probe.py
```

路径是规划建议，优先扩展已有模块，避免重复建设。

## 11. 最终结论

v1.1.4 要把 GLES Expert Skill
从"具有大量规则和实验能力的专家知识包"推进为：

**能够识别真实 GPU
能力、理解业务约束、测量性能和能效、验证画质、决定是否采用优化、失败时安全回退，并用独立证据证明结论的工程决策系统。**

最重要的三个交付：

1.  真实硬件测量体系：Adreno、Mali，必要时 PowerVR。
2.  可信验收闭环：真实 closure receipt、独立复核、最终代码树 CI。
3.  真实业务与 Agent 闭环：四引擎、八主线、20 工单、100/40/25 评测。

只有这三条同时完成，才考虑下一阶段 v1.2.0。若仍有物理设备、Provider
或历史义务未完成，继续保留 PARTIAL/BLOCKED，不用版本号宣布最终完成。

## 12. 官方资料与项目依据

### Android / Google

-   APA
    发布说明（2026-05-19）：https://developer.android.com/blog/posts/introducing-android-performance-analyzer-the-next-evolution-in-profiling-for-android
-   APA Frame Profiler
    兼容性：https://developer.android.com/android-performance-analyzer/frame-profiler/compatibility
-   APA System Trace
    数据说明：https://developer.android.com/android-performance-analyzer/view/data
-   AGI GPU
    Counters：https://developer.android.com/agi/sys-trace/counters
-   Android PowerStats
    HAL：https://source.android.com/docs/core/power/power-stats-hal
-   APA 确认实际渲染
    API：https://developer.android.com/games/develop/vulkan/detect-rendering-api

### Arm

-   Arm Performance
    Studio：https://developer.arm.com/tools-and-software/arm-performance-studio
-   Streamline：https://support.arm.com/tools-and-software/streamline-performance-analyzer

### Qualcomm

-   Qualcomm Profiler User
    Guide：https://docs.qualcomm.com/doc/80-54323-2
-   Qualcomm Linux Graphics
    Guide：https://docs.qualcomm.com/bundle/publicresource/topics/80-80020-19

### Imagination

-   PVRTune
    Manual：https://docs.imgtec.com/tools-manuals/pvrtune-manual/html/pvrtune-manual/topics/introduction.html
-   PVRPerfServer：https://docs.imgtec.com/tools-manuals/pvrtune-manual/html/pvrtune-manual/topics/pvrperfserver-overview/pvrperfserver.html

### Khronos

-   OpenGL ES Registry：https://registry.khronos.org/OpenGL/index_es.php

### 项目基线

-   最新
    main：https://github.com/oahc09/gles-rendering-expert-skill/commit/5021f77b6c2616739565d537f04e41a610bdf9b9
-   v1.1.3
    执行状态：https://github.com/oahc09/gles-rendering-expert-skill/blob/5021f77b6c2616739565d537f04e41a610bdf9b9/docs/v1.1.3/execution-status.md
-   v1.1.3
    验收验证器：https://github.com/oahc09/gles-rendering-expert-skill/blob/5021f77b6c2616739565d537f04e41a610bdf9b9/tools/check_v113_acceptance.py
-   Fence
    实验实现：https://github.com/oahc09/gles-rendering-expert-skill/blob/5021f77b6c2616739565d537f04e41a610bdf9b9/benchmarks/workflow/strategy_render.py

------------------------------------------------------------------------

**规划状态：已形成 v1.1.4
迭代建议；尚未写入仓库、创建分支、实施或发布。**
