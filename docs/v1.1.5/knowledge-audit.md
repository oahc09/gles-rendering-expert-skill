# v1.1.5 Stage2 知识审计 + Stage3 映射（worker D）

基线：`fix/v115-final-closure` @ `main@2e9287e`。范围：`references/cards/` 31 张知识卡、
`agents/**`、新增 `references/rule-index.json` 与 `tools/test_knowledge_audit.py`。
未改 `SKILL.md`/`README.md`/`skill-index.json`/`gles.py`（发现的问题在文末报告）。
并发 worker 正在改 `skill-index.json` 等文件，本审计的映射以审计时读到的内容为准。

方法：逐卡核对 GLES 2.0–3.2/EGL/GLSL ES 版本与扩展边界、API/枚举/shader 示例、
MUST/SHOULD/CONDITIONAL 强度、Mali/Adreno/PowerVR 泛化、卡间冲突
（sync/release/context-lost/FBO/纹理格式/精度）。能以规范知识确证的真错误直接修正；
不确定项只标记（§4），不改。无 `glslangValidator`/Mesa/GLES 头文件可用，
shader 片段做静态检查（§3），不冒充编译验证。

## 1. 逐卡结论（31 行）

检查面向缩写：V=版本/扩展边界，A=API/枚举/示例，N=规范强度，G=厂商泛化，X=卡间冲突。

