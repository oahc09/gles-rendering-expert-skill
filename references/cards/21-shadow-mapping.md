# 移动端阴影贴图

> **Category**: Lighting | **GLES Version**: 3.0+ | **Source**: `references/rules/shadow-mapping-mobile.md`

## 核心规则

1. 两遍结构：Pass 1 从光源把深度渲到**深度纹理**（不是 renderbuffer，后面要采样）；Pass 2 采样比较得阴影因子。
2. 深度用 `GL_DEPTH_COMPONENT24`；只渲深度的 FBO 要 `glDrawBuffers(1, &noColor)` (with `noColor = GL_NONE`) + `glReadBuffer(GL_NONE)`，且深度必须被保留（不 invalidate）。
3. **阴影图分辨率是带宽预算**：移动端默认 1024²，hero 光才 2048²；级联阴影 2–3 级足够。
4. **偏移必须调**：常数偏移 + 斜率偏移（`glPolygonOffset`）防阴影痤疮；偏移过大 → peter-panning。每个光单独调。
5. 用 `sampler2DShadow` + `GL_COMPARE_REF_TO_TEXTURE` 做硬件深度比较。下例用最近邻逐 tap 比较，越界 tap 按受光处理，过滤成本在目标设备测量。
6. 光源正交矩阵收紧到可见接收范围，提升有效分辨率；只对投射物渲染阴影遍。
7. 透明物体不进阴影遍（需要时用 alpha-tested 变体——注意 `discard` 会关该 draw 的 early-Z）。
8. 阴影遍本身是一次 FBO 切换，尽量让它紧邻消费它的 pass。

## 代码模式

GLES 3.0 核心路径。创建深度纹理和配置深度 FBO 后，从常规 Z 光源空间采样。整个点落在光锥外时返回受光。

```cpp
// Shadow FBO setup
glGenTextures(1, &shadowDepthTex);
glBindTexture(GL_TEXTURE_2D, shadowDepthTex);
glTexStorage2D(GL_TEXTURE_2D, 1, GL_DEPTH_COMPONENT24, 1024, 1024);
glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_MODE, GL_COMPARE_REF_TO_TEXTURE);
glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_FUNC, GL_LEQUAL);

glBindFramebuffer(GL_FRAMEBUFFER, shadowFbo);
glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D,
                       shadowDepthTex, 0);
const GLenum noColor = GL_NONE;
glDrawBuffers(1, &noColor);   // depth-only; no color on a depth-only FBO in GLES
glReadBuffer(GL_NONE);
```

```glsl
// Main pass: per-tap depth-compare shadow sample (NEAREST above; use LINEAR
// filtering for hardware bilinear PCF instead of manual taps)
#version 300 es
precision mediump float;
uniform highp sampler2DShadow u_ShadowMap;
in highp vec4 v_LightSpacePos;

// Returns visibility: 1.0 is lit. The map uses conventional (not reversed) Z.
mediump float ShadowFactor() {
    if (v_LightSpacePos.w <= 0.0) return 1.0;
    highp vec3 proj = v_LightSpacePos.xyz / v_LightSpacePos.w * 0.5 + 0.5;
    if (proj.z < 0.0 || proj.z > 1.0 ||
        any(lessThan(proj.xy, vec2(0.0))) || any(greaterThanEqual(proj.xy, vec2(1.0))))
        return 1.0;

    highp ivec2 size = textureSize(u_ShadowMap, 0);
    highp ivec2 center = ivec2(floor(proj.xy * vec2(size)));
    mediump float visibility = 0.0;
    for (int y = -1; y <= 1; ++y) {
        for (int x = -1; x <= 1; ++x) {
            highp ivec2 tap = center + ivec2(x, y);
            if (any(lessThan(tap, ivec2(0))) || any(greaterThanEqual(tap, size))) {
                visibility += 1.0;
            } else {
                highp vec2 uv = (vec2(tap) + 0.5) / vec2(size);
                visibility += texture(u_ShadowMap, vec3(uv, proj.z));
            }
        }
    }
    return visibility / 9.0;
}
```

## 常见陷阱

| 陷阱 | 症状 | 修正 |
|:-----|:-----|:-----|
| 无偏移 | 阴影痤疮条纹 | 常数+斜率偏移 |
| 偏移过大 | 阴影脱离物体 | 减偏移、收紧光源视锥 |
| 深度用 renderbuffer | 主 pass 无法采样 | 深度**纹理**附件 |
| `sampler2D` 手动比较 | 无硬件过滤、tap 多 | `sampler2DShadow` + compare mode |
| depth-only FBO 漏设 `glDrawBuffers(1, &noColor)` (with `noColor = GL_NONE`) | 部分驱动 INVALID_OPERATION | draw/read buffer 置 NONE |

## 关联卡片

- [04-framebuffer-objects](04-framebuffer-objects.md) — FBO 生命周期与 invalidate
- [09-overdraw-fillrate](09-overdraw-fillrate.md) — `discard` 与 early-Z
- [08-tbdr-bandwidth](08-tbdr-bandwidth.md) — 阴影遍的带宽代价
