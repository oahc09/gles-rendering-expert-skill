# G01 系统壁纸、多 Surface 与恢复

G01 适用于壁纸预览黑屏、关闭预览后桌面停帧、尺寸变化后错帧，以及隐藏后仍提交帧的问题。用 `python tools/gles.py diagnose G01` 进入本手册。

## 所有权与诊断

[IslandWallpaper](src/main/java/org/example/gleslab/IslandWallpaper.java) 为每个 WallpaperService Engine 建立独立 HandlerThread。Engine 借用 SurfaceHolder 的窗口，所有 EGL/GL 操作在自己的 owner 上串行执行。先对齐进程、Engine、context generation 和 surface generation，再判断帧是否属于当前实例。预览关闭只回收其自身对象，桌面实例的 SurfaceFlinger 图层仍应推进。

| 症状 | 核对 | 恢复或退出条件 |
| --- | --- | --- |
| 关预览后桌面停帧 | 分别看 owner、图层、旧新 Surface 和呈现时间戳 | 预览对象释放完成，桌面仍有新呈现。若窗口无效，等待系统回调提供有效 Surface。 |
| resize 或恢复后首帧异常 | 对齐新尺寸和 drawable 代次，保留上下文丢失及 swap 错误 | 对窗口错误重建窗口，context 丢失时刷新 GL 资源。旧 GL 名称归旧上下文。 |
| 隐藏后有新帧，或恢复首帧过慢 | 核对可见状态、回调队列及图层呈现时间戳 | 隐藏时停止绘制，重新可见时恢复调度。呈现间隔与内部提交分开计。 |
| PQ 请求被拒或颜色异常 | 核对屏幕、EGL 配置、颜色空间及实际 surface | 记录拒绝原因并切到独立 SDR RGBA8 路径。参见 [HDR 输出契约](HDR-OUTPUT.md)。 |

## 最小复现

从仓库根目录构建 `gradle -p examples/android_cases :wallpaper:assembleDebug --offline`（需要 JDK 17、Android SDK 35 与已预热的 Gradle 缓存，`--offline` 不下载依赖）。在明确选定的 ADB 目标安装 APK，通过系统选择器预览和设置测试壁纸。测试结束恢复测试前的壁纸。

1. 启动桌面壁纸，在系统选择器打开第二个预览，分别记下 owner、EGL 代次和 SurfaceFlinger 图层。关闭预览，继续观察原桌面图层。
2. 在模拟器改变窗口尺寸，再恢复初始尺寸。用系统界面遮挡桌面，采两次同一图层的最后呈现时间戳。返回桌面，记录首个新呈现及颜色是否正确。
3. 预先固定场景、分辨率、刷新率、亮度、供电与采样间隔。对 10/30 分钟记录保留 FD、PSS、帧和热状态原始样本，并注明每项采样来源。若只有 SurfaceFlinger 数据，报告呈现时序。

历史台账包含 Adreno 830 真机预览，以及模拟器多实例、resize、隐藏恢复与 10/30 分钟采样。本轮沿用这些记录，真机完整多实例、长时热曲线和实体 HDR 校准仍待验证。业务壁纸还需代表性资产及业务帧预算。[历史验收记录](../../../docs/v1.1.3/execution-status.md#g01-模拟器专项证据) · [WallpaperService.Engine](https://developer.android.com/reference/android/service/wallpaper/WallpaperService.Engine)
