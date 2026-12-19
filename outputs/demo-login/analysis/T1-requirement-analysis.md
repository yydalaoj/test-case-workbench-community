## Atomic requirements
### REQ-001 登录成功
- statement: 正常账号提交有效凭据后进入账户首页。
- sourceRefs: SRC-001 L3
- acceptanceCriteria: 登录成功后可见账户首页。
- status: confirmed

### REQ-002 临时锁定
- statement: 连续输错密码五次后锁定十五分钟。
- sourceRefs: SRC-001 L4
- acceptanceCriteria: 锁定期间正确密码也不能登录。
- status: confirmed
