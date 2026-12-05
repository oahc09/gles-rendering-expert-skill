# v1.1.3 执行状态 · 2026-12-05

当前推进 **S2 六策略与业务覆盖**。六策略软件闭环和经验治理已运行，G01 真机预览已通过，其真机多实例和长时仍待验证，交付点 A、B、C 均待验收。

实施起点为 `d73240bd34b48a3641fd8ed4799b287681295e70`，包含 PR #18 的四项修复。候选包与这次主机 CI 绑定到下述通过基线。历史检查器继续保护 25 个来源文件和 146 项义务。当前台账另外映射 60 个 ID，其中增强计划 W0–W16 的原文条款仍需核对。

## 通过基线与交付包

| 项目 | 证据 |
| --- | --- |
| 基线 | `main@ced689bcfb1c74c720e30a4192da87a3c0d60f83`，Git tree `044d0b877fe091c34159412ee6945d41b2797e22` |
| 完整主机 CI | `GLES candidate validation` 的 `host-contracts` 成功，最终回归清单记录 1,484 项通过，0 项跳过。[CI #46252303490](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/46252303490) |
| CI 产物 | `gles-v108-host-reports` 已上传，包含本次主机运行报告。[产物 #15306682254](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/46252303490/artifacts/15306682254) |
| 候选包 | `gles-rendering-expert-skill-v1.1.3-candidate-ced689b.zip`，SHA-256 `fe46f7cf285724cf907e355cb1611c2877d6216a0378765d07a7308f6b7a8d57`。两次构建一致，包内 1,994 个源码及资源文件逐一匹配该 Git tree 的 blob。 |
| 干净安装 | Git 仓库外的空目录安装通过。包自检为 `PACKAGE_VERIFIED`，Mesa llvmpipe 的 discard 首跑为 `HOST_PASS`，回执导入后经验库校验通过。外部交付目录保存了 `package-verification.json` 和 `clean-install-strategy-receipt.json`。 |

这组证据适用于上述提交和源码树。包版本为 `v1.1.3 candidate`，技能稳定版元数据为 `1.0.2`。完整技术验收仍为 `technical_ready: false`，发布授权独立记录。

| 范围 | 状态 | 实际证据与剩余条件 |
| --- | --- | --- |
| W00 / W01 | PARTIAL | R2-01 至 R2-04 本地验证通过。阴影实际片段按 GLES 3.0、3.1、3.2 核心头编译，Mesa GLES 3.0 和 3.2 执行边缘 PCF 与负控。高风险片段清单目前覆盖阴影三段，其他规范性示例和增强计划原文待补。 |
| W02 / W03 | PARTIAL | 壁纸 Git 工程已生成源文件哈希和所有权声明。主机 llvmpipe 的 discard 实验已关联 ProjectContext、两次真实 DeviceLab 采集和实际像素回执，并通过 8 类失配负控。动态业务、跨平台和真机运行证据的通用绑定仍待验证。 |
| W04 / W05 | PARTIAL | 六策略取得软件 GLES 回执，coherent fetch 使用锁定 ANGLE。禁用该扩展时候选保持 BLOCKED，ping-pong baseline 通过。discard + 单次 resolve 完成四路实际画面对比。导入 7 个逻辑案例，其中 1 个实际字形画质反例，验证同条件拦截、撤回、证据缺失传播、自审拒绝。尚待 50/10、独立复核、真机计时和额外业务边界。 |
| W06 | PARTIAL | G01 壁纸通过真机预览和 API 37 模拟器多实例、resize、后台恢复及 10/30 分钟采样。G04 固定资产异步切换和取消已通过主机与 API 37 模拟器验证。G05 固定 SDR AVC 双输出、回读、关键帧 seek 与注入背压已通过主机与 API 37 模拟器验证。实体 HDR 校准、第二类物理 GPU、真机多实例与长时、G05 真机与业务媒体及 G04 业务工程集成仍待验收。 |
| W07 | PARTIAL | Godot 4.5.1 的 G03 初始回放已通过 Linux 软件 GLES 3.2 和 Android API 37 x86_64 模拟器 GLES 3.1，两个平台均有错误驱动负控。Filament 1.66.0 的 G06 基础子集在 API 37 模拟器和 Adreno 830 真机通过，1.81.0 的模拟器资源回归通过。完整业务与设备矩阵、Cocos 和 Unity 工程仍待完成。 |
| W08 | BLOCKED | 冻结 100 题数据校验通过，真实响应 0。真实 provider 预算、独立预审、40 个旗舰任务和其中 25 个项目闭环仍待满足。 |
| W09 | PARTIAL | 实际 90 天抓取显示 Unity releases 空、URP changelog 两条候选。续跑保留已知身份，部分来源命中限流。此前两次定时成功均早于状态接续实现，仍需新版本的线上状态产物。 |
| W10 | PARTIAL | `ced689b` 的完整主机 CI、可复现候选包和干净目录首跑已通过。仍需验证关闭回执及独立复核，并在最终验收代码树变化后重新绑定完整 CI。 |

## 剩余验收项

以下门槛沿用[开发任务书](../GLES_Rendering_Expert_Skill_v1.1.3_Development_Plan_2026-11-28.md)。

| 范围 | 待补证据与验收 |
| --- | --- |
| 继承义务与规范片段（W00–W01） | 取得 v1.1.2 增强计划原文，并逐项核对 W0–W16 与现有 25 个历史来源、146 项映射；补齐任务书要求的实际 Markdown 片段最低版本与扩展验证。 |
| 项目接入、策略与经验（W02–W05） | 将现有主机绑定验证扩展到指定业务、设备和项目。补齐六策略在适用业务与设备上的硬约束、补采、预算、A/A、A/B、停止、回退和反馈。决策合同已有 22 个主机请求通过。仍需核验 ≥30 个可重放 A/B 协议（其中 ≥10 个无收益、退化或混淆控制）、≥20 个正负复合情境、≥12 个质量/性能权衡场景，以及 ≥50 个唯一经验案例（其中 ≥10 个冲突或反例）。 |
| Android 与引擎业务（W06–W07） | 完成 G01 真机多实例与生命周期，G02 Cocos 商城、G03 Godot 完整战斗、G04 异步资源的业务工程集成与真机验证、G05 相机/视频双输出的真机与业务媒体复验、G06 Filament 完整 PBR 与 1.81.0 真机资源验证、G07 Unity URP 特效、G08 字体/Text3D。收齐四引擎原生 GLES、20 工单和八主线的逐项运行记录，各主线有负控，至少两条完整验证失败或降级回退。MAGE 专项仍需授权项目输入。 |
| 物理 GPU、显示与平台（W04、W06–W07、W10） | 补齐第二类物理 GPU，优先 Mali，并核对各厂商、平台和特定场景的继承义务。完成规定的真机 10/30 分钟长时及热状态验证、实体面板 HDR 校准、Windows ANGLE/WoA 和 Embedded Linux 真实运行。保留设备、驱动、ABI、实际 backend、帧与资源证据。 |
| 真实模型与独立复核（W08） | 提供可用 provider、模型和预算，完成独立预审，执行冻结 100 题真实 Off/On、≥40 旗舰任务（含 ≥25 项目闭环）。分别报告正文与完整项目协议，核验 P0 非法生成 0、有效首次运行率 ≥90%、合法控制误报率 ≤5%。 |
| 研究雷达（W09） | 在新版本线上调度中取得两次实际成功的批次，验证状态跨批次延续。完成受审阅的采用、拒绝或撤回，并与业务实验关联。 |
| 关闭回执与最终收口（W10） | 实现正式关闭回执验证并取得独立复核。逐项将适用义务与合格证据关联，计算技术就绪；最终验收代码树如变化，重新构建包并运行、归档该树的完整 CI。 |

### 需外部资源的项目

| 资源类别 | 所需资源及对应验收 |
| --- | --- |
| 真机、显示与平台 | 可安装调试 APK 并采集日志的 Android 实机窗口，至少包括 Adreno 与另一类物理 GPU，优先 Mali。需要 HDR 面板及经校准的亮度/色度测量仪，另需 Windows on Arm ANGLE 和 Embedded Linux 实机或板卡。用于真机多实例、资源/媒体、性能、热状态及跨平台验证。 |
| 引擎 SDK 与项目输入 | 可构建 Android 原生工程的 Cocos 编辑器或 SDK 与导出模板。具有有效授权并能构建 URP Android 项目的 Unity Editor 和工具链。MAGE 迁移需要获准的源码或最小可复现场景。Godot 4.5.1 官方模板和 Filament 公开依赖已经可用。 |
| 模型与预算 | 可运行真实 Off/On 的 provider 与模型配置，及支持冻结 100 题、≥40 旗舰任务（含 ≥25 项目闭环）和规定重复次数的预算。提供预算与运行授权，凭据在执行环境配置。 |
| 独立复核与历史材料 | v1.1.2 增强计划原文、可核验的独立复核者及复核时间。用于冻结题集预审、评分复核、经验和关闭回执复核。 |

### 本轮新增的本地与模拟器证据

外部证据目录 `v1.1.3-local-acceptance-20261129` 保留两条可复现路径。基线候选 ZIP 仍绑定 `ced689b`。

- **W02 主机软件绑定**。两次 DeviceLab 采集的环境指纹一致，构建源码哈希与 ProjectContext 一致。真实 discard 回执通过校验，可关联同一报告的 Mesa 渲染器与 GLES 版本。8 个负控分别否决后端、源码提交、环境指纹、context 或 drawable 代际、原始捕获哈希、workload 和质量 oracle 失配。见 `w02-binding-validation.json`、配套原始回执与 `check-w02-bindings.py`。验证范围为软件 GLES，设备计数器与物理性能仍待采。
- **W03 主机决策合同**。现有能力与约束 oracle 的 22 个不同请求均通过，逐例保留实际输入、决策 ID、候选状态及阻塞原因。见 `w03-decision-scenarios.json` 和 `record-w03-decisions.py`。完整业务场景与复合情境另外计数。
- **G03 Android 模拟器回放**。从官方 Godot 4.5.1 调试模板导出 x86_64 APK，在 API 37 模拟器实际运行 GLES 3.1。四帧通过实例数、扩容、拾取、HUD 与粒子检查。Linux 软件 GLES 3.2 同一回放通过；Linux 和 Android 的错误驱动期望均被拒绝。见 `g03-repro-verification.json`、原始日志、APK 和四张读回。验收脚本核对已安装 APK 与本地产物哈希，以及 Android 回执中的源码与导出配置哈希。导出预设与回放检查的本轮工作树改动由对应源码哈希标识。

### G04 资源切换专项

[复现入口](../../examples/android_cases/resource-switch/README.md)覆盖限定 RGBA 资产。主机实际执行同一解码器，验证有效像素、坏格式与预算拒绝。API 37 x86_64 模拟器运行 GLES 3.1，记录冷启动各阶段、A 慢 B 快、warm/shared、过期 shader 身份回退、坏资产、超预算、取消和加载中退出。A 的迟到结果未执行 GL 上传，旧纹理在 fence 返回已完成后删除，系统截图中 B 的颜色在拒绝与取消后保持可见。

外部证据目录 `v1.1.3-g04-20261129` 保存 `g04-acceptance.json`、可离线校验的 `verify-g04.py`、APK、原始日志和截图。源文件与 APK 哈希记录在验收回执中。此项覆盖 G04、B04 和 B18 的固定夹具子集。完整 B18 的磁盘 program binary、热更新与跨环境缓存仍待补证。

| G04 外部资源 | 对应待验项 |
| --- | --- |
| 可安装调试 APK 并采集 GLES 日志的真机，含 Adreno 与第二类物理 GPU | 重放切换和退出，在较重实际负载下采集 fence 等待、资源占用和纹理退休，验证不同驱动的首帧与缓存回退。 |
| 获准的 Cocos 或 MAGE 构建环境、真实资产或最小场景与缓存样本 | 接入工具链的读取、解码或转码、上传、着色器首用和热切换。覆盖实际资产的取消与共享、持久化缓存拒载。 |

### G05 相机与视频双输出专项

API 37 x86_64 AVD 以 OpenGL ES 3.1 执行 [G05 固定夹具回放](../../examples/android_cases/media-dual/README.md)。Camera2 虚拟后置相机在录制 36 帧后继续预览至 75 帧。MediaCodec 解码 48 帧 AVC 夹具，预览与编码各输出 48 帧。两路共用 OES 采样及效果，分别生成可回读的 MP4。Android MediaCodec 分别重新解码 36、48 帧到 EOS，主机 FFmpeg 全帧核对帧 ID、色块和 PTS。相机输入记录了 90° 方向和实际纹理变换，dataspace 为未指定。视频夹具的 AVC SPS 由 320×240 裁切至 318×238，Android 解码记录了显示尺寸与 dataspace，输出为 BT.709 SDR。

关闭预览后从 1,000,000 µs 的同步帧启动解码，录制 24 帧，输出 PTS 从零开始。注入编码积压后，预览仍输出 48 帧，编码跳过 3 帧后恢复，保留 PTS 缺口并正常排空，写出 45 帧。该证据覆盖 G05 和 B05 的固定组合，B16 的宿主恢复和 B19 的 HDR 路径仍待验收。

外部证据目录 `v1.1.3-g05-20261205` 保存 `g05-acceptance.json`、实际安装的 APK、日志、截图、AVC 头、四个录制文件及可复现源码。回执绑定工作树基线 `5021f77`、本轮源文件哈希和已安装 APK 哈希。候选包仍绑定 `ced689b`。

| G05 外部资源 | 对应待验项 |
| --- | --- |
| 可安装调试 APK 并采集日志的 Adreno 真机和第二类物理 GPU，优先 Mali | 复验真实相机传感器方向、前后镜头与 crop/dataspace、硬件编解码、宿主恢复、持续背压和资源占用。 |
| 获准的业务视频样本及目标编解码配置 | 验证业务分辨率、帧率、色彩和运行中连续 seek，如要求支持其他编码组合则逐项复验。 |
| 实体 HDR 显示、校准仪及可信 HDR 信号源 | 验证 B19 的端到端色彩与实体面板输出。 |

线上研究雷达历史运行可见 [2026-11-16 批次](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/43855916360) 与 [2026-11-23 批次](https://github.com/oahc09/gles-rendering-expert-skill/actions/runs/45175590205)。URP 来源使用官方 [包 changelog](https://github.com/Unity-Technologies/Graphics/blob/master/Packages/com.unity.render-pipelines.universal/CHANGELOG.md) 的提交历史。

引擎复现入口见 [Godot G03](../../examples/engine_cases/godot-g03/README.md) 和 [Filament G06](../../examples/engine_cases/filament-g06/README.md)。

## G01 模拟器专项证据

两台 API 37 x86_64 AVD 安装了 SHA-256 一致的壁纸 APK。SwiftShader 路径中，桌面和预览各有独立 EGL owner 线程。关闭预览后桌面线程及其图层保留并继续呈现。预览在 `1000×2200` 下仍出图，恢复原尺寸后桌面继续呈现。设置页遮住桌面时，图层最后一次呈现时间戳在两次采样间未变，返回后重新推进。该检查通过 SurfaceFlinger 观察呈现，应用内部 GPU 提交计数未采集。

| 模拟器后端 | 实测时长 | 采样数 | FD 起止 | PSS 范围 |
| --- | ---: | ---: | ---: | ---: |
| NVIDIA 转译，GLES 3.1 | 600.973 秒 | 41 | 139 → 135 | 31,013–31,321 KiB |
| SwiftShader 转译，GLES 3.0 | 1800.683 秒 | 121 | 166 → 166 | 29,340–30,819 KiB |

两轮均在桌面壁纸前台运行，每 15 秒采样，进程 PID 与目标图层保持稳定，每个采样窗口均取得新的呈现时间戳。GPU 时间与功耗缺失。两个 AVD 都未报告 HDR 类型，壁纸选择 SDR RGBA8，另有 Java HDR 策略、嵌入 shader 编译及 Mesa HDR→SDR 数值控制通过。结论覆盖两套模拟后端的软件路径。实体显示校准需要实际面板测量，第二类物理 GPU 仍待验收。 [Android Emulator 图形模式](https://developer.android.com/studio/run/emulator-acceleration) [Android 混合 SDR/HDR 验证](https://source.android.com/docs/core/display/mixed-sdr-hdr)

## 2026-11-29 复审修复

- 经验导入验证执行状态、GL 错误、必需守卫和像素结构。六策略实际软件回执通过，四类矛盾的 compute 回执均被拒绝。
- Filament 和 gltfio 更新至 1.81.0，包含窗口引用释放修复。通过 Android API 37 模拟器的 10 轮 SwapChain 销毁和重建，每轮均恢复出图，销毁后 FD 均为 120。1.81.0 真机泄漏曲线仍待测量。 [官方版本](https://github.com/google/filament/releases/tag/v1.81.0)
- 阴影功能卡片同步光锥和 PCF tap 边界，源码中的片段加入实际 GLES 3.0 编译和读回。
- Fence 超时后写出失败位置、已完成观测和实际 baseline 回退读回。软件故障注入保留了四条 baseline 观测，回退像素通过。
- 雷达递归读取旧档，CI 从仓库旧档引导独立的输出目录。离线回放保留 961 个身份，其中 624 个为此前遗漏，重复候选未新增。线上调度仍待运行。
- 台账固定规范化后的完整义务合同，证据弱化、替换锚点和重新指派工作包三种负控均被拒绝。
