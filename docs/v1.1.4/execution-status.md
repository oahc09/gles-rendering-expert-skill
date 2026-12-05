# v1.1.4 执行台账 · 2026-12-05

起点为 `main@5021f77b6c2616739565d537f04e41a610bdf9b9`，tree `6b6ec1f8b91b4d1ae97e6ca36668bbeeb962a549`。[任务书](development_plan.md)按原始字节归档。[义务映射](obligations.json)保留 25 个历史来源、146 项历史义务、v1.1.3 的 60 个 ID 和 v1.1.4 的 11 个工作包。原 v1.1.2 增强任务书仍待提供，现有映射继续保留 W0–W16。当前技术验收与发布授权均为 false。

| 工作包 | 状态 | 已取得证据与剩余条件 |
| --- | --- | --- |
| W00 基线与继承 | PARTIAL | 固定原始任务书和提交树，验证公开历史来源与继承映射。仍待 v1.1.2 增强任务书原文逐项复核。 |
| W01 Fence | LOCAL_PASS | 在真实 Mesa 软件上下文执行正常 ring 及七个故障回放。创建空 fence 输出 FAIL，回退前持久化四条 baseline。等待超时、WAIT_FAILED、GL 渲染错误、删除错误、清理不覆盖原错及回退失败均有原始回执。正式关闭需干净汇总代码树与独立复核。 |
| W02 Closure | PARTIAL | W01 的注册 oracle 可从原始回执重算结果，签名、commit/tree、Git 输入 blob、原始文件哈希、复核隔离、撤回及有效期均有验证。当前仅 W01 有正式 oracle，其他范围需补专用验证器和真实签名证据。 |
| W03 测量适配 | PARTIAL | 同一 DeviceLab 源码已在 Mesa 和 API 37 x86_64 AVD 取能力。Mesa 的计时采样超出整个查询窗口而被拒，AVD 未公布 timer 扩展。实际 AVD Perfetto 记录包含 G05 owner 线程、53 条应用 FrameTimeline 记录及模拟 PowerStats 数据。仍需原生 Adreno/Mali、已绑定驱动和厂商计数器采集。 |
| W04 能效 | PARTIAL | 性能与 E0–E4 合同、累计差分、时钟与归因检查、A/A 和 AB/BA 配对分析已有主机测试。真实硬件能耗归因和 Advisor 采用闭环待补。 |
| W05 六策略 | PARTIAL | 五条 Mesa 软件策略和锁定 ANGLE 的 coherent fetch 共六条通过。discard 与 resolve 组合通过，字形反例按预期报告 QUALITY_FAIL。物理设备六策略和四类 workload 的 A/A、A/B、预算与长时数据待补。 |
| W06 Android | PARTIAL | 沿用 [G01 / G04 / G05 实测记录](../v1.1.3/execution-status.md)。G05 两路输入、独立输出、PTS/EOS、背压和录制回读已通过固定组合模拟器与主机验收。新增 G05 录制中按 Home、前台重建 EGL 并重新录制的模拟器证据。真机及业务工程条件仍待满足。 |
| W07 四引擎与 G08 | PARTIAL | 继承 G03 Godot 示例与 G06 Filament 已有子集。Mesa 与锁定 ANGLE 的距离场文本 GLES 回读均通过。原生四引擎的完整业务、二十工单及 G08 的字库、图集和 Text3D 网格仍待验证。 |
| W08 经验与组合 | PARTIAL | 本轮重新导入 7 个唯一软件观察，含 1 个反例，均保留 CANDIDATE。继承撤回和组合回放，50/10、20、12、30/10 门槛继续有效。 |
| W09 模型及雷达 | BLOCKED | 冻结题集校验通过，真实响应仍为 0。真实 100/40/25、独立评分及新版本连续两轮线上成功仍待执行。 |
| W10 总验收 | BLOCKED | 新增按完整 Git commit 构建的入口，逐一核对 blob。用 `ced689b` 回归生成与 v1.1.3 候选相同 SHA-256 的 ZIP，干净安装校验通过，旧树无法打成 v1.1.4。v1.1.4 仍待最终 main 树、完整 CI、构建安装、首跑和复核。 |

## 复现与证据

主机和 AVD 证据在外部目录 `v1.1.4-s0-20261205`。`fence-final` 保存故障回执和回退前检查点，`software-regression` 保存策略与覆盖验证，`perfetto/workload.pftrace` 和 `workload-inventory.json` 保存系统跟踪及分析。`host-unit-manifest-native.json` 记录 WSL 原生文件系统上的本地回归，使用 JDK 17 和锁定的 Registry 数据，1,489 项通过、0 项跳过。早期挂载目录执行的依赖缺失和超时报告一并保留。`ced689b-first-run/strategy-receipt.json` 记录历史基线包的独立首跑，结果为 HOST_PASS。

