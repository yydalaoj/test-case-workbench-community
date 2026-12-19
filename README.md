# 用例工坊 · AI Test Case Workbench Community

[MIT 许可证](LICENSE) · [快速开始](#本地运行) · [架构与使用说明](docs/architecture-and-usage.md) · [第三方声明](test-case-workbench/frontend/THIRD_PARTY_NOTICES.md)

一个支持桌面软件、网页、CLI 与 MCP 调用的本地 AI 测试设计平台。可选择本机 Qoder CLI（Auto）、Codex CLI + Skill，或 OpenAI Chat Completions 兼容模型 API。

完整的组件职责、真实数据流、运行阶段、数据格式和操作方法见 [架构与使用说明](docs/architecture-and-usage.md)。该文档是项目维护基线，后续代码、Skill、接口或使用方式变化时必须在同一提交中同步更新。

核心能力：

- 从需求生成可审查的测试计划。
- 在「需求分析」按已登记需求检查无测试点、有点无用例、判据待确认和原文待核对四类问题；可用用例编号反查原文与测试点。只读清单不改变审批，不能证明原文已全部识别。
- 在人工确认测试计划后生成结构化测试用例。
- 在本地 HTML5 工作台中以思维导图查看测试计划和测试用例。
- 修订计划并重新审批；从导图或清单编辑正式用例，保存草稿、新增、删除、恢复、补写和按版本复核。
- 导出可由 XMind 打开的 `.xmind` 文件。
- 将通过校验的测试用例无损转换为 XML。
- 使用 Schema、覆盖率、追溯关系和正向/负向回归门禁控制质量。
- 可通过 CLI 或 MCP 接入 Codex、Claude Code、Cursor 等 Agent 工具。
- 可在网页设置模型 API，不安装 Codex 也能完成两阶段生成。
- 可编译为 macOS、Windows、Linux 桌面软件；桌面包内置后端、CLI 和 MCP，不要求终端用户安装 Python 或 Node。

## 目录

- `test-case-workbench/`：React + TypeScript + FastAPI + SQLite 本地工作台。
- `test-case-workbench/mcp/`：调用平台 API 的本地 stdio MCP Server。
- `test-case-workbench/desktop/`：Electron Forge 桌面壳、打包配置和发行测试。
- `test-case-workbench/scripts/workbench_cli.py`：调用平台 API 的命令行客户端。
- `outputs/generate-test-cases/`：Codex 测试用例生成 Skill。
- `outputs/demo-login/`：无需模型账号即可查看的合成登录示例。
- `tests/`：后端、XMind 导出和 Skill 回归测试与夹具。
- [evaluation/](evaluation/README.md)：独立 A/B 试验和盲评工具，不随工作台启动。
- `.github/workflows/test.yml`：自动回归检查；前端交互测试位于 `test-case-workbench/frontend/src/App.test.tsx`。
- `docs/architecture-and-usage.md`：开源项目架构、数据流、使用方式、限制和维护规则。

## 本地运行

以下命令适用于 macOS 和 Linux 的终端，需要 Git、Python 3.9+ 和 Node.js 22.12+。

```bash
git clone https://github.com/yydalaoj/test-case-workbench-community.git
cd test-case-workbench-community/test-case-workbench
./scripts/setup.sh
./scripts/dev.sh
```

访问 `http://127.0.0.1:8765`。首次启动选择「账户登录与安全验证」→「需求分析」查看示例；也可下载计划、用例 XMind 和 XML。社区版不包含外部专项规则包、历史运行或预编译安装包。

## 桌面打包

```bash
cd test-case-workbench
./scripts/setup-desktop.sh
npm run make --prefix desktop
```

macOS/Windows ZIP 输出到 `test-case-workbench/desktop/out/make/zip/`，Linux `.deb` 输出到 `test-case-workbench/desktop/out/make/deb/`。GitHub Actions 的 `Desktop packages` 工作流分别构建并验收三平台软件包。桌面、CLI、MCP 退出后后台任务继续；可通过桌面菜单“停止后台服务并退出”或内置工具 `stop` 停止空闲服务。完整说明及 CLI/MCP 配置见 [架构与使用说明](docs/architecture-and-usage.md)。

本地数据库、运行日志、虚拟环境、前端依赖和构建产物均被 Git 忽略。首次启动时会自动创建运行数据目录。

运行环境：Python 3.9+、Node.js 22.12+。实际生成时准备已登录的 Qoder CLI、Codex CLI 或兼容的模型 API 三者之一。工作台数据保存在本机，但生成会将需求及相关上下文交给所选引擎，请先确认材料允许发送。服务面向单用户本机、单进程运行。测试命令和运行限制见 [工作台说明](test-case-workbench/README.md)。

## 主要交付

- 测试计划 XMind
- 测试用例 XMind
- 测试用例 XML
- 后台 canonical JSON 与校验报告
- `outputs/generate-test-cases/` 中的基础 Skill 源文件
- macOS/Windows 桌面 ZIP、Linux Debian 安装包
