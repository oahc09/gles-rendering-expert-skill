# Android lifecycle examples

Use the current business manuals for the [G01 wallpaper](wallpaper/README.md),
[G04 resource switch](resource-switch/README.md), and [G05 media dual output](media-dual/README.md).
Each manual identifies its device evidence and remaining acceptance work.
The source-validation notes below cover the original wallpaper and surfacevideo modules.
Java and Android-target native compilation from that stage are archived in
`../../docs/v1.0.4/evidence/android-followup/`.

## Build on an authorized Android development environment

Install JDK17-compatible tooling, Gradle8.9, Android SDK platform35/build-tools,
platform-tools, NDK27.0.12077973 and CMake3.22.1 for the native module. Gradle needs network access to the Google/Maven Central repositories or a prewarmed cache with the pinned artifacts; `adb install`/`adb shell` need an authorized connected device or emulator (add `-s <serial>` when more than one target is attached).
Android Gradle Plugin8.7.3 is pinned in the root build file; repositories are Google
and Maven Central. No binary Gradle wrapper is bundled or downloaded automatically.

```sh
cd examples/android_cases
# Set ANDROID_HOME to your installed SDK, or add untracked local.properties.
gradle :wallpaper:assembleDebug :surfacevideo:assembleDebug
adb install -r wallpaper/build/outputs/apk/debug/wallpaper-debug.apk
adb install -r surfacevideo/build/outputs/apk/debug/surfacevideo-debug.apk
adb shell am start -n org.example.gleslab.surfacevideo/org.example.gleslab.ExternalSurfaceActivity
```

Enable the wallpaper through the system wallpaper picker, selecting **GLES lifecycle
wallpaper**. User confirmation remains required; the code does not change wallpaper
or global graphics settings automatically.

## Case A: touch-driven live wallpaper / multiple Engine ownership

`IslandWallpaper` creates one HandlerThread/EGL owner per WallpaperService Engine.
Preview and actual home-screen instances do not share object names. Surface attach,
resize, destruction, visibility and touch are serialized onto that owner. Surface
destruction waits for an owner acknowledgement after cancelling frame callbacks
and releasing EGLSurface, or waits until the owner has actually exited; interruption
is preserved without returning early. Calls from the owner execute directly, and
rejected Handler posts wait for thread exit rather than assuming cleanup happened. Display
callbacks use Choreographer; invisibility suspends scheduling. This is vsync-driven
submission, **not evidence of optimal frame pacing or a replacement for measured
Swappy integration**.

The surface is borrowed from SurfaceHolder (never released by this renderer).
EGL_BAD_SURFACE/BAD_NATIVE_WINDOW waits for a new window; EGL_CONTEXT_LOST discards
old GL names, rebuilds context and shaders, and preserves only CPU state. No invented
APP_CMD_CONTEXT_LOST event is used. Errors are logged and retries are bounded by
surface/frame events rather than a busy loop. Output attempts a verified BT.2020/PQ RGB10A2 EGL surface only when the matching display and EGL capabilities permit it; otherwise it rebuilds an SDR RGBA8 path. See `wallpaper/HDR-OUTPUT.md` for the precise acceptance boundary. Surface request acceptance is not physical HDR verification.

## Case B: Surface producer → SurfaceTexture/external texture → GLSurfaceView

`ExternalSurfaceActivity` creates a deterministic Canvas producer Surface and consumes
its frames through GL_TEXTURE_EXTERNAL_OES. Using a generated producer avoids camera
permission/device availability while exercising the real Android queue/texture path.
The external ESSL3 extension is checked by exact-token enumeration; absent support
shows a clear-color fallback, never an illegal sampler or claimed imported frame.
SurfaceTexture.updateTexImage runs only on the GL owner, with its supplied transform
matrix, and Android's SurfaceTexture synchronization is used rather than invented
native fence ownership. This default mode remains separate from the explicit native AHardwareBuffer/EGLImage mode described below.

Choreographer drives the UI producer; OnFrameAvailable schedules rendering on the GL
thread. Each listener captures its own registration, so a queued callback from an
old SurfaceTexture cannot mark its replacement ready or supply the signal for
`updateTexImage`. Notifications coalesce within that registration. Pause retires the
registration before releasing the producer and queues the consumer cleanup before
pausing the view. Context recreation also detaches the old listener before releasing
the consumer. A render request already accepted before retirement may still cause a
redraw, but it does not carry the old frame flag across generations.

Run the deterministic Java regression with a Java 17+ JDK on PATH:
`python3 -m unittest discover -s examples/android_cases -p test_frame_mailbox.py -v`.
The test runs the production mailbox on the host and gates the callback until the new
consumer has been registered. It does not emulate Android's Handler, graphics queue
or driver; real pause/recreate and frame acquisition still need Android hardware.