| # | 卡 | 面向 | 结论与修正 |
|---|---|---|---|
| 01 | api-version-constraints | V A N | 修正：图元清单限定 3.0/3.1，补 3.2 adjacency/`GL_PATCHES`；扩展入口点与核心函数链接区分。3.2 含 ASTC LDR/advanced blend/debug 经核对为核心吸收，无误。 |
| 02 | texture-formats-compression | V A N X | 修正真错误：`glTexStorage2D` 部分 mip chain 合法（与卡 10 单层用法冲突），完整 chain 仅为 generate+采样完整链所需；「始终压缩/始终 mipmap」降为 SHOULD 并列例外；ASTC 3.2 核心、3.0/3.1 查扩展；法线 ETC2 补 EAC RG。 |
| 03 | buffer-objects | V A N | 修正真错误：GLES 默认 VAO 0 可用（桌面 core 思维误植），显式 VAO 是 SHOULD；std140 三个 mat4 字节偏移 0/16/32 → 0/64/128。 |
| 04 | framebuffer-objects | A N X | 与 P112-ATTACHMENT 对齐：保留存活/未知内容，invalidate 仅限已死附件；MRT 采样数必须一致、尺寸 SHOULD 一致（原「必须同宽高」过强）；blit resolve 改 P112-MSAA 基线表述；深度入颜色附件补浮点格式选项。 |
| 05 | shader-precision-layout | V A N X | 修正：`#version` 前允许注释/空白（原称不得有注释）；fragment 精度可逐声明（P112-PRECISION），无普适 mediump；`layout(location)` 与无分支改写降为 SHOULD/CONDITIONAL 实测。 |
| 06 | compute-shader | V A N G | 修正示例真 bug：条件 `return` 后 `barrier()` 未定义行为、float `atomicMax` 不存在、全线程写 shared 竞态；`memoryBarrierShared()` 在 `barrier()` 前是习语非 MUST（barrier 本身同步 shared；SSBO 跨组仍需 `glMemoryBarrier*`）；warp 宽度按代际限定；ByRegion 改 CONDITIONAL。 |
| 07 | egl-context-lifecycle | V A X | 共享/不共享清单补 Renderbuffer/TF 为不共享；context lost 检测补 `eglMakeCurrent` 路径且与 surface 销毁区分；surfaceless 先查扩展。 |
| 08 | tbdr-bandwidth | N G X | 「禁止 glReadPixels/glFinish」降为 SHOULD（与 SKILL/P112 一致，合法用途保留）；带宽算例修正：invalidate DEPTH24_STENCIL8 仅省 store ≈0.50 GB/s（原 1.2 无依据）；tile 尺寸/「零成本」/FB fetch 按代际与扩展限定。 |
| 09 | overdraw-fillrate | N G | discard/gl_FragDepth 影响按厂商/代际/pass 限定；alpha-to-coverage 补 MSAA+enable 前提；early_fragment_tests 不使 discard 免费。 |
| 10 | msaa-antialiasing | N G X | 「禁止手动 blit」与 P112-MSAA 冲突，改为核心 blit 基线 + 扩展 CONDITIONAL 比较；4x 为实测起点；16x 成本去绝对化；补按格式采样上限。 |
| 11 | synchronization | V N X | 基本正确（已含 SHOULD/CONDITIONAL 与 fence 超时处理）；仅 ByRegion 陷阱行补 CONDITIONAL 限定。 |
| 12 | draw-call-optimization | V X | TF/compute 选择挂 `GLES-TF-COMPUTE-CHOICE`；indirect 保留字段与 barrier 表述无误。 |
| 13 | mali-pls-multiview | V G A | PLS 预算 ~128 bit 按 GPU 限定（查上限）；multiview 示例补 `a_Pos` 声明；foveated 标为应用层策略。 |
| 14 | adreno-gmem-vrs-lrz | N G | LRZ「禁止 discard」降为 SHOULD 避免；AFME「省 50%」标厂商宣称需实测；SGSR2 改 CONDITIONAL 候选；VRS×PLS 互斥按扩展/实现限定。`glShadingRateQCOM` 无需 glEnable 与规则文件一致。 |
| 15 | windows-egl-angle | V G X | WoA「Adreno 规则全部适用」改为 CONDITIONAL（ANGLE 翻译改变 GMEM/LRZ 语义，挂 GLES-BACKEND-SCOPE）；固定后端挂 GLES-WINDOWS-CONTEXT。ANGLE token 数值核对无误。 |
| 16 | powervr-hsr-img-extensions | N G X | 「禁止 depth pre-pass」与 P112-DEPTH 冲突，改为单 pass 基线+实测实验；HSR「零 overdraw」、downsample「免费」、cubic 成本去绝对化；program binary 缓存键补 renderer/驱动/format。 |
| 17 | android-video-interoperability | V N X | 与 P112-VIDEO 对齐：外部纹理禁上传、CPU 拷贝入 2D 为合法回退、AHB RGBA 可能 2D 导入；essl3 扩展名按 GLSL 版本区分；显式 fence 限定 AHB 路径（SurfaceTexture 隐式同步）；销毁顺序为所有权纪律。 |
| 18 | gpu-profiling-toolchain | V G | `GL_KHR_debug` 改 3.2 核心/3.0-3.1 查扩展（原「全平台」）；RenderDoc GLES 捕获支持随版本限定。本卡无「代码模式」节（工具表替代），格式偏差记录于 §4。 |
| 19 | frame-pacing | V N | swapInterval 0 由「禁止」改有意实验例外；`AChoreographer_postFrameCallback64` 补 API 29+；三缓冲非普适默认。 |
| 20 | hdr-and-display | V A X | 属性名修正 `EGL_GL_COLORSPACE` → `EGL_GL_COLORSPACE_KHR`；RGBA16F 可渲染在 3.0/3.1 需 `EXT_color_buffer_half_float`/`EXT_color_buffer_float`（原卡默认可用）。scRGB 1.0=80 nits 无误。 |
| 21 | shadow-mapping | A | 示例注释「hardware-PCF」与 NEAREST 设置矛盾，改为逐 tap 比较并注明 LINEAR 才有硬件双线性 PCF；深度保留与卡 04 一致。 |
| 22 | gpu-skinning | V A | 示例用 `layout(binding=)` 却无 `#version`：补 `#version 310 es`、精度与全部属性/uniform 声明，成为完整 VS；注明 300 es 路径。 |
| 23 | post-processing-chain | V X | RGBA16F/R11F_G11F_B10F 可渲染扩展条件（同卡 20）；LUT 片段补 `#version 300 es`+精度。 |
| 24 | translation-layers | A G | 删除未经证实的「ANGLE varying 精度不匹配静默置零」断言，改为宽容≠规范；扩展枚举改 `glGetStringi` 精确匹配。本卡无「代码模式」节（矩阵替代）。MobileGL 版本宣称见 §4。 |
| 25 | transform-feedback | V A X | 缓冲溢出后果修正：超出写入被丢弃/未定义（原称 INVALID_OPERATION）；挂 GLES-TF-COMPUTE-CHOICE。无 `glGetBufferSubData`、separate attribs 最小 4 无误。 |
| 26 | geometry-shader | V A | 修正：shader 结束自动完成当前图元，末尾 `EndPrimitive()` 可省略（原称漏掉丢图元）；补 `GL_EXT_geometry_shader`。max_vertices 最小 256 无误。 |
| 27 | texture-streaming-lod | V A N X | resident 区间逻辑修正：完整性要求 [BASE,MAX] 全定义，粗→细靠降低 BASE（原只改 MAX 不成立）；NPOT mip 尺寸 `max(1,w>>level)`；完整 chain 改 SHOULD；流送带宽数字标量级示例；sparse 限定核心；帧内 GenerateMipmap 降 SHOULD。 |
| 28 | gpu-culling | V A G | occlusion query flush 按实现限定；std430 `Batch` stride 32 B 要求 host 布局一致。indirect 命令第四字段 ES 为 reservedMustBeZero，核对无误。 |
| 29 | text-rendering-sdf | A X | 补 discard 早退与 early-Z 的实测关系；sRGB 禁用、fwidth 时序、预乘公式核对无误。 |
| 30 | clustered-lighting | V A N G | 修正示例真 bug：一个 SSBO 含两个 unsized array 非法，拆为 counts/indices 两个 buffer；uint16 宣称与 uint32 骨架不一致已注明；对数 slice 方向（0=远）注明两侧同向；厂商行改 CONDITIONAL。 |
| 31 | screen-space-effects | V A X | R16F/RG16F 可渲染扩展条件；R16F 附件输出由 `vec2` 改 `float`；MSAA 深度补 3.1 `sampler2DMS` 路径。线性化公式核对无误。 |

