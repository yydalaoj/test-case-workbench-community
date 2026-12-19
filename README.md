<div align="center">
  <img src="test-case-workbench/frontend/public/favicon.svg" width="72" alt="用例工坊">
  <h1>用例工坊 · AI Test Case Workbench</h1>
  <p>从一段需求到一份可以评审、追溯和交付的测试用例。</p>
  <p><a href="README.en.md">English</a> · <a href="https://github.com/yydalaoj/test-case-workbench-community/releases/latest">下载桌面版</a> · <a href="docs/architecture-and-usage.md">使用手册</a> · <a href="https://github.com/yydalaoj/test-case-workbench-community/issues">反馈问题</a></p>

[![Regression checks](https://github.com/yydalaoj/test-case-workbench-community/actions/workflows/test.yml/badge.svg)](https://github.com/yydalaoj/test-case-workbench-community/actions/workflows/test.yml)
[![MIT](https://img.shields.io/badge/license-MIT-176957)](LICENSE)
</div>

用例工坊是单用户、本地运行的 AI 测试设计工作台。先审查测试计划，再批准生成正式用例。点开导图中的用例，既能看前置条件、操作和预期，也能沿测试点回查原文。

![登录示例：从需求清单切换到测试计划、用例导图，再查看锁定用例详情](docs/media/walkthrough.gif)

## 下载安装

桌面版内置后端、基础 Skill、CLI 和 MCP，无需安装 Python 或 Node.js。请在 [GitHub Releases](https://github.com/yydalaoj/test-case-workbench-community/releases/latest) 的 **Assets** 中选软件包，不要选 Source code。

| 系统 | 选择的文件 | 安装与启动 |
|---|---|---|
| macOS · Apple 芯片 | `darwin-arm64` ZIP | 解压，将 `AI Test Case Workbench.app` 移入「应用程序」后打开。 |
| Windows · x64 | `win32-x64` ZIP | 全部解压到独立目录，双击 `ai-test-case-workbench.exe`，保留旁边的资源目录。 |
| Linux · x64 | `amd64.deb` | 在下载目录执行 `sudo apt install ./ai-test-case-workbench_0.2.11_amd64.deb`，从应用菜单启动。验收环境为 Ubuntu 24.04。 |

软件包未做 Apple 公证或 Windows 发行商签名。若系统提示来源未知，请先核对下载来源和发布页 SHA-256，遵循本机安全策略。社区版默认使用独立数据目录。退出窗口后任务仍可运行；升级前选择「工作台 → 停止后台服务并退出」。

## 第一次使用

**不需要账号。** 初次启动，打开「账户登录与安全验证」只读示例，在「需求分析」搜索 `TC-002`，核对原文第 4 行的锁定规则，再到用例导图点开对应节点。可以直接下载[测试计划](outputs/demo-login/output/test-plan.xmind)、[用例 XMind](outputs/demo-login/output/test-cases.xmind) 和 [XML](outputs/demo-login/output/test-cases.xml)。

**使用自己的需求。** 在「模型设置」选一种引擎并设为默认：

| 引擎 | 准备工作 |
|---|---|
| Qoder CLI · Auto | 本机安装并运行 `qodercli login`，回到工作台「检查登录」。 |
| Codex CLI | 安装并登录本机 Codex CLI，工作台调用内置的测试设计 Skill。 |
| 平台模型 API | 输入兼容 Chat Completions 的 Base URL（如 `https://api.example.com/v1`）、模型名和所需密钥，测试连接后保存。无需安装上面两个 CLI。 |

新建运行，粘贴文本或导入 UTF-8 `.md` / `.txt`。先核对需求和测试点，修订后重审，确认计划再点「批准并生成」。本地保存不等于离线推理：所选引擎会收到需求和相关上下文，可能产生费用。请先确认材料允许发送。

## 评审时关注什么

**哪些需求还没有测试点？** 清单按需求分析阶段登记的条目统计，不从用例倒推。在下方回归样例中，10 条需求只关联了 8 条，筛选后能直接看到遗漏的币种和渠道。另有「有点无用例」「判据待确认」「原文待核对」三种筛选。清单不改变审批，关联完整也不代表原文已全部识别。

![订单导出回归样例：筛选出两条没有测试点的需求](docs/media/gaps.png)

**修改会影响哪份交付物？** 在自己的运行里，正式用例可以编辑、补写、删除和恢复。发布修改会更新正式用例导图、XMind、XML，并要求重新复核。自由批注只影响本机导图，不能修改正式用例。

<details>
<summary>查看用例详情截图</summary>

![登录锁定：前置条件、测试数据、操作与预期结果](docs/media/details.png)

</details>

## 架构与集成

```mermaid
flowchart LR
  UI["桌面 / Web / CLI / MCP"] --> API["本地 FastAPI + SQLite"]
  API --> A["Qoder / Codex / 模型 API"]
  A --> P["测试设计与校验"]
  P --> X["计划导图与 XMind"]
  P --> H{"人工批准"}
  H -->|生成并校验| C["正式用例 JSON"]
  C --> V["用例清单与导图"]
  C --> D["XMind 与 XML"]
```

接入 Agent 可使用内置 CLI 或 stdio MCP，详见[调用示例与配置](docs/architecture-and-usage.md#7-使用入口)。XML 是工作台的用例定义格式，不是 JUnit 执行结果。工作台面向单机使用，不要直接暴露在公网。

## 从源码启动

macOS / Linux：Git、Python 3.9+、Node.js 22.12+。

```bash
git clone https://github.com/yydalaoj/test-case-workbench-community.git
cd test-case-workbench-community/test-case-workbench
./scripts/setup.sh
./scripts/dev.sh
```

打开 <http://127.0.0.1:8765>。源码开发服务器使用固定端口，桌面版会自动寻找空闲端口。

[开发与测试](docs/architecture-and-usage.md#10-开发与验证) · [桌面构建](docs/architecture-and-usage.md#61-构建桌面发行版) · [评测工具](evaluation/README.md) · [贡献约定](AGENTS.md) · [第三方声明](test-case-workbench/frontend/THIRD_PARTY_NOTICES.md) · [MIT](LICENSE)
