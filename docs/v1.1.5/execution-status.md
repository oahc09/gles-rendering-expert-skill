# v1.1.5 PR01–PR10 执行状态 · 2026-12-06

最终收口实现已提交至 `8193854`，[完整 CI #59](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/50583461439) 通过（主机单元回归清单 1,252 项、0 项跳过）。v1.1.5 三种验证包固定该基线，v1.1.3 候选包固定 `ced689b`。新增修复、独立 Windows/WSL 编译与实验、G04 尝试、逐包 SHA-256、产物链接及最新正式阻塞见 [最终收口实施与验收记录](final-audit-execution.md)。

实施基线是 `main@9d7d6798149c702693bc66904eb25445600b8ec8`，Git tree `28d7ec60fd25678e8d2ad8e85f7e16df29585d5d`。本轮依据 2026-12-06 任务书，原文件 SHA-256 为 `2dbcc6c15676a3a6151fe79221bcc6db7846b4b3a7729c74e5a754425741364b`。历史来源和前版义务继续由 [v1.1.4 台账](../v1.1.4/obligations.json) 及原验证器核对。现有 v1.1.3 候选包绑定 `ced689b`。

| 范围 | 当前交付 |
| --- | --- |
| PR01 统一当前入口 | README 和 SKILL 指向当前台账。技能版本元数据和旧工具入口沿用已有值。 |
| PR02 高风险规则 | 登记顶点输入、后端证据、Windows 上下文、变换反馈与 compute 四条规则。冻结 Registry 可精确检查命令或枚举。主机使用 GLES 3.0 头文件编译通过通用顶点输入对照，拒绝桌面 `glVertex3f`。完整 31 卡和挂接片段审计待推进。 |
| PR03 任务路由 | 八类意图有入口，G04 首条路径从任务路由到实际证据复核。纯文档模式走相同索引，保留未知 API 和后端。 |
| 多证据关单合同 | 组合器验证多个可信 oracle 结果、AND/OR、重复 run、证据范围和失效重开。当前用于合同测试，v1.1.4 W01 正式验证器继续独立运行。 |
| PR04 三种分发包 | 同源重复构建、依赖、干净安装和首跑通过，产物标记为 DEVELOPMENT_PREVIEW。见 [PR04 验证记录](#pr04-三种分发包)。 |
| PR05 Android 业务手册与首条回放 | G01、G04、G05 已有从症状到源码、回退、复验和证据的业务手册。G04 固定夹具的统一入口回放已通过。见 [PR05 回放记录](#pr05-android-业务手册与回放)。 |
| PR06 六策略与能效接入 | 六条软件回执、实际回退、经验反馈及采用分支合成对照通过。真机采用保持 BLOCKED。见 [证据接口与复现](advisor-evidence.md)。 |
| PR07 引擎手册、业务路由与经验 | 8 条主线、20 个工单完成路由映射。Godot G03 与 Filament G06 的固定回放补齐本轮证据，3 条观察归为 2 个逻辑案例。见 [引擎手册和入库复现](engine-business.md)。 |
| PR08–PR10 集成验证 | G03 多证据签名测试、Agent 离线预检与历史线上雷达连续性已验证。`main@1532ab2` 的完整 CI #53 通过，1,513 项通过、0 项跳过。三种本地验证包与 CI 构建指纹一致。正式整版验收仍待真机、业务、模型和独立复核。见 [CI、验证包与剩余验收](remaining-acceptance.md)。 |

## PR07 引擎回放与经验

本轮基线 `main@36fc85f2e9b93783937a1bba5164e8655284bfe4`，tree `4361cf3dfbfc5940c3e69b217a07b26643318bd8`。`tools/gles.py route B01` 至 `B20` 保留原计划的多主线关系，B20 同时保留 W02/W10。Cocos G02、Unity G07 与业务 Text3D 已有诊断与待验路径。

| 范围 | 本轮实际结果 | 证据等级 |
| --- | --- | --- |
| Godot 4.5.1 G03 Linux | 从原始项目执行 Mesa llvmpipe GLES 3.2，固定四帧与拾取通过。桌面 GL 错误驱动控制退出码为 1。 | ENGINE_HOST_SOFTWARE_OBSERVATION |
| Godot 4.5.1 G03 Android | 使用既有导出 APK，在 API 37 x86_64 AVD 的 NVIDIA GLES 3.1 转译后端复跑，比较了 APK 内嵌脚本和运行输入哈希。正向四帧通过，错误驱动预设返回 FAIL。SwiftShader 3.0 的早期运行出现 shader 编译错误及读回失败，保留原始日志。 | ENGINE_EMULATOR_OBSERVATION |
| Filament 1.81.0 G06 Android | 使用 Android Studio JBR 25、Gradle 9.5.1、SDK 37 离线从本轮源码强制构建。API 37 AVD 上完成模型切换、required extension 拒载、拾取、光照切换、四张缩略图和 10 轮 SwapChain 重建。各轮恢复首帧，销毁后的 FD 样本均为 121。首帧后过早请求 PixelCopy 的失败记录保留，延后采集通过。 | ENGINE_EMULATOR_OBSERVATION |

证据目录 `v1.1.5-pr07-20261206` 保留 Linux 的 `g03-linux`、Android 的 `g03-android-host`、Filament 的 `g06-final`、本轮回放脚本、`experience-final.sqlite3` 及 `experience-validation-final.json`。库中 2 个唯一逻辑案例均为 CANDIDATE，3 条分范围观察复核通过。修改证据等级及替换 G03 视口读回的两项负控均被拒绝。这些结果适用于固定夹具和上述后端。

| 外部资源 | 对应待验 |
| --- | --- |
| 可采集日志的 Adreno 与 Mali 等目标真机 | G03 Android 真机、G06 1.81.0 真机窗口引用和长时资源曲线。 |
| Cocos Editor／native Android 导出模板、授权商城源码和样本 | G02、B02、B11 等真实项目复验。 |
| Unity Editor 与锁定 URP/Android SDK、获准的画面和插件工程 | G07、B12 等 RenderGraph、后处理、resize 与宿主状态复验。 |
| Godot 蒙皮、LOD 与负缩放角色；Filament 真 glTF、纹理、透明、蒙皮与 IBL；授权字体及 Text3D 数据 | 完整 G03、G06、G08 业务范围，与固定夹具证据分开验收。 |

## PR06 软件闭环与采用对照

基线 `main@11337c283dd5350fd903744c281e86895d188b96`，tree `399ed2625508d4a25c3e9be6853446a593de0f55`。五条 Mesa 和一条锁定 ANGLE 策略的真实软件 GL 回执通过复核，六条能效均为 E0。discard 加单次 resolve 的组合通过。禁用 coherent fetch 扩展时，实际执行的 ping-pong 路径保留，Advisor 保持 baseline。真实字形反例被拒绝。七种 Fence 故障有原始回执和停止前的观察，回退结论可复算。反馈录入七个软件候选记录，其中一个字形反例。该反例的撤回流程在外部测试库运行。

模拟的双收益对照触发采用分支。无收益、收益冲突、scope 不符与缺采样均保留 baseline。更换环境、源码树、工作负载、原始哈希、过期和篡改回退像素的输入均被拒绝。主机单元测试、v1.1.3 回执回归和原 W01 签名集成测试通过。外部目录 `v1.1.5-pr06-20261206` 保留实际软件回执和故障检查点、`verify-pr06.py`、测试经验库、合成控制及 `bridge-final/verification.json`。

物理验收需要可安装调试构建的 Adreno 和 Mali 真机、真实业务工程与固定资产、设备和驱动的可用计时／计数器、可归因的能耗窗口、同范围画质与回退 oracle，以及独立复核。本轮软件路径保持生产 baseline，物理 GPU 时间和真实能耗未采集。

## PR04 三种分发包

本轮固定源码为 `main@6f69b2c39bfa2deae2bfeba1204415d5a5972fd4`，tree `d1cede8bd583e2bd4dad280442680d4681512bf4`。三份 ZIP 从同一提交读取文件并逐一核对 Git blob。本轮打包器和 profile 规则作为构建输入单独保留并记录哈希。字节数为入包源码内容总和，归档大小和 ZIP 哈希另存于外部回执。

下例 `/path/to/...` 与 `SHA256_FROM_BUILD` 为占位符，替换为实际的新 ZIP／安装目录路径与构建输出的 SHA-256；安装目录须为空或不存在。

| 包 | 文件数 | 源码字节数 | 干净安装首跑 |
| --- | ---: | ---: | --- |
| Core | 131 | 871,722 | 从 SKILL、任务索引到 G04 手册的离线路径通过，31 张卡齐全。离线 Registry 能查询 `glVertexAttribPointer`；运行时检查记为 NOT_RUN。 |
| Engineering | 219 | 1,341,417 | 安装目录内的路由、API 查询、doctor、经验 CLI 启动通过，Mesa discard 实验返回 HOST_PASS。 |
| Lab | 2,047 | 24,422,994 | 全部跟踪文件入包，Mesa discard 首跑通过，冻结题集完整性验证通过。模型执行状态仍为 NOT_PROVIDER_EVALUATED。 |

Core 和 Engineering 满足规划中的 2 / 6 MiB 预算。依赖核验覆盖活跃文档图、任务索引及相应包内入口。清单标记转到其他 profile 的工具或历史归档链接，Engineering 的 Mesa 首跑在 WSL 执行，Windows 上的 doctor 将该运行依赖报告为 BLOCKED。Engineering 包内另通过 G04 主机解码测试和六条软件策略，回执见 `engineering-strategies` 和 `engineering-g04-host.stdout`。完整 Lab 验收另需锁定的 Khronos XML、SDK 和相应设备或 provider。

~~~sh
python tools/package_skill.py build /path/to/core.zip --profile core --commit 6f69b2c39bfa2deae2bfeba1204415d5a5972fd4
python tools/package_skill.py install /path/to/core.zip /path/to/new-core --dry-run
python tools/package_skill.py install /path/to/core.zip /path/to/new-core --expected-sha256 SHA256_FROM_BUILD
python tools/package_skill.py doctor /path/to/new-core
~~~

用 `engineering` 或 `lab` 代替 `core` 即可构建其余两种包。`--dry-run` 校验整包后预览安装操作。相同包再次安装返回 `ALREADY_INSTALLED`。本地修改或不同包身份会阻止原地覆盖。升级使用另一空目录，切回此前校验通过的目录即可回退。

从安装目录执行 Python 工具时，用 `PYTHONDONTWRITEBYTECODE=1` 将子进程也纳入禁止写入字节码的设置，并将实验输出放在安装目录之外。这样首跑后的严格清单校验仍可通过。

外部目录 `v1.1.5-pr04-20261206` 提供 `verify-pr04.py`。在应用本轮打包器的工作树执行 `python verify-pr04.py <仓库根目录> <新证据目录>`。`verified-final/verification.json` 记录两次构建哈希、安装、doctor 与首跑，配套目录保存构建工具副本、原始输出和实验回执。初次检查发现的 Engineering 缺依赖失败保留在早期验证目录。用兼容入口重建的历史 `ced689b` ZIP 与原候选包哈希一致。上述三份开发验证包各有自己的源码身份。

## PR05 Android 业务手册与回放

本轮基线 `main@7b8a7f951fdb626231f208381155f1e042431f46`，tree `839271befca21c13b6df30f8eda37d015be40746`。入口分别为 [G01 系统壁纸](../../examples/android_cases/wallpaper/README.md)、[G04 异步资源切换](../../examples/android_cases/resource-switch/README.md)和 [G05 相机／视频双输出](../../examples/android_cases/media-dual/README.md)。G01、G05 手册引用已有设备证据，本轮重新运行 Android 主机测试共 31 项。

G04 在 API 37 x86_64 AVD 的 SwiftShader GLES 3.0 上通过 10 项固定夹具。晚到的 A 按同一会话、context 和 drawable 重新核对后被丢弃，B 保持可见。shader 缓存身份不符时实际执行源码链接，坏资产和预算拒载保留蓝帧。取消推进请求号，退出推进会话号。旧纹理的 fence 返回 `GL_ALREADY_SIGNALED` 后退休。独立截图核对得到冷帧 RGB `227,52,75`，切换后和取消后 RGB `36,120,230`。两项负控分别修改当前 drawable 代次及关闭 shader 回退标志，离线校验均拒绝。

外部目录 `v1.1.5-pr05-20261206` 保留路由输出、`g04-final/g04-acceptance.json`、逐字节一致的 `g04-reverified.json`、安装哈希、APK、构建与主机日志、截图及负控结果。工作树的 profile 依赖核对结果单独记录。候选包继续使用 `ced689b`；此前 PR04 的三个开发包仍对应 `6f69b2c`。

## G04 路径

从仓库根目录运行。前三条为离线路由／查询；`verify --serial` 需要已连接的 API 37 AVD（或目标设备）、JDK 17 与已预热的 Gradle 缓存，将 `emulator-5554` 替换为实际序列号、`/path/to/new-evidence` 替换为尚不存在的新证据目录。`--evidence` 一条只复核该目录中的已有证据。

~~~sh
python tools/gles.py route G04
python tools/gles.py diagnose "异步资源切换，迟到回调"
python tools/gles.py check --api 3.0 --symbol glVertexAttribPointer
python tools/gles.py verify G04 --serial emulator-5554 --replay-out /path/to/new-evidence
python tools/gles.py verify G04 --evidence /path/to/new-evidence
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
| G01 可采日志的真机、代表性壁纸资产、显示校准设备 | 真机桌面与预览多实例、10/30 分钟 FD/内存/帧及热状态、实体 HDR。 |
| G04 获准的业务项目、代表性资产、旧 shader binary 样本及目标真机 | 业务解码或转码、持久缓存、热切换、资源压力及目标首帧预算。 |
| G05 代表性业务媒体及目标真机相机、硬编解码与显示能力 | 真机两路输入、编码负载、背压、方向／色彩及复杂生命周期。 |
| Adreno/Mali 真机、其他适用平台和测量设备 | 原生驱动、GPU 功耗及第二类物理 GPU。 |
| Cocos/Unity 工具链、获准引擎或 MAGE 业务输入、模型 provider 与预算 | 后续引擎和真实 Agent 验收。 |
