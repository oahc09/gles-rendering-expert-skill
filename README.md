# gles-rendering-expert-skill

![GLES Rendering Expert Skill](assets/gles-rendering-expert-banner.png)

> **AI Expert Skill for OpenGL ES 3.x Mobile Rendering** — Inject precise GLES state-machine knowledge, TBDR bandwidth optimization rules, and production-grade C++17/GLSL ES code patterns into your AI coding assistant.

## Current workflow

Start with [SKILL.md](SKILL.md) or run `python tools/gles.py route G04` from the repository root. The
[v1.1.6 development baseline](docs/v1.1.6/baseline.md) tracks supported
routes, replay evidence and open acceptance requirements. The validated v1.1.3
candidate remains bound to `ced689b`.

The current source version is **1.1.6** (development preview). The v1.1.5 packages are pinned to 8193854. Metadata references below describe historical snapshots.

## v1.0.7 shader/material/pipeline candidate

See the [exact development plan](docs/v1.0.7-development-plan.md),
[baseline/gaps](docs/v1.0.7-baseline-and-gap.md),
[acceptance traceability](docs/v1.0.7-traceability.md) and
[release gates](docs/v1.0.7-release-gates.json).

- [Standalone tools](benchmarks/pipeline/README.md): bounded shader variants/cache
  policy, material ABI/reflection, RenderGraph lifetimes, hazard and diagnostic checks.
- [C++17/GLES runtime lab](examples/pipeline/README.md): ten acceptance scenarios,
  six analytic color/material reference images, positive/negative software captures
  and explicit GLES3.0/3.1/3.2 routing checks.
- [Eight shader A/B experiments](references/pipeline/shader-performance.md): actual
  compile/link controls with static risks; physical GPU measurements remain NOT_RUN.
- [Agent Benchmark 3.0](benchmarks/agent/V107_CASES.md): 30 new tasks, 172 total,
  independent first-run/numeric/visual evidence metrics. No live provider run.
- [90-day source review](references/research/2026-11-02-v107/README.md): exact
  Filament diffs, source→rule→sample→test decisions and explicitly deferred signals.

This is a reviewable source candidate, **not a released v1.0.7**. Metadata remains
**1.0.2** and all v1.0.3–v1.0.6 gates are preserved. Physical-device, calibrated
screen and live-model acceptance remain open. Local validation is not remote CI;
[the host workflow](.github/workflows/validation.yml) runs for PRs targeting main or by manual dispatch.

## v1.0.4 device/scene/repair candidate

See [exact plan](docs/v1.0.4-development-plan.md), [old closure](docs/v1.0.3-closure.md),
[traceability](docs/v1.0.4-traceability.md) and [new release gates](docs/v1.0.4-release-gates.json).
New executable work: [8 real GL scenes + visual goldens](benchmarks/scenes/README.md),
[device/backend capture lab](benchmarks/device_lab/README.md),
[trace triage](benchmarks/traces/README.md), [24 repair cases](benchmarks/agent/REPAIR_WORKFLOW.md),
and [two Android source projects](examples/android_cases/README.md).
Old 64 Agent cases and 112 rule contracts remain intact. Metadata stays **1.0.2**:
mobile hardware, Android target builds, explicit AHardwareBuffer/HDR and live-provider
acceptance are incomplete. Source implementation is not a completed v1.0.4 release.

## v1.0.3 engineering candidate (not released)

The full [development plan](docs/v1.0.3-development-plan.md) is implemented as a
reviewable candidate; **metadata stays 1.0.2 until every acceptance gate passes**.
See [requirements and limits](docs/acceptance-traceability.md),
[machine-readable release gates](docs/release-gates.json) and [baseline audit](docs/baseline-audit.md).

