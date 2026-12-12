# 纹理格式 & ASTC/ETC2 压缩

> **Category**: Texture | **GLES Version**: 3.0+ | **Source**: `references/rules/gles-api-standards.md` §3, `references/rules/mali-arm-best-practices.md` §4

## 核心规则

1. **SHOULD 对颜色纹理优先使用压缩纹理**（ASTC 优先，ETC2 为 GLES 3.0 保底）；数据纹理、LUT、SDF/MSDF 图集、外部纹理等需要精确通道语义时用未压缩格式。
2. GLES 要求 `glTexImage2D` 的 internalformat/format/type **严格配对**，不可随意组合。
3. 优先使用 **`glTexStorage2D`（不可变存储）** 而非 `glTexImage2D`——驱动优化更好，且 shader image 必须用不可变纹理。
4. **`glTexStorage2D` 的 `levels` 可以是部分 mip chain**（`1 <= levels <= 1 + floor(log2(max(w,h)))`，如卡 10 的单层 MSAA 目标）。只有打算用 `glGenerateMipmap` 生成并采样完整 chain 时才需分配完整层数；不可变存储不能被 `glGenerateMipmap` 扩层，超出已分配层级的采样使纹理不完整。
5. **SHOULD 为会被缩小采样的颜色纹理生成/附带 mipmaps**——减少纹理缓存 miss、带宽和走样；UI 原尺寸图、SDF/MSDF、外部纹理等例外见对应卡。
6. ASTC LDR 在 GLES 3.2 为核心；在 3.0/3.1 使用前必须 **运行时检查** `GL_KHR_texture_compression_astc_ldr`（HDR profile 另查 `GL_KHR_texture_compression_astc_hdr`）。
7. 选择 **满足视觉要求的最大 ASTC block（最低 bpp）**，不要一刀切 4x4。

## 代码模式

```cpp
// ✅ 不可变纹理 + mipmap（levels 必须覆盖完整 mip chain）
GLsizei mipLevels = 1 + static_cast<GLsizei>(std::floor(std::log2(
    static_cast<float>(std::max(w, h)))));
glBindTexture(GL_TEXTURE_2D, tex);
glTexStorage2D(GL_TEXTURE_2D, mipLevels, GL_RGBA8, w, h);
glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, w, h, GL_RGBA, GL_UNSIGNED_BYTE, data);
glGenerateMipmap(GL_TEXTURE_2D);  // OK: levels 已预分配
glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR_MIPMAP_LINEAR);

// ✅ ASTC 上传
glCompressedTexImage2D(GL_TEXTURE_2D, 0, GL_COMPRESSED_RGBA_ASTC_6x6_KHR,
                       w, h, 0, dataSize, astcData);
```

**ASTC Block 选择表：**

| Block | bpp | 适用场景 |
|:------|:----|:---------|
| 4×4 | 8.00 | UI、主角 albedo（最高质量） |
| 6×6 | 3.56 | 通用 albedo / 平衡 |
| 8×8 | 2.00 | 大面积 diffuse / 低频细节 |
| 12×12 | 0.89 | 天空盒 / 背景（最低成本） |

**离线压缩工具链（离线完成，运行时零解码成本）：**

| 工具 | 用途 |
|:-----|:-----|
| `astcenc`（ARM 官方） | ASTC 编码器；`-tl`（thorough）档质量最高、最慢，CI 用 thorough、迭代用 medium |
| `toktx`（Khronos KTX-Software） | 生成 KTX/KTX2 容器，自动打包完整 mip chain（`--genmipmap`） |
| KTX2 + supercompression | 容器格式支持 zstd 超压缩与 basis_universal；**注意**：GLES 原生只认 ASTC/ETC2 块数据，basis_universal 转码路径需要运行时转码器，纯 GLES 项目优先直接用 ASTC 块 + zstd |

构建期流程：源图 → astcenc 按上表选 block 压缩 → toktx 打包 mip chain → 运行时 `glCompressedTexImage2D` 逐层上传（配合 PBO 异步上传见卡 03）。

## 常见陷阱

| 陷阱 | 后果 | 修正 |
|:-----|:-----|:-----|
| `glTexStorage2D` 只分配部分 levels 却采样更深层级 | 纹理不完整（不可变存储不能扩层） | 按采样需求分配；完整 chain 用 `levels = 1 + floor(log2(max(w,h)))` |
| `glTexImage2D` 传 `GL_RGBA8` 作 internalformat (GLES 2.0 兼容模式) | INVALID_ENUM | 用 `GL_RGBA` 或改用 `glTexStorage2D` |
| 未检查 ASTC 扩展直接上传 | INVALID_ENUM / 黑屏 | 运行时查询，fallback 到 ETC2 |
| 法线贴图用 ETC2 RGB 模式 | 通道耦合可能导致质量差 | ASTC、EAC RG 双通道（`GL_COMPRESSED_RG_EAC`）或未压缩 RG |
| 无 mipmap 的 minify 采样 | 闪烁走样 + 带宽浪费 | 生成 mipmap + `GL_LINEAR_MIPMAP_LINEAR` |
| 用 `glTexImage2D` 创建 shader image 纹理 | 未定义行为 | 必须 `glTexStorage*` 不可变 |
| 运行时 CPU 解码 PNG/JPG 上传 | 首帧卡顿 + 内存峰值 | 离线 ASTC/KTX2，运行时零解码 |

## 关联卡片

- [01-api-version-constraints](01-api-version-constraints.md) — 扩展检查流程
- [03-buffer-objects](03-buffer-objects.md) — PBO 异步纹理上传
- [08-tbdr-bandwidth](08-tbdr-bandwidth.md) — 纹理带宽是 TBDR 主要开销
