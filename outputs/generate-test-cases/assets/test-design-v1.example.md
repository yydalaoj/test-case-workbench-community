# Test design example

- runId: `run-20260813-demo`
- requirementId: `DEMO-001`
- status: `ready_for_approval`

## Scope summary

- In scope: 账户登录与安全锁定
- Out of scope: 第三方登录
- Main risks: 账户越权与暴力破解

## Test points

### TP-001 有效凭据登录成功

- requirementRefs: REQ-001
- modulePath: 账户 / 登录
- testTypes: functional
- methods: equivalence-partitioning
- layer: e2e
- risk: high
- preconditions: 账号已注册且状态正常；用户位于登录页
- oracle: 登录成功且进入账户首页
- exclusions:

### TP-002 连续输错密码后临时锁定

- requirementRefs: REQ-002
- modulePath: 账户 / 登录 / 安全控制
- testTypes: functional, security
- methods: state-transition, boundary-value
- layer: e2e
- risk: critical
- preconditions: 账号已注册且未锁定；失败计数已清零
- oracle: 达到阈值时账号被临时锁定，锁定期内拒绝登录

## Exclusions

| Item | Reason | Requirement refs |
|-|-|-|
| 第三方 OAuth | 不在本次需求中 | REQ-001 |

## Coverage matrix

| Requirement | Test points | Risk | Notes |
|-|-|-|-|
| REQ-001 | TP-001 | high | 主路径 |
| REQ-002 | TP-002 | critical | 安全状态转换 |

## Open issues

- none