另：`agents/claude-code.yaml` 两处与卡对齐（`#version` 位置表述、glReadPixels 由
Never 降为 SHOULD）。`agents/openai.yaml` 仅含 P112 标记，无需改。

跨卡冲突收敛结果：attachment 存活（04/08/14/16 ↔ P112-ATTACHMENT）、MSAA resolve
（04/10/31 ↔ P112-MSAA）、depth pre-pass（16/30 ↔ P112-DEPTH）、精度（05/22/23/29/31
↔ P112-PRECISION）、外部纹理（17 ↔ P112-VIDEO）、浮点附件可渲染性（20/23/31 统一
扩展条件）、同步强度（06/08/11 与 SKILL 的 SHOULD 表述一致）。

## 2. 统一规则 ID 与可追溯索引

既有三套 ID 不新造，统一索引于 `references/rule-index.json`（50 条）：
`GLES-*` 14 条（源 `references/skill-index.json` 的 `rules`，含并发 worker 新增的
TBDR-ATTACHMENT/PRECISION/EGL-LIFECYCLE/MALI-PLS/ADRENO-GMEM/POWERVR-HSR/
ANDROID-INTEROP/FRAME-PACING/HDR-DISPLAY/PROFILING-EVIDENCE）、
`P112-*` 6 条（源 `docs/v1.1.2/rule-index.json`）、`R001–R030` 30 条
（源 `benchmarks/rules/catalog.json`，经 `tools/build_rule_inventory.py` 的 inventory）。
每条映射 `id -> severity(MUST/SHOULD/CONDITIONAL) + card + doc + section + referenced_in`。
测试校验：ID 唯一、card/doc 文件存在、R/P112 与注册表精确相等、GLES 条目 ⊆ skill-index、
且卡片/SKILL/agents 中引用的每个 ID 都能解析（审计时 0 未解析）。
注意：skill-index 若再新增 GLES-* 规则，需重跑索引生成（映射表在审计脚本中，非仓内工具）。

