# XMind 导出映射

XMind 是从已校验产物派生的审查与交付格式，不是事实源。现代 `.xmind` 文件是 ZIP 容器，`content.json`、`metadata.json` 与 `manifest.json` 必须位于压缩包根目录。

## 模块树（两类导图共用）

- `modulePath` 先规范化为非空分段列表：设计文件中按 `/` 切分字符串，用例 JSON 中直接使用字符串数组；空分段被丢弃，全部为空时回退为单个 `未分组模块`。
- 分段按首次出现顺序构成前缀树，不按字母重排。
- 模块节点自身没有直接挂载测试点或用例、且只有一个子模块时，父子名称合并为一个模块节点并写成 `A / B / C`，因此不会出现无分叉的单链层级。
- 模块已有直接内容，或子模块不少于两个时保留分叉，子模块作为独立的下级模块节点。

## 测试计划导图

压缩显示的模块标题与节点 ID 分离。ID 使用完整未压缩模块路径的分段序列；聚合测试点 ID 还包含所属模块身份。相同名称出现在不同父模块时仍具有不同 ID。导出器校验 XMind 整棵主题树的节点数与 ID 唯一性。

输入为通过结构校验的 `design/test-design.md`，输出：

- `output/test-plan.xmind`
- `output/test-plan.mindmap.json`，仅供本地 HTML 可视化

层级固定为：根主题 → 范围与主要风险 / 测试点 / 明确排除项 / 待澄清与开放问题。测试点分支下为压缩后的模块树，模块下挂测试点（`TP-001 标题`，按风险标注优先级），测试点下为需求追溯、测试类型、设计方法、测试层级、前置条件、预期结果、排除项。范围说明保留“测试范围、范围之外、主要风险”标签，排除理由作为节点备注展示。

## 测试用例导图

输入为通过全部门禁的 canonical `output/test-cases.json`，输出：

- `output/test-cases.xmind`
- `output/test-cases.mindmap.json`，仅供本地 HTML 可视化

层级固定为：根主题 → 模块（压缩后的模块树）→ 测试点分组（仅共享时）→ 测试用例 → 用例内容。

- **测试点聚合**：在同一叶子模块内按 `testPointId` 统计用例数。只有 1 条用例时，用例直接挂在模块下；不少于 2 条时创建测试点分组节点。传入 `--design` 且能查到标题时，分组标题为 `TP-001 标题`，否则只用测试点编号。
- **前置条件**：仅 1 条时直接挂 `前置：…`；不少于 2 条时挂“前置条件”分组，每条一个子节点。
- **测试数据**：每项写成 `键：JSON 值`，统一放在“测试数据”分组下，值保留原有空格与类型。
- **操作步骤**：`步骤 N：操作` 直接作为用例的子节点，其下挂 `预期：…`；没有固定的“操作步骤与预期”外壳节点。
- **追溯与风险**：每个用例末尾只有一个“追溯与风险”分组，默认折叠，其下最多三个子节点：追溯（测试点与需求编号）、风险、标签。
- `sourceRefs` 中的文件路径不进入导图。

在 `.xmind` 的 `content.json` 中，默认折叠的节点带 `"branch": "folded"`，其余节点保持展开。

## 命令

```bash
python3 "$SKILL_ROOT/scripts/export_to_xmind.py" plan --design "$RUN_DIR/design/test-design.md" --output-xmind "$RUN_DIR/output/test-plan.xmind" --output-tree "$RUN_DIR/output/test-plan.mindmap.json"
python3 "$SKILL_ROOT/scripts/export_to_xmind.py" cases --input "$RUN_DIR/output/test-cases.json" --design "$RUN_DIR/design/test-design.md" --output-xmind "$RUN_DIR/output/test-cases.xmind" --output-tree "$RUN_DIR/output/test-cases.mindmap.json"
python3 "$SKILL_ROOT/scripts/export_to_xmind.py" validate --input "$RUN_DIR/output/test-plan.xmind"
```

`cases` 的 `--design` 可选：不传时导图内容完全相同，只是共享测试点的分组只显示编号。设计文件不存在时按未传入处理；设计文件只提供测试点标题，用例内容始终以 canonical JSON 为准。工作台导出用例导图时，会在运行目录存在 `design/test-design.md` 的情况下自动传入。

导图标题和节点必须由源文件确定性生成。禁止在导图中补充源产物没有的业务规则；源设计或 JSON 变化后必须重新导出。

脚本会先执行源文件结构校验，拒绝无效输入。输入、设计、XMind 输出和预览输出必须为不同文件；软链接路径、硬链接别名和相同路径均被拒绝。XMind 先写临时文件并校验，再原子替换目标文件，避免中断时留下半个工作簿。

## 网页导图的评审视角

网页编辑器读取 `.mindmap.json` 后按三档视角设置展开状态，切换视角只改变展开状态，不算内容修改：

| 视角 | 测试计划导图 | 测试用例导图 |
|-|-|-|
| 大纲 | 展开到模块，测试点收起 | 展开到模块和测试点分组，用例收起 |
| 评审（默认） | 测试点展开，细节可见 | 用例的前置、测试数据、步骤展开，“追溯与风险”收起 |
| 完整 | 全部展开 | 全部展开 |
