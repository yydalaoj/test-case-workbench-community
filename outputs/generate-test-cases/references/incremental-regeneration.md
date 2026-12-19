# 增量再生与用例血缘

仅在用户提供上一版已批准 canonical JSON、要求更新既有用例，或需要比较两个版本时读取。

## 原则

- 上一版 JSON 是基线，不得就地覆盖。新版本使用新的 `runId` 和输出目录。
- 场景语义没有变化时保留原 `TC-###`；新增场景分配从未使用过的新 ID；删除场景进入 retired 清单，不回收编号。
- 同一 ID 不得静默迁移到另一个测试点。若设计合并或拆分测试点，需要在评审中显式确认 ID 迁移。
- 只有标题、标签、优先级或来源说明改变，不等于新场景；执行条件、步骤、数据或预期改变时视为内容修订。
- 不用相似度阈值自动改写 ID。模糊匹配只能产生候选建议，必须人工确认，避免把两个相近但不同的风险场景合并。

## 流程

1. 完成新需求的 T1–T3，并重新批准设计哈希。
2. 生成当前候选 JSON 时，把上一版用例作为只读血缘参考；禁止把它当作当前需求事实。
3. 对明确保留的同一场景复用 ID；新场景追加 ID；不在当前设计中的旧场景标记 retired。
4. 当前 JSON 通过常规校验后，运行版本比较：

```bash
python3 "$SKILL_ROOT/scripts/compare_case_versions.py" \
  "$BASELINE_JSON" "$RUN_DIR/output/test-cases.json" \
  --output "$RUN_DIR/reports/version-lineage.json"
```

5. `renumberedScenarios`、`suspiciousIdReuse` 或 `duplicateScenarioGroups` 非空时停止交付。修复后使用新的报告文件名重验。
6. 在交付摘要中列出 unchanged、modified、added、retired 数量；保留基线和当前文件的 SHA-256。

## 与内容重复门禁的关系

`validate_cases.py` 会对标题、模块、前置条件、步骤、测试数据做规范化指纹。若两个不同 ID 的可执行场景完全相同，视为硬错误；应合并其 `requirementRefs`、`risk`、`tags` 或 `sourceRefs`，而不是保留两份用例。

该门禁只处理确定性的完全重复。近似重复仍由独立质量评审判断，避免基于启发式阈值误删必要的边界或负向场景。
