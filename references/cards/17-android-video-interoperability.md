# Android 视频纹理 & 缓冲区互操作

> **Category**: Interop | **GLES Version**: 3.0+ | **Source**: `references/rules/android-interoperability.md`

## 核心规则

1. **P112-VIDEO：SurfaceTexture 相机/解码器帧经 `GL_TEXTURE_EXTERNAL_OES` + EGLImage 进入 GLES，不可向外部纹理 `glTexImage2D` 上传像素**；若 CPU 可合法访问源数据，拷入普通 `GL_TEXTURE_2D` 是独立合法回退；AHardwareBuffer 的 RGBA 等格式也可能以 `GL_TEXTURE_2D` 导入，取决于格式/usage 与扩展。
2. Shader 必须声明扩展 + `samplerExternalOES` 并运行时检查：GLSL ES 1.00 用 `GL_OES_EGL_image_external`，GLSL ES 3.00+ 用 `GL_OES_EGL_image_external_essl3`。
3. 外部纹理强制 `GL_CLAMP_TO_EDGE` + `NEAREST/LINEAR` 过滤，**无 mipmap**（`glGenerateMipmap` 报错）。
4. 每帧由 `SurfaceTexture::updateTexImage()` 刷新内容，不要重复调用 `glEGLImageTargetTexture2DOES` 除非换 buffer。
5. YUV→RGB 由硬件完成，不要手写转换；仅在直接导入原始 plane（AHardwareBuffer 多平面）时手写。
6. API 26+ 优先 `AHardwareBuffer` + `EGL_ANDROID_get_native_client_buffer`（稳定 NDK C ABI），替代裸 gralloc。
7. **AHardwareBuffer/EGLImage 路径的生产者/消费者 MUST 显式 fence 同步**（`EGL_SYNC_NATIVE_FENCE_ANDROID` + `glWaitSync`）并转移所有权；SurfaceTexture 路径由 BufferQueue 隐式同步，勿重复套用。
8. 销毁按所有权顺序 SHOULD：纹理 → EGLImage → AHardwareBuffer，且在生产者/消费者都完成之后；EGLImage 本身引用计数，顺序是所有权纪律而非 use-after-free 的规范保证。

## 代码模式

```cpp
// ✅ AHardwareBuffer 导入（API 26+）
EGLClientBuffer cb = eglGetNativeClientBufferANDROID(ahb);
EGLint attrs[] = { EGL_IMAGE_PRESERVED_KHR, EGL_TRUE, EGL_NONE };
EGLImageKHR img = eglCreateImageKHR(dpy, EGL_NO_CONTEXT,
                                    EGL_NATIVE_BUFFER_ANDROID, cb, attrs);
glBindTexture(GL_TEXTURE_EXTERNAL_OES, tex);
glEGLImageTargetTexture2DOES(GL_TEXTURE_EXTERNAL_OES, img);
```

## 常见陷阱

| 陷阱 | 后果 | 修正 |
|:-----|:-----|:-----|
| 外部图绑到 `GL_TEXTURE_2D` | 黑屏/未定义 | 用 `GL_TEXTURE_EXTERNAL_OES` |
| 缺 `#extension` | 编译失败/采样错误 | 添加 require 指令 |
| `GL_REPEAT` wrap | 边缘未定义 | 强制 `CLAMP_TO_EDGE` |
| 忘记 `updateTexImage()` | 画面停在首帧 | 帧到达回调驱动 |
| 所有权未清就销毁 EGLImage/AHB | 后续采样内容未定义/竞态 | 先等消费者完成，按纹理→EGLImage→AHB 释放 |
| 无 fence 同步直接绘制 | 撕裂/花帧 | `glWaitSync` 等生产者 fence |

## 关联卡片

- [02-texture-formats-compression](02-texture-formats-compression.md) — 普通纹理格式规则
- [07-egl-context-lifecycle](07-egl-context-lifecycle.md) — EGLImage 与上下文
- [11-synchronization](11-synchronization.md) — Fence 同步原语