Context preservation is disabled to exercise recreation on resume. Display HDR
and wide-color capabilities are logged, but the chosen EGL output remains SDR RGBA8;
capable hardware is not confused with an HDR-configured surface.

## Explicit AHardwareBuffer mode

To request the native diagnostic after installing the app:

```sh
adb shell am start -n org.example.gleslab.surfacevideo/org.example.gleslab.ExternalSurfaceActivity --ez ahb true
```

The `surfacevideo` module also contains a JNI/CMake path for a small deterministic
CPU-produced RGBA8 AHardwareBuffer, imported as EGLImage and sampled with a regular
2D texture. It validates an imported FBO/readback pattern before displaying the
texture, and falls back to the default external-texture path if a capability,
allocation, import or correctness check fails. This is a synchronous correctness
example, not an asynchronous camera/Vulkan/native-fence importer and not a measured
zero-copy optimization. Native source owns its allocation; the EGL context/display
remain borrowed from GLSurfaceView. Context recreation must not delete stale GL
names in a new context.

## Device acceptance and goldens still required

1. Build both APKs; retain Gradle/JDK/SDK versions and compile logs.
2. Native driver and (only when device policy permits) package-scoped ANGLE Vulkan
   backend: record actual GL/EGL strings/extensions and controlled backend selection.
3. Wallpaper preview+home simultaneously; resize/rotate; touch; hide/show; screen-off;
   app lifecycle; repeated context creation/destruction. Watch GL/EGL errors and leaks.
4. External Surface: moving cyan rectangle and white label must remain correctly
   oriented without stale frames; pause/resume 100 times; rotate; surface recreation.
5. Capture per-device screenshots as **device goldens after review**, not from desktop
   GL. No Android golden images exist in this repository yet: `NOT_RUN`.
6. Record CPU/GPU frame timing and thermal state before evaluating pacing, HDR or
   native/ANGLE performance. Do not use source inspection as a passing measurement.

Primary documentation: [WallpaperService.Engine](https://developer.android.com/reference/android/service/wallpaper/WallpaperService.Engine),
[SurfaceTexture](https://developer.android.com/reference/android/graphics/SurfaceTexture),
[GLSurfaceView](https://developer.android.com/reference/android/opengl/GLSurfaceView),
[Choreographer](https://developer.android.com/reference/android/view/Choreographer),
[EGL14](https://developer.android.com/reference/android/opengl/EGL14).

## Available local checks

`python3 -m unittest discover -s examples/android_cases -p "test_*.py" -v` runs structural safeguards only. `python3 examples/android_cases/validate_shaders.py` actually compiles and links all embedded GLSL pairs using glslang (requires `glslangValidator` on PATH, or `--compiler <path>`; it writes `shader-extraction-validation.json` in the repository root by default); it does not compile Java or prove Android lifecycle behavior. `target-status.json` retains those distinctions.


## Reproduce source compilation without claiming APK or device execution

Replace the `/path/to/...` placeholders with your installed JDK, Android 35 `android.jar`, and NDK r27 paths; none of these toolchains is in the repository.

```sh
python3 examples/android_cases/compile_sources.py --jdk /path/to/jdk \
  --android-jar /path/to/android-35/android.jar --ndk /path/to/android-ndk-r27 \
  --output /tmp/android-source-validation.json
```

This actually compiles Java against Android APIs and links arm64 API26 native
code, including the existing validation harness and six legacy examples. A
successful compiler run does not run the imported image or display pipeline.
The native compiler check also validates the ELF LOAD alignment of the module
and its packaged C++ shared runtime; APK ZIP alignment is a separate packaging
check. Toolchains are not committed to the repository.

### Wallpaper drawable vs. context replacement (AUD-05)

A visibility-only reprobe with the same live drawable and compatible output
keeps it. A SurfaceHolder update, changed window or reattach after Surface
destruction replaces only the EGL drawable when the output is compatible;
the same context retains its program. Output changes that require a different
configuration, negotiated PQ-to-SDR fallback, owner shutdown, and actual
`EGL_CONTEXT_LOST` still take the context-retirement path. EGL errors and
output identity remain distinct from real device capabilities. Logcat now
records independent `contextGeneration` and `surfaceGeneration` values for
device verification.

Run `python3 -m unittest discover -s examples/android_cases -p test_wallpaper_surface_policy.py`
for the real Java host policy and source wiring tests. These do not certify a
WallpaperService on Android. Android APK/installation, home+preview
lifecycle, true context loss and sustained physical-device evidence remain
separate gates.
