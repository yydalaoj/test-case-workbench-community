# T1 Requirement analysis

- runId: `<run-id>`
- requirementId: `<requirement-id>`
- title: `<requirement-title>`
- status: `draft | clarification_required | passed`

## Sources

| sourceRef | Kind | Path or URL | Version or SHA-256 | Notes |
|-|-|-|-|-|
| SRC-001 | prd | `<path-or-url>` | `<version>` | `<notes>` |

## Goals

- `<business or user goal>`

## In scope

- `<testable scope item>`

## Out of scope

| Item | Reason | Source refs |
|-|-|-|
| `<excluded item>` | `<why excluded>` | `SRC-001` |

## Atomic requirements

### REQ-001 `<short title>`

- statement: `<single testable obligation>`
- acceptanceCriteria: `<observable pass condition>`
- rolesAndStates: `<affected roles and states>`
- risk: `critical | high | medium | low`
- sourceRefs: `SRC-001`
- status: `confirmed | awaiting_clarification`

## Dependencies and assumptions

| Type | Description | Source refs | Status |
|-|-|-|-|
| dependency | `<dependency>` | `SRC-001` | confirmed |

## Clarifications

### CL-001 `<question title>`

- question: `<one concrete question>`
- whyBlocking: `<what decision changes>`
- relatedRequirements: `REQ-001`
- sourceRefs: `SRC-001`
- critical: `true | false`
- status: `open | answered`
- answer: `<leave empty until the user answers>`

## Risks

| Risk | Severity | Related requirements | Mitigation or test implication |
|-|-|-|-|
| `<risk>` | high | `REQ-001` | `<implication>` |

## Conclusion

`passed` only when every critical clarification is answered and every atomic requirement has evidence.
