# GLES 采集工具与证据边界

工具版本、设备与驱动、应用权限、实际后端、采样间隔、工具开销及缺失原因随每次采集保存。驱动没有发布 counter 或生产者注册后实际无样本时，报告保留未知或未运行。厂商计数器的定义与归一化方式绑定到具体代际和驱动。

| 工具 | 适用字段、条件与边界 |
| --- | --- |
| Perfetto System | Android 系统调度、FrameTimeline、设备发布的频率和 PowerStats。先核对 ADB 权限、生产者及原始样本。报告轨道、时间窗、丢失和单位，按各 producer 的实际频率计算。 |
| Android Performance Analyzer | System Profiler 使用 Perfetto 系统轨迹。Frame Profiler 支持 Vulkan，GLES 需经 ANGLE 转译到 Vulkan。该帧结果须保留 ANGLE 后端，原生 GLES 的计数器依赖目标设备实际暴露。 |
| AGI GPU Counters | 在支持的 Android 驱动上用系统采样读取计数器，记录计数器定义及应用归因。AGI 的 OpenGL 帧捕获走定制 ANGLE。 |
| Arm Streamline | 已通过目标连接验证的 Mali/Immortalis GPU，可采实际硬件计数器和热状态。Frame Advisor 做帧分析，Mali Offline Compiler 做静态估计。 |
| Qualcomm Snapdragon Profiler | 目标 Snapdragon/Adreno 暴露的硬件计数器、时间线和受支持的 GLES 帧检查。安装、目标权限和 counter 实际可用性逐台验证。 |
| PVRTune | 受支持的 PowerVR 驱动启用硬件 profiling 后，用 PVRPerfServer 获取计数器或时序。记录 BVNC、驱动、counter 组以及采集频率。 |
| RenderDoc | 目标构建和 API 支持时可检查帧资源与 draw，抓帧开销须单独记录。单帧抓取不用于能耗归因。 |

官方资料见 [Android Performance Analyzer 兼容性](https://developer.android.com/android-performance-analyzer/frame-profiler/compatibility)、[系统采集](https://developer.android.com/android-performance-analyzer/run)、[AGI 系统采样](https://developer.android.com/agi/sys-trace/system-profiler)、[Arm Streamline](https://developer.arm.com/tools-and-software/streamline-performance-analyzer)、[Snapdragon Profiler](https://www.qualcomm.com/developer/software/snapdragon-profiler) 和 [PVRPerfServer](https://docs.imgtec.com/tools-manuals/pvrtune-manual/html/pvrtune-manual/topics/pvrperfserver-overview/pvrperfserver.html)。

## 复现入口

`benchmarks/device_lab/probe.cpp` 使用真实 EGL 上下文查询能力。仅当精确 token 和必要函数入口均存在时发出计时查询，非阻塞轮询 `QUERY_RESULT_AVAILABLE_EXT` 并检查 `GPU_DISJOINT_EXT`。结果超出主机实际提交到读取的时间窗时保留原始数值并拒绝将其用于性能。正式渲染应将轮询安排在后续帧。
[EXT_disjoint_timer_query](https://registry.khronos.org/OpenGL/extensions/EXT/EXT_disjoint_timer_query.txt)

主机适配器的 `raw_probe` 包含三行 JSON。Android 用 NDK 为对应 ABI 编译同一源文件，并在设备捕获 JSONL。同时记录 ADB 获取的 `qemu`、`model`、`build_fingerprint`、`soc`、`abi`、`api_level` 字段。

~~~sh
printf '{"platform":"host","backend":"software"}\n' | python3 benchmarks/device_lab/host_adapter.py > mesa-probe.json
python3 benchmarks/device_lab/capability_profile.py mesa-probe.json
python3 benchmarks/device_lab/capability_profile.py avd-probe.jsonl --android-facts avd-facts.json
~~~

Android 跟踪使用已有 G05 应用。保持该应用在前台，在 9 秒窗口内运行一次 **Video**。`record_android_trace` 使用官方 Perfetto release tag 提供的工具。`measurement_inventory.py` 提取系统轨道、应用 FrameTimeline 和调度记录，并保留缺失字段。

~~~sh
python record_android_trace -s emulator-5554 -n -c benchmarks/traces/sql/gles-media.pftxt -o workload.pftrace
python benchmarks/traces/sql/measurement_inventory.py --processor trace_processor_shell --trace workload.pftrace --package org.example.gleslab.mediadual
~~~