## 3. Normative snippet 静态检查

环境无 `glslangValidator`、Mesa、GLES 头文件、PyOpenGL（已查），故不做编译冒充。
`tools/test_knowledge_audit.py` 从卡片原文提取 14 个 GLSL 片段（多 shader fence 按
`#version` 切分；9 个完整、3 个声明片段、2 个部分片段 09/31），检查：
`#version` 合法性与前置 token、特性最低版本（compute/SSBO/`layout(binding=)`/
early_fragment_tests ≥310 es，geometry ≥320 es）、300 es+ 桌面构造
（gl_FragColor/texture2D/attribute/varying/固定管线矩阵）、fragment 精度、
扩展门控 built-in（gl_ViewID_OVR/PLS）、保留字标识符、单 block 多 unsized array、
条件 return 后 barrier。9 个负控（真实片段变异：gl_FragColor、texture2D、删精度、
compute 降 300 es、binding 于 300 es、双 unsized array、return 后 barrier、
保留字、#version 前 token）全部被检出。厂商绝对化宣称扫描（零/免费/全部适用等
无限定词）修正后 0 命中。卡数=31、结构节、MUST/SHOULD/CONDITIONAL 存在性一并校验。

## 4. 未决标记（不确定，未改卡）

- 卡 18/24 无「代码模式」节（工具表/矩阵替代）：格式偏差，非知识错误。
- 卡 24 MobileGL「桌面 GL 4.2→Vulkan/GLES」版本宣称未独立核实；卡 14 SGSR2/AFME
  收益、卡 13 PLS 精确预算、卡 08 各代 tile 尺寸均需目标设备/厂商文档复核。
- 卡 27 `textureQueryLod` 的 GLSL ES 版本可用性未确证，卡内已改为「须核对」。
- 卡 20 `Display.HdrCapabilities` 的 API 级别/弃用状态未核；CTA-861-3 metadata
  缩放注释（min luminance ×10000）建议对 EGL 扩展原文复核。
- 卡 03 代码 fence 内含 GLSL（UBO/SSBO）标为 cpp，未纳入 glsl 提取；SSBO 示例
  `Particle` 类型未定义，属声明片段。
- 示例多为片段（未声明 uniform/属性），静态检查不证明可编译；真编译需 glslang
  或目标驱动，属外部工具链关卡。

## 5. Stage3 映射（G01–G08 + 20 工单）

`references/skill-index.json`（只读核对）：`scenarios` 恰为 g01–g08，
`work_orders` 恰为 b01–b20，每工单 `scenarios` 非空且 ⊆ g01–g08（测试锁定）。

| 主线 | 入口（required_refs） | 工单 | 外部关卡（evidence_needed 摘要） |
|---|---|---|---|
| G01 壁纸 | examples/android_cases/wallpaper | B01 B14 B16 B20 | 真机多实例、FD/内存长时采样 |
| G02 Cocos 商城 | docs/v1.1.5/engine-business §G02 | B02 B11 B17 | 获准 Cocos native 工程+授权资产（BLOCKED 外部） |
| G03 Godot 战斗 | examples/engine_cases/godot-g03 | B03 B09 B10 B14 B15 | 固定回放已有；真机/蒙皮 LOD 待验 |
| G04 异步资源 | examples/android_cases/resource-switch | B04 B18 | 固定夹具回放已有；业务资产/真机待验 |
| G05 相机视频 | examples/android_cases/media-dual | B05 B16 B19 | 代表性媒体+真机相机/编解码 |
| G06 Filament | examples/engine_cases/filament-g06 | B06 B10 B14 B17 B18 B19 B20 | 固定回放已有；真 glTF/真机待验 |
| G07 Unity URP | docs/v1.1.5/engine-business §G07 | B07 B11 B12 B13 B16 B19 | Unity/URP 工具链+获准工程（BLOCKED 外部） |
| G08 字形/Text3D | docs/v1.1.5/engine-business §G08 | B02 B08 B11 B17 | 授权字体、atlas/挤出网格独立实测 |

