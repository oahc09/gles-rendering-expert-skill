# G05 相机与视频双输出

Camera2 和 MediaCodec 解码分别将帧送入 SurfaceTexture。一个 EGL owner 使用同一张 OES 纹理和生产者提供的变换矩阵，向预览窗口、AVC 编码窗口绘制 BGR 换位效果及帧 ID。MediaMuxer 将编码写成 MP4。回读模式用 MediaCodec 打开实际录制文件，直接预览解码结果。

## 构建与主机检查

使用 JDK 17、Android SDK 35、Gradle 8.11.1。从仓库根目录执行。

~~~powershell
gradle -p examples/android_cases :media-dual:assembleDebug --offline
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
New-Item -ItemType Directory -Force $evidence | Out-Null
$apk = 'examples/android_cases/media-dual/build/outputs/apk/debug/media-dual-debug.apk'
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
adb -s $serial logcat -d -T $stamp -s G05Media:V AndroidRuntime:E | Set-Content "$evidence/g05-logcat.txt"
foreach ($mode in 'camera','video','seek','pressure') {
    adb -s $serial exec-out run-as org.example.gleslab.mediadual cat "files/$mode.mp4" > "$evidence/$mode.mp4"
    if ($LASTEXITCODE -ne 0) { throw "Missing $mode.mp4" }
}
Copy-Item $apk "$evidence/media-dual-debug.apk"
$installed = (adb -s $serial shell pm path org.example.gleslab.mediadual).Trim().Substring(8)
adb -s $serial shell sha256sum $installed | Set-Content "$evidence/installed-apk-sha256.txt"
'ro.kernel.qemu','ro.build.version.sdk','ro.product.cpu.abi','ro.build.fingerprint','ro.product.model' |
    ForEach-Object { "$_=$(adb -s $serial shell getprop $_)" } | Set-Content "$evidence/device.txt"
adb -s $serial emu avd name | Add-Content "$evidence/device.txt"
git rev-parse HEAD | Set-Content "$evidence/source-base.txt"
python examples/android_cases/media-dual/verify-g05.py $evidence
~~~

主机校验器需要 FFmpeg 和 ffprobe。它检查已安装 APK 哈希、Android 读回、每个录制文件的 AVC/SDR 标签、帧 ID、颜色、PTS 顺序及其与输入时钟的一致性，生成 `g05-acceptance.json`。其中相机的旋转矩阵和 dataspace 期望与本轮虚拟设备绑定。Seek 路径验证新会话在同步帧起录。真机切换方向、运行中连续 seek、额外编解码组合和持续压力属于后续验收。