- [Rule contracts](benchmarks/rules/README.md): 30 scoped rules / 112 distinct positive and negative scenarios, not a source-code compiler.
- [Host validation](examples/validation/README.md): actual C++17, EGL pbuffer/shared contexts and ESSL 300/310/320 compilation. Software Mesa results are **not mobile GPU performance evidence**.
- [Agent benchmark](benchmarks/agent/README.md): 64 annotated cases and paired adapter runner. Infrastructure tests use synthetic responses; live model comparison is **BLOCKED_BY_PROVIDER**.
- [Capability/backend matrix](references/matrices/backend-device-matrix.md), [technology playbooks](references/playbooks/modern-rendering.md), [research radar](references/evolution/technology-radar.md).
- [Host validation workflow](.github/workflows/validation.yml): PRs targeting main and manual dispatch. Local evidence does not mean remote CI ran.

Physical-device acceptance is **BLOCKED_BY_HARDWARE**. Run `python3 tools/check_release_gates.py --require-release` to enforce the full gate (currently exits nonzero by design).

## Why This Skill?

Large Language Models frequently:
- **Confuse Desktop OpenGL with OpenGL ES** — generating `glBegin/glEnd`, `glPolygonMode`, or invalid texture formats.
- **Ignore TBDR architecture** — producing code that causes massive DRAM bandwidth waste on mobile GPUs (Mali, Adreno, PowerVR).
- **Miss EGL/context management** — overlooking context loss recovery, shared context synchronization, and proper lifecycle.

This skill aims to reduce these failure modes by guiding AI output toward **mobile-first, TBDR-aware, GLES 3.0+ idioms**.

## Quick Start

### Cursor IDE
```bash
# Copy the skill file to your project's cursor rules
mkdir -p .cursor/rules
cp SKILL.md .cursor/rules/gles-rendering-expert.mdc
```

### Claude Projects / ChatGPT Custom GPTs
Copy the entire content of [`SKILL.md`](SKILL.md) into your project's system instructions or custom GPT configuration.

### Windsurf / Roo-Code / Other AI Tools
Paste `SKILL.md` content as a system prompt or custom rule in your tool's configuration.

## Repository Structure

