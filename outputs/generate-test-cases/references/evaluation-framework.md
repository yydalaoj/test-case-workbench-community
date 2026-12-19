# Generation evaluation framework

Read this file only in `eval` mode or when comparing a model, rule set, or Skill version.

## Isolate the object under evaluation

- To compare models, fix the Skill, knowledge, tools, parameters and dataset.
- To compare Skills, fix the model, parameters, knowledge and tools.
- To evaluate one stage, supply an independently approved upstream artifact.
- To evaluate the product, retain stage logs so failures remain attributable.

## Build the dataset

Use a complete requirement package as one sample. Label task type, difficulty, risk, input completeness, technical-plan presence and dataset split. Maintain a fixed regression set, a flowing set of recent failures, a separate high-risk challenge set, and a hidden holdout.

Keep evaluator-only fields separate from generator-visible input. The generator must not read required targets, forbidden claims, reference cases or judge rubrics.

## Score gates before quality

Fail a run when any hard gate fails: invalid structure, broken traceability, unresolved critical ambiguity, critical high-risk error, unsupported promise, prohibited scope expansion or unauthorized external action.

Only after gates pass, score coverage, fidelity, executability, observability, boundary quality, density and maintainability from 0 to 4.

## Repeat and report

Run the same configuration at least three times. Disable response caching for repeated stochastic draws; if cache state cannot be verified, label independence as unknown. Report gate pass rate, per-metric pass rate, mean, spread, worst run, target-set stability, recurring error types, latency and cost when available. Do not report only one total score.

Keep ordinary regression samples and adversarial/high-risk challenge samples separate. For the challenge set, define a per-sample pass-rate threshold and fail the configuration when any required sample falls below it; never let a strong overall mean hide a rare critical failure.

Send every high-risk sample, judge disagreement and threshold-near result to human review. Feed a production failure into a flowing set only after redaction and human adjudication.
