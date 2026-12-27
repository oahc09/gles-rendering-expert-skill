# v1.1.6 开发基线 · 2026-12-27

当前源码为 1.1.6 开发预览。PR01–02 从 main 的 `6d5cd9870a6d49df11c10b25b8e7bf6dc2b3ac19` 开始，tree 为 `6bb473552e19c5828fae9d3dcc74cef24ded2d8c`。任务书 `GLES_Rendering_Expert_Skill_v1.1.6_Development_Plan_2026-12-27.md` 的 SHA-256 为 `87725d032da35de16de5885ed6e760b15a0a35f14b1f93f7d2d95e7c0f322c71`。历史门禁从这个 Git 基线读取当时的 SKILL。v1.1.5 三包与 CI #59 属于 `8193854`，v1.1.3 候选包属于 `ced689b`。[历史证据与资源](../v1.1.5/final-audit-execution.md)

## 义务与预检

基线预检需要包含历史提交的完整 Git 仓库。Core 通过文档索引定位材料，Engineering 和 Lab 的 G04 复核另需原始项目 Git checkout。

~~~sh
python tools/check_v116_baseline.py
python tools/gles.py route G04
~~~

[义务清单](obligations.json) 绑定 25 个历史来源、146 条原映射、60 个 v1.1.3 ID、11 个 v1.1.4 ID、10 个 v1.1.5 ID 以及本版 9 个 PR。旧工作包关联沿用原台账，历史依赖未明确时记为 null。责任字段为原负责人或待分派角色。证据位置和正式逐项验证器缺失分别记为 null。V114-W01 有独立验证器，仍需签名原件；余下 235 项需补齐正式映射。v1.1.2 增强原文与 v1.1.5 独立审计原文待补。预检只报告缺项。五项正式门禁须分别复算，发布另需授权。

## G04 原件

使用 API 37 模拟器完整采集目录。以下占位符须替换为实际 Git 项目与外部归档路径，安装模式在 Engineering 或 Lab 根目录运行。

~~~sh
python tools/gles.py verify G04 --strict --project-root /path/to/project --evidence /path/to/evidence
python tools/check_v116_baseline.py --bundle /path/to/bundle --trust /path/to/trust.json
~~~

第二条在开发仓库运行。沿用 v1.1.5 的 gate.json、executor.sig、review.json、review.sig、撤回列表与外置信任文件。gate 为 engine_business_matrix，environment 仅含 platform=android-emulator-api37。单份签名清单绑定一个描述文件，使用原 artifact schema 和相同的 gate、environment、source_commit、source_tree，kind 为 g04-emulator-raw/v1。artifacts 为严格验证器输出的文件名到 SHA-256 映射，原件置于 bundle 下的 raw/。复算要求当前 Git HEAD 与采集提交、tree 一致。event_locations 给出 g04-emulator.log 的行号、单调时间、请求与资源代次。截图映射到场景事件，实际展示时刻尚待采集。该观察只覆盖固定模拟器资产，不能关闭真实业务矩阵。失败应保留原日志和 UI 树。

组装 raw/ 时只复制严格复核输出的 artifacts 所列文件。采集脚本额外生成的 g04-acceptance.json 是派生报告，应放在 raw/ 之外。复核时重新计算该报告中的事实。

## 首轮验证记录

2026-12-27 以工作树运行预检，历史来源和新增 ID 校验通过。四个旧 ZIP 按各自既有 SHA-256 执行安装预检均通过。新源码的三个 profile 依赖闭包已解析，正式 ZIP 与线上 CI 待绑定新提交。

G04 的 APK 构建和主机解码通过。原 AVD 的 package、window 服务不可用，安装报错 `Can't find service: package`。独立 API 37 AVD 在宿主 GPU 和 SwiftShader 路径均停留在 offline。完整回放为 BLOCKED。外部归档 `v1.1.6-pr01-02/g04` 保存本次构建身份、APK 和主机日志。对旧 `v1.1.5-final-audit/g04-retry` 的严格复核识别了 UI 树的 ANR 遮挡，并报告缺少 race.png、retained.png、provenance.json。有效回放、迟到请求、签名及撤回分支的本地测试使用合成原件。

## 后续合同

- PR03 按设备、驱动、场景、策略分别保存 A/A 噪声、交错 AB/BA、可归因能耗时间轴和画质。每类六策略分别保留 10 分钟观察与连续 30 分钟记录。扩展缺失单列回退，计时、热状态或采样不足时保留 baseline。配对次数和噪声阈值须在采集前冻结。
- PR04/07 先复核 G04，再做 G06 展示链。逐工单绑定帧断言，四引擎、八主线、二十工单和两条真实降级路径各自验收。PR08 补齐决策 ≥20、复合 ≥20、权衡 ≥12、协议 ≥30（负控 ≥10）、唯一经验 ≥50（冲突或反例 ≥10）与撤回重算。
- PR05 保留原冻结 100 题 Off/On，新增 ≥40 旗舰含 ≥25 项目闭环。保留旧版对照与配对中位数，另报 1−ΣOn/ΣOff。质量与首次运行不得退化。真实 Provider、预算与独立评分待提供。
- PR06/09 接入正式门禁和 CI 原件。CI 生成 reports/v116，历史 v115 报告保持可读。版本化包须从同一已提交的 Git 树构建，验证外部工程、升级回退及安装后完整性。