```
gles-rendering-expert-skill/
├── SKILL.md                       # Core System Prompt (AI Skill entry point)
├── README.md                      # This file
├── LICENSE                        # MIT License
├── .cursorrules                   # Cursor IDE quick-link
├── references/                    # All reference material (rules, cards, examples)
│   ├── rules/                     # Modular rule documents
│   │   ├── gles-api-standards.md      # API version constraints & desktop API prohibition
│   │   ├── tbdr-bandwidth-rules.md    # TBDR bandwidth & FBO discard optimization
│   │   ├── egl-and-context.md         # EGL lifecycle & multi-thread context sync
│   │   ├── glsl-es-optimization.md    # GLSL ES precision & shader optimization
│   │   ├── mali-arm-best-practices.md # ARM Mali techniques (OpenGL ES SDK for Android)
│   │   ├── windows-platform.md        # Windows: ANGLE, Windows-on-ARM, NDK host
│   │   ├── android-interoperability.md # Video texture, EGLImage, AHardwareBuffer, Vulkan interop, 16KB pages
│   │   ├── profiling-tools.md         # GPU profilers & structured diagnosis workflow
│   │   ├── frame-pacing.md            # Swap interval, Choreographer, Swappy
│   │   ├── hdr-and-display.md         # HDR / wide color gamut display pipeline
│   │   ├── shadow-mapping-mobile.md   # Shadow mapping adapted for TBDR mobile
│   │   ├── gpu-skinning.md            # GPU skinning (UBO/SSBO matrix palette)
│   │   ├── post-processing-chain.md   # Bloom, blur variants, 3D LUT color grading
│   │   ├── translation-layer-gles.md  # ANGLE / MobileGL / SwiftShader host testing
│   │   ├── variable-rate-shading.md   # VRS: QCOM_shading_rate & GL_EXT_fragment_shading_rate family
│   │   ├── transform-feedback.md      # Transform feedback (GLES 3.0 core)
│   │   ├── geometry-shaders.md        # Geometry shaders (GLES 3.2 only)
│   │   ├── texture-streaming-lod.md   # Mip streaming, PBO uploads, LOD gating, virtual tiles
│   │   ├── gpu-culling.md             # GPU-driven culling: compute+indirect (3.1), queries, hi-Z
│   │   ├── text-rendering-sdf.md      # SDF/MSDF text: atlases, fwidth AA, batching
│   │   ├── clustered-lighting.md      # Forward+ clustered lighting (GLES 3.1+)
│   │   ├── screen-space-effects.md    # SSAO / soft particles / motion blur depth reuse on TBDR
│   │   ├── adreno/                    # Qualcomm Adreno techniques, one topic per file
│   │   │   ├── README.md              # Adreno module index & GMEM/LRZ vocabulary
│   │   │   ├── gmem-load-store.md     # Avoid GMEM loads / reduce GMEM stores
│   │   │   ├── efficient-msaa.md      # On-tile MSAA resolve
│   │   │   ├── variable-rate-shading.md # QCOM_shading_rate (VRS)
│   │   │   ├── lrz-and-flexrender.md  # LRZ, FlexRender, depth
│   │   │   └── frame-extrapolation-and-upscaling.md # AFME, SGSR2
│   │   └── powervr/                   # Imagination PowerVR techniques, one topic per file
│   │       ├── README.md              # PowerVR module index & HSR/ISP vocabulary
│   │       ├── hsr-and-rendering-order.md # HSR, no depth pre-pass
│   │       ├── pixel-local-storage-and-deferred.md # PLS on-chip deferred
│   │       ├── img-extensions.md      # IMG_framebuffer_downsample, cubic, binary shaders
│   │       └── bandwidth-and-tile-management.md # Clear/invalidate, PB, MSAA
│   ├── cards/                     # Knowledge cards by GLES feature (quick reference)
│   │   ├── README.md              # Card index & format guide
│   │   ├── 01-api-version-constraints.md  # API version & desktop GL prohibition
│   │   ├── 02-texture-formats-compression.md  # Texture formats & ASTC/ETC2
│   │   ├── 03-buffer-objects.md       # VAO/VBO/UBO/SSBO/PBO
│   │   ├── 04-framebuffer-objects.md  # FBO lifecycle & MRT
│   │   ├── 05-shader-precision-layout.md  # GLSL ES precision & I/O
│   │   ├── 06-compute-shader.md       # Compute shader & sync
│   │   ├── 07-egl-context-lifecycle.md  # EGL init/thread/context-lost
│   │   ├── 08-tbdr-bandwidth.md       # TBDR architecture & bandwidth
│   │   ├── 09-overdraw-fillrate.md    # Overdraw & fill-rate
│   │   ├── 10-msaa-antialiasing.md    # MSAA on TBDR
│   │   ├── 11-synchronization.md      # Fence/memory barrier/orphaning
│   │   ├── 12-draw-call-optimization.md  # Batching/instancing/indirect
│   │   ├── 13-mali-pls-multiview.md   # Mali PLS & multiview
│   │   ├── 14-adreno-gmem-vrs-lrz.md  # Adreno GMEM/VRS/LRZ
│   │   ├── 15-windows-egl-angle.md    # Windows EGL/ANGLE/Windows-on-ARM
│   │   ├── 16-powervr-hsr-img-extensions.md # PowerVR HSR/PLS/IMG extensions
│   │   ├── 17-android-video-interoperability.md # Video texture & buffer interop
│   │   ├── 18-gpu-profiling-toolchain.md # GPU profilers & diagnosis workflow
│   │   ├── 19-frame-pacing.md       # Swap interval/Choreographer/Swappy
│   │   ├── 20-hdr-and-display.md    # HDR & wide color gamut output
│   │   ├── 21-shadow-mapping.md     # Mobile shadow mapping
│   │   ├── 22-gpu-skinning.md       # GPU skinning
│   │   ├── 23-post-processing-chain.md # Bloom/blur/color grading
│   │   ├── 24-translation-layers.md # ANGLE/MobileGL/SwiftShader
│   │   ├── 25-transform-feedback.md  # Transform feedback GPU buffer update
│   │   ├── 26-geometry-shader.md     # Geometry shader primitive generation (3.2)
│   │   ├── 27-texture-streaming-lod.md # Mip streaming & LOD control
│   │   ├── 28-gpu-culling.md         # GPU-driven culling / indirect draw
│   │   ├── 29-text-rendering-sdf.md  # SDF/MSDF text rendering
│   │   ├── 30-clustered-lighting.md  # Forward+ clustered lighting
│   │   └── 31-screen-space-effects.md # SSAO / soft particles / motion blur
│   └── examples/                  # Reference code (few-shot samples)
│       ├── egl_context_manager.cpp    # EGL init, shared context, context loss
│       ├── vertex_array_object.hpp    # RAII VBO/VAO with state cache
│       ├── offscreen_pipeline.cpp     # FBO with glInvalidateFramebuffer (TBDR)
│       ├── video_texture_pipeline.cpp # External OES video/camera texture (Android)
│       ├── msaa_ontile_resolve.cpp    # On-tile MSAA via EXT_multisampled_render_to_texture
│       ├── pbo_streaming_upload.cpp   # Triple-buffered PBO texture streaming
│       └── shaders/
│           ├── pbr_brdf.frag             # Cook-Torrance PBR (GLSL ES 3.00)
│           ├── particle_simulation.comp  # Compute particle system (GLSL ES 3.10)
│           ├── deferred_pls.frag         # Pixel Local Storage deferred shading (Mali)
│           └── multiview_stereo.vert     # Single-pass stereo via GL_OVR_multiview2
├── agents/                        # AI agent configurations
│   ├── claude-code.yaml           # Claude Code integration
│   └── openai.yaml                # OpenAI Codex/GPT integration
├── assets/                        # Visual assets
│   └── gles-rendering-expert-banner.png  # Project banner
```

