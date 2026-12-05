# GPU 性能和能效实验

每组固定提交、工作负载、设备、实际后端、分辨率、刷新率、画质、亮度、充电边界和后台条件。冷启动、预热、稳态、恢复各自成组。按 GPU-bound、Bandwidth-bound、CPU/driver-bound、Mixed 四类覆盖，先过合法性、画质和资源预算，再比较同一窗口的性能和能耗。

先采至少两次 A/A 形成噪声范围，再以 AB/BA 或 BA/AB 两个相反顺序采集 A/B。保留帧、线程和 GPU 的原始测量。GPU 计时缺失、disjoint 或不可信时保持未知。将每个功耗源的测量边界和单位与帧时报告一起归档。

| 等级 | 允许的证据与结论 |
| --- | --- |
| E0 | 缺少可用能耗，保留正确性、性能与资源观察。 |
| E1 | GPU 频率、利用率、硬件计数器或热状态，用于解释负载。 |
| E2 | 受控电池或整机能量窗口，作用域保持 Battery 或 Device。 |
| E3 | 平台定义的电源轨或硬件累计量，须给出单位及归因参考，作用域限 GPU 或 SoC。 |
| E4 | 可追溯校准的仪器，保留校准文档及实际接线所决定的作用域。 |

Perfetto PowerStats 可以输出非等间隔的累计读数。保存每个样本的时间戳、同一工作负载的起止点、单位、设备供电方式和计数器重置情况。单位换算后取窗口差分。回绕须由采集端明确标记并提供模数，未解释的计数下降会被拒绝。模拟器的电池读数或电源轨名称仅能验证解析与采集链路。[Perfetto Power 数据源](https://perfetto.dev/docs/data-sources/battery-counters)

~~~sh
python benchmarks/device_lab/measurements_v114.py performance performance-observation.json
python benchmarks/device_lab/measurements_v114.py energy energy-observation.json
python benchmarks/device_lab/measurements_v114.py compare energy-comparison.json
~~~

输入使用 `gles.performance-observation/v1`、`gles.energy-observation/v1`、`gles.energy-comparison/v1`。可执行样例见 `benchmarks/device_lab/test_measurements_v114.py`。比较流程检查环境、窗口、来源及作用域一致，计算配对差值与 A/A 噪声范围。性能改善同时能耗上升时结果为 `INCONCLUSIVE`，保持 baseline。`PERFORMANCE_GAIN`、`ENERGY_GAIN` 和 `BALANCED_GAIN` 是测量分类。生产采用仍由既有 Advisor 决策，并需要目标原始证据及质量、内存和热约束核验。
