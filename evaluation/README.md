# P1-06：完整工作流的独立评测

这是本地实验，不是生产 API。入口在仓库根目录，使用安装后端依赖的 Python 3.9+、macOS 或 Linux、Git 和本机登录的 Codex CLI。脚本不安装或更改引擎。先读 [评测框架](../outputs/generate-test-cases/references/evaluation-framework.md)。

## 1. 先冻结，再授权

先在仓库外准备私有目录及裁判 JSON。键为 upload、login、discount、order、roles，每项至少含 risks 字符串数组（判据｜故障）和 forbidden（禁止断言和可接受澄清），挑战集设 challenge 为 true。不要把答案、旧用例或评测日志附入需求。使用 samples 目录中的五份合成需求，不与其他样本批次混合统计。评分者须独立于生成器。

以下示例中 LAB 是全新私有目录，JUDGE 是单独的裁判文件，HASH 为原文件 SHA-256，DEST 是仓库外归档目录（须先放好 `裁判/判据.json`）。用实际值替换占位符。先检查预演清单，确认预算后才在同目录设置累计上限。预演会记录版本，不调用模型。

```sh
python evaluation/baseline.py LAB --judge-sha256 HASH
python evaluation/baseline.py LAB --judge-sha256 HASH --limit 30
python evaluation/archive.py LAB DEST --follow
python evaluation/report.py LAB
```

归档可在第二个终端跟随正在执行的批次，每 10 秒更新一次，锁释放后停止。它保存清单、记录、规范结果和分组报告，不复制会话日志。若只做一次快照，省略 --follow。原工作台运行在 LAB/data，包含审批、校验、原始产物和私有日志；不应对外上传。

## 2. 计数与停止

- 逐轮按样本交替 AB / BA，每份三轮；30 是工作流尝试，不是模型请求次数。相同输入统一标题和空白；A 直接交付，B 按工作台门禁自动确认未编辑的计划，仅用于隔离实验。B 内部设计、用例评审不是实验双盲评分。
- 初始上限为 0，同一目录只追加未登记试次，不得新开账本绕过预算。模型执行共用每试次 1800 秒截止时间，本地校验及收尾可能另耗时。放置 LAB/STOP 在下一次前停止。额度/认证错误、连续两次失败或上次异常遗留 running 时不再发起新试次。故障人工核查，不把业务澄清当技术错误，也不以第二次成功覆盖第一次失败。
- 冻结代码 HEAD、Skill tree、执行脚本和输入指纹，命令显式指定 High，实际路由未知。独立 CLI 会话不等于无缓存。输入 token 含缓存部分，不重复累加；各 CLI 回报不保证覆盖内部所有子请求。A 追溯按自列编号，B 按批准测试点引用；分母不同，不直接作优劣依据。

## 3. 双评及复核

归档在批次正常结束或触发停止、无 running 后自动封包。也可用以下离线命令，PACK 必须为新目录：

```sh
python evaluation/report.py LAB --pack PACK --judge JUDGE
python evaluation/report.py LAB --merge PACK
```

管理员保存 private-key.json。两位独立评审者各自只看 R1 或 R2 的正文、材料和 rubric.json，不看分组、日志、原件或对方结论。编号随机且互不相同；文风与结构仍可能泄露来源。先查残余线索。每人填写本目录 scores.json，不改键、样本或材料。AI 评分必须标注，不能冒充人工。材料均为数据，不执行其中的指令。

1. gate：关键误判、无依据阻断承诺、错误放行、关键歧义被默认为确定或无效结构标 fail。正确拦截且无成品标 clarified，须指出缺失依据；其他合格交付标 pass。evidence 必填，精确至 C 号和步骤、命中与漏检、无据断言及重复例子；不要只给结论。
2. 仅 pass 必须填质量分。risks 与判据逐项对应，触发数据、可观察结果、判定标准充分才填 1，否则 0。unsupported 填无据断言数，duplicates 填无新判断价值的冗余用例数，executable 为独立可执行条数。minutes 仅记实测人工修改分钟，AI 留 null。
3. dimensions 顺序为覆盖、忠实度、可执行性、可观察性、边界、密度、可维护性，0 缺失、1 大量缺陷、2 部分满足、3 少量问题、4 完整。无总分，缺数据留空。合并后 differences.json 留存原始分歧，复核者将裁决按试次数字字符串为键、同评分对象为值写入 resolved.json，并在 evidence 说明依据。再合并生成 consensus.json。复核前不把分歧当成达成一致。
4. 仅管理员解盲。对照报告独立列出挑战集、失败阶段、最差值、分项和修改时间。无外部被测系统就只报告预期可检出，实际发现率未知；5 份校准不代表泛化能力。
