# AI 测试用例生成工作台：架构与使用说明

本文档描述仓库当前真实实现，包括系统边界、组件职责、运行流程、数据格式、使用方法和扩展约束。代码、Skill、接口、数据格式或用户操作发生变化时，必须在同一个提交中同步更新本文档。

社区版源码基线：2026-12-19（桌面运行时 0.2.11）。下文版本号说明功能沿革，不代表本仓库提供以往版本的安装包。

社区版自有代码按 [MIT 许可证](../LICENSE) 发布。第三方依赖保留各自许可，思维导图组件见[第三方声明](../test-case-workbench/frontend/THIRD_PARTY_NOTICES.md)。示例数据来自本仓库的合成登录场景；模型服务和账号不随源码提供。

0.2.10 修复计划修订时的规则来源和决策表、失败原因展示、Codex 阶段二重试、导图视角定位与需求文件导入。修订时不再沿用旧的“Design checks / 设计检查”结论及其下级标题，避免旧路径数量与新测试点冲突；以本次反向检查和独立评审为准。多次修订仍指向最初的 T1。升级前先在旧版菜单中选择“停止后台服务并退出”。新版运行时与 0.2.9 使用不同的版本标识，避免旧服务仍运行时误用旧代码。

0.2.9 合并下述 0.2.8 本地修复和 P0 工作流：计划修订与重新审批、统一正式用例编辑、草稿与发布分离、新增与删除恢复、覆盖缺口处理和按版本人工复核。升级自 0.2.7 或 0.2.8 验收版时，先在旧版菜单选择“停止后台服务并退出”，再启动新版。升级不迁移浏览器自由批注到正式用例；原有项目、运行及模型设置沿用原数据目录。

0.2.4 合并导图压缩、用例内部降噪、三档评审视角及平台稳定性改进，并修复验收发现的四项问题。导图节点按完整模块路径和测试点生成稳定 ID，导出校验拒绝重复主题；模型编号先预留明确的合法编号，重复或未知引用会使设计校验失败；浏览器缓存记录生成基线及内容修改状态；跨项目创建运行后同步切换侧栏项目、列表和详情。

0.2.8 修复修改或删除用例后重复下载可能得到旧文件的问题：下载响应一律 `Cache-Control: no-store`，页面入口在下载地址后附加当前内容版本（XML、用例 XMind 使用 `caseSha256`，计划 XMind 使用 `designSha256`），版本参数不参与也不替代服务端哈希校验；入口页面同样禁止缓存。同时修正小窗口首次打开导图时根标题落在首屏之外的问题，见“导图编辑器”一节。

### 双击启动与自动端口

社区版桌面程序及内置 CLI/MCP 默认共用独立的 `AI Test Case Workbench Community/data`，位于 macOS 的 `~/Library/Application Support`、Windows 的 `%APPDATA%` 或 Linux 的 `$XDG_CONFIG_HOME`（默认 `~/.config`）下。不会自动导入其他版本的运行和密钥；如设置 `WORKBENCH_DATA_ROOT`，请为不同版本选用不同目录。源码启动仍使用工程内的数据目录。桌面资源目录附带 MIT 许可证与第三方导图组件声明。

三平台打包使用 macOS 15 ARM64、Windows x64 和 Ubuntu 24.04 x64 的原生 runner。打包验收会占用两个候选端口，再启动实际桌面窗口并检查后台发现及并发重启。

手动运行 Desktop packages 时，可填写以该提交完整 SHA 为目标的草稿 Release 标签。三个 runner 各自在验收后把安装包上传到该草稿，维护者核对三个附件后发布。发布触发标签构建时，若已发布版本指向同一完整提交且三个对应版本的安装包均已上传、大小非零，则跳过重复打包；普通标签与手动构建仍正常执行。

运行时符号链接测试按当前系统的路径分隔符检查修复结果，兼容 Windows 和 Unix。发行附件由 Python 遍历构建目录定位，兼容 macOS 自带的 Bash 3。

首次双击优先绑定本机 8765，已被占用时尝试 8766，仍被占用则让操作系统分配空闲端口。后台在同一个套接字上绑定和提供服务。之后优先沿用上次自动启动成功的端口，让浏览器按来源保存的编辑内容在端口可用时仍能访问。项目、运行及模型设置使用原数据目录。桌面窗口、内置 CLI、MCP 和停止命令通过该目录的实例记录发现实际端口。显式设置 `TEST_CASE_WORKBENCH_URL` 或 CLI `--url` 时尊重指定地址，冲突会提示错误。升级前可在旧版菜单选择“停止后台服务并退出”。`stop` 不校验后台版本，可以停止同一数据目录中仍在运行的旧版后台；`cli`、`mcp` 和桌面窗口仍拒绝复用版本不一致的后台。

### 社区版生成规则

社区版使用仓库内的基础 Skill、校验器和示例，不分发外部专项规则包、旧安装包或历史运行。导入业务资料前，请确认可发送给所选引擎。升级桌面版前通过旧版菜单停止后台服务，然后打开新版。

桌面发布修复：打包显式收集动态 Skill 的 XML 依赖；密钥写入兼容 Windows；桌面、CLI、MCP 共用独立后台服务，客户端退出不再结束生成任务。复用服务必须匹配运行时版本和数据目录，后台停止需使用本地管理令牌并拒绝正在生成的任务。Linux 增加带沙箱安装配置的 Debian 安装包，发布验收包含实际窗口启动及内置工具的 XML/XMind 导出，而不只检查 MCP 健康状态。

## 1. 项目定位

本项目是一个本地运行、工具无关的 AI 测试设计平台。用户可以使用开箱即用的桌面软件，也可以从源码启动网页、CLI 或 MCP；生成侧既可以调用本机 Qoder CLI 或 Codex CLI，也可以由平台直接调用 OpenAI Chat Completions 兼容的模型 API。通过模型 API 使用桌面版时无需另装 CLI、Python 或 Node。

系统由五类能力组成：

1. **交互入口**：Electron 桌面软件、React 网页、命令行客户端和 MCP Server 都调用同一套平台 API。
2. **后端编排**：FastAPI 负责持久化、两阶段状态机、人工审批、引擎分派、质量门禁和产物下载。
3. **AI 生成引擎**：可选择 Qoder CLI（Auto）、Codex + `generate-test-cases` Skill，或平台内置模型 API 流程。
4. **确定性程序能力**：Python 工具负责 Schema、追溯、覆盖率和 XML 一致性校验，并生成 XML、XMind 和网页导图数据。
5. **可视化编辑**：网页负责审查、全屏浏览和编辑测试计划、测试用例思维导图。

