# Godot Compatibility · G03 战斗回放

固定 Godot 4.5.1 stable（`f62fdbde15035c5576dad93e586201f4d41ef0cb`），场景和网格均由仓库内 GDScript 生成，使用项目软件许可证。Linux 官方 x86_64 ZIP 的 SHA-512 为 `5bccbed65a94b82c7c319fdb15719ee8113a6e503976cc54e16f1c61fe95f3d74e5e40b8449b5bb89ff7f424574c20af01a4f5ef08b389e4dc338b245185b0b9`。 [官方版本](https://github.com/godotengine/godot/releases/tag/4.5.1-stable)

在可用的 X11 会话里运行，`godot` 须为 PATH 上已安装的上述 Godot 4.5.1 stable 可执行文件。将回执写到源码树外的已存在目录。

```sh
godot --path examples/engine_cases/godot-g03 --display-driver x11 \
  --rendering-method gl_compatibility --rendering-driver opengl3_es --audio-driver Dummy \
  -- --require-driver=opengl3_es --receipt=/tmp/g03.json
```

固定 seed 1337，按 0 → 12 → 48 → 12 实例运行四个取样点。零实例图像须无黄色角色且不可拾取哨兵。其余阶段画面须包含角色、HUD、粒子并通过哨兵射线拾取。扩容后保留 48 容量，收缩通过 visible count 完成。输出四张实际视口读回、源文件哈希、引擎版本、驱动、GPU 名称、draw call 与 CPU 脚本更新时间。GPU 时间和上传时间在当前收集器中为 `null`。

初次运行中，0 → 12 后有碰撞但角色在视口中缺失。此场景现在为 MultiMesh 指定覆盖动画范围的 AABB，并在写完变换后发布可见数量。

## Android 模拟器复现

使用 Godot 4.5.1 官方 APK 调试模板，配置 Godot 的 Android SDK、JDK 和调试签名。仓库中的 `Android Emulator G03` preset 只打包 x86_64，并在应用私有目录写出回执与四张 640×360 视口读回。将下例 `emulator-5554` 替换为实际 AVD 序列号。 [官方 Android 导出说明](https://docs.godotengine.org/en/4.5/tutorials/export/exporting_for_android.html) · [官方导出模板](https://github.com/godotengine/godot-builds/releases/tag/4.5.1-stable)

```sh
godot --headless --path examples/engine_cases/godot-g03 --editor --import
godot --headless --path examples/engine_cases/godot-g03 --export-debug "Android Emulator G03" /tmp/g03.apk
adb -s emulator-5554 install -r /tmp/g03.apk
adb -s emulator-5554 shell am start -W -n org.example.gleslab.godotg03/com.godot.game.GodotApp
adb -s emulator-5554 exec-out run-as org.example.gleslab.godotg03 cat files/g03-receipt.json
```

重跑前先归档应用内的旧回执。确认本轮日志和回执已经写入后再读取四张 `files/g03-receipt.json.frame-<帧>.png`。Android 上 Godot 的 Compatibility 驱动标识为 `opengl3`，GLES API 版本以同一轮的 Godot 运行日志为准。负控可在工程副本内将包名改为 `org.example.gleslab.godotg03.negative`，将预设期望驱动改为 `opengl3_es`。应用仍应出图，回执应因驱动标识不匹配返回 `FAIL`。

当前覆盖 G03、B03、B09 和 B17 的基础子集，已验证 Linux 软件 GLES 与 Android 模拟器。后续仍需蒙皮、LOD、负缩放、完整裁剪和远距离回放，Android 真机和性能单独验收。 [Godot Compatibility 渲染器](https://docs.godotengine.org/en/4.5/tutorials/rendering/renderers.html)

## 战斗片段诊断

从 `python tools/gles.py diagnose B03` 或 `route B09` 进入。角色能拾取却不可见时，先对照 [回放代码](battle.gd) 的包围盒、实际容量、发布的 visible count 和固定帧截图。将 Raycast 命中、HUD 提示和渲染提交分别检查。旧回放里曾出现容量从零恢复后碰撞有效、角色像素缺失，修复包含显式覆盖动画范围的 AABB，以及写完 transform 后再发布 visible count。

目标后端不符合预期时退出该回放的验收判定并收集实际驱动日志。不要把仍能出图视为通过了目标后端。业务回放另需压缩纹理、蒙皮角色、代表性 LOD 和负缩放资产，以及目标设备上的 GPU 时间与上传时间。当前脚本只记录 CPU transform 更新时间。
