# Canonical JSON 到内部 XML v1 映射

## 适用范围

`test-cases-xml-v1` 是 `generate-test-cases` 第一版的内部交换格式，不是任何测试管理平台、XMind 或其他平台 的导入协议。只有通过 JSON Schema、引用校验和质量门禁的最终 canonical JSON 才能转换。XML 是可重新生成的派生产物，JSON 始终是事实源。

需要输出 XML 时，先完整读取本文件，再运行转换脚本；禁止让模型手写 XML。目标平台提供样例或 XSD 后，应新增适配器和独立 Schema，不要修改 canonical JSON 的含义。

## 命令

从 Skill 根目录执行：

```bash
python3 scripts/convert_cases_to_xml.py \
  --input /absolute/path/test-cases.json \
  --output /absolute/path/test-cases.xml \
  --xsd assets/test-cases-xml-v1.xsd
```

转换器默认拒绝覆盖已存在文件。明确需要原子替换时增加 `--force`。它会先检查 canonical JSON 的必要结构和未知字段，再把 XML 写入同目录临时文件，依次执行 JSON/XML 语义无损核对和 XSD 校验，全部通过后才原子落盘。输入输出同路径、输出符号链接、未知字段和非法 XML 1.0 字符都会失败。

单独验证已有 XML：

```bash
python3 scripts/validate_cases_xml.py \
  --xml /absolute/path/test-cases.xml \
  --json /absolute/path/test-cases.json \
  --xsd assets/test-cases-xml-v1.xsd
```

验证器优先使用 Python `lxml`，不可用时回退到 `xmllint --nonet`。两者都不可用时仍会先完成本地 XML 结构和可选 JSON 语义核对，但最终返回失败并明确提示安装 XSD 验证器。`--skip-xsd` 仅供诊断，不满足交付门禁。

## 文档形状

```xml
<testCaseBundle schemaVersion="1.0" runId="run-001" designVersion="0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef">
  <requirement id="REQ-BUNDLE-001">
    <title>需求标题</title>
    <sourceRefs>
      <sourceRef>context/prd.md#section</sourceRef>
    </sourceRefs>
  </requirement>
  <testCases>
    <testCase id="TC-001" testPointId="TP-001" priority="P0">
      <!-- 完整字段见 assets/test-cases-xml-v1.example.xml -->
    </testCase>
  </testCases>
</testCaseBundle>
```

XML 元素无命名空间。元素顺序是契约的一部分，由 XSD 固定。

## 字段映射

| Canonical JSON | XML v1 | 约束 |
|---|---|---|
| `schemaVersion` | `/testCaseBundle/@schemaVersion` | 非空字符串 |
| `generation.runId` | `/testCaseBundle/@runId` | 非空字符串 |
| `generation.designVersion` | `/testCaseBundle/@designVersion` | 已批准设计文件的 64 位小写 SHA-256 |
| `requirement.id` | `/testCaseBundle/requirement/@id` | 非空字符串 |
| `requirement.title` | `/testCaseBundle/requirement/title` | 保留原文本 |
| `requirement.sourceRefs[]` | `requirement/sourceRefs/sourceRef` | 可选；出现时至少一项，保留顺序 |
| `testCases[]` | `testCases/testCase` | 至少一项，保留数组顺序 |
| `testCases[].id` | `testCase/@id` | 全文唯一 |
| `testCases[].testPointId` | `testCase/@testPointId` | 非空字符串 |
| `testCases[].priority` | `testCase/@priority` | `P0`、`P1`、`P2` 或 `P3` |
| `testCases[].title` | `testCase/title` | 保留原文本 |
| `testCases[].requirementRefs[]` | `testCase/requirementRefs/requirementRef` | 至少一项，保留顺序 |
| `testCases[].modulePath[]` | `testCase/modulePath/module` | 至少一项，保留层级顺序 |
| `testCases[].risk[]` | `testCase/risks/risk` | 至少一项；这里是业务风险标签，不是设计测试点的单值 severity |
| `testCases[].preconditions[]` | `testCase/preconditions/precondition` | 容器必需，数组可以为空 |
| `testCases[].steps[]` | `testCase/steps/step` | 至少一步，保留顺序 |
| `steps[].action` | `step/action` | 非空字符串 |
| `steps[].expected` | `step/expected` | 非空字符串 |
| 步骤数组位置 | `step/@index` | 从 1 开始连续生成；不是独立 JSON 字段 |
| `testCases[].testData` | `testCase/testData[@encoding='json']` | 任意 JSON object 的 canonical JSON 文本 |
| `testCases[].tags[]` | `testCase/tags/tag` | 容器必需，数组可以为空 |
| `testCases[].sourceRefs[]` | `testCase/sourceRefs/sourceRef` | 可选；出现时至少一项，保留顺序 |

顶层、`requirement`、`generation`、case 和 step 的未知字段会导致转换失败，避免字段被静默丢弃。所有字符串数组不允许重复。`testData` 内部键保持开放。

## `testData` 无损序列化约定

`testData` 必须是 JSON object。转换器使用 Python 标准 JSON 编码生成文本，固定参数语义如下：

- UTF-8，Unicode 不转成 `\uXXXX`；
- 对象键按 Unicode 码点排序；
- 分隔符固定为 `,` 和 `:`，不写无意义空格；
- `NaN`、`Infinity` 和 `-Infinity` 非法；
- 字符串、数字、布尔值、`null`、数组和嵌套对象保持 JSON 类型；
- XML 库负责把 JSON 文本中的 `&`、`<`、`>` 等字符转义。解析 XML 后得到的是原 JSON 文本，随后再解析为对象做等值比较。

例如 JSON 对象：

```json
{"query":"A&B <测试>","count":0,"enabled":false,"optional":null}
```

在 XML 源文件中表示为：

```xml
<testData encoding="json">{"count":0,"enabled":false,"optional":null,"query":"A&amp;B &lt;测试&gt;"}</testData>
```

XSD 能约束 `encoding="json"` 和文本容器；JSON 是否合法、解码后是否为 object、是否与源数据等值由 `validate_cases_xml.py` 检查。

## 无损门禁

转换后重新解析 XML，并重建完整 canonical 模型，与输入 JSON 做深度等值比较。检查范围不仅包括用例数量、ID 和步骤数，也包括：

- Schema、运行和设计版本；
- 需求 ID、标题及可选来源；
- 用例顺序和每个 case 的全部字段；
- 所有数组的内容与顺序；
- 每一步动作和预期；
- `testData` 的嵌套值与 JSON 数据类型；
- 可选字段的“缺失”与“出现”状态。

XSD 通过但语义不等值时仍判定失败。转换脚本只在两类检查都通过后发布目标文件。

## 安全与兼容边界

- 使用 `xml.etree.ElementTree` 创建节点，不拼接 XML 标签或属性。
- 输入字符串包含 XML 1.0 不可表示字符时失败，不做静默替换。
- 验证器拒绝 `DOCTYPE` 和 `ENTITY`，`lxml` 禁止实体解析、DTD 加载和网络访问，`xmllint` 使用 `--nonet`。
- XML 1.0 会把元素文本中的原始回车规范化为换行。因此 canonical 字符串不应使用孤立 `CR`；如业务必须精确保留该字符，需在未来协议中增加显式编码策略。普通 `LF` 换行、制表符、中文、引号、`&`、`<`、`>` 均受支持。
- 该协议不宣称可以直接导入某个平台。平台协议必须另建映射、XSD 和往返测试。