测试用例的唯一正式事实源是当前版本的 `output/test-cases.json`（初次生成位于运行根目录，人工修订位于当前版本目录）。初次生成必须通过全部门禁；人工修订必须通过结构、追溯和导出校验，质量待人工复核。XML、测试用例 XMind 和网页导图都是其派生产物；测试计划导图从已经校验的 `design/test-design.md` 派生。网页默认不把 JSON 作为主要阅读界面。

## 2. 系统架构

```mermaid
flowchart LR
    User[用户] --> Web[React 网页]
    User --> Desktop[Electron 桌面软件]
    Desktop --> Web
    Agent[Agent / IDE] --> MCP[MCP stdio Server]
    Script[脚本 / CI] --> CLI[CLI 客户端]
    Web --> API[FastAPI 平台 API]
    MCP --> API
    CLI --> API
    API --> DB[(SQLite)]
    API --> RunDir[运行目录]
    API --> Dispatch{生成引擎}
    Dispatch --> Codex[Codex CLI]
    Codex --> Skill[generate-test-cases Skill]
    Dispatch --> Qoder[Qoder CLI Auto]
    Qoder --> Artifacts
    Dispatch --> Model[OpenAI-compatible Model API]
    Skill --> Artifacts[分析 / 设计 / Canonical JSON]
    Model --> Artifacts
    Artifacts --> Gates[结构 / 追溯 / 覆盖 / 评审门禁]
    Gates --> XML[确定性 XML]
    Gates --> XMind[确定性 XMind / 导图树]
    XML --> Web
    XMind --> Web
```

桌面、网页、CLI 和 MCP 不会分别实现业务流程。它们都调用平台 API，因此共享相同的数据、审批点、状态机和门禁。

### 2.1 网页展示层

目录：`test-case-workbench/frontend/`

技术栈为 React、TypeScript、Vite、Vitest，以及带 Drag、KeyboardNavigation、Select、TouchEvent、Export 和 ExportXMind 插件的 `simple-mind-map`。

主要职责：

- 在左上角的项目下拉框中切换或新建项目；“最近运行”只列出当前项目的运行（`GET /api/runs?projectId=`），新建运行归入所选项目。
- 从顶栏或“最近运行”旁带有无障碍名称和标题的加号创建运行，并选择 `qoder`、`codex` 或 `model-api` 引擎。
- 配置并测试直连模型的 Base URL、模型名、API Key 和生成参数。
- 展示需求分析、进度、事件和可信产物状态。
- 审查并批准指定 SHA-256 版本的测试计划。
- 以思维导图展示和编辑测试计划、测试用例。
- 下载通过校验的 XML、测试计划 XMind 和测试用例 XMind：响应禁止浏览器缓存，地址附带当前内容版本，修改或删除用例后再次下载得到的是最新产物。顶栏始终提供下载入口，“总览”页的“产物与门禁”列表在已生成的可下载产物旁提供同一入口；窄屏（宽度不超过 1000px）下顶栏下载按钮只显示图标，并保留 `title` 提示，不再隐藏。

| 页面 | 数据源 |
|---|---|
| 需求分析 | `analysis/T1-requirement-analysis.md` |
| 测试计划导图 | `output/test-plan.mindmap.json` |
| 测试用例导图 | `output/test-cases.mindmap.json` |
| 用例清单 | `output/test-cases.json` |
| XML 下载 | `output/test-cases.xml` |

XML 不参与页面渲染；页面导图读取 `*.mindmap.json`。

### 2.2 思维导图组件

测试用例导图支持单击用例主题或其子主题，在覆盖约四分之三视口面积的模态窗口中打开正式用例详情；用例清单点击标题或行打开同一窗口。详情使用服务端校验后的 canonical JSON，并按原始导图稳定节点 ID 关联到用例。已完成的正式运行可在详情中编辑标题、模块、优先级、前置条件、测试数据（带类型）、操作步骤与预期、风险和标签，也可从详情底部或清单操作列确认删除单条用例。用例 ID 和需求追溯保持稳定。全屏、双击编辑与三档视角仍支持。演示样例只读。

**正式模式**：点击测试点或“修订测试计划”打开 `PlanEditor.tsx`，可增删测试点、修改模块、需求关联、方法、风险、前置与预期。保留原计划中已声明的需求集合，不允许移除某需求的最后一个测试点而不补齐。计划草稿暂不参与批准。提交时生成带 `parent_id` 的新运行，复制并核对输入、沿用分析和引擎配置，保留父会话的 `rulesRead`（无记录则明确说明），通过 `reusedT1From` 与需求 SHA-256 标识 T1 原始来源。只复制分析快照，不继承审批。按本次测试点重建决策表、反向检查及覆盖矩阵，矩阵风险取关联点最高值，使用 Skill 复验、生成预览并重新请求独立设计评审（会调用原引擎）。评审失败回原运行继续修订；通过后才允许用新 SHA-256 批准生成。原运行、审批和人工修改保留，不把原用例自动合并到新版本。

**用例工作流**：在用例导图双击用例或步骤进入正式编辑，也可从清单打开同一详情。选择“新增用例”后关联已批准测试点，程序分配编号与需求引用。选择“保存草稿”可离开并继续编辑；选择“保存修改”“确认新增”或确认删除，先保存草稿再请求发布。发布失败仍可继续编辑、重试或放弃草稿，正式版本与上一组有效导出保持不变。每次运行各保留一个计划草稿和一个用例操作草稿。草稿保存在本机 SQLite 的 `drafts`，使用草稿 ID 防止多窗口误覆盖。

**覆盖与复核**：总览可定位缺口、补写或恢复本次升级后删除的用例（`deleted_cases` 保存删除时内容）。复核前需处理用例草稿；缺口须逐项随请求提交、明确勾选并填写原因，接受风险不增加覆盖率。复核时间、原因、风险项、设计和用例哈希与版本 ID 绑定存入 `human_reviews`。编辑、删除、新增、恢复产生新版本，旧复核不沿用。覆盖报告随新版本一并校验哈希。

