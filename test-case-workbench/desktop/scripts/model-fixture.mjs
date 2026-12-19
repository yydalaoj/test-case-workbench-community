// Deterministic local model responses; never contact a paid model in package tests.
export const analysis = {
  requirementId: 'LOGIN-001', title: '登录需求',
  goals: ['验证有效账号登录'], inScope: ['有效账号登录'], outOfScope: [],
  atomicRequirements: [{ id: 'REQ-001', title: '有效登录', statement: '有效账号可以登录',
    acceptanceCriteria: '提交有效凭据后进入首页', rolesAndStates: '用户；未登录到已登录', risk: 'high' }],
  dependencies: [], clarifications: [], risks: [],
  scopeSummary: { inScope: '有效登录', outOfScope: '未定义行为', mainRisks: '主路径失败' },
  testPoints: [{ id: 'TP-001', title: '有效账号登录成功', requirementRefs: ['REQ-001'],
    modulePath: ['账户', '登录'], testTypes: ['functional'], methods: ['scenario'],
    layer: 'integration', risk: 'high', preconditions: ['账号有效'], oracle: '登录成功并进入首页', exclusions: [] }],
  exclusions: [], openIssues: [],
}
export const review = {
  verdict: 'pass', gateResults: [{ gate: 'coverage', result: 'pass', evidence: ['REQ-001 -> TP-001'] }],
  findings: [], residualRisks: [],
}
export const cases = {
  schemaVersion: '1.0', requirement: { id: 'LOGIN-001', title: '登录需求' },
  generation: { runId: 'will-be-replaced', designVersion: '0'.repeat(64) },
  testCases: [{ id: 'TC-001', testPointId: 'TP-001', title: '有效账号登录成功',
    requirementRefs: ['REQ-001'], modulePath: ['账户', '登录'], priority: 'P0', risk: ['high'],
    preconditions: ['账号有效'], steps: [{ action: '提交有效账号和密码', expected: '登录成功并进入首页' }],
    testData: { account: 'valid-user' }, tags: ['functional'] }],
}
export const caseReview = { ...review, scores: Object.fromEntries(
  ['coverage', 'fidelity', 'executability', 'observability', 'boundaryQuality', 'density', 'maintainability'].map(key => [key, 4]),
) }
