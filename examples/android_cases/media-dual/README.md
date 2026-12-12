# G05 相机与视频双输出

Camera2 和 MediaCodec 解码分别将帧送入 SurfaceTexture。一个 EGL owner 使用同一张 OES 纹理和生产者提供的变换矩阵，向预览窗口、AVC 编码窗口绘制 BGR 换位效果及帧 ID。MediaMuxer 将编码写成 MP4。回读模式用 MediaCodec 打开实际录制文件，直接预览解码结果。

## 双输出故障诊断

从 `python tools/gles.py diagnose G05` 进入。以 [DualPipeline](src/main/java/org/example/gleslab/mediadual/DualPipeline.java) 的 owner 和每个输入 generation 为边界。源的纹理变换和 dataspace 先核对，再检查每条输出及其时钟。

| 症状 | 优先检查 | 回退或通过条件 |
| --- | --- | --- |
| 旋转、裁切或色彩不对 | 对照 Camera2 方向、解码显示尺寸、SurfaceTexture transform、dataspace 和输出色彩标签 | 用已知色块与标记验证预览和 MP4。dataspace 未指定时据实记录。 |
| 预览正常而 MP4 卡顿或变速 | 核对源时间戳、输入时钟映射、编码队列、丢帧和 MP4 PTS | 背压时预览继续，编码保留时间缺口。回读时验证 PTS 与顺序。 |
| Home 后录制中断或返回黑屏 | 核对输入、会话代次、EGL 重建、编码 drain 和 EOS | 停止后只认正常收尾的文件。返回后新会话应恢复预览，重新录制并完成回读。 |
| 文件存在但内容错误 | Android 再解码，两路文件都保留原始输出；主机逐帧读回，检查帧 ID、色块、PTS 和 EOS | 只把已解码并通过像素与时序检查的录制计入证据。 |

