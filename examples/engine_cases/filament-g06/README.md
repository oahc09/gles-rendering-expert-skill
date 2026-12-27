# Filament Android · G06 商品查看

使用 Filament 和 gltfio 1.81.0，构建依赖见 `gradle.lockfile`。该版本包含 Android Surface-backed SwapChain 销毁时的 `ANativeWindow` 引用释放修复。两份 glTF 2.0 资产均为本项目的程序化盒体，带自包含顶点和法线数据，以及不同的形状、基础色、metallic 和 roughness。 [Filament 官方发布](https://github.com/google/filament/releases/tag/v1.81.0) · [窗口引用修复](https://github.com/google/filament/commit/08c1f3e0ea65f77e85fe60b18e49e9951fb3be84)

构建使用 JDK 21 或兼容的更新版本、Android SDK 37、AGP 9.2.0 与 Gradle 9.4.1 或兼容的更新版本。Filament 与 gltfio 的 AAR 需要能读取 Java 21 字节码的编译器。Gradle 需要能访问依赖仓库的网络，或已预热 Filament/gltfio AAR 等锁定依赖的缓存；并设置 `ANDROID_HOME`（或 `local.properties`）指向 Android SDK 37。

```sh
gradle -p examples/engine_cases/filament-g06 assembleDebug
```

应用在 Activity 线程上创建 OpenGL Engine。Surface 重建时替换 SwapChain，尺寸变化时更新 Viewport 与相机投影。装载新资产成功后才退休旧资产，无法支持的 required extension 保留旧资产。拾取和缩略图读回在回调中核对模型和 drawable generation。

固定操作为打开应用、切换两份模型、改变环境光强度、点击模型和空白处、保存缩略图、触发 required-extension 拒绝、退出重进。缩略图保存在应用私有目录的 `files/<资产>-thumbnail.png`。这是 G06 初始子集。后续仍需纹理色彩、蒙皮、透明材质、反射 IBL 与设备长时验收。

对初始 amber、切换后的 blue、required-extension 拒绝后的 blue 和低光照下的 blue 各按一次 **Thumbnail**。每次等待 `Saved thumbnail`，立刻用 `adb -s <serial> exec-out run-as org.example.gleslab.filament cat files/<资产>-thumbnail.png` 以原始字节保存为 `amber.png`、`blue.png`、`blue-after-fallback.png`、`blue-low-light.png`。下一次同资产读回会覆盖应用内同名文件。使用 Pillow 13 执行 `python examples/engine_cases/filament-g06/check_readbacks.py <缩略图目录>`，比较模型区域的色彩、切换、拒载回退与光照差异。

## 商品查看诊断

### v1.1.6 固定回放

先按上文构建，在取得安装授权后把同一调试包安装到独立 API 37 x86_64 AVD。将构建日志和 APK 分别保存为新目录中的 build.log 及 g06.apk。替换下方序列号和目录占位符，准备 Pillow 13、adb 和原始 Git checkout。第一条在开发仓库运行，脚本重启该调试应用，执行四次读回、拾取、一次预热和十次前后台切换。第二条离线检查 PID、资源代次、FD 原件及首帧顺序。安装版从技能根目录执行第二条时加 --project-root 指向对应 Git 源码目录。

~~~sh
python examples/engine_cases/filament-g06/replay.py --serial emulator-5586 /path/to/new-evidence
python tools/gles.py verify G06 --strict --evidence /path/to/new-evidence
~~~

从 `python tools/gles.py diagnose B06` 进入。颜色或透明异常时先确认 glTF 纹理语义和实际材质。当前程序化模型仅用于颜色、形状与直接光照对照。切换模型、Surface 或 drawable 后，按 [ViewerActivity](src/main/java/org/example/gleslab/filament/ViewerActivity.java) 的 model/surface generation 核对 picking 与缩略图回调。拒绝 required extension 后，应看到同代资产仍在且前后缩略图差异在阈值内。若黑屏在反复进出后台后出现，将 SwapChain 销毁和新 Surface 首帧与 FD 曲线对齐。APK 应记录实际 Filament 和 gltfio 版本；Android API 或 GPU 商标不能代替版本和后端记录。

真机验收需目标驱动、带纹理的获准商品、透明与蒙皮样本、IBL 资源及长时资源曲线。APK 回放时留存实际安装哈希、日志、原始缩略图和设备身份。