~~~sh
mkdir -p /tmp/v114-fence
EGL_PLATFORM=surfaceless LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe \
  GLES_FENCE_TEST_CONFIG=docs/v1.1.3/mesa-linux.json GLES_FENCE_TEST_ARTIFACTS=/tmp/v114-fence \
  python3 -m unittest discover -s benchmarks/workflow -p check_fence_receipt.py
GLES_FENCE_TEST_ARTIFACTS=/tmp/v114-fence python3 -m unittest discover -s tools -p check_v114_closure_integration.py
python3 -m unittest discover -s benchmarks/device_lab -p 'test_*.py'
python3 tools/check_v114_acceptance.py
~~~

正式 W01 bundle 使用 `closure-receipt.schema.json`。`receipt.json` 指向本轮 8 个策略回执、7 个回退前检查点，并列出策略回执中的所有关键输入 Git blobs，另加 `benchmarks/workflow/check_fence_receipt.py` 和 `tools/validate_closure_receipt.py`。执行者以 OpenSSH `ssh-keygen -Y sign -n gles-v114-closure` 签名，签名保存为 `executor.sig`。独立复核者对 `review.json` 签名为 `review.sig`，复核文件包含 `reviewer`、`receipt_sha256`、`reviewed_at` 和 `verdict`。单独管理的 trust 文件包含 `actors`（ID 到 `role` 和 Ed25519 `public_key` 的映射）及 `revoked_receipt_sha256`。在干净的证据对应 checkout 执行 `python3 tools/check_v114_acceptance.py --bundle /path/to/bundle --trust /path/to/trust.json`。

最终 main SHA 确定后，用 `python3 tools/package_skill.py build /path/to/v1.1.4.zip --candidate 1.1.4 --commit FULL_SHA` 构建。用同一 SHA 重建并比较两份产物哈希，再执行 `install`、`check` 和首跑。打包器读取提交树，测试工作区改动不会进入归档。 安装自检要求目录与包清单完全一致（不忽略额外文件或缓存），仅证明当前清单和内容相符。比对可信发布来源时，用独立保存的 ZIP SHA-256 和 Git 提交。为保持安装目录干净，运行示例时把输出写到包外，并使用 `PYTHONDONTWRITEBYTECODE=1` 避免生成 Python 缓存。

### G05 模拟器生命周期补验

API 37 x86_64 AVD 的 GLES 3.1 转译后端使用与原 G05 回执哈希一致的 APK。视频录制中按 Home，应用在输入 EOS 前停止并正常收尾，保存 7 帧 AVC。返回同一进程后 EGL 重建，重新点 Video 完成 48 帧，随后在 Android 回读 48 帧并到达 EOS。主机 FFmpeg 解码两份 MP4，逐帧核对帧 ID，并核对 PTS 从零开始、严格递增。证据覆盖 G05 视频输入的后台停止和前台恢复。

外部目录 `v1.1.4-avd-lifecycle-20261205` 保留 `replay.py`、`run-02/acceptance.json`、logcat、截图和两份 MP4。复跑时选用同一 APK 和 1080×2400 竖屏 AVD，从主机执行 `python replay.py emulator-5554 <新证据目录>`，脚本使用已观察的按钮位置并验证安装哈希。初次按钮定位超时的原始日志保留在 `run-01`。

## 外部条件

| 所需资源 | 对应验收 |
| --- | --- |
| 可安装调试 APK 并采集数据的 Adreno 和 Mali 真机，及历史要求适用的 PowerVR | W03–W06，登记实际 GLES 后端、驱动、采样权限，运行六策略和 Android 生命周期。在合适的供电条件下采集功耗及热状态。 |
| 可用的厂商采集环境、受支持真实电源轨或校准仪器、HDR 面板 | 验证计数器定义、物理能耗归因和 HDR 实体校准。 |
| Cocos SDK、Unity Editor 及可构建工程，获准 MAGE 输入和真实业务资产/媒体 | W06–W07，补齐授权业务、四引擎和平台矩阵。 |
| 真实模型 provider、预算及独立预审和评分人员 | W09，按冻结协议跑完真实 Off/On 与项目任务。 |
| v1.1.2 增强任务书、独立复核人、受信签名公钥及最终 main 集成授权 | 核对继承义务、签发 closure receipt、在最终代码树运行 CI、候选包及干净安装。 |