## Core Capabilities

| Capability | Description |
|:---|:---|
| **API Boundary Enforcement** | Strict GLES 3.0/3.1/3.2 only — check versioned core APIs and explicitly admitted extension paths |
| **TBDR Optimization** | Automatic `glInvalidateFramebuffer`, FBO clear patterns, bandwidth analysis |
| **RAII C++17** | All GPU resources managed via move-only RAII classes with state caching |
| **GLSL ES Precision** | Correct `precision` declarations, `highp`/`mediump` guidance per data type |
| **EGL Lifecycle** | Full init/teardown, shared contexts, Android context-lost recovery |
| **Android Interop** | Video/camera textures (`GL_OES_EGL_image_external`), EGLImage, `AHardwareBuffer`, Vulkan interop, 16 KB pages |
| **Frame Pacing & HDR** | Choreographer/Swappy cadence, high-refresh panels, HDR/wide-gamut display output |
| **VRS & Advanced Pipeline** | Variable Rate Shading (QCOM & EXT surfaces), transform feedback, geometry shaders, MRT/G-buffer discipline |
| **Profiling Guidance** | Structured diagnosis with Streamline / Snapdragon Profiler / AGI / Perfetto |
| **Performance Diagnosis** | Structured analysis: Symptom → Root Cause → Fix → Expected Improvement |

## Target GPUs

- **ARM Mali / Immortalis** (T6xx, T7xx, T8xx, G31–G78, G710, G715, Immortalis-G720/G925)
- **Qualcomm Adreno** (3xx, 4xx, 5xx, 6xx, 7xx, 8xx)
- **Imagination PowerVR** (Series 6, 7, 8, 9, Series 10, Series 12XE)

## Use Cases

1. **Mobile Engine Development** — RAII resource management, render pass architecture
2. **Shader Writing** — Correct GLSL ES 3.00/3.20 with proper precision
3. **Performance Optimization** — TBDR bandwidth reduction, overdraw elimination
4. **Platform Integration** — EGL setup, Android NDK, multi-threaded loading
5. **Debugging** — Frame stutter analysis, thermal throttling diagnosis

