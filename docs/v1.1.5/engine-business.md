# 引擎业务诊断与验收入口

用 `python tools/gles.py route G03` 按主线路由，或用 `python tools/gles.py route B17` 按工单定位。跨主线工单会返回全部相关手册和原验收摘要。验收范围以 [原任务书](../GLES_Rendering_Expert_Skill_v1.1.3_Development_Plan_2026-11-28.md) 为准。

| 主线 | 业务手册 | 当前复现基础 |
| --- | --- | --- |
| G01 | [多实例系统壁纸](../../examples/android_cases/wallpaper/README.md) | 历史 Android 预览与 AVD 生命周期 |
| G02 | [Cocos 商城](#g02-cocos-商城ui3d) | 待获准的 Cocos native 工程 |
| G03 | [Godot 战斗回放](../../examples/engine_cases/godot-g03/README.md) | 固定 seed、MultiMesh、拾取、HUD 和粒子 |
| G04 | [异步资源切换](../../examples/android_cases/resource-switch/README.md) | 固定资产的回放、缓存回退和 fence 退休 |
| G05 | [相机／视频双输出](../../examples/android_cases/media-dual/README.md) | 固定 AVC 和模拟器双输入 |
| G06 | [Filament 商品查看](../../examples/engine_cases/filament-g06/README.md) | 两份程序化 glTF，OpenGL 与 SwapChain 生命周期 |
| G07 | [Unity URP 后处理](#g07-unity-urp-后处理) | 待获准的 Unity URP GLES 工程 |
| G08 | [字形和 Text3D](#g08-动态字形与-text3d) | 有软件距离场回读，业务字库和网格链路待验证 |

## G02 Cocos 商城/UI+3D

锁定 Cocos 编辑器、原生 Android 导出模板和实际 GLES renderer。用固定商品列表覆盖滚动、嵌套 mask、头像、透明弹窗、点击及文本变化。排查 UI 和 3D 混绘时，记录透明排序、stencil 写读、材质状态与实际画面，再将 draw-call 变化关联到每次 clip、材质或批处理打断。对照关闭批处理或暂时去掉可疑的 mask 时保留点击命中和画质要求。验收保留同输入下的画面与命中、批次原因和开关后的资源变化。需要获准的 Cocos native 工程、导出工具及授权商品资产。

## G07 Unity URP 后处理

锁定 Unity 与 URP 的配对版本，并确认当前安卓进程实际运行 GLES。用固定摄像机、UI、命中反馈和透明表面验证 RendererFeature、RenderGraph 输入及 attachment 生命周期。场景 resize、换摄像机和禁用效果时，核对读写尺寸、copy 的目的、颜色／alpha 与插件恢复后的第一张宿主帧。透明或屏幕空间输入缺失时走预先定义的质量降级并比对可见输出。需要 Unity Android 工具链、获准的业务工程和素材。完整 URP 工程与运行证据仍待接入。

## G08 动态字形与 Text3D

固定字体版本、许可和 CJK／Latin 字串。动态 atlas 覆盖缺字、淘汰再入和局部上传，读回验证描边、文字可读性和可见性。Text3D 分开验证具有孔洞的轮廓、挤出侧面、法线、UV 与退化轮廓拒绝，记录顶点和面数量、winding 及实际像素。失败时保留 2D 标签。软件距离场读回只覆盖其 shader 路径。字体整形、真字库 atlas 和挤出网格需要独立实测。

## 跨工单边界

B10、B11、B14、B16–B20 会跨多个主线，不能用单条主线的合格回执推导其他主线通过。B20 附带原 W02/W10 义务。Windows ANGLE/WoA、Embedded Linux 和 Android 的实现及窗口生命周期分别记录实际后端。用户设备、真实业务资产、第三方 SDK 和独立复核结果在验收台账中分开登记。

## 复核与经验入库

使用 Lab 或源码工作区，安装 Pillow 13。下例 `/path/to/...` 均为占位符，替换为实际的证据目录与经验库路径；证据目录须已按对应手册采集完成。按对应业务手册采集，并使用归档附带的 G03、G06 回放脚本保存原始文件。G03 Android 的收集目录保留正负两份运行 JSON、日志、APK、装机哈希和每组四张实际视口图。Linux 运行保留两组 JSON、日志、四帧及进程退出码。G06 保留构建日志、APK、装机哈希、模型与 SwapChain 日志、四张缩略图及 FD 采样。

~~~sh
python tools/engine_evidence.py g03-linux /path/to/evidence/g03-linux > /path/to/evidence/g03-linux/observation.json
python tools/engine_evidence.py g03-android /path/to/evidence/g03-android-host > /path/to/evidence/g03-android-host/observation.json
python tools/engine_evidence.py g06-emulator /path/to/evidence/g06-final > /path/to/evidence/g06-final/observation.json
python tools/experience_cases.py --store /path/to/experience.sqlite3 --evidence-root /path/to/evidence import-engine g03-linux/observation.json --actor pr07-executor
python tools/experience_cases.py --store /path/to/experience.sqlite3 --evidence-root /path/to/evidence validate
~~~

另外两次导入替换为各自的 `observation.json`。验证器重新读取 Git blob、运行日志和图像，按 `ENGINE_HOST_SOFTWARE_OBSERVATION` 或 `ENGINE_EMULATOR_OBSERVATION` 保存为 `CANDIDATE`。同一逻辑案例在不同 scope 的观察分别保存，逻辑案例只计一次。用 `query --evidence ENGINE_EMULATOR_OBSERVATION` 可列出模拟器记录。撤回可沿用经验库的 revision 机制，工程观察的独立复核与发布关单需另行完成。