工单全表：B01 壁纸(g01) B02 商城/UI+3D(g02,g08) B03 战斗(g03) B04 启动/加载(g04)
B05 相机/视频(g05) B06 PBR 展示(g06) B07 水体/玻璃(g07) B08 字体/Text3D(g08)
B09 实例绘制(g03) B10 灯光/阴影(g03,g06) B11 嵌套遮罩/玻璃 UI(g02,g07,g08)
B12 URP 后处理(g07) B13 透明/3DGS(g07) B14 长时/热状态(g01,g03,g06)
B15 大世界/LOD(g03) B16 混合 UI/native texture(g01,g05,g07)
B17 拾取/回读/缩略图(g02,g03,g06,g08) B18 热更新/cache(g04,g06)
B19 HDR/temporal/DRS(g05,g06,g07) B20 跨平台(g01,g06; work_packages W02/W10)。
缺口：G02/G07 仅有 engine-business 手册节、无独立示例工程（外部工具链/授权阻塞）；
其余主线入口存在但真机/业务证据未齐（见 execution-status 外部资源表）。

Text3D earcut 检查：全仓 `earcut` 仅出现在两份计划文档的禁用条款中
（`docs/GLES_Rendering_Expert_Skill_v1.1.3_Development_Plan_2026-11-28.md`、
`docs/v1.1.4/development_plan.md`，要求独立实现、不 vendor/翻译 `earcut.hpp`）；
代码/JSON 中 0 命中（测试锁定，排除测试自身）。

GPU 链模块（只读）：`tools/project_context.py`(95) 依赖 gpu_decision 的校验助手，
经 `gles.py diagnose --project-manifest` 接入；`tools/gpu_session.py`(148) 依赖
gpu_decision + 可选 experience store，有 `test_gpu_session.py`，但未见 gles.py 入口
直接引用（靠 package_profiles 打包）；DeviceLab 在 `benchmarks/device_lab/`
（lab.py/compare.py/evidence_v112/measurements_v114 + 测试），advisor_evidence
以 sys.path 方式引用其 measurements/evidence；`tools/gpu_decision_v111.py`(302)
为决策核心（attachment_lifecycle + experience cases）；`optimization_experiments.py`(43)
策略注册表被 advisor/experience 共用；`optimization_advisor.py`(223) 组合
experiments+decision+fingerprint；experience 在 `tools/experience_cases.py`(487) +
`advisor_evidence.py`，经 gles.py doctor 清单与 optimize 路径接入。
接线状态：decision/advisor/experiments/experience/project_context 已进统一入口；
gpu_session 与 DeviceLab 为独立 CLI/基准，未进 gles.py 主路由（报告，不改）。

## 6. SKILL.md 报告项（未编辑，归 docs worker）

- 元数据 `version: 1.0.2` 与 v1.1.5 不一致（execution-status 称沿用旧值，仍建议对齐）。
- TBDR tile 写 16×16~64×64，卡 08 为 16×16~128×128 量级，口径不一致。
- 「prefer framebuffer fetch/PLS」未带扩展/一致性条件；`layout(location)` 写为
  全部属性/输出的硬性要求，与卡 05 的 SHOULD 不一致。
- `#pragma unroll` 非 GLSL ES 标准（厂商扩展），未标注。
- 「SSBO only in compute or advanced pipelines」过窄：3.1 起 vertex/fragment 亦可。
- Vendor 表 Mali「memoryBarrierShared() before barrier()」与卡 06 修正后语义不一致。

## 7. 验证结果

- `python3 tools/test_knowledge_audit.py`：7 tests OK（卡数/结构、规范标记、
  规则索引、14 片段静态检查、9 负控、厂商扫描、Stage3 映射+earcut）。
- `python3 tools/validate_rules.py --v112`：30 规则/112 用例全过，v112 6 规则/29 用例全过。
- 未运行真 shader 编译（无工具链，见 §3）；未 push/commit/PR。