## Requirements

- OpenGL ES 3.0+ capable device
- C++17 compiler (Clang for Android NDK, GCC for Linux embedded)
- EGL 1.4+ platform support

## Contributing

Contributions are welcome! Areas of interest:
- Additional GPU-specific optimization notes (new Mali/Adreno/PowerVR architectures)
- More code examples (deferred rendering, MSAA patterns, video texture pipelines)
- Benchmark data validating bandwidth savings
- Additional AI tool integrations

## License

[MIT](LICENSE) — Free for commercial and personal use.

## Acknowledgments

Inspired by [vulkan-rendering-expert-skill](https://github.com/oahc09/vulkan-rendering-expert-skill) — the Vulkan counterpart to this GLES-focused skill.

## v1.0.5 sustained-quality engineering candidate

Longrun capture, hysteretic quality recommendations, numeric/color regressions,
resource pressure, Perfetto SQL and 24 additional Agent cases build on the merged
v1.0.4 implementation. See [acceptance and limitations](docs/v1.0.5/acceptance.md)
and the [exact plan](docs/v1.0.5/development-plan.md). Metadata remains **1.0.2**;
physical-device and provider blockers are not waived by source delivery.

## v1.0.6 system candidate

Cross-API AHB/native-fence source, multi-Surface lifecycle, deterministic compute, five advanced effects, twelve precision groups, runtime KTX transcode/video guards, conditional driver records, ten authored compiler reducers and thirty new Agent cases. See [acceptance and limitations](docs/v1.0.6/acceptance.md). Actual software/compile evidence is separated from blocked physical-device/provider acceptance. Metadata remains 1.0.2; no release is claimed.

## v1.0.9 development candidate (not a release)

Incremental workload fingerprints, estimated attachment cost, evidence-constrained
optimization advice, read-only RenderGraph suggestions, 30 new Agent tasks, and
bounded software GLES shader/overlap/texture controls. See
[original plan](docs/v1.0.9/development-plan.md) and
[validation and remaining scope](docs/v1.0.9/validation-report.md).
All predecessor gates remain binding. Real GPU/provider acceptance and broader
original-plan experiments remain incomplete; metadata stays unchanged.


### v1.0.9 end-to-end host candidate

- [Executable workload-to-Advisor workflow](benchmarks/workflow/README.md): actual GLES replay, artifact revalidation, quality rejection and baseline fallback; never software performance VERIFIED.
- [Compressed streaming chain](benchmarks/compressed_streaming/README.md): pinned KTX preparation, cache/budget and actual upload/readback with original-pixel fallback.
- [Remaining original-plan gates](docs/v1.0.9/completion-matrix.md) and [scope clarification](docs/v1.0.9/original-scope-audit.md). Original visual failures, physical-device/provider and independent review gates remain.
- The read-only [research radar workflow](.github/workflows/research-radar.yml) supports scheduled and manual collection. Collector output is not adoption or device evidence.

## v1.1.1 Ultimate Engineering Expert (development candidate)

The [offline GPU decision and experience preview](docs/v1.1.1/architecture.md) produces bounded experiment suggestions, not renderer changes or measured gains. See the [v1.1.1 status](docs/v1.1.1/release-gates.json); no release is implied.

## v1.1.2 engineering candidate (not released)

Host checks cover bounded contracts and software draw/readback, including
[UI resolve, odd-size YUV, atlas formats and indirect culling](benchmarks/product_smoke/README.md).
These do not certify Android lifecycle behavior, physical GPU performance,
native engine integrations or live-model quality. Release metadata stays 1.0.2.

## v1.1.3 engineering candidate

Use the [first-run guide](docs/v1.1.3/README.md) to verify the installed package, run a software GLES experiment and import its receipt. See the [current acceptance status](docs/v1.1.3/execution-status.md) for the evidence collected on each platform.
