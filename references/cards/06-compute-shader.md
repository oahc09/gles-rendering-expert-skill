# Compute Shader — 工作组织 & 同步

> **Category**: Compute | **GLES Version**: 3.1+ (GLSL ES 3.10) | **Source**: `references/rules/glsl-es-optimization.md` §5, `references/rules/mali-arm-best-practices.md` §3

## 核心规则

1. `#version 310 es` + `layout(local_size_x, local_size_y, local_size_z) in;`；local_size SHOULD 选目标 GPU warp/wave 宽度的倍数（随厂商与代际变化，如 Adreno 常见 32、Mali 常见 4/8/16，须查设备并实测）；最低保证 128 invocations/workgroup。
2. **SSBO 用 `std430`**（紧凑）；最小 128 MiB；支持 unsized array + `.length()`。
3. **Shader image 纹理必须不可变**（`glTexStorage*`）；format qualifier 必须匹配 `glBindImageTexture` 的 format 参数；用 `layout(binding=N)` 而非 `glUniform1i`。
4. **`shared` 内存** ≥16 KiB，未初始化、非持久——用于 workgroup 内数据复用以减少带宽。
5. **同步正确性（关键）**：
   - Workgroup 内：`barrier()` 同时做执行同步并保证 shared 变量写入对组内其他 invocation 可见；`memoryBarrierShared()` 在其前是常见习语但非 MUST。SSBO/image 的跨 workgroup 可见性不由 `barrier()` 保证，须用 `glMemoryBarrier*`（组内 buffer 排序用 `groupMemoryBarrier()`）。`barrier()` 只能在 dynamically-uniform 控制流中调用——条件 `return` 后再 `barrier()` 是未定义行为。
   - 跨 GL 命令：`glMemoryBarrier(<BITS>)` 描述下一步如何读取数据（如 `GL_VERTEX_ATTRIB_ARRAY_BARRIER_BIT`）。
6. **TBDR 友好（CONDITIONAL）**：fragment image load/store 在区域依赖与允许的 barrier bits 满足约束时用 `glMemoryBarrierByRegion()`（不保证避免全部 tile flush）；加 `layout(early_fragment_tests) in;` 恢复 early-Z。
7. Compute 相对 GL 其余部分 **异步执行**——dispatch 后不自动同步。

## 代码模式

```glsl
#version 310 es
layout(local_size_x = 64) in;
struct Particle {
    vec4 pos;
    vec4 vel;
};
layout(std430, binding = 0) buffer ParticleBuf {
    Particle particles[];
};
uniform uint u_Count;
uniform float u_Dt;

shared uint s_MaxSpeedBits;  // workgroup-local reduction

void main() {
    uint id = gl_GlobalInvocationID.x;
    if (gl_LocalInvocationIndex == 0u) s_MaxSpeedBits = 0u;
    barrier();  // all invocations must reach here: no early return above
    if (id < u_Count) {
        particles[id].pos.xyz += particles[id].vel.xyz * u_Dt;
        // float atomicMax does not exist in ES 3.10; use bit-cast uint for
        // non-negative finite speeds, or a shared-memory tree reduction.
        atomicMax(s_MaxSpeedBits, floatBitsToUint(length(particles[id].vel.xyz)));
    }
    barrier();
}
```

```cpp
// Host: dispatch → barrier → draw from same SSBO
glDispatchCompute(groups, 1, 1);
glMemoryBarrier(GL_VERTEX_ATTRIB_ARRAY_BARRIER_BIT);
glDrawElements(GL_TRIANGLES, count, GL_UNSIGNED_SHORT, nullptr);
```

## 常见陷阱

| 陷阱 | 后果 | 修正 |
|:-----|:-----|:-----|
| 条件 `return` 后仍有 `barrier()` / 以为 `barrier()` 同步 SSBO 跨组可见性 | 未定义行为（死锁）/ 读到 stale 数据 | barrier 在 uniform 控制流；跨组用 `glMemoryBarrier*` |
| `barrier()` 在 divergent branch 中 | 死锁 | 仅 uniform 分支或所有线程都到达 |
| Dispatch 后直接 draw 同一 SSBO | 读到旧数据 | `glMemoryBarrier(GL_VERTEX_ATTRIB_ARRAY_BARRIER_BIT)` |
| 用 `glTexImage2D` 创建 image 纹理 | 未定义行为 | `glTexStorage2D` 不可变 |
| 全屏 fragment image 用 `glMemoryBarrier` | 全 tile flush 到 DRAM | `glMemoryBarrierByRegion()` |
| local_size 非目标 warp 倍数 | 线程浪费 | 按目标代际 warp 宽度取倍数并实测 |

## 关联卡片

- [03-buffer-objects](03-buffer-objects.md) — SSBO std430 布局
- [11-synchronization](11-synchronization.md) — Memory barrier 全表
- [09-overdraw-fillrate](09-overdraw-fillrate.md) — early_fragment_tests
