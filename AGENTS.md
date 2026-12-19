# Repository instructions

- Every repository change must update `docs/architecture-and-usage.md` in the same patch so that architecture, data flow, usage, limitations, commands, and directory descriptions remain accurate.
- Treat `output/test-cases.json` as the canonical test-case source. XML, test-case XMind, and the test-case preview tree are derived artifacts. The test-plan preview tree and XMind are derived from the validated test design.
- Do not describe browser mind-map edits as updates to canonical JSON or XML unless a validated server-side write-back flow has actually been implemented.
- Run the relevant backend, Skill, frontend, and build checks before reporting a change complete.
