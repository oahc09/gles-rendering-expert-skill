# PR06 GPU 实验、能效与 Advisor

`python tools/gles.py optimize` 可以找到这一证据路径。使用既有 Decision、六策略执行器、能效归一化、Advisor 和经验库。本轮接口接受注册软件实验的原始回执，先核对当前 Git 基线、回执输入与复核器哈希、工作负载、环境、Decision ID、原始回执 SHA-256 和运行时间。七天为本轮在线复核窗口。跨目录复制工作区和证据时保持原基线、输入字节与相对路径。基线或环境变化后重新采集。工作树的源码与运行时驱动绑定以回执中的具体输入为准。

## 软件复现

在 Linux 或 WSL 的仓库根目录执行。使用新证据目录，准备与已有回放相同的 Mesa 与锁定 ANGLE 配置。下面的命令复用现有实验入口。将 `/path/to/locked-angle.json` 替换为已锁定的 ANGLE 配置路径（占位符，仓库内无此文件）。

~~~sh
export EGL_PLATFORM=surfaceless LIBGL_ALWAYS_SOFTWARE=1 GALLIUM_DRIVER=llvmpipe
out=/tmp/gles-pr06-evidence
mkdir -p "$out/fence"
for strategy in discard-dead-attachment fence-ring-reuse texture-mip-selection resolve-msaa-once compute-to-fragment; do
  python benchmarks/workflow/strategies.py --config docs/v1.1.3/mesa-linux.json --strategy "$strategy" --expect HOST_PASS --output "$out/$strategy.json" || exit
done
python benchmarks/workflow/strategies.py --config /path/to/locked-angle.json --strategy coherent-framebuffer-fetch --expect HOST_PASS --output "$out/coherent-framebuffer-fetch.json"
python benchmarks/workflow/strategies.py --config docs/v1.1.3/mesa-linux.json --strategy texture-mip-selection --case glyph --expect QUALITY_FAIL --output "$out/glyph.json"
python benchmarks/workflow/strategies.py --config docs/v1.1.3/mesa-linux.json --composition --expect HOST_PASS --output "$out/composition.json"
GLES_FENCE_TEST_CONFIG=docs/v1.1.3/mesa-linux.json GLES_FENCE_TEST_ARTIFACTS="$out/fence" python -m unittest discover -s benchmarks/workflow -p check_fence_receipt.py
~~~

在同一 shell 会话中（沿用上文的 `$out`；新会话须先重新设置 `out`），从一份原始回执创建绑定、重算建议，再用独立的经验数据库验证反馈。选择 `glyph.json` 可复现画质拒绝；将它换为 `fence/null.json` 或 `fence/fallback.json` 可复核实际回退状态。

~~~sh
python tools/advisor_evidence.py bind glyph.json "$out/glyph-binding.json" --root "$out"
python tools/advisor_evidence.py evaluate "$out/glyph-binding.json" --root "$out"
python tools/advisor_evidence.py feedback "$out/glyph-binding.json" --root "$out" --store "$out/experience.sqlite3" --actor pr06-executor
python tools/advisor_evidence.py evaluate "$out/glyph-binding.json" --root "$out" --store "$out/experience.sqlite3"
~~~

| 输入 | 可验证的建议 |
| --- | --- |
| 六条软件正确性通过 | 能效 E0，GPU 时间为空，保持 baseline，等待物理证据。 |
| 字形反例 | 重新计算画质失败。反馈到经验库后，同 scope 的后续 Decision 带入质量拦截。撤回只解除经验拦截，这次实测画质失败仍保留。 |
| Fence 创建、等待、渲染异常或清理失败 | 从已完成观察和像素复算回退。回退成功时保留 baseline。回退失败或不宜重试时停止并恢复。 |
| 缺少 coherent fetch 扩展 | 保留 ping-pong baseline，标记优化 BLOCKED。 |
| 带 `gles.advisor-synthetic-control/v1` 的成对测试 | 由能效模块重算 A/A 噪声、AB/BA、负载边界和收益。只输出合成控制分支，生产选择继续保持 baseline。 |

采用分支由合成的同 scope 双收益正控触发。反控包含目标能效 scope 不符、能效/性能冲突、缺能耗数据、无收益、预算超限、质量失败、时钟或窗口错配。运行中间值和实际硬件样本必须分开记录。G04 的迟到回调与缓存拒载继续按 [业务回退手册](../../examples/android_cases/resource-switch/README.md)验证。当前作用域为固定软件实验和合成决策对照，实机采用还需物理策略 oracle、关联业务资产和独立复核。
