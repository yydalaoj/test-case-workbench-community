import { afterEach, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App, { chooseSavedMap, contentSignature, focusMapRoot, indexCaseTopics, revealDistance, shouldExpand, toEditorNode, withPreset, type EditorNode, type ViewPreset } from './App'

const runs=[
  {id:'a',title:'运行甲',project_id:'p',status:'awaiting_user',stage:'awaiting-design-approval',engine:'codex',updated_at:'2026-09-27T00:00:00Z'},
  {id:'b',title:'运行乙',project_id:'p',status:'awaiting_user',stage:'awaiting-design-approval',engine:'codex',updated_at:'2026-09-27T00:00:00Z'},
]
const detail=(index:number)=>({...runs[index],canApprove:true,designSha256:'a'.repeat(64),isDemo:false,events:[],
  artifacts:{has:{design:true,planTree:true,planXmind:true},counts:{cases:0,requirements:1,testPoints:1},state:{}}})
const map=(name:string)=>({data:{schemaVersion:'1.0',kind:'test-plan',title:name,root:{id:name,title:name,kind:'root',children:[]}}})
const response=(data:unknown)=>({ok:true,json:async()=>data}) as Response
function deferred(){let resolve!:(value:Response)=>void;const promise=new Promise<Response>(r=>{resolve=r});return {promise,resolve}}
type Handler=(url:string,options?:RequestInit)=>Promise<Response>
function mockFetch(overrides:Record<string,Handler>={}){
  const mock=vi.fn((url:string,options?:RequestInit)=>{
    const keyed=overrides[`${options?.method||'GET'} ${url}`]||overrides[url]
    if(keyed)return keyed(url,options)
    const routes:Record<string,unknown>={
      '/api/projects':[{id:'p',name:'测试项目'}],'/api/runs':runs,'/api/runs?projectId=p':runs,
      '/api/health':{codexAvailable:false,modelApiAvailable:true,modelApiModel:'test-model',skillAvailable:true},
      '/api/settings/model':{provider:'openai-compatible',baseUrl:'http://localhost:11434/v1',model:'test-model',requiresApiKey:false,temperature:.2,maxTokens:12000,timeoutSeconds:180,hasApiKey:false,configured:true},
      '/api/runs/a':detail(0),'/api/runs/b':detail(1),
      '/api/runs/a/download/plan-xmind':new Blob(),
      '/api/runs/a/artifacts/plan-map':map('甲导图'),'/api/runs/b/artifacts/plan-map':map('乙导图'),
      '/api/runs/a/approve':{ok:true},
    }
    return Promise.resolve(response(routes[url]||{}))
  })
  vi.stubGlobal('fetch',mock)
  return mock
}
afterEach(()=>{cleanup();vi.unstubAllGlobals()})

it('late detail response cannot replace the newly selected run',async()=>{
  const pending=deferred()
  mockFetch({'/api/runs/a':()=>pending.promise})
  render(<App/> )
  fireEvent.click(await screen.findByRole('button',{name:'运行乙 待确认'}))
  await screen.findByRole('heading',{name:'运行乙'})
  await act(async()=>pending.resolve(response(detail(0))))
  expect(screen.queryByRole('heading',{name:'运行甲'})).toBeNull()
  expect(screen.getByRole('heading',{name:'运行乙'})).toBeTruthy()
})

it('late map response cannot replace the current map',async()=>{
  const pending=deferred()
  const mock=mockFetch({'/api/runs/a/artifacts/plan-map':()=>pending.promise})
  render(<App/> )
  await waitFor(()=>expect(mock.mock.calls.some(([url])=>url==='/api/runs/a/artifacts/plan-map')).toBe(true))
  fireEvent.click(screen.getByRole('button',{name:'运行乙 待确认'}))
  await screen.findByLabelText('可编辑思维导图画布：乙导图')
  await act(async()=>pending.resolve(response(map('甲导图'))))
  expect(screen.queryByLabelText('可编辑思维导图画布：甲导图')).toBeNull()
  expect(screen.getByLabelText('可编辑思维导图画布：乙导图')).toBeTruthy()
})

it('approval sends the reviewed design hash and engine status comes from health',async()=>{
  const mock=mockFetch()
  render(<App/> )
  fireEvent.click(await screen.findByRole('button',{name:'批准并生成'}))
  await waitFor(()=>expect(mock.mock.calls.some(([url])=>url==='/api/runs/a/approve')).toBe(true))
  const call=mock.mock.calls.find(([url])=>url==='/api/runs/a/approve') as unknown as [string,RequestInit]
  expect(JSON.parse(String(call[1].body)).designSha256).toBe('a'.repeat(64))
  expect(screen.getByText('Codex CLI：未就绪')).toBeTruthy()
  expect(screen.getByText('模型 API：test-model 可用')).toBeTruthy()
})

it('a clarification state never offers approval even when a design file exists',async()=>{
  mockFetch({'/api/runs/a':async()=>response({...detail(0),canApprove:false,stage:'awaiting-input'})})
  render(<App/> )
  await screen.findByText('需求或测试计划待处理')
  expect(screen.queryByRole('button',{name:'批准并生成'})).toBeNull()
})

it('selects Qoder Auto for new runs without changing the historical Codex run',async()=>{
  const mock=mockFetch({
    '/api/health':async()=>response({codexAvailable:true,qoderInstalled:true,defaultEngine:'qoder',skillAvailable:true}),
    'POST /api/runs':async()=>response({...runs[0],engine:'qoder'})
  })
  render(<App/>)
  await screen.findByText(/Qoder CLI：已安装/)
  fireEvent.click(screen.getByRole('button',{name:'从侧栏新建运行'}))
  expect(screen.getByLabelText('生成引擎')).toHaveProperty('value','qoder')
  fireEvent.change(screen.getByLabelText('运行名称'),{target:{value:'Qoder'}})
  fireEvent.change(screen.getByLabelText('需求内容'),{target:{value:'有效的账号密码可以完成登录。'}})
  fireEvent.click(screen.getByRole('button',{name:'创建运行'}))
  await waitFor(()=>expect(mock).toHaveBeenCalledWith('/api/runs',expect.objectContaining({
    method:'POST',body:expect.stringContaining('"engine":"qoder"')
  })))
})

it('model settings can be opened and show the configured provider',async()=>{
  mockFetch()
  render(<App/> )
  fireEvent.click((await screen.findAllByRole('button',{name:'模型设置'}))[0])
  expect(await screen.findByRole('heading',{name:'模型 API 设置'})).toBeTruthy()
  expect((screen.getByDisplayValue('test-model') as HTMLInputElement).value).toBe('test-model')
})

const otherRuns=[
  {id:'c',title:'运行丙',project_id:'q',status:'completed',stage:'completed',engine:'model-api',updated_at:'2026-09-27T00:00:00Z'},
]
const completed={...otherRuns[0],canApprove:false,isDemo:false,events:[],artifacts:{has:{design:true,planTree:true,planXmind:true,casesTree:true,casesXmind:true,xml:true,technicalSkipped:true},counts:{cases:3,requirements:2,testPoints:2},state:{}}}

it('switching projects shows only that project and its own runs',async()=>{
  const mock=mockFetch({
    '/api/projects':async()=>response([{id:'p',name:'测试项目'},{id:'q',name:'支付项目'}]),
    '/api/runs':async()=>response([...runs,...otherRuns]),
    '/api/runs?projectId=p':async()=>response(runs),
    '/api/runs?projectId=q':async()=>response(otherRuns),
    '/api/runs/c':async()=>response(completed),
  })
  render(<App/> )
  fireEvent.change(await screen.findByRole('combobox',{name:'项目'}),{target:{value:'q'}})
  await screen.findByRole('heading',{name:'运行丙'})
  expect(screen.queryByRole('button',{name:'运行甲 待确认'})).toBeNull()
  expect(mock.mock.calls.some(([url])=>url==='/api/runs?projectId=q')).toBe(true)
  fireEvent.change(screen.getByRole('combobox',{name:'项目'}),{target:{value:'p'}})
  await screen.findByRole('button',{name:'运行甲 待确认'})
  expect(screen.queryByRole('button',{name:'运行丙 已完成'})).toBeNull()
})

it('a new project is created, selected and used by the next run',async()=>{
  const posted:string[]=[]
  const mock=mockFetch({
    '/api/projects':async()=>response([{id:'p',name:'测试项目'}]),
    'POST /api/projects':async(_url,options)=>{posted.push(String(options?.body));return response({id:'new',name:'结算项目'})},
    'GET /api/projects':async()=>response([{id:'p',name:'测试项目'},{id:'new',name:'结算项目'}]),
    '/api/runs?projectId=new':async()=>response([]),
    '/api/runs/created':async()=>response({...detail(0),id:'created',project_id:'new',title:'结算用例',
      status:'draft',stage:'input',engine:'model-api',canApprove:false,
      artifacts:{has:{},counts:{cases:0,requirements:0,testPoints:0},state:{}}}),
    'POST /api/runs':async(_url,options)=>{posted.push(String(options?.body));return response({id:'created',project_id:'new',title:'结算用例',status:'draft',stage:'input',engine:'model-api',updated_at:'2026-09-27T00:00:00Z'})},
  })
  render(<App/> )
  await screen.findByRole('button',{name:'运行甲 待确认'})
  fireEvent.click(screen.getByRole('button',{name:'新建项目'}))
  fireEvent.change(await screen.findByPlaceholderText('例如：支付与结算'),{target:{value:'结算项目'}})
  fireEvent.click(screen.getByRole('button',{name:'创建项目'}))
  await waitFor(()=>expect(screen.getByRole('combobox',{name:'项目'})).toHaveProperty('value','new'))
  fireEvent.click(screen.getByRole('button',{name:'新建运行'}))
  fireEvent.change(screen.getByPlaceholderText('例如：登录与权限变更'),{target:{value:'结算流程'}})
  fireEvent.change(screen.getByPlaceholderText('粘贴 PRD、验收标准、接口约束或补充说明…'),{target:{value:'这是一段用于测试的结算需求描述'}})
  fireEvent.click(screen.getByRole('button',{name:'创建运行'}))
  await waitFor(()=>expect(posted.length).toBe(2))
  expect(JSON.parse(posted[0])).toEqual({name:'结算项目'})
  expect(JSON.parse(posted[1]).projectId).toBe('new')
  await screen.findByRole('heading',{name:'结算用例'})
  expect(mock.mock.calls.some(([url])=>url==='/api/runs?projectId=new')).toBe(true)
})

it('the overview offers the verified downloads next to each artifact',async()=>{
  mockFetch({'/api/runs/a':async()=>response({...detail(0),status:'completed',stage:'completed',artifacts:completed.artifacts})})
  render(<App/> )
  fireEvent.click(await screen.findByRole('button',{name:'总览'}))
  const plan=await screen.findByRole('link',{name:'下载计划'})
  expect(plan.getAttribute('href')).toBe(`/api/runs/a/download/plan-xmind?v=${'a'.repeat(64)}`)
  expect(screen.getByRole('link',{name:'下载用例'}).getAttribute('href')).toBe('/api/runs/a/download/cases-xmind')
  expect(screen.getByRole('link',{name:'下载 XML'}).getAttribute('href')).toBe('/api/runs/a/download/xml')
})

it('every download link follows the content version of its own artifact',async()=>{
  let version='b'.repeat(64)
  const current=()=>({...detail(0),status:'completed',stage:'completed',caseSha256:version,
    artifacts:{...completed.artifacts,has:{...completed.artifacts.has,casesTree:false}}})
  mockFetch({'/api/runs/a':async()=>response(current())})
  render(<App/> )
  const expected=()=>[
    `/api/runs/a/download/plan-xmind?v=${'a'.repeat(64)}`,
    `/api/runs/a/download/cases-xmind?v=${version}`,
    `/api/runs/a/download/xml?v=${version}`,
  ]
  const links=()=>['测试计划 XMind','测试用例 XMind','XML'].map(name=>screen.getByRole('link',{name}).getAttribute('href'))
  await waitFor(()=>expect(links()).toEqual(expected()))
  version='c'.repeat(64)
  fireEvent.click(screen.getByRole('button',{name:'运行乙 待确认'}))
  fireEvent.click(screen.getByRole('button',{name:'运行甲 待确认'}))
  await waitFor(()=>expect(links()).toEqual(expected()))
  fireEvent.click(screen.getByRole('button',{name:'总览'}))
  await waitFor(()=>expect(screen.getByRole('link',{name:'下载用例'}).getAttribute('href')).toBe(`/api/runs/a/download/cases-xmind?v=${version}`))
  expect(screen.getByRole('link',{name:'下载计划'}).getAttribute('href')).toBe(`/api/runs/a/download/plan-xmind?v=${'a'.repeat(64)}`)
})

it('the map is scrolled just far enough to show as much of the canvas as the window holds',()=>{
  expect(revealDistance(700,590,801,78)).toBe(489)
  expect(revealDistance(300,590,801,78)).toBe(89)
  expect(revealDistance(300,2000,801,78)).toBe(182)
  expect(revealDistance(100,590,801,78)).toBe(0)
  expect(revealDistance(200,590,1440,78)).toBe(0)
})

it('creating a run in a different project switches its list and selection to that project',async()=>{
  const created={...runs[0],id:'new-q',project_id:'q',title:'新支付运行',status:'draft',stage:'initialized'}
  const pending=deferred()
  const mock=mockFetch({
    '/api/projects':async()=>response([{id:'p',name:'测试项目'},{id:'q',name:'支付项目'}]),
    'POST /api/runs':async()=>response(created),
    '/api/runs?projectId=q':()=>pending.promise,
    '/api/runs/new-q':async()=>response({...detail(0),...created,canApprove:false,artifacts:{...detail(0).artifacts,has:{}}}),
  })
  render(<App/>)
  await screen.findByRole('heading',{name:'运行甲'})
  fireEvent.click(screen.getByRole('button',{name:'新建运行'}))
  fireEvent.change(screen.getByLabelText('所属项目'),{target:{value:'q'}})
  fireEvent.change(screen.getByLabelText('运行名称'),{target:{value:created.title}})
  fireEvent.change(screen.getByLabelText('需求内容'),{target:{value:'这是一段需要验证的支付业务需求描述'}})
  fireEvent.click(screen.getByRole('button',{name:'创建运行'}))
  await waitFor(()=>expect(screen.getByRole('combobox',{name:'项目'})).toHaveProperty('value','q'))
  await screen.findByRole('heading',{name:created.title})
  expect(screen.queryByRole('button',{name:'运行甲 待确认'})).toBeNull()
  expect(mock.mock.calls.some(([url])=>url==='/api/runs?projectId=q')).toBe(true)
  await act(async()=>pending.resolve(response([...otherRuns,created])))
  expect((await screen.findByRole('button',{name:'新支付运行 草稿'})).classList.contains('active')).toBe(true)
})

it('a late list response from another project does not replace the current project list',async()=>{
  const pending=deferred()
  mockFetch({
    '/api/projects':async()=>response([{id:'p',name:'测试项目'},{id:'q',name:'支付项目'}]),
    '/api/runs?projectId=q':()=>pending.promise,
  })
  render(<App/>)
  await screen.findByRole('heading',{name:'运行甲'})
  const picker=screen.getByRole('combobox',{name:'项目'})
  fireEvent.change(picker,{target:{value:'q'}})
  fireEvent.change(picker,{target:{value:'p'}})
  await screen.findByRole('button',{name:'运行甲 待确认'})
  await act(async()=>pending.resolve(response(otherRuns)))
  expect(screen.queryByRole('button',{name:'运行丙 已完成'})).toBeNull()
})

it('only text and structure changes count as local edits',()=>{
  const original={data:{text:'登录',uid:'n1',kind:'test-point',meta:{},expand:false,isActive:false},children:[{data:{text:'子主题',uid:'n2'},children:[]}]}
  const same=JSON.parse(JSON.stringify(original))
  same.data.expand=true;same.data.isActive=true;same.data.fillColor='#fff';same.children[0].data.expand=true
  expect(contentSignature(same)).toBe(contentSignature(original))
  const renamed=JSON.parse(JSON.stringify(original))
  renamed.children[0].data.text='改名'
  expect(contentSignature(renamed)).not.toBe(contentSignature(original))
  const added=JSON.parse(JSON.stringify(original))
  added.children.push({data:{text:'新主题',uid:'n3'},children:[]})
  expect(contentSignature(added)).not.toBe(contentSignature(original))
})

const branch=(kind:string,children:EditorNode[]=[])=>({data:{text:kind,uid:kind,kind},children})
const caseTree=()=>{
  const testCase=branch('test-case',[branch('preconditions'),branch('data-group'),branch('step'),branch('trace')])
  return branch('root',[branch('module',[branch('test-point',[testCase])])])
}

it('an old layout-only cache cannot override a regenerated tree with the same source hash',()=>{
  const old=caseTree()
  const generated={...old,children:[branch('module',[branch('test-case')])]}
  const oldData={root:withPreset(old,'outline')}
  const cached={data:oldData,baseline:contentSignature(old),edited:false}
  expect(chooseSavedMap(generated,cached,null)).toEqual({data:undefined,recoverable:false})
  // Legacy records cannot prove whether they contain a user's edits. They remain recoverable.
  expect(chooseSavedMap(generated,null,{data:oldData})).toEqual({data:undefined,recoverable:true})
  expect(chooseSavedMap(old,null,{data:oldData}).recoverable).toBe(false)
  expect(chooseSavedMap(old,cached,null).data).toEqual(oldData)
})

it('an explicitly edited draft survives a newer generated layout',()=>{
  const old=caseTree()
  const draft={...old,data:{...old.data,text:'我的测试计划'}}
  const generated={...old,children:[branch('module',[branch('test-case')])]}
  const saved={data:{root:draft},baseline:contentSignature(old),edited:true}
  expect(chooseSavedMap(generated,saved,null).data?.root).toEqual(draft)
  expect(chooseSavedMap(old,saved,null).data?.root).toEqual(draft)
})

const actualCase={id:'TC-001',title:'文档 ID 唯一保存',priority:'P1',testPointId:'TP-001',
  modulePath:['文档','上传'],requirementRefs:['REQ-001'],preconditions:['已准备有效需求文档'],
  testData:{name:'  upload  ',count:2,enabled:true},steps:[
    {action:'上传需求文档',expected:'返回非空文档 ID'},
    {action:'通过 ID 读取文档',expected:'返回原始正文'},
  ],risk:['文档串档'],tags:['functional']}

it('clicking a case or its title in the list shows the complete verified case',async()=>{
  mockFetch({
    '/api/runs/a':async()=>response({...detail(0),status:'completed',artifacts:{...detail(0).artifacts,has:{json:true}}}),
    '/api/runs/a/artifacts/json':async()=>response({data:{testCases:[actualCase,{...actualCase,id:'TC-002',title:'草稿审批',preconditions:[],testData:{},steps:[{action:'批准草稿',expected:'生成正式用例'}]}]}}),
  })
  render(<App/>)
  fireEvent.click(await screen.findByRole('button',{name:'用例清单'}))
  fireEvent.click(await screen.findByRole('button',{name:actualCase.title}))
  const panel=within(screen.getByRole('dialog',{name:'正式测试用例详情'}))
  expect(panel.getByText('已准备有效需求文档')).toBeTruthy()
  expect(panel.getByText('"  upload  "',{normalizer:value=>value})).toBeTruthy()
  for(const step of actualCase.steps){
    expect(panel.getByText(step.action,{exact:true})).toBeTruthy()
    expect(panel.getByText(step.expected,{exact:true})).toBeTruthy()
  }
  fireEvent.click(panel.getByRole('button',{name:'关闭用例详情'}))
  fireEvent.click(screen.getByText('TC-002',{exact:true}))
  const second=within(screen.getByRole('dialog',{name:'正式测试用例详情'}))
  expect(second.getByText('无额外前置条件')).toBeTruthy()
  expect(second.getByText('生成正式用例')).toBeTruthy()
  expect(second.queryByText('返回原始正文')).toBeNull()
  fireEvent.click(second.getByRole('button',{name:'关闭用例详情'}))
  expect(screen.queryByRole('dialog',{name:'正式测试用例详情'})).toBeNull()
})

it('the formal case dialog saves edits and list delete uses the refreshed version',async()=>{
  let items=[actualCase,{...actualCase,id:'TC-002',title:'草稿审批'}]
  let version='a'.repeat(64)
  const runDetail=()=>({...detail(0),status:'completed',caseSha256:version,updated_at:version,artifacts:{...detail(0).artifacts,has:{json:true}}})
  const confirm=vi.fn(()=>true)
  vi.stubGlobal('confirm',confirm)
  const mock=mockFetch({
    '/api/runs/a':async()=>response(runDetail()),
    '/api/runs/a/artifacts/json':async()=>response({data:{testCases:items}}),
    'PATCH /api/runs/a/cases/TC-001':async(_url,options)=>{
      const payload=JSON.parse(String(options?.body))
      expect(payload.caseSha256).toBe(version)
      items=[{...items[0],...payload.changes},items[1]]
      version='b'.repeat(64)
      return response(runDetail())
    },
    'DELETE /api/runs/a/cases/TC-002':async(_url,options)=>{
      expect(JSON.parse(String(options?.body)).caseSha256).toBe(version)
      items=items.filter(item=>item.id!=='TC-002')
      version='c'.repeat(64)
      return response(runDetail())
    },
    'DELETE /api/runs/a/cases/TC-001':async()=>{
      items=[];version='d'.repeat(64);return response(runDetail())
    },
  })
  render(<App/>)
  fireEvent.click(await screen.findByRole('button',{name:'用例清单'}))
  fireEvent.click(await screen.findByRole('button',{name:actualCase.title}))
  const panel=within(screen.getByRole('dialog',{name:'正式测试用例详情'}))
  fireEvent.click(panel.getByRole('button',{name:'编辑用例'}))
  fireEvent.change(panel.getByLabelText('用例标题'),{target:{value:'修改后的标题'}})
  fireEvent.change(panel.getByLabelText('预期 1'),{target:{value:'可读取的文档 ID'}})
  fireEvent.click(panel.getByRole('button',{name:'保存修改'}))
  await screen.findByRole('button',{name:'修改后的标题'})
  expect(items[0].steps[0].expected).toBe('可读取的文档 ID')
  fireEvent.click(screen.getByRole('button',{name:'删除 TC-002'}))
  await waitFor(()=>expect(screen.queryByRole('button',{name:'草稿审批'})).toBeNull())
  expect(confirm).toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button',{name:'修改后的标题'}))
  fireEvent.click(within(screen.getByRole('dialog',{name:'正式测试用例详情'})).getByRole('button',{name:'删除用例'}))
  await screen.findByText('暂无匹配的测试用例')
  expect(mock.mock.calls.some(([url,options])=>url.endsWith('/TC-001')&&options?.method==='DELETE')).toBe(true)
})

it('maps every formal case descendant to its stable topic identity, including old exported trees',()=>{
  const root={id:'root',title:'测试用例',kind:'root',children:[
    {id:'mod',title:'模块',kind:'module',children:[{id:'case-a',title:'TC-001 文档 ID',kind:'test-case',children:[
      {id:'pre',title:'前置条件',kind:'preconditions',children:[]},
      {id:'step',title:'步骤 1',kind:'step',children:[{id:'expected',title:'预期',kind:'expected',children:[]}]},
    ]},{id:'case-b',title:'TC-002 审批',kind:'test-case',children:[]}]},
  ]}
  const index=indexCaseTopics(root)
  expect(['case-a','pre','step','expected'].map(id=>index.get(id))).toEqual(Array(4).fill('TC-001'))
  expect(index.get('case-b')).toBe('TC-002')
  expect(index.get('mod')).toBeUndefined()
  expect(index.get('new-local-topic')).toBeUndefined()
})

it('the cases map requests verified JSON alongside its preview and reports rejected artifacts',async()=>{
  const mock=mockFetch({
    '/api/runs/a':async()=>response({...detail(0),status:'completed',artifacts:{...detail(0).artifacts,has:{json:true,casesTree:true}}}),
    '/api/runs/a/artifacts/cases-map':async()=>response(map('正式用例导图')),
    '/api/runs/a/artifacts/json':async()=>({ok:false,json:async()=>({detail:'产物哈希不匹配'})}) as Response,
  })
  render(<App/>)
  await screen.findByLabelText('可编辑思维导图画布：正式用例导图')
  fireEvent.click(screen.getByRole('button',{name:'用例详情'}))
  expect(await screen.findByText('无法读取正式用例：产物哈希不匹配')).toBeTruthy()
  expect(mock.mock.calls.some(([url])=>url==='/api/runs/a/artifacts/json')).toBe(true)
})

it('shows failed review evidence and sends the approved hash only for a retryable generation',async()=>{
  const event='未通过项：设计评审 DR-003 [medium] TP-014 缺少决策行；建议：补充 Excel'
  const failed={...detail(0),status:'failed',stage:'generation',canApprove:false,canRetryGeneration:true,
    error:'Codex 执行失败，退出码 1：usage limit',events:[{message:event,level:'error',created_at:runs[0].updated_at}]}
  const mock=mockFetch({'/api/runs/a':async()=>response(failed)})
  render(<App/>)
  await screen.findByText(failed.error)
  expect(screen.getByText(event)).toBeTruthy()
  fireEvent.click(screen.getByRole('button',{name:'重试阶段二'}))
  await waitFor(()=>expect(mock).toHaveBeenCalledWith('/api/runs/a/retry-generation',
    expect.objectContaining({method:'POST',body:JSON.stringify({designSha256:failed.designSha256})})))
  expect(screen.queryByRole('button',{name:'批准并生成'})).toBeNull()
})

it.each(['md','TXT'])('imports a .%s file from the accessible sidebar into editable text',async ext=>{
  mockFetch()
  render(<App/>)
  await screen.findByRole('heading',{name:'运行甲'})
  const create=screen.getByRole('button',{name:'从侧栏新建运行'})
  expect(create.getAttribute('title')).toBe('新建运行')
  fireEvent.click(create)
  const input=screen.getByLabelText(/导入需求文件/)
  expect(input.getAttribute('accept')).toBe('.md,.txt')
  const upload=(name:string,text:string)=>fireEvent.change(input,{target:{files:[new File([text],name)]}})
  upload('bad.pdf','不允许导入')
  expect(screen.getByText('仅支持 .md 或 .txt 文件')).toBeTruthy()
  const text='用户上传需求文档后可读取唯一文档 ID。'
  upload('上传需求.'+ext,text)
  await waitFor(()=>expect(screen.getByLabelText('需求内容')).toHaveProperty('value',text))
  expect(screen.getByLabelText('运行名称')).toHaveProperty('value','上传需求')
  expect(screen.getByRole('button',{name:'创建运行'})).toHaveProperty('disabled',false)
  vi.stubGlobal('confirm',()=>false)
  upload('替换.md','另一份需求内容')
  expect(screen.getByLabelText('需求内容')).toHaveProperty('value',text)
})

it.each(['button','Escape'])('restores the page offset on fullscreen exit via %s',async exit=>{
  mockFetch()
  const scrollTo=vi.fn()
  vi.stubGlobal('scrollTo',scrollTo)
  vi.stubGlobal('scrollY',320)
  render(<App/>)
  await screen.findByLabelText('可编辑思维导图画布：甲导图')
  fireEvent.click(screen.getByRole('button',{name:'全屏浏览'}))
  vi.stubGlobal('scrollY',0)
  if(exit==='Escape')fireEvent.keyDown(document,{key:'Escape'})
  else fireEvent.click(screen.getByRole('button',{name:'退出全屏'}))
  expect(scrollTo).toHaveBeenCalledWith(0,320)
})

it('restores readable 60% zoom and centres the root even for a 9% fit',()=>{
  const canvas=document.createElement('div')
  canvas.className='is-fullscreen'
  canvas.getBoundingClientRect=()=>new DOMRect(0,100,1000,500)
  const node=document.createElementNS('http://www.w3.org/2000/svg','g')
  node.getBoundingClientRect=()=>new DOMRect(20,400,200,20)
  let scale=0.09
  const view={setScale:(s:number)=>{scale=s},narrow:vi.fn(),enlarge:vi.fn(),translateXY:vi.fn()}
  const renderer={root:{group:{node}},activeNodeList:[],textEdit:{show:vi.fn()},setRootNodeCenter:vi.fn()}
  focusMapRoot({renderer,view,resize:vi.fn()},canvas)
  expect(scale).toBe(0.6)
  expect(view.translateXY).toHaveBeenCalledWith(80,-60)
})

it('review presets change only the expand state of a map',()=>{
  const tree=caseTree()
  const signature=contentSignature(tree)
  const inner=(preset:ViewPreset,map:'plan'|'cases'='cases')=>Object.fromEntries(
    withPreset(tree,preset,map).children[0].children[0].children[0].children.map(node=>[node.data.kind,node.data.expand]))
  expect(inner('review')).toEqual({preconditions:true,'data-group':true,step:true,trace:false})
  expect(inner('outline')).toEqual({preconditions:false,'data-group':false,step:false,trace:false})
  expect(inner('full')).toEqual({preconditions:true,'data-group':true,step:true,trace:true})
  for(const map of ['plan','cases'] as const)for(const preset of ['outline','review','full'] as const)
    expect(contentSignature(withPreset(tree,preset,map))).toBe(signature)
  expect(shouldExpand('test-case','outline','cases')).toBe(false)
  expect(shouldExpand('test-point','outline','cases')).toBe(true)
  expect(shouldExpand('test-point','outline','plan')).toBe(false)
  expect(shouldExpand('module','outline','plan')).toBe(false)
  expect(shouldExpand('module','review','plan')).toBe(true)
  expect(shouldExpand('test-point','review','plan')).toBe(false)
  expect(shouldExpand('test-point','full','plan')).toBe(true)
  expect(toEditorNode({id:'a',title:'追溯',kind:'trace',children:[]}).data.expand).toBe(false)
  expect(toEditorNode({id:'b',title:'步骤 1',kind:'step',children:[]}).data.expand).toBe(true)
})

it('switching view presets never marks the map as locally edited',async()=>{
  mockFetch()
  render(<App/> )
  await screen.findByLabelText('可编辑思维导图画布：甲导图')
  expect(screen.getByText('60%',{exact:true})).toBeTruthy()
  const group=screen.getByRole('group',{name:'评审视角切换'})
  expect(within(group).getByRole('button',{name:'评审'}).title).toContain('测试点标题')
  expect(within(group).getByRole('button',{name:'评审'}).getAttribute('aria-pressed')).toBe('true')
  for(const name of ['大纲','评审','完整']){
    fireEvent.click(within(group).getByRole('button',{name}))
    expect(within(group).getByRole('button',{name}).getAttribute('aria-pressed')).toBe('true')
    expect(within(group).getAllByRole('button').filter(button=>button.getAttribute('aria-pressed')==='true')).toHaveLength(1)
    expect(screen.getByText('无本机内容修改')).toBeTruthy()
    expect(screen.queryByText('本机修改已自动保存')).toBeNull()
    expect(screen.queryByRole('button',{name:'恢复原始导图'})).toBeNull()
  }
  expect(screen.queryByRole('button',{name:/展开全部|收起分支/})).toBeNull()
})

const point={id:'TP-001',title:'上传回读',oracle:'能读取全文',risk:'high',requirementRefs:['REQ-001'],
  modulePath:['文档'],testTypes:['functional'],methods:['scenario'],preconditions:[],layer:'integration',exclusions:[]}

it('saving a typed plan draft prevents approval until resolved',async()=>{
  const model={...detail(0),points:[point]}
  const mock=mockFetch({
    '/api/runs/a':async()=>response(model),
    'PUT /api/runs/a/draft':async(_url,options)=>response({...JSON.parse(String(options?.body)),draftId:'p1'}),
  })
  render(<App/>)
  fireEvent.click(await screen.findByRole('button',{name:'修订测试计划'}))
  fireEvent.change(screen.getByLabelText('预期结果'),{target:{value:'正文和原文逐字一致'}})
  fireEvent.click(screen.getByRole('button',{name:'保存计划草稿'}))
  await screen.findByRole('button',{name:'继续修订计划'})
  expect((screen.getByRole('button',{name:'批准并生成'}) as HTMLButtonElement).disabled).toBe(true)
  const call=mock.mock.calls.find(([url])=>url.endsWith('/draft'))!
  expect(JSON.parse(String(call[1]?.body)).points[0].oracle).toBe('正文和原文逐字一致')
})

it('an older run detail cannot display a newer collection as its own',async()=>{
  mockFetch({
    '/api/runs/a':async()=>response({...detail(0),status:'completed',revision:'before',artifacts:{...detail(0).artifacts,has:{json:true}}}),
    '/api/runs/a/artifacts/json':async()=>response({revision:'after',data:{testCases:[actualCase]}}),
  })
  render(<App/>)
  fireEvent.click(await screen.findByRole('button',{name:'用例清单'}))
  await screen.findByText(/用例版本已变化，请刷新/)
  expect(screen.queryByText(actualCase.title)).toBeNull()
})

it('a draft-only add command does not change the formal list or call publish',async()=>{
  const model={...detail(0),status:'completed',stage:'completed',canApprove:false,revision:'original',
    caseSha256:'c'.repeat(64),points:[point],artifacts:{...detail(0).artifacts,has:{json:true}}}
  const mock=mockFetch({
    '/api/runs/a':async()=>response(model),
    '/api/runs/a/artifacts/json':async()=>response({revision:'original',data:{testCases:[]}}),
    'PUT /api/runs/a/draft':async(_url,options)=>response({...JSON.parse(String(options?.body)),draftId:'c1'}),
  })
  render(<App/>)
  fireEvent.click(await screen.findByRole('button',{name:'用例清单'}))
  fireEvent.click(await screen.findByRole('button',{name:'新增用例'}))
  fireEvent.change(await screen.findByLabelText('操作 1'),{target:{value:'上传后按 ID 查找'}})
  fireEvent.click(screen.getByRole('button',{name:'保存草稿'}))
  await screen.findByRole('button',{name:'继续编辑草稿'})
  expect(screen.getByText('暂无匹配的测试用例')).toBeTruthy()
  const call=mock.mock.calls.find(([url])=>url.endsWith('/draft'))!
  expect(JSON.parse(String(call[1]?.body))).toMatchObject({action:'add',target:'TP-001',revision:'original'})
  expect(mock.mock.calls.some(([url])=>url.endsWith('/publish'))).toBe(false)
})