最小范围为 Camera2 虚拟摄像头和固定 SDR AVC，分别验证预览、编码及回读。历史台账还记录了 MediaCodec 视频后台中断、同进程 EGL 重建和重录。正式业务需真机、实际媒体与目标编解码参数，HDR 另需校准显示和信号源。[历史生命周期记录](../../../docs/v1.1.4/execution-status.md#g05-模拟器生命周期补验) · [SurfaceTexture](https://developer.android.com/reference/android/graphics/SurfaceTexture)

## 构建与主机检查

使用 JDK 17、Android SDK 35、Gradle 8.11.1。从仓库根目录执行，并预先设置 `ANDROID_HOME`、`JAVA_HOME` 与指向独立已预热缓存的 `GRADLE_USER_HOME` 环境变量（脚本会校验这些路径存在）。

~~~powershell
# 独立的、已预热的 Gradle 缓存；不可包含 init 脚本或用户 gradle.properties。
$evidence = Join-Path (Get-Location) 'g05-evidence'
$commit = (git rev-parse HEAD).Trim()
$gradle = (Get-Command gradle).Source
python examples/android_cases/media-dual/g05_build_receipt.py $evidence --commit $commit `
    --gradle $gradle --sdk $env:ANDROID_HOME --java-home $env:JAVA_HOME --gradle-home $env:GRADLE_USER_HOME
if ($LASTEXITCODE -ne 0) { throw 'G05 build failed' }
python -m unittest discover -s examples/android_cases -p 'test_*.py'
~~~

夹具为单轨 SDR AVC，24 fps，共 48 帧，第 0 秒和第 1 秒为同步帧。前半段左红右蓝，后半段左绿右黄。AVC SPS 将 320×240 编码尺寸裁切成 318×238。仓库内已有夹具，需重建时可把下面命令输出到另一个目录核对，再替换夹具。

~~~powershell
ffmpeg -f lavfi -i 'color=c=red:s=318x238:r=24:d=2' -vf 'drawbox=x=159:y=0:w=159:h=238:color=blue:t=fill,drawbox=x=0:y=0:w=159:h=238:color=lime:t=fill:enable=gte(t\,1),drawbox=x=159:y=0:w=159:h=238:color=yellow:t=fill:enable=gte(t\,1)' -c:v libx264 -threads 1 -profile:v baseline -g 24 -keyint_min 24 -sc_threshold 0 -pix_fmt yuv420p -color_range tv -colorspace bt709 -color_primaries bt709 -color_trc bt709 -movflags +faststart fixture.mp4
ffmpeg -i fixture.mp4 -map 0:v:0 -frames:v 1 -c:v copy -bsf:v trace_headers -f null -
~~~

## 模拟器回放

本轮使用带虚拟后置相机的 API 37 x86_64 AVD，后端为 Android Emulator OpenGL ES Translator。用 adb 查出模拟器序列号，将下例的 `emulator-5554` 替换为该序列号。安装后打开应用，点 **Camera** 并允许相机权限，再从一个新的 Activity 进程开始采集。

~~~powershell
$serial = 'emulator-5554'
$evidence = Join-Path (Get-Location) 'g05-evidence'
$apk = Join-Path $evidence 'media-dual-debug.apk'
if (!(Test-Path (Join-Path $evidence 'g05-build.json'))) { throw 'Missing pinned build receipt' }
adb -s $serial install -r $apk
adb -s $serial shell am start -W -n org.example.gleslab.mediadual/.MediaDualActivity
~~~

授权后停止进程，记录新一轮起始时间，再打开应用。

~~~powershell
adb -s $serial shell am force-stop org.example.gleslab.mediadual
$stamp = (adb -s $serial shell date '+%m-%dT%H:%M:%S').Trim().Replace('T',' ') + '.000'
adb -s $serial shell am start -W -n org.example.gleslab.mediadual/.MediaDualActivity
~~~

| 操作 | 等待条件及检查 |
| --- | --- |
| **Camera** | `recording_finalized mode=camera` 显示 36 帧和 `encoder_eos=true`。继续预览约 1 秒后点 **Stop input**。`input_stopped` 的 `preview_frames` 大于 36。 |
| **Video** | `input_stopped mode=video` 显示 48 帧预览，录制 48 帧且 encoder EOS 成立。首帧预览左侧应为蓝色。 |
| **Read camera**、**Read video** | 分别等待 `input_stopped mode=read-camera` 和 `mode=read-video`。Android 实际解码 36、48 帧到 EOS，读到洋红标记。 |
| **Preview toggle**、**Seek video** | 预览关闭后从 1 秒同步帧开始，录制 24 帧，`preview_frames=0`。结束后再次打开预览。 |
| **Test backpressure** | 暂缓排空一个已提交的真实编码帧，预览继续处理 48 帧，编码跳过 3 帧后恢复并写出 45 帧。缺口保留在 PTS 中。 |

操作期间可用 `adb -s $serial logcat -d -T $stamp -s G05Media:I` 查看状态。每个模式只跑一次供校验器归档。用 PowerShell 7.4+ 执行以下命令，保留 `exec-out` 的二进制输出。

~~~powershell
adb -s $serial logcat -v threadtime -d -T $stamp -s G05Media:V AndroidRuntime:E | Set-Content "$evidence/g05-logcat.txt"
foreach ($mode in 'camera','video','seek','pressure') {
    adb -s $serial exec-out run-as org.example.gleslab.mediadual cat "files/$mode.mp4" > "$evidence/$mode.mp4"
    if ($LASTEXITCODE -ne 0) { throw "Missing $mode.mp4" }
}
$installed = (adb -s $serial shell pm path org.example.gleslab.mediadual).Trim().Substring(8)
adb -s $serial shell sha256sum $installed | Set-Content "$evidence/installed-apk-sha256.txt"
'ro.kernel.qemu','ro.build.version.sdk','ro.product.cpu.abi','ro.build.fingerprint','ro.product.model' |
    ForEach-Object { "$_=$(adb -s $serial shell getprop $_)" } | Set-Content "$evidence/device.txt"
adb -s $serial emu avd name | Add-Content "$evidence/device.txt"
python examples/android_cases/media-dual/verify-g05.py $evidence
~~~

主机校验器需要 FFmpeg 和 ffprobe。它检查已安装 APK 哈希、Android 读回、每个录制文件的 AVC/SDR 标签、帧 ID、颜色、PTS 顺序及其与输入时钟的一致性，生成 `g05-acceptance.json`。其中相机的旋转矩阵和 dataspace 期望与本轮虚拟设备绑定。Seek 路径验证新会话在同步帧起录。真机切换方向、运行中连续 seek、额外编解码组合和持续压力属于后续验收。

### 构建与会话证据的边界

构建脚本在全新的临时目录从完整 Git commit 的原始 blob 装配 Android 输入，离线强制构建
本轮 APK。保存 `g05-build.json`、`g05-build.log` 和 APK 并一同归档。回执记录源码树、
输入文件哈希、工具链及离线依赖文件的摘要；这些是可信构建宿主的本地回执，不是
第三方签名证明。正常校验必须匹配当前 checkout；使用 `verify-g05.py EVIDENCE --historical`
可显式检查另一个仍可读取的 Git commit，旧证据没有构建回执时须重新构建、安装和采集，
不能事后将旧 APK 贴到新源码上。

采集采用 `-v threadtime`，只保留一次启动中的六个模式。校验绑定 EGL owner 的 PID/TID
及各模式的唯一 generation；Seek 以当前代的全部编码帧 `preview=false` 和停止日志的
`preview_frames=0` 为准，而不是搜索整个日志中无所属关系的按钮事件。