兼容原有接口：正式用例修改通过 `PATCH /api/runs/{runId}/cases/{caseId}`，删除通过同路径 `DELETE`，均携带 `caseSha256` 进行乐观并发校验。后端在 `case-revisions/<revision>/` 中生成新的完整 canonical JSON、XML、XMind、浏览树及校验报告，再通过 SQLite 原子切换当前版本及哈希。旧版文件保留。API、清单、导图和正式导出读取同一当前版本；测试计划保持原批准版本。人工删除允许产生覆盖缺口或空集合，使用显式的 `--allow-empty` / `--allow-gaps` 校验路径，AI 初次生成仍要求非空、全覆盖和质量评审。人工修改后展示待人工复核状态及实际覆盖缺口，历史 AI 评审结论不代表现有版本。

**自由批注模式**：进入“自由批注”单独维护个人脑图，退出回到正式数据。编辑器位于 `test-case-workbench/frontend/src/App.tsx` 的 `MindMapPanel` 中，支持：

- 双击、空格或 F2 编辑主题。
- Tab 添加子主题；Enter、Shift+Enter 添加同级主题。
- Ctrl/Command+Enter 添加父主题。
- Delete 删除分支；Ctrl/Command+Delete 仅删除当前主题。
- 拖拽、多选、复制粘贴、方向键导航、撤销和重做。
- 缩放、折叠、展开、排序、右键菜单和沉浸式全屏编辑。使用按钮或 Esc 退出全屏时恢复进入前的页面滚动位置；若为点击工具栏已将画布推到屏幕下方，则向下滚动露出画布，不重置导图缩放和拖动位置。
- 按运行、产物类型和源版本保存到浏览器 `localStorage`。
- 导出当前编辑状态为 `.xmind`。
- 三档评审视角（大纲 / 评审 / 完整）。

每次打开测试计划或测试用例导图，画布以 60% 显示，深绿色根标题定位在画布左侧、垂直居中，主分支向右展开。首次打开或切换导图时，若画布有部分在窗口之外，页面先滚动到窗口能容纳的画布范围，再按顶栏下方实际可见的画布区域计算纵向位置，因此 1280×800 等较矮的窗口无需手动滚动即可看到完整根标题。在高度不超过 900px 的窗口，已完成且导出就绪的导图页收起流程步骤和完成提示。初始定位只在加载完成时执行一次，轮询、保存、展开节点和普通重绘不会再次改变视角；全屏和详情弹窗打开时不滚动页面。可继续拖动画布或使用工具栏手动缩放、适应画布。重新打开时重置视野，但仍保留本机内容编辑。

工具栏的视角切换组提供三档，新加载的导图默认使用“评审”：

| 视角 | 测试计划导图 | 测试用例导图 |
|-|-|-|
| 大纲 | 显示范围与首层模块，收起模块内容 | 展开到模块和测试点分组，用例收起 |
| 评审 | 展开模块，显示测试点标题，收起点内详情 | 前置条件、测试数据和操作步骤展开，“追溯与风险”收起 |
| 完整 | 全部展开 | 全部展开 |

切换视角会按当前导图（含本机编辑）重设各节点的展开状态，不会改动文字或层级。切换视角或点击“适应画布”都会恢复到 60%，并在可见区域重新定位根标题；大图允许拖动查看，不再强制缩小到全图可见。

正式视图从服务端已校验数据生成，详情与预览按版本读取。缩放、展开、选中不修改正式数据；批注模式中的增删、自由文字、拖拽和快捷键只修改本机批注，可选择“下载批注 XMind”。顶部下载始终使用当前正式版本。恢复原始导图只清理当前版本的个人批注。

新版缓存键增加 `:v2`，记录生成树的内容签名与实际编辑标志。源 JSON 未变但导图布局升级时，纯浏览缓存失效，真实编辑稿仍可打开。旧版缓存缺少编辑标志，无法可靠区分浏览与编辑，所以先显示新版正式导图，旧树若有差异则保留在“恢复旧版缓存”入口供用户确认恢复。“恢复原始导图”经确认后清除两代缓存。

### 2.3 后端平台层

目录：`test-case-workbench/backend/`

- `app/main.py`：数据库、API、任务调度、引擎分派、设置、审批和下载。
- `app/model_api.py`：OpenAI 兼容客户端及不依赖 Codex 的生成流程。
- `app/revisions.py`：计划字段与序列化、用例命令和追溯绑定。
- `app/gates.py`：输入、设计、评审、批准版本、用例、覆盖率和 XML 门禁。

Codex 可执行文件在每次使用时重新解析：优先取 `CODEX_BIN`，其次查找 `PATH`，再依次检查 Homebrew（`/opt/homebrew/bin`、`/usr/local/bin`）、Codex/ChatGPT 应用内置程序（含嵌套的 CodexCLI.app）、用户目录下的 `~/.npm-global/bin`、`~/.local/bin` 以及 Windows 的 `%APPDATA%\npm`。从 Finder 启动的桌面进程只继承精简 `PATH`，该顺序让它在安装 Codex 后无需重启系统即可找到程序。创建 `codex` 引擎运行时若找不到 Codex，接口返回 409，并且不会留下草稿运行。

运行详情只统计通过校验的产物：`output/test-cases.json` 未通过校验时用例数为 0，测试设计未通过校验时测试点为 0，需求义务只统计已校验需求分析中出现的 `REQ-` 标识。失败后默认打开总览。运行记录优先摘录未修复的 critical/high 发现，否则摘录 medium/low，每份评审最多三项，显示编号、等级、目标、问题（优先 `message`）与修复建议。评审和校验门禁不因摘要策略改变。Codex 非零退出时从本次 JSONL 最后 64 KiB 逆向读取结构化错误，找不到时保留退出码。

SQLite 保存项目、运行、事件和不含密钥的模型设置；每次运行使用独立目录。运行目录、引擎配置快照和内部产物哈希不会由运行 API 暴露。服务端记录正式产物 SHA-256，校验后的文件若被修改，就不再作为可信产物提供。

平台仅面向本机单用户、单进程运行。受信主机限定为本机地址，非本机网页 Origin 的写操作会被拒绝；当前没有公网身份认证。

### 2.4 生成引擎

#### Codex 引擎

目录：`outputs/generate-test-cases/`

Codex 引擎通过 `codex exec` 显式使用该 Skill：`SKILL.md` 定义流程和审批点，`references/` 保存规则，`assets/` 保存模板、Schema、XSD 和示例，`scripts/` 提供确定性工具，`subagents/` 保存评审规则。Skill 规定 AI 不得从需求直接跳到用例，也不得手写 XML 或 XMind。

#### Qoder CLI 引擎（0.2.11）

