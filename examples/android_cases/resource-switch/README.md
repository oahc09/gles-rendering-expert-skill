# G04 异步资源切换与取消

此 Android 工程使用有限的 RGBA 资产走实际读取、解析、解码、纹理上传、shader 编译和链接、画面读回与交互就绪。只在 GLSurfaceView 渲染线程创建、切换和退休 GL 对象。工作线程池有两个 worker 和两个排队位置，单次解码上限为 4096 字节。 [GLSurfaceView API](https://developer.android.com/reference/android/opengl/GLSurfaceView)

## 本地与模拟器复现

```sh
python -m unittest discover -s examples/android_cases -p test_resource_asset.py
gradle -p examples/android_cases :resource-switch:assembleDebug --offline
adb -s emulator-5554 install -r examples/android_cases/resource-switch/build/outputs/apk/debug/resource-switch-debug.apk
adb -s emulator-5554 shell am start -W -n org.example.gleslab.resourceswitch/.ResourceSwitchActivity
```

每轮保留从冷启动开始的 `G04Resource` 日志。等界面出现 `Visible cold-A`，按表顺序操作。

| 操作 | 期望结果 |
| --- | --- |
| 冷启动 | 读取、解析、解码、上传、编译、链接、读回依次发生。A 读回 RGBA 为 `227,52,75,255`。 |
| Race A / B | A 停在解码完成后的闸门。B 先读回 `36,120,230,255`，随后释放 A，A 的迟到结果被丢弃。A 的旧纹理在 fence 发出完成信号后删除。 |
| Warm B、Shared B | 命中已解码 CPU 资产与当前 context 的 program。相同资产的场景切换继续借用现有纹理。 |
| Stale shader | 注入不匹配的缓存身份，拒绝复用旧 program，实际重新编译和链接，B 的读回保持通过。 |
| Bad asset、Over budget | 拒绝坏格式和超解码预算输入，保留原画面。 |
| Cancel A | 在 A 等待期间使请求序号失效，释放后丢弃结果。 |
| Exit loading | 在 A 等待期间退出 Activity，使会话失效。旧结果被丢弃，无纹理上传。 |

```sh
adb -s emulator-5554 logcat -d -s G04Resource:I AndroidRuntime:E
```

应用报告的是范围内的首帧正确性、缓存路径及所有权行为。可见帧通过实际 GLES 读回核对，旧纹理用 fence 监视，不以 CPU 取消当作 GPU 完成。取消会使结果失效。在此固定解码器已开始执行的工作允许自行完成。shader 缓存范围为当前进程的 program 复用，磁盘 program binary、重载期间的真实业务资产和物理 GPU 压力仍需对应验收。

## 离线复核

构建后把 APK 存为 `g04-resource-switch-debug.apk`，在仓库根目录执行 `python examples/android_cases/resource-switch/verify-g04.py --record-build . <目录>/g04-resource-switch-debug.apk > <目录>/build.json`。在 `device.json` 中记录 `qemu`、`api`（来自设备属性，字符串）与目标设备上 `sha256sum` 得到的 `apk_sha256`。保存测试输出 `g04-host-test.log`、本轮日志 `g04-emulator.log`，以及冷启动、竞争结束和取消后的 `cold.png`、`race.png`、`retained.png`。

在仓库根目录执行 `python tools/gles.py verify G04 --evidence <目录>`。命令比对构建记录、Git blob 和安装哈希，从日志重算事件顺序、读回和回退，截图随回执附哈希供复查。
