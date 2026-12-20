# G04 异步资源切换与取消

此 Android 工程使用有限的 RGBA 资产走实际读取、解析、解码、纹理上传、shader 编译和链接、画面读回与交互就绪。只在 GLSurfaceView 渲染线程创建、切换和退休 GL 对象。工作线程池有两个 worker 和两个排队位置，单次解码上限为 4096 字节。 [GLSurfaceView API](https://developer.android.com/reference/android/opengl/GLSurfaceView)

## 症状到回退

从 `python tools/gles.py diagnose G04` 进入。以 [ResourceSwitchActivity](src/main/java/org/example/gleslab/resourceswitch/ResourceSwitchActivity.java) 的 `req/session/context/drawable`、纹理 ID 和单调时钟为线索。

| 症状 | 核对与处理 | 判断成功 |
| --- | --- | --- |
| 首帧慢或黑屏 | 拆开读、解析、解码、上传、编译、链接、可见与可交互时点。在首帧未通过前保留原可用内容。 | 用实际像素读回核验提交帧，以各阶段单调时钟做定位。 |
| 快速切换后旧图覆盖 | 在解码返回后检查请求序号、会话、context 和 drawable。作废结果不进入 GL 上传。 | 挂住旧 A，等待 B 可见，再放行 A。A 被丢弃，B 稳定。 |
| 缓存或共享资源出错 | 校验 program 身份与代次，失配则走源码编译。相同 context 中共享纹理按活跃所有权借用。 | 缓存拒绝后实际重新链接，纹理 ID 和像素符合预期。 |
| 超预算、取消或退出 | 预算和格式不合格时保持最后一帧。取消作废 CPU 请求。旧纹理在 fence 完成后退休。 | 拒载、取消和退出均有对应事件。旧纹理删除有已完成 fence 证据。 |

## 一条命令采集与复核

在 JDK 17、已预热 Gradle 缓存和 API 37 AVD 环境，从仓库根目录运行。将 `emulator-5554` 替换为 `adb devices` 查到的实际序列号，`/path/to/new-evidence` 替换为尚不存在的新证据目录。命令强制离线构建 APK、运行主机解码测试、在指定模拟器安装并执行表中的操作，然后调用离线 oracle。证据目录须为新目录。脚本优先从 UI 树定位按钮，已核对的 1080×2400 竖屏 AVD 支持坐标回退。

~~~sh
python tools/gles.py verify G04 --serial emulator-5554 --replay-out /path/to/new-evidence
python tools/gles.py verify G04 --evidence /path/to/new-evidence
~~~

Gradle 不在 PATH 时用 `--gradle <已安装的 Gradle 可执行文件>`。运行证据包含构建日志、实际安装哈希、主机测试、G04Resource 原始日志和截图。正式业务验收需要授权的真实资产、目标设备与帧预算。持久 shader binary 热切换及真实设备压力仍待验证。

## 本地与模拟器复现

本地构建需要 JDK 17、Android SDK 35（设置 `ANDROID_HOME` 或 `local.properties`）与 Gradle；`--offline` 要求依赖已在 Gradle 缓存中预热，不下载任何东西。`adb -s emulator-5554` 中的序列号替换为实际 AVD／设备序列号，下面的 logcat 亦然。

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

在仓库根目录执行 `python tools/gles.py verify G04 --evidence <目录>`。命令比对构建记录、Git blob 和安装哈希，从日志重算事件顺序、读回、回退、请求/会话/context/drawable 代次与 fence 退休。截图不再只附哈希：oracle 用标准库 PNG 解码器（颜色类型 0/2/3/4/6、位深 8/16 及规范允许的低位深、五种行滤波、Adam7、逐 chunk CRC）实际解码三张截图，核对竖屏尺寸、上半部 GLSurfaceView 关键像素与期望色覆盖率（冷帧 RGB `227,52,75`，切换后与取消保留帧 RGB `36,120,230`，容差 ±10）；黑屏、损坏/非 PNG 或错场景截图即使哈希记录正确也会被拒绝。APK 同样实际打开核对：zip 结构与条目 CRC、二进制 `AndroidManifest.xml`（AXML 字符串池与属性解析）的包名必须为 `org.example.gleslab.resourceswitch`、`classes*.dex` 头、`META-INF/` 条目或 APK 签名块、内置资产；本应用为纯 Java 不含 `lib/<abi>/`，若 APK 带原生库则至少一个 ABI 须能在 `device.json` 记录的设备 ABI 上安装。

### 完整溯源与旧证据

`replay-g04.py` 在回放结束时写出 `provenance.json`（schema `g04-provenance/1`），把源码 head/tree、三个 Gradle 构建配置哈希、APK 包名/版本/原生 ABI、装机身份（包名+装机 APK 哈希+设备 ABI）、进程身份（包名+pid）、截图尺寸与期望色、以及运行产物（模拟器日志、主机日志、截图、APK、`build.json`、`device.json`）的 SHA-256 绑在一起，并以严格模式自验。严格复核还要求 Gradle assembleDebug 成功日志、ADB 安装成功日志及完整设备身份，运行事件 PID 须与 threadtime 日志一致；APK 内四份夹具资产必须与绑定 Git 源文件的字节哈希一致。离线复核时凡证据中声明的字段都会重算比对，任一不一致即拒绝，未知字段同样拒绝。

没有 `provenance.json` 的旧证据仍可复核（日志代次、源码/APK 哈希、PNG 解码与 APK 结构检查照常执行），但回执标为 `verification_level: LEGACY`、`full_provenance: false` 并列明 `limitations`：进程身份、超出 `apk_sha256` 的装机身份、构建配置与运行产物哈希绑定未经核验，不得当作完整溯源呈现。要求完整溯源时执行 `python examples/android_cases/resource-switch/verify-g04.py --strict . <目录>`，旧证据会被直接拒绝。负控与正控在 `tools/test_g04_verifier.py`（合成夹具，非设备证据）：黑屏、损坏 PNG、错场景、无效 APK、错包名/ABI、溯源不一致、错资源代次均拒绝，合法回放通过。