使用本机 Qoder 账号，固定使用 Auto 路由，不保证每次调用同一底层模型。先按[官方安装说明](https://docs.qoder.com/cli/installation)安装 CLI，执行 `qodercli login`。工作台优先识别 `QODER_BIN`，其次是工作台专用的 `~/.local/share/test-case-workbench/qoder/node_modules/.bin/qodercli`、PATH 及常用安装目录。专用安装请使用该绝对路径加 `login`。npm 安装的 CLI 需要可用的 Node.js，不能只安装桌面端 Qoder。

在“模型设置”选择“Qoder CLI · Auto”，检查登录并设为默认。偏好保存在当前工作台数据目录的 SQLite 表 `engine_settings`，不覆盖原 API 配置。网页、CLI、MCP 新建运行时可分别指定引擎（CLI：`--engine qoder`；MCP：`engine: "qoder"`），省略时使用已保存的默认值。未设置偏好则沿用原行为。旧运行、修订和审批保持原引擎。新增 `PUT /api/settings/engine` 和 `GET /api/settings/qoder/status`；健康检查的 `qoderInstalled` 仅表示找到程序，不代表已登录。

`backend/app/qoder.py` 使用官方[脚本模式](https://docs.qoder.com/cli/run-in-scripts)，在临时目录以标准输入传递规则与需求，不提供内建工具或 MCP 服务，不持久化 CLI 会话。仅登录状态由工作台检查，账号由 CLI 管理。需求和评审材料会发往 Qoder，消耗对应账号额度。复用下述结构化流程的四次独立调用、审批、校验与导出；不经兼容 API，不自动切换到其他引擎。Qoder 的响应约束要求排除项也按原子需求编号追溯；不修改 Skill 规则与用例 Schema。每次生成请求超时 600 秒，失败时按事件提示处理，阶段二重试仅适用于 Codex。

#### 平台模型 API 引擎

`backend/app/model_api.py` 实现相同的两阶段合同，不需要 Codex：

1. 通过 `/chat/completions` 请求模型生成结构化需求分析和测试设计。
2. 平台确定性渲染约定 Markdown，并执行设计校验。
3. 以单独一次模型调用执行逻辑评审，然后等待人工批准。
4. 批准后请求模型生成 canonical JSON。
5. 执行 Schema、引用、覆盖率、质量评审和 XML 一致性门禁。

平台对模型返回的标识做统一归一化：需求引用和测试点标识不区分大小写、`-`/`_`/空格及前导零（`tp1`、`TP-01`、`POINT-1` 都映射到 `TP-001`），测试点标识只接受纯数字编号，`TP-LOGIN-01` 这类含字母的编号会按顺序重新编号，需求标识仍允许 `REQ-LOGIN-01` 这类形式，需求分析、测试设计、排除项和覆盖率矩阵使用同一套标识；排除项没有关联时标为“无具体引用”，未知的需求引用将报错，测试点没有任何可识别的需求引用时直接报错，不会生成追溯缺失的设计。

模型响应始终视为不可信输入；校验失败时运行安全失败。当前评审是同一已配置模型的独立调用，不等同于跨模型评审，也没有自动修复循环。当前只兼容 OpenAI Chat Completions 协议；其他原生协议需要兼容代理或新增适配器。

### 2.5 确定性工具层

| 脚本 | 作用 |
|---|---|
| `init_session.py` | 创建或恢复运行目录与状态 |
| `validate_inputs.py` | 建立和核对输入清单、输入哈希 |
| `update_session.py` | 原子更新阶段、任务、产物和批准记录 |
| `validate_design.py` | 校验设计结构和追溯关系 |
| `merge_case_batches.py` | 合并分批用例并拒绝冲突、重复 ID |
| `validate_cases.py` | 按 Schema、设计版本和引用关系校验 JSON |
| `build_coverage_report.py` | 检查需求、测试点和用例覆盖 |
| `compare_case_versions.py` | 审计增量更新的用例 ID 血缘 |
| `convert_cases_to_xml.py` | canonical JSON 转换为内部 XML v1 |
| `validate_cases_xml.py` | 安全解析、XSD 和 JSON/XML 语义校验 |
| `export_to_xmind.py` | 从设计或 JSON 生成 XMind 和页面预览树；`cases` 可用 `--design` 提供测试点标题 |

### 2.6 CLI 与 MCP 适配层

- `test-case-workbench/scripts/workbench_cli.py` 是零第三方运行依赖的 HTTP CLI。
- `test-case-workbench/mcp/` 使用官方 TypeScript MCP SDK，提供本地 stdio Server。
- `test-case-workbench/scripts/workbench_mcp.py` 是桌面发行包使用的无第三方依赖 stdio 桥，避开 Windows GUI 进程的 stdio 限制。
- 源码模式下 CLI 和 TypeScript MCP 要求 FastAPI 平台正在运行，不直接访问 SQLite 或运行目录。打包后的控制台工具会在需要时自动启动内置平台。
- MCP 的批准工具要求准确设计 SHA-256 和 `explicitUserApproval: true`，避免 Agent 隐式越过人工确认点。
- CLI `run wait` 的退出码：运行完成或等待用户确认时为 0，运行失败时为 1，超时仍在运行时为 2。`settings set` 先读取已保存的模型设置，再只把给出的字段（`--base-url`、`--model`、`--temperature`、`--max-tokens`、`--timeout-seconds`）合并后提交，未给出的字段保持原值；模型尚未配置 Base URL 和模型名时必须同时给出这两项。API Key 通过 `--api-key-env 指定环境变量名` 写入而不会出现在命令行中，`--clear-api-key` 清除已存密钥，`--no-api-key-required` 和 `--api-key-required` 互相排斥，用于关闭或重新开启 API Key 要求；没有任何字段时直接报错退出。
- 桌面 stdio 桥把无法解析的 JSON 请求回应为 `-32700` 解析错误，`arguments` 或 `params` 不是 JSON 对象时返回工具错误或按空参数处理，请求处理中的未预期异常不会终止 stdio 循环。

当前 MCP 仅提供 stdio，适合 Codex、Claude Code、Cursor 等本地 MCP Host；尚未提供远程 Streamable HTTP MCP 服务。
MCP 工具的 `structuredContent` 始终遵守对象约束；平台 API 返回数组时会包装为 `{ "items": [...] }`，`content` 中仍保留原始 JSON 文本。

### 2.7 桌面打包层

目录：`test-case-workbench/desktop/`

桌面发行版使用 Electron Forge 构建：

- Electron 创建隔离的本地窗口，`contextIsolation`、sandbox 开启，`nodeIntegration` 关闭。
- PyInstaller 把 FastAPI、Python 运行时、前端静态文件、Skill 规则、Schema、XSD、确定性脚本、CLI 和 MCP 打包为 `ai-test-case-workbench-tool` 控制台运行时。
- 桌面启动器在 `127.0.0.1:8765` 启动内置服务，再加载同一套网页界面。
- 应用菜单使用自定义“视图”菜单，只保留“强制重新加载界面”（Ctrl/Command+Shift+R）、开发者工具和全屏切换，不注册重新加载及缩放的默认快捷键，Ctrl/Command+R、Ctrl/Command+0、Ctrl/Command+加减号留给网页导图使用。
- 新建数据目录后提供只读登录示例 `outputs/demo-login/`，可离线体验清单、导图和导出。该示例用于展示，不是模型质量评测结果。
- 示例清单和导图依据文件字节校验 SHA-256。`.gitattributes` 固定演示文本和 Skill 示例使用 LF 换行，并将 XMind 标为二进制，避免 Windows 自动转换换行后出现来源或版本不匹配。
- 数据写入 Electron 的用户数据目录，不写入应用安装目录。
- PyInstaller 运行时包含 Python 框架的符号链接。Electron Forge 复制附加资源时会把相对链接改写为构建机上的绝对路径，因此打包钩子（`forge.config.cjs` 的 `postPackage`，实现在 `scripts/runtime-symlinks.cjs`）在每次打包后把这些链接改回包内相对链接，若有链接指向应用之外则直接让打包失败。macOS ZIP 以保留符号链接的方式生成。
- GUI 可执行程序只负责桌面窗口；软件包内置的控制台运行时提供 `cli`、`mcp` 和后端启动能力。该分离保证 Windows MCP stdio 可被 Agent 可靠捕获，也让 Linux CLI/MCP 不依赖图形会话。
- 控制台运行时、CLI 与 MCP 会显式使用 UTF-8 标准输入输出，避免 Windows 本地代码页破坏中文 JSON 或 MCP 消息。
- `.github/workflows/desktop-build.yml` 在 macOS、Windows 和 Linux 原生 runner 上构建；macOS/Windows 输出 ZIP，Linux 输出 `.deb`。Debian maker 将系统安装目录中的 `chrome-sandbox` 设置为 root 所有及 4755，使用沙箱正常启动，不添加 `--no-sandbox` 或关闭全局内核安全限制。

PyInstaller 使用目录模式而非单文件自解压模式，以降低桌面、CLI 和 MCP 的冷启动时间。构建产物位于 `desktop/out/`，不提交 Git。
发布冒烟测试直接启动控制台运行时，验证其自动启动内置后端、完成真实 MCP stdio 握手、发现 9 个工具、调用健康检查，并通过 MCP 创建和回读隔离的临时项目，同时断言列表使用合规的对象包装。测试不依赖显示器，并透传启动错误日志。单元测试另行覆盖创建草稿运行的参数路由和审批必须显式确认的安全约束。

## 3. 两阶段生成流程

无论从哪个入口发起、选择哪个引擎，流程合同相同。

### 3.1 分析与测试计划

```text
需求输入 → 输入清单与哈希 → 需求理解 → 技术影响分析
→ 测试点设计 → 设计结构校验 → 单独的设计评审调用
→ test-design.md → test-plan.mindmap.json + test-plan.xmind
→ 等待用户批准准确的设计 SHA-256
```

有关键业务条件缺失时，Codex 流程可以进入 `awaiting-input`。平台模型 API 流程当前在结构或评审未通过时直接失败，由用户补充需求后新建运行。

### 3.2 用例与导出

```text
已批准 test-design.md → 生成 output/test-cases.json
→ Schema、设计版本和引用校验 → 覆盖率检查
→ 单独的用例质量评审调用 → JSON 转 XML 并校验
→ JSON 转 test-cases.mindmap.json + test-cases.xmind
→ 服务端复验并记录产物哈希
```

任何硬门禁失败，运行都不能标记为完成。

**阶段二重试**：仅限已批准设计且在 `generation` 失败的 Codex 运行。排除额度或连接问题后，在总览点击“重试阶段二”。服务端复核输入、设计哈希、批准记录和设计评审，并原子领取任务，拒绝重复启动。继续在原运行目录以 resume 模式执行 Task 4，保留之前的日志和已有候选文件供引擎检查；引擎可能重新生成，仍需通过全部终审和导出校验，不能把中断时的 JSON 直接当成正式结果。分析失败、修订评审失败或平台模型 API 运行不提供此入口。

## 4. 数据模型与格式关系

### 4.1 Canonical JSON

正式用例受 `test-cases.schema.json` 约束：

```json
{
  "schemaVersion": "1.0",
  "requirement": { "id": "REQ-BUNDLE-ID", "title": "需求标题" },
  "generation": {
    "runId": "run-id",
    "designVersion": "已批准设计的 SHA-256"
  },
  "testCases": []
}
```

每条用例至少包含稳定 ID、测试点引用、需求引用、标题、模块、优先级、风险、前置条件、步骤、测试数据和标签。JSON 是所有格式适配器的输入。

### 4.2 XML

当前 XML 是内部 `test-cases-xml-v1`，由 canonical JSON 确定性生成。它必须通过 XSD，并与 JSON 的数量、字段、步骤顺序和测试数据语义一致。解析器拒绝 DOCTYPE、ENTITY 等不安全输入。TestRail、Xray、Zephyr 等格式应以独立适配器扩展。

### 4.3 XMind 与网页导图

```text
测试计划：test-design.md  → test-plan.xmind + test-plan.mindmap.json
测试用例：test-cases.json（附带 test-design.md 中的测试点标题）→ test-cases.xmind + test-cases.mindmap.json
```

`.xmind` 用于下载和外部编辑，`*.mindmap.json` 用于网页编辑器；两者来自同一导出工具。

两类导图的模块层级都由 `modulePath` 的前缀树压缩而来：模块自身没有直接内容且只有一个子模块时合并为一个 `A / B / C` 节点，有直接内容或多个子模块时保留分叉。测试用例导图中，同一模块内一个测试点只对应一条用例时，用例直接挂在模块下；对应多条用例时才生成测试点分组，分组标题取自设计文件中的测试点标题。用例内部依次为前置条件、“测试数据”分组、直接挂在用例下的 `步骤 N：操作`（其下为 `预期：…`）和默认折叠的“追溯与风险”；`sourceRefs` 文件路径不进入导图。在 `.xmind` 中默认折叠的分支写为 `"branch": "folded"`。

完整层级和命令见 `outputs/generate-test-cases/references/xmind-mapping.md`。`output/test-cases.json` 的 Schema 和 XML 导出逻辑不随导图层级变化。

## 5. 目录结构

```text
.
├── .github/                              # CI、PR 模板和文档同步检查
├── docs/architecture-and-usage.md        # 本文档
├── outputs/
│   ├── generate-test-cases/              # Skill、规则、Schema、XSD、工具
│   └── demo-login/
├── test-case-workbench/
│   ├── backend/                          # FastAPI、SQLite、模型流程和门禁
│   │   └── runtime_entry.py              # 源码与冻结后端的统一入口
│   ├── desktop/                          # Electron Forge 桌面发行版
│   ├── frontend/                         # React/Vite 可视化平台
│   ├── mcp/                              # stdio MCP Server
│   └── scripts/
│       ├── setup.sh                      # 安装并构建
│       ├── dev.sh                        # 启动本地服务
│       └── workbench_cli.py              # 平台 CLI
├── tests/                                # 后端、导出器和 Skill 回归测试
├── AGENTS.md                             # 仓库修改规则
└── README.md
```

虚拟环境、`node_modules`、静态构建、数据库、密钥和运行产物不提交 Git。

## 6. 安装与启动

从源码运行要求 Python 3.9+、Node.js 22.12+、npm，以及下列至少一个生成引擎：已登录的 Qoder CLI、Codex CLI，或 OpenAI Chat Completions 兼容的模型服务。平台先在 `PATH` 和常见安装位置查找 `codex`（见 2.3），找不到时可设置 `CODEX_BIN` 指向可执行文件。桌面发行版已经内置 Python 与 Node 运行时；使用模型 API 时无需安装 Codex。

```bash
git clone https://github.com/yydalaoj/test-case-workbench-community.git
cd test-case-workbench-community/test-case-workbench
./scripts/setup.sh
./scripts/dev.sh
```

访问 <http://127.0.0.1:8765>。初始化脚本创建 Python 虚拟环境，安装后端、前端与 MCP 依赖，并构建网页到 FastAPI 静态目录。开发服务器不是公网生产部署配置。

### 6.1 构建桌面发行版

macOS/Linux 本地构建：

```bash
cd test-case-workbench
./scripts/setup-desktop.sh
cd desktop
npm run make
```

构建过程先编译前端，再用 PyInstaller 构建内置后端，最后由 Electron Forge 生成当前操作系统和 CPU 架构对应的发行包。macOS/Windows ZIP 输出到 `test-case-workbench/desktop/out/make/zip/`，Linux `.deb` 输出到 `test-case-workbench/desktop/out/make/deb/`（构建机需有 dpkg/fakeroot）。Windows 可按相同步骤使用 Python、npm 安装依赖，也可直接运行 GitHub Actions 的 `Desktop packages` 工作流。

桌面包必须在目标操作系统上原生构建，不能用一个 macOS 构建同时产出 Windows/Linux 可执行文件。当前自动构建产物尚未使用商业代码签名证书。

## 7. 使用入口

### 7.1 网页 + Codex

1. 确认左侧显示 Codex 和 Skill 可用。
2. 在左上角选择项目（或点击“新建项目”创建），新建运行并选择“Codex CLI”，输入名称，粘贴需求或导入本地 UTF-8 `.md` / `.txt`。浏览器将文件读入可编辑文本框，名称留空时取文件名，替换已有需求前需确认。提交时仍只发送文本（10 至 200000 字符），不上传原文件或路径。
3. 开始分析并审查需求分析、测试计划导图。
4. 确认准确设计版本后批准生成。
5. 查看或编辑测试用例导图，并从顶栏或“总览”页下载 XMind 或 XML。导图默认使用正式数据；“自由批注”仅影响批注导出。

### 7.2 网页 + 模型 API

1. 点击“模型设置”，找到“模型 API 设置”。
2. 填写 Base URL、模型名及可选 API Key，测试连接后保存。
3. 新建运行并选择“平台模型 API”。
4. 后续审查、批准和下载流程与 Codex 引擎相同。

API Key 不会由读取接口回传。默认保存在 `data/model-api-key`，权限为 `0600`；环境变量 `WORKBENCH_MODEL_API_KEY` 优先级更高，可避免把密钥写入数据目录。每次 `model-api` 运行快照不含密钥的配置；密钥仍使用运行时当前值。

### 7.3 CLI

平台启动后，在仓库根目录执行：

```bash
python3 test-case-workbench/scripts/workbench_cli.py health
python3 test-case-workbench/scripts/workbench_cli.py project list
python3 test-case-workbench/scripts/workbench_cli.py run create \
  --project PROJECT_ID --title "登录功能" \
  --requirement-file requirement.md --engine model-api --start
python3 test-case-workbench/scripts/workbench_cli.py run status RUN_ID
```

审查设计后明确批准：

```bash
python3 test-case-workbench/scripts/workbench_cli.py run approve RUN_ID \
  --design-sha 64位SHA256 \
  --decision "已审查范围、风险和测试点，同意生成"
```

可通过 `TEST_CASE_WORKBENCH_URL` 或全局 `--url` 改变地址。`run artifact` 读取产物，`run download` 下载 XML/XMind，`run wait` 等待阶段结束，退出码为 0（完成或待确认）、1（失败）或 2（超时仍在运行）。

无界面配置模型 API，并把密钥写入数据目录：

```bash
python3 test-case-workbench/scripts/workbench_cli.py settings set \
  --base-url https://api.example.com/v1 --model model-name \
  --api-key-env WORKBENCH_MODEL_API_KEY
```

### 7.4 MCP

平台启动后，将下方 Server 配置加入支持 MCP 的 Agent 工具，并替换绝对路径：

```json
{
  "mcpServers": {
    "test-case-workbench": {
      "command": "npm",
      "args": ["start", "--prefix", "/absolute/path/test-case-workbench/test-case-workbench/mcp"],
      "env": { "TEST_CASE_WORKBENCH_URL": "http://127.0.0.1:8765" }
    }
  }
}
```

MCP 暴露 9 个工具：健康检查、项目查询/创建、运行查询/创建、启动分析、读取运行、读取产物，以及明确批准设计并生成。不同 Host 的配置文件位置不同，但 Server 命令相同。

### 7.5 桌面软件、内置 CLI 与 MCP

macOS/Windows 解压对应平台的 ZIP 后，运行 `AI Test Case Workbench`。Linux（Ubuntu 24.04 / Debian 系）优先安装 `.deb`，由安装程序配置 Electron 沙箱。桌面程序自动启动独立后台服务和窗口；关闭窗口或退出 CLI/MCP **不会停止后台服务或生成任务**。

macOS 安装后的内置 CLI 示例：

```bash
'/Applications/AI Test Case Workbench.app/Contents/Resources/runtime/ai-test-case-workbench-tool/ai-test-case-workbench-tool' cli health
```

macOS MCP Host 配置示例：

```json
{
  "mcpServers": {
    "test-case-workbench": {
      "command": "/Applications/AI Test Case Workbench.app/Contents/Resources/runtime/ai-test-case-workbench-tool/ai-test-case-workbench-tool",
      "args": ["mcp"]
    }
  }
}
```

Windows/Linux 的控制台工具位于应用目录的 `resources/runtime/ai-test-case-workbench-tool/`，Windows 文件名带 `.exe`。传入 `cli health` 调用 CLI，传入 `mcp` 作为 MCP Server。未运行时自动启动内置后端；只复用版本和规范化数据目录一致的实例。不匹配则报错，绝不默默连接其他目录。直接双击桌面主程序仍只打开图形界面。

控制台工具也支持 `start`、`stop`、`serve`：`start` 启动持久后台，`stop` 使用数据目录中的本地管理令牌请求优雅退出（生成中拒绝停止），`serve` 前台运行并可用 Ctrl+C 退出。桌面“工作台”菜单提供“停止后台服务并退出”。升级前先停止旧版服务。`TEST_CASE_WORKBENCH_URL` 可指定其他本机端口（只允许 HTTP loopback 地址），配合 `WORKBENCH_DATA_ROOT` 隔离测试数据；同一数据目录只允许一个内置服务。独立源码 HTTP 客户端仍可通过自身 `--url` 使用已有服务。

## 8. 运行产物

```text
<data-root>/runs/<runId>/
├── context/requirement.md
├── context/manifest.json
├── analysis/T1-requirement-analysis.md
├── analysis/T2-technical-analysis.md
├── design/test-design.md
├── batches/
├── output/
│   ├── test-cases.json
│   ├── test-cases.xml
│   ├── test-plan.xmind
│   ├── test-plan.mindmap.json
│   ├── test-cases.xmind
│   └── test-cases.mindmap.json
├── reports/
├── review/
├── logs/
└── .session_state.json
```

默认数据根目录为 `test-case-workbench/data/`，可通过 `WORKBENCH_DATA_ROOT` 改写。

## 9. API 概览

| 方法 | 路径 | 用途 |
|---|---|---|
| `GET` | `/api/health` | 检查平台、Codex、模型 API 和 Skill |
| `POST` | `/api/runtime/stop` | 仅内置后台：校验本地管理令牌、拒绝生成中停止、优雅退出 |
| `GET/PUT` | `/api/settings/model` | 读取掩码设置或保存模型设置 |
| `PUT` | `/api/settings/engine` | 保存新运行的默认引擎（qoder、codex、model-api） |
| `GET` | `/api/settings/qoder/status` | 检查本机 CLI 登录，不返回账号身份或凭据 |
| `POST` | `/api/settings/model/test` | 使用临时或已保存配置测试连接 |
| `GET/POST` | `/api/projects` | 查询或创建项目 |
| `GET/POST` | `/api/runs` | 查询全部或 `?projectId=` 指定项目的运行；创建指定引擎的运行，Codex 不可用时返回 409 |
| `GET` | `/api/runs/{id}` | 获取状态、产物和事件 |
| `POST` | `/api/runs/{id}/execute` | 启动分析和测试设计 |
| `PUT` | `/api/runs/{id}/draft` | 保存计划或用例草稿；覆盖需携带当前 draftId |
| `POST` | `/api/runs/{id}/draft/{draftId}/publish` | 校验后发布用例，或提交新计划运行评审 |
| `DELETE` | `/api/runs/{id}/draft/{draftId}` | 放弃指定草稿 |
| `POST` | `/api/runs/{id}/cases` | 携带 caseSha256、revision、action、target 及可选 changes 新增、修改、删除或恢复；新增目标为测试点 ID |
| `POST` | `/api/runs/{id}/review` | 绑定 caseSha256、revision，提交 acceptedGaps 和 reason |
| `POST` | `/api/runs/{id}/approve` | 批准特定设计 SHA-256 并生成用例 |
| `POST` | `/api/runs/{id}/retry-generation` | 运行详情 `canRetryGeneration` 为真时携带 `designSha256` 重试 Codex 阶段二，不重新批准 |
| `GET` | `/api/runs/{id}/artifacts/{name}` | 读取可信文本或 JSON 产物 |
| `GET` | `/api/runs/{id}/download/{format}` | 下载 XML 或 XMind；响应为 `Cache-Control: no-store`，可选查询参数 `v` 只用于区分内容版本，不影响服务端哈希校验 |

API 没有公网认证，不应直接暴露到公网。

## 10. 开发与验证

```bash
test-case-workbench/.venv/bin/python -m pip install -r test-case-workbench/backend/requirements-dev.txt
test-case-workbench/.venv/bin/python -m unittest discover -s tests -v
test-case-workbench/.venv/bin/python tests/run_skill_regression.py
npm test --prefix test-case-workbench/frontend
npm run build --prefix test-case-workbench/frontend
npm test --prefix test-case-workbench/mcp
npm test --prefix test-case-workbench/desktop
npm run make --prefix test-case-workbench/desktop
npm run test:packaged --prefix test-case-workbench/desktop
```

在仓库根目录构建前端后运行 `node tests/workbench_p0_browser.mjs`（需本机 Chrome、unzip、Node 可解析 playwright，可通过 NODE_PATH 指定）。它在临时数据目录用本地固定模型响应实测导图、编辑、下载、恢复和复核。可选 `WORKBENCH_UPLOAD_REPLAY` 指向包含 `reports/design-validation-attempt-2.json` 与 `output/test-cases.json` 的原上传验收目录，用其测试点与用例回放大图。测试不会修改原运行或调用真实模型。

测试覆盖状态机、双引擎分派、Codex 缺失时的 409、Codex 查找顺序、未校验产物不计数、失败原因写入事件、模型标识归一化、模型密钥边界、模型流程、审批并发、路径安全、JSON/XML 语义、XMind 容器、Skill 正负向门禁、前端交互与构建、MCP 的真实 stdio 握手、MCP stdio 桥对畸形请求的处理，以及 CLI 等待退出码和模型设置字段。运行时回归检查服务身份、数据目录排他锁、客户端退出不杀后台、停止旧版后台、Windows 密钥保存分支及停止接口鉴权。桌面单元测试检查窗口隔离配置、应用菜单不占用导图快捷键，以及运行时符号链接修复和越界链接检测。打包验收使用独立临时数据目录和随机本地端口，不能复用用户正在运行的实例。自动测试不会请求真实供应商模型；发布前仍应使用目标模型执行一组受控验收需求。

`desktop/scripts/smoke-packaged.mjs` 运行实际发行包：先扫描应用包内运行时的符号链接（不得指向应用之外），macOS 下把 ZIP 解压到临时目录，并在不依赖构建目录的前提下从解压副本启动后台、检查健康状态后停止，以确认发行包可搬移；随后验证全部内置 Skill 脚本加载、XML/XSD/JSON 一致性、两类 XMind 导出、MCP 握手、模型密钥保存及重启恢复、超过旧 5 秒退出窗口的模拟模型生成、人工批准后生成/下载、错误数据目录拒绝复用，以及真实 Electron 窗口渲染。Linux 在安装 `.deb` 后通过 Xvfb 运行窗口，不禁用沙箱；模拟模型仅用于程序链路验收，不代表真实模型质量评测。

窗口验收同时等待页面加载和 `ready-to-show`，再检查 React 根节点内容、窗口可见性、Node 隔离和沙箱配置；Linux CI 使用独立 D-Bus 会话，避免把无桌面 runner 的会话配置误当作应用问题。

社区版在 Windows 也从 ZIP 解压副本启动后台；三端均验证登录示例的原文行号、测试点与正式用例对应关系，下载两张 XMind 及 XML，并在模拟生成后断言删除唯一用例会产生缺口、恢复后关联重建。验收使用固定模型响应，不代表真实模型的质量评价。

### P1-06 独立评测（不接入生产工作流）

仓库根目录的 [evaluation](../evaluation/README.md) 是独立实验工具。使用五份合成需求；只引用原始正文。A 组直接生成，B 组通过隔离数据目录中的 FastAPI TestClient 调用原 Codex 分析、审批和生成接口。实验为可批准计划自动提交原哈希，不是人工验收；绝不在日常工作台上使用该策略。两组指定相同模型和 High，忽略个人配置，不改变 Qoder 默认引擎、正式 Skill、产品接口、历史运行或正式用例格式。

使用后端虚拟环境运行 `python evaluation/baseline.py --help` 查看预算和裁判指纹参数，默认 0 次。仅显式授权后增加累计上限，最多 30 次；生成需要联网和有效账号。离线执行 `python evaluation/report.py <独立实验目录>` 校验输入与产物指纹、汇总逐次指标；`--pack` 与 `--merge` 仅用于离线双评。裁判、评审包、密钥和运行日志一律放在仓库外，不随安装包发布。追溯口径不是独立风险召回，生成成功也不等于实测通过。回归随 `python -m unittest discover -s tests` 执行，不消耗模型额度。

### 优先级 3 第一阶段：只读需求清单

进入运行的「需求分析」查看独立需求清单。前端 `RequirementPanel.tsx` 按需读取 `GET /api/runs/{run_id}/requirements`。后端 `app/inventory.py` 只解析 T1 原子需求段的唯一 REQ 标题，不用设计、风险表、用例或正文里出现的编号补分母。展示的是已登记条目（含待确认项），不是原文完整性证明。只认可当前运行已校验的计划和同版本正式用例；演示使用内置样例。草稿不参与，删除、恢复后的统计随正式版本更新。原有总览、覆盖脚本和审批仍沿用原口径。

可按缺口、原文定位和判据筛选，查看测试点、正式用例、澄清和 T1 原文。显式 SRC-001 行号在输入清单校验通过后才定位；无行号只供人工对照。判据检查限于 T1 状态、缺失/默认判据和显式问题，不推断业务含义。无法解析时保留原文，缺计划或用例时不计算相应缺口。该视图不写文件或数据库、不改变 Skill、审批、导出、历史运行或用例 Schema。

「需求原文」可勾选“仅看未引用正文行”，按输入快照行号列出没有被 T1 原子需求显式引用的非空、非 Markdown 标题行。背景和没有行号的整篇引用也可能在此列出，并非自动识别的遗漏。运行上述浏览器回归还会检查 8/10、缺口筛选和原文对照，设置 `INVENTORY_SHOTS` 为已有目录可保存三种宽度的截图。

## 11. 当前限制

- 输入支持 Markdown/纯文本，尚未实现多文件上传和 Office/PDF 抽取。
- Codex 引擎仍通过 `codex exec`，尚未使用 app-server 流式调用与中断能力。
- 模型 API 仅支持 OpenAI Chat Completions 兼容协议；无流式输出、供应商专用适配器和自动修复循环。
- 模型 API 的独立评审调用仍使用同一个配置模型。
- MCP 仅为本地 stdio；平台 API 和 MCP 均无公网认证。
- 桌面 ZIP 当前未做 Apple notarization、商业代码签名或 Windows 签名，下载运行时可能出现 Gatekeeper/SmartScreen 警告；正式公开发布前应配置签名密钥。
- 桌面版目前使用 Electron 默认应用图标，品牌图标、DMG/MSI/安装向导和自动更新尚未实现。
- Linux GUI 当前验收目标为 Ubuntu 24.04 x64 的 `.deb` 安装；其他发行版、非标准沙箱安全策略需单独验证。Linux 不再把解压即用的 ZIP 当作受支持桌面安装方式。
- 仅支持本地单用户、单进程，不支持多 worker 调度。
- XML 是内部格式，尚未提供 TestRail、Xray、Zephyr 适配器。
- 自由批注只保存在单个浏览器，不参与正式 JSON/XML 门禁；“恢复原始导图”只丢弃本机编辑稿，服务端产物不会被修改。
- 内置的账户登录演示运行只用于查看操作和导出效果，未经独立质量评审。
- AI 业务判断仍可能出错，高风险需求必须人工审查。

## 12. 文档同步规则

`docs/architecture-and-usage.md` 是架构与使用方式的维护基线。页面、API、数据库、状态机、引擎、Skill、格式、门禁、安装、配置、CLI、MCP 或重要目录变化时，必须同步更新本文档。

根目录 `AGENTS.md`、Pull request 模板和 GitHub Actions 文档同步检查共同降低遗漏风险。文档只描述已经实现的行为；未落地内容必须明确标记为规划。
