# 用例工坊（本地 MVP）

一个面向测试设计流程的本地工作台。它把需求输入、需求理解、测试计划确认、结构化用例生成、XMind 可视化审查和 XML 导出组织成可操作的阶段，而不是依赖连续聊天。

仓库级组件架构、数据格式关系和完整使用方式见 [`docs/architecture-and-usage.md`](../docs/architecture-and-usage.md)。功能、接口、Skill 或操作流程发生变化时，必须同步维护该文档。

## 已实现

- React + TypeScript 工作台界面，内置合成登录示例。
- FastAPI + SQLite 本地服务，项目、运行和事件持久化。
- 提供 Qoder CLI、Codex CLI 与平台模型 API 三种生成引擎；平台模型 API 兼容 OpenAI Chat Completions 协议。
- 提供网页、CLI 和 MCP 三个入口，均复用同一套 API、审批点和质量门禁。
- 提供 Electron 桌面发行版，内置 FastAPI、前端、Skill、CLI 与 MCP，用户解压后可直接运行。
- 分两段执行：先生成测试计划 XMind 并等待人工批准，再生成测试用例 XMind 与 XML。
- 测试计划和测试用例均提供可编辑的本地思维导图，并可下载当前编辑结果为原生 `.xmind` 文件。
- 导图的“自由批注”支持双击/空格编辑、拖拽重排、多选、复制粘贴、撤销重做、方向键导航、右键菜单、缩放折叠和沉浸式全屏编辑；常用快捷键对齐 XMind。
- 正式导图与用例清单共用同一版本；修订测试计划会创建新运行并重新评审、批准。用例可存草稿、增删、恢复和补写，并在总览按版本复核。顶栏下载正式文件。
- 用例清单只作为辅助检索视图；JSON 留在后台作为事实源，不在主界面展示或提供下载。
- XMind 与 XML 都由确定性脚本从已校验数据导出，并执行结构核对。
- Skill 会话状态通过原子命令更新，设计批准记录 SHA-256。
- 服务端独立复验输入清单、批准版本、用例结构、覆盖报告、质量评审及 XML 一致性。文件存在本身不代表通过。
- 运行启动和批准使用数据库条件更新，重复请求返回 409。下载时检查产物哈希，已修改的产物需重新校验。

## 启动

```bash
./scripts/setup.sh
./scripts/dev.sh
```

然后访问 `http://127.0.0.1:8765`。所有新运行数据保存在 `data/runs/`，数据库保存在 `data/workbench.db`。

环境：Python 3.9+、Node.js 22.12+，并准备已登录的本机 Qoder CLI、Codex CLI 或兼容的模型 API。`CODEX_BIN` 可指定 CLI 路径。模型 API 在页面“设置”中配置；也可通过 `WORKBENCH_MODEL_API_KEY` 注入密钥。XML 的 XSD 校验依赖 lxml，已加入安装清单。

服务使用单进程运行。后台任务保存在进程内，服务重启后会把遗留的运行中任务标为中断。旧版待批准测试计划会在启动时复验，通过后继续显示批准入口；不会自动批准。

## 回归验证

在仓库根目录执行：

```bash
test-case-workbench/.venv/bin/python -m pip install -r test-case-workbench/backend/requirements-dev.txt
test-case-workbench/.venv/bin/python -m unittest discover -s tests -v
test-case-workbench/.venv/bin/python tests/run_skill_regression.py
npm test --prefix test-case-workbench/frontend
npm run build --prefix test-case-workbench/frontend
npm test --prefix test-case-workbench/mcp
npm test --prefix test-case-workbench/desktop
```

## 桌面发行版

```bash
./scripts/setup-desktop.sh
npm run make --prefix desktop
```

macOS/Windows ZIP 输出到 `desktop/out/make/zip/`，Linux `.deb` 输出到 `desktop/out/make/deb/`。桌面主程序负责打开窗口；包内 `resources/runtime/ai-test-case-workbench-tool/` 下的控制台工具传入 `cli` 或 `mcp` 后，分别作为命令行客户端或 MCP stdio Server。需要时自动启动独立后台，退出客户端不终止生成；使用内置工具 `stop` 或桌面菜单停止空闲服务。只复用同版本、同数据目录的后台。

测试使用临时数据库和测试产物，不调用真实模型，也不读写个人运行数据。

## 当前边界

- 输入框先支持 Markdown/纯文本；多文件上传和 Office/PDF 抽取留到下一迭代。
- Codex 引擎通过 `codex exec`；模型 API 引擎当前只支持 OpenAI Chat Completions 兼容协议，两者都没有流式进度。
- 源码 MCP 是本地 stdio 适配器，需要平台服务先启动；桌面包内控制台工具的 `mcp` 模式会自动启动内置平台。尚未提供远程 MCP 和公网认证。
- macOS/Windows 桌面包目前为未签名 ZIP；Linux 使用配置好沙箱权限的 `.deb`。尚未提供品牌图标、DMG/MSI、自动更新和正式代码签名。
- XML 是 Skill 定义的内部 `test-cases-xml-v1`；TestRail、Xray、Zephyr 等平台格式需要独立适配器。
- 当前为单用户本机工具，不提供公网身份认证或多 worker 任务调度。失败或需澄清时，通过新建运行提交补充后的需求。
- 机器校验能确认结构、覆盖和一致性；评审报告的业务判断质量仍需人工审查。演示样例会明确标注未完成独立质量评审。
- 自由批注只保存在本机浏览器；正式编辑请退出批注并双击用例，或点击计划测试点。
