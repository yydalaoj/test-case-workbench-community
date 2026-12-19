<div align="center">
  <img src="test-case-workbench/frontend/public/favicon.svg" width="72" alt="Workbench">
  <h1>AI Test Case Workbench · Community</h1>
  <p>Review the plan before generating test cases. Trace a case back to the requirement it tests.</p>
  <p><a href="README.md">简体中文</a> · <a href="https://github.com/yydalaoj/test-case-workbench-community/releases/latest">Download</a> · <a href="docs/architecture-and-usage.md">Technical guide (Chinese)</a> · <a href="https://github.com/yydalaoj/test-case-workbench-community/issues">Issues</a></p>
</div>

A local, single-user test design tool for QA engineers. The desktop app includes the backend, CLI, stdio MCP server and core test design Skill. The current UI is in Chinese.

![Offline walkthrough: requirements, plan, case map and lockout test details](docs/media/walkthrough.gif)

## Install

Choose an asset from [Releases](https://github.com/yydalaoj/test-case-workbench-community/releases/latest), not the source archive. Python and Node.js are not required for the desktop packages.

| Target | Package | Start |
|---|---|---|
| Apple silicon Macs | `darwin-arm64` ZIP | Extract and move `AI Test Case Workbench.app` to Applications. |
| Windows x64 | `win32-x64` ZIP | Extract the entire archive to its own folder, then launch `ai-test-case-workbench.exe`. |
| Linux x64 | `amd64.deb` | Run `sudo apt install ./ai-test-case-workbench_0.2.11_amd64.deb` from the download folder. Tested on Ubuntu 24.04. |

No Apple notarization or Windows publisher signature. Verify the source and SHA-256 on the release page and follow your device's security policy. The community desktop profile is separate. Closing the window leaves background tasks running. To stop the service before upgrading, choose 工作台 → 停止后台服务并退出.

## Try it offline

Open the read-only login example 账户登录与安全验证. Click 需求分析 and search for `TC-002`. Compare the lockout rule on line 4 with the steps in the case map (测试用例导图). No account is needed. Inspect the sample [plan](outputs/demo-login/output/test-plan.xmind), [cases](outputs/demo-login/output/test-cases.xmind) and [XML](outputs/demo-login/output/test-cases.xml).

## Generate your own cases

1. Open 模型设置 (model settings). Choose **Qoder CLI Auto** after running `qodercli login`, use an authenticated **Codex CLI**, or save a **Chat Completions-compatible API** base URL, model and key if required. Test the connection and set the default engine.
2. Select 新建运行 (new run). Paste requirements or import UTF-8 Markdown or TXT. Your engine receives the input and related context and may charge for usage. Only submit content you are allowed to share.
3. Review the requirements and test plan. Revise or approve (批准并生成) to generate cases. The traceability panel flags missing points, missing cases, unclear criteria and source references that need review. It only counts registered requirements.

![Two of ten requirements have no test point in this regression fixture](docs/media/gaps.png)

4. Open the case map or list to inspect [steps and expected results](docs/media/details.png). Publishing a formal edit updates the case map, XMind and XML and requires review again. Local map annotations do not change formal cases.

## Architecture and development

```mermaid
flowchart LR
  UI["Desktop / Web / CLI / MCP"] --> API["Local FastAPI + SQLite"]
  API --> A["Qoder / Codex / Model API"]
  A --> P["Validated test plan"]
  P --> X["Plan map + XMind"]
  P --> H{"Human approval"}
  H -->|Generate and validate| C["Canonical case JSON"]
  C --> V["List + case map"]
  C --> D["XMind + XML"]
```

For a source checkout on macOS or Linux, install Git, Python 3.9+ and Node.js 22.12+.

```bash
git clone https://github.com/yydalaoj/test-case-workbench-community.git
cd test-case-workbench-community/test-case-workbench
./scripts/setup.sh
./scripts/dev.sh
```

Open <http://127.0.0.1:8765>. The desktop app handles port conflicts automatically; the development server uses a fixed port. Do not expose the service publicly. XML contains test definitions, not JUnit results.

[CLI and MCP](docs/architecture-and-usage.md#7-使用入口) · [Tests](docs/architecture-and-usage.md#10-开发与验证) · [Contribution rules](AGENTS.md) · [Third-party notices](test-case-workbench/frontend/THIRD_PARTY_NOTICES.md) · [MIT](LICENSE)
