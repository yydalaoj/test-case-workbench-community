import { PlanEditor, type Point, type PlanDraft } from './PlanEditor'
import { RequirementPanel } from './RequirementPanel'
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import {
  Activity, AlertCircle, ArrowRight, Check, CheckCircle2,
  Circle, Code2, Download, FileCheck2, FileText, FlaskConical, GitBranch,
  FolderKanban, Keyboard, LayoutDashboard, LoaderCircle, Menu, Play, Plus, Search,
  ShieldCheck, Sparkles, X, ZoomIn, ZoomOut, Maximize2, Minimize2, Undo2, Redo2,
  Save, Trash2, Focus, CornerDownRight, ListPlus,
  Settings, Server, KeyRound, RotateCcw,
} from 'lucide-react'

type Project = { id: string; name: string }
type Run = {
  id: string; project_id: string; title: string; status: string; stage: string;
  engine: string; error?: string; updated_at: string;
}
type Event = { level: string; message: string; created_at: string }
type CaseDraft={action:'edit'|'add'|'delete';target:string;caseSha256:string;revision?:string;draftId?:string;changes?:Partial<TestCase>}
type RunDetail = Run & {
  canApprove: boolean; canRetryGeneration?: boolean; designSha256?: string; isDemo: boolean;
  caseSha256?: string; manuallyEdited?: boolean; revision?:string; points?:Point[];
  deletedCases?:Pick<TestCase,'id'|'title'|'testPointId'>[]
  drafts?:{case?:CaseDraft;plan?:PlanDraft}
  humanReview?:{status:string;reason:string;reviewedAt:string}
  artifacts: {
    state: Record<string, unknown>
    counts: { cases: number; requirements: number; testPoints: number }
    has: Record<string, boolean>
    coverage?: Record<string, unknown>
    validation?: Record<string, unknown>
  }
  events: Event[]
}
type TestCase = {
  id: string; title: string; priority: string; testPointId: string;
  requirementRefs: string[]; modulePath: string[]; steps: { action: string; expected: string }[];
  preconditions: string[]; testData: Record<string, unknown>; risk: string[]; tags: string[];
}
type MindNode = {
  id: string; title: string; kind: string; note?: string;
  meta?: Record<string, string | number>; children: MindNode[]
}
type MindMapDoc = { schemaVersion: string; kind: string; title: string; sourceSha256?: string; root: MindNode }
type Engine='qoder'|'codex'|'model-api'
const engineName=(engine:string)=>engine==='qoder'?'Qoder CLI · Auto':engine==='codex'?'Codex CLI':'平台模型 API'
type Health = { defaultEngine?:Engine|null; qoderInstalled?:boolean; codexAvailable:boolean; modelApiAvailable:boolean; modelApiModel?:string; skillAvailable:boolean }
type ModelSettings = {
  provider:string;baseUrl:string;model:string;requiresApiKey:boolean;temperature:number;
  maxTokens:number;timeoutSeconds:number;hasApiKey:boolean;configured:boolean
}
export type EditorNode = { data: Record<string, unknown>; children: EditorNode[] }
type MindMapInstance = {
  on: (name:string,handler:(...args:any[])=>void)=>void
  off: (name:string,handler:(...args:any[])=>void)=>void
  destroy: ()=>void
  resize: ()=>void
  getData: (withConfig?:boolean)=>any
  updateData: (data:any)=>void
  execCommand: (name:string,...args:any[])=>void
  export: (type:string,isDownload?:boolean,name?:string)=>Promise<unknown>
  view: { narrow:()=>void; enlarge:()=>void; setScale:(scale:number)=>void; translateXY:(x:number,y:number)=>void }
  renderer: { root?:{group?:{node:SVGGElement}}; activeNodeList:any[]; textEdit:{show:(options:{node:any})=>void}; setRootNodeCenter:()=>void }
  keyCommand: { addShortcut:(key:string,handler:()=>void)=>void; removeShortcut:(key:string)=>void }
}

let mindMapExtensionsReady=false
const DEFAULT_MAP_SCALE=0.6

const api = async <T,>(path: string, options?: RequestInit): Promise<T> => {
  const response = await fetch(path, options)
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: '请求失败' }))
    throw new Error(Array.isArray(body.detail)?'字段格式不正确，请检查输入':body.detail || '请求失败')
  }
  return response.json()
}

export function downloadHref(runId:string, format:string, detail?:Pick<RunDetail,'caseSha256'|'designSha256'>):string{
  // The path stays constant across regenerated revisions; the content hash gives each one its own URL.
  const version=format==='plan-xmind'?detail?.designSha256:detail?.caseSha256
  return `/api/runs/${encodeURIComponent(runId)}/download/${format}${version?`?v=${version}`:''}`
}

export function revealDistance(canvasTop:number, canvasHeight:number, viewportHeight:number, stickyBottom:number, wanted=Math.min(canvasHeight,viewportHeight-stickyBottom-40)):number{
  const visible=Math.min(canvasTop+canvasHeight,viewportHeight)-Math.max(canvasTop,stickyBottom)
  return Math.max(0,wanted-visible)
}

const stages = [
  ['input', '需求输入'],
  ['analysis', '需求理解'],
  ['design', '测试设计'],
  ['approval', '人工确认'],
  ['generation', '用例生成'],
  ['completed', '校验与导出'],
]

const stageIndex = (run?: RunDetail) => {
  if (!run) return 0
  if (run.stage === 'completed') return 6
  if (run.stage === 'generation') return 4
  if (run.stage.includes('approval') || run.status === 'awaiting_user') return 3
  if (run.artifacts?.has?.design) return 2
  if (run.stage === 'analysis' || run.artifacts?.has?.requirementAnalysis) return 1
  return 0
}

const statusLabel: Record<string, string> = {
  completed: '已完成', running: '生成中', awaiting_user: '待确认', failed: '失败', draft: '草稿',
}

export default function App() {
  const [projects, setProjects] = useState<Project[]>([])
  const [activeProjectId, setActiveProjectId] = useState('')
  const [runs, setRuns] = useState<Run[]>([])
  const [activeId, setActiveId] = useState('')
  const [detail, setDetail] = useState<RunDetail | null>(null)
  const [tab, setTab] = useState('overview')
  const [cases, setCases] = useState<TestCase[]>([])
  const [caseLoadError, setCaseLoadError] = useState('')
  const [mindMap, setMindMap] = useState<MindMapDoc | null>(null)
  const [planHasLocalEdits, setPlanHasLocalEdits] = useState(false)
  const [query, setQuery] = useState('')
  const [showCreate, setShowCreate] = useState(false)
  const [showSettings, setShowSettings] = useState(false)
  const [showNewProject, setShowNewProject] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [mobileNav, setMobileNav] = useState(false)
  const [health, setHealth] = useState<Health|null>(null)
  const activeRef=useRef(activeId)
  activeRef.current=activeId
  const projectRef=useRef(activeProjectId)
  projectRef.current=activeProjectId
  const detailRequest=useRef<AbortController|null>(null)
  const actionLock=useRef(false)

  const fetchRuns = (projectId: string) =>
    api<Run[]>(projectId ? `/api/runs?projectId=${encodeURIComponent(projectId)}` : '/api/runs')

  const refreshLists = async () => {
    const projectId=projectRef.current
    const [projectItems, runItems] = await Promise.all([
      api<Project[]>('/api/projects'), fetchRuns(projectId),
    ])
    setProjects(projectItems)
    if(projectRef.current!==projectId)return
    setRuns(runItems)
    setActiveId(current=>current || runItems[0]?.id || '')
  }

  const selectProject = async (projectId: string, preferredRunId?: string) => {
    projectRef.current=projectId
    setActiveProjectId(projectId)
    setRuns([])
    setActiveId(preferredRunId||'')
    try {
      const runItems=await fetchRuns(projectId)
      if(projectRef.current!==projectId)return
      setRuns(runItems); setActiveId(preferredRunId||runItems[0]?.id||'')
    } catch(e) { setError((e as Error).message) }
  }

  const refreshRun = async (chooseView = false) => {
    const requestId=activeId
    if (!requestId) return
    detailRequest.current?.abort()
    const controller=new AbortController()
    detailRequest.current=controller
    const item = await api<RunDetail>(`/api/runs/${requestId}`,{signal:controller.signal})
    if(controller.signal.aborted || activeRef.current!==requestId)return
    setDetail(item)
    if (chooseView || (detail?.status==='running' && item.status!=='running')) {
      if (item.status === 'failed') setTab('overview')
      else if (item.status === 'completed' && item.artifacts.has.casesTree) setTab('cases-map')
      else if (item.artifacts.has.planTree) setTab('plan-map')
      else setTab('overview')
    }
  }

  useEffect(() => {
    (async () => {
      const [projectItems, runItems] = await Promise.all([api<Project[]>('/api/projects'), fetchRuns('')])
      setProjects(projectItems)
      const first = projectItems.find(item => item.id === runItems[0]?.project_id) || projectItems[0]
      if (!first) return
      const own = runItems.filter(run => run.project_id === first.id)
      setRuns(own); setActiveProjectId(first.id); setActiveId(own[0]?.id || '')
    })().catch(e => setError(e.message))
  }, [])
  useEffect(() => {
    setDetail(null);setError('');setQuery('');setPlanHasLocalEdits(false)
    refreshRun(true).catch(e => {if(e.name!=='AbortError')setError(e.message)})
    return()=>detailRequest.current?.abort()
  }, [activeId])
  useEffect(()=>{
    let cancelled=false
    const check=()=>api<Health>('/api/health')
      .then(value=>{if(!cancelled)setHealth(value)}).catch(()=>{if(!cancelled)setHealth(null)})
    check(); const timer=window.setInterval(check,15000)
    return()=>{cancelled=true;window.clearInterval(timer)}
  },[])
  useEffect(() => {
    if (!detail || detail.status !== 'running') return
    let cancelled=false
    let timer:number
    const poll=async()=>{
      await refreshRun().catch(()=>undefined)
      await refreshLists().catch(()=>undefined)
      if(!cancelled)timer=window.setTimeout(poll,2500)
    }
    timer=window.setTimeout(poll,2500)
    return () => {cancelled=true;window.clearTimeout(timer)}
  }, [detail?.status, activeId])

  useEffect(() => {
    setCases([]); setMindMap(null); setCaseLoadError('')
    if (!activeId || detail?.id!==activeId) return
    const controller=new AbortController()
    const options={signal:controller.signal}
    const valid=()=>!controller.signal.aborted
    if ((tab === 'cases' || tab === 'cases-map' || tab === 'overview' && detail.drafts?.case) && detail.artifacts.has.json) {
      api<{ revision?:string; data: { testCases?: TestCase[] } }>(`/api/runs/${activeId}/artifacts/json`,options)
        .then(x => {
          if(x.revision&&x.revision!==detail.revision)throw new Error('用例版本已变化，请刷新')
          if(!Array.isArray(x.data?.testCases))throw new Error('正式用例数据格式无效')
          if(valid())setCases(x.data.testCases)
        }).catch(e => {if(valid())setCaseLoadError((e as Error).message)})
    }
    if (['plan-map', 'cases-map'].includes(tab)) {
      api<{ revision?:string; data: MindMapDoc }>(`/api/runs/${activeId}/artifacts/${tab}`,options)
        .then(x => {
          if(!valid())return
          if(tab==='cases-map'&&x.revision&&x.revision!==detail.revision)throw new Error('用例版本已变化，请刷新')
          setMindMap(x.data)
        }).catch(e => {if(valid()){setMindMap(null);if(detail.artifacts.has[tab==='plan-map'?'planTree':'casesTree'])setError(e.message)}})
    }
    return()=>controller.abort()
  }, [tab, activeId, detail?.updated_at, !!detail?.drafts?.case && tab==="overview"])

  const filteredCases = useMemo(() => cases.filter(item =>
    `${item.id} ${item.title} ${item.modulePath?.join(' ')}`.toLowerCase().includes(query.toLowerCase())
  ), [cases, query])

  useEffect(()=>{setPlanHasLocalEdits(false)},[tab])
  const [planFocus,setPlanFocus]=useState<string|null>(null)
  const [editor,setEditor]=useState<TestCase|null>(null)
  const [reason,setReason]=useState('')
  const [accepted,setAccepted]=useState(false)
  const [saving,setSaving]=useState(false)
  const saveLock=useRef(false)
  const retryDraft=useRef<string|undefined>(undefined)
  const points=detail?.points||[]
  const caseDraft=detail?.drafts?.case
  const planDraft=detail?.drafts?.plan
  const gaps=detail?.artifacts.coverage?.gaps as {uncoveredTestPointIds:string[];uncoveredRequirementRefs:string[]}|undefined
  const missing=[...(gaps?.uncoveredTestPointIds||[]),...(gaps?.uncoveredRequirementRefs||[])]
  useEffect(()=>{setPlanFocus(null);setEditor(null);setReason('');setAccepted(false)},[activeId,detail?.revision])
  const write=async(path:string,method:string,data?:unknown)=>{
    if(!detail||detail.id!==activeId)throw new Error('请重新打开当前运行')
    const result=await api<RunDetail>('/api/runs/'+activeId+'/'+path,{
      method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
    if(activeRef.current!==activeId)return
    detailRequest.current?.abort()
    if(result.id!==activeId){
      setActiveId(result.id)
      void refreshLists().catch(e=>setError(e.message))
    }else setDetail(result)
  }
  const submitDraft=async(data:CaseDraft|PlanDraft,publish:boolean)=>{
    if(saveLock.current||!detail||detail.id!==activeId)throw new Error('正在保存，请稍候')
    saveLock.current=true;setSaving(true)
    try{
      const kind='points' in data?'plan':'case'
      const saved=await api<CaseDraft|PlanDraft>('/api/runs/'+activeId+'/draft',{
        method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
      if(activeRef.current!==activeId)return
      setDetail(d=>d&&d.id===activeId?{...d,drafts:{...d.drafts,[kind]:saved}}:d)
      if(publish){
        try{await write('draft/'+saved.draftId+'/publish','POST')}
        catch(error){retryDraft.current=saved.draftId;throw error}
      }
    }finally{saveLock.current=false;setSaving(false)}
  }
  const runAction=async(fn:()=>Promise<void>)=>{
    if(saveLock.current)return
    saveLock.current=true
    setError('');setSaving(true)
    try{await fn()}catch(e){setError((e as Error).message)}finally{saveLock.current=false;setSaving(false)}
  }
  const version={caseSha256:detail?.caseSha256||'',revision:detail?.revision}
  const mutateCase:CaseMutationHandler=async(id,changes,draftOnly=false)=>{
    if(!detail?.caseSha256||detail.id!==activeId)throw new Error('用例版本不可编辑，请刷新')
    if(!detail.revision){
      if(draftOnly)throw new Error('当前服务不支持草稿，请重启新版工作台')
      await write('cases/'+id,changes?'PATCH':'DELETE',{caseSha256:version.caseSha256,changes})
      return
    }
    const action=changes?id.startsWith('TP-')?'add':'edit':'delete'
    if(caseDraft && ((!editor && caseDraft.draftId!==retryDraft.current) ||
      (caseDraft.target!==id&&action!=='add') || caseDraft.action!==action))
      throw new Error('请先处理当前用例草稿')
    await submitDraft({...version,action,target:id,changes,draftId:caseDraft?.draftId},!draftOnly)
    if(action==='add')setQuery('')
  }
  const caseMutation=detail?.artifacts.has.json&&detail.status==='completed'&&!detail.isDemo&&detail.caseSha256?mutateCase:undefined
  const canPlan=!!points.length&&!detail?.isDemo&&(detail?.canApprove||!!planDraft||detail?.status==='completed')
  const blankCase=(point:Point):TestCase=>({id:point.id,title:point.title,priority:'P1',testPointId:point.id,requirementRefs:point.requirementRefs,
      modulePath:point.modulePath,steps:[{action:'',expected:point.oracle}],preconditions:point.preconditions,
      testData:{},risk:[point.risk],tags:point.testTypes})
  const openCase=(point:Point)=>setEditor(blankCase(point))
  const resumeCase=()=>{
    if(!caseDraft)return
    const item=caseDraft.action==='add'?points.find(p=>p.id===caseDraft.target):cases.find(c=>c.id===caseDraft.target)
    if(item){
      const base='testPointId' in item?item:blankCase(item)
      setEditor({...base,...caseDraft.changes})
    }
  }
  const discard=(id?:string)=>{
    if(id&&window.confirm('放弃此草稿？正式版本不受影响。'))void runAction(()=>write('draft/'+id,'DELETE'))
  }
  const trigger = async (action: 'execute' | 'approve' | 'retry-generation') => {
    if (!activeId || detail?.id!==activeId || actionLock.current) return
    const requestId=activeId
    actionLock.current=true
    setBusy(true); setError('')
    try {
      await api(`/api/runs/${activeId}/${action}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: action === 'execute' ? undefined : JSON.stringify({designSha256:detail.designSha256}),
      })
      if(activeRef.current===requestId)await refreshRun()
      await refreshLists()
    } catch (e) { if(activeRef.current===requestId&&(e as Error).name!=='AbortError')setError((e as Error).message) } finally { actionLock.current=false;setBusy(false) }
  }

  const currentStage = stageIndex(detail || undefined)
  const compactFlow = detail?.status==='completed' && tab.endsWith('-map')
    && detail.artifacts.has.casesTree && detail.artifacts.has.xml && detail.artifacts.has.casesXmind

  return <div className="app-shell">
    <aside className={`sidebar ${mobileNav ? 'open' : ''}`}>
      <div className="brand"><div className="brand-mark"><FileCheck2 size={20}/></div><div><strong>用例工坊</strong><span>AI Test Workbench</span></div></div>
      <button className="nav-close" onClick={() => setMobileNav(false)}><X size={18}/></button>
      <div className="side-section">
        <label>项目</label>
        <div className="project-picker">
          <FolderKanban size={16}/>
          <select aria-label="项目" value={activeProjectId} disabled={!projects.length} onChange={event => selectProject(event.target.value)}>
            {!projects.length && <option value="">暂无项目</option>}
            {projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}
          </select>
          <button aria-label="新建项目" title="新建项目" onClick={() => setShowNewProject(true)}><Plus size={15}/></button>
        </div>
      </div>
      <nav>
        <button className="nav-item active"><LayoutDashboard size={17}/>工作台</button>
        <button className="nav-item" onClick={()=>setShowSettings(true)}><Settings size={17}/>模型设置</button>
        <button className="nav-item"><FlaskConical size={17}/>评测记录<span className="coming">稍后</span></button>
      </nav>
      <div className="side-section run-list">
        <div className="section-head"><label>最近运行</label><button aria-label="从侧栏新建运行" title="新建运行" onClick={() => setShowCreate(true)}><Plus size={16}/></button></div>
        {runs.map(run => <button key={run.id} className={`run-item ${activeId === run.id ? 'active' : ''}`} onClick={() => {setActiveId(run.id); setMobileNav(false)}}>
          <span className={`run-dot ${run.status}`}></span><span><b>{run.title}</b><small>{statusLabel[run.status] || run.status}</small></span>
        </button>)}
      </div>
      <div className="engine-card">
        <div><Sparkles size={16}/><strong>生成引擎</strong></div>
        <p>Qoder CLI：{health?.qoderInstalled?'已安装':'未安装'}{health?.defaultEngine==='qoder'?' · 默认 Auto':''}</p>
        <p>Codex CLI：{health?.codexAvailable?'可用':'未就绪'}</p>
        <p>模型 API：{health?.modelApiAvailable?`${health.modelApiModel} 可用`:'未配置'}</p>
        <p>Skill：{health?.skillAvailable?'generate-test-cases':'未找到'}</p>
      </div>
    </aside>

    <main>
      <header className="topbar">
        <button className="menu-button" onClick={() => setMobileNav(true)}><Menu size={20}/></button>
        <div><p>当前运行</p><h1>{detail?.title || '选择或创建运行'}</h1></div>
        <div className="top-actions">
          {detail?.artifacts.has.planXmind && <a className="button secondary" title="测试计划 XMind" href={downloadHref(activeId,'plan-xmind',detail)}><Download size={16}/><span>测试计划 XMind</span></a>}
          {detail?.artifacts.has.casesXmind && <a className="button secondary" title="测试用例 XMind" href={downloadHref(activeId,'cases-xmind',detail)}><Download size={16}/><span>测试用例 XMind</span></a>}
          {detail?.artifacts.has.xml && <a className="button secondary" title="XML" href={downloadHref(activeId,'xml',detail)}><Download size={16}/><span>XML</span></a>}
          <button className="button secondary settings-button" onClick={()=>setShowSettings(true)}><Settings size={16}/><span>模型设置</span></button>
          <button className="button primary" onClick={() => setShowCreate(true)}><Plus size={16}/>新建运行</button>
        </div>
      </header>

      <section className="content">
        {error && <div className="alert"><AlertCircle size={17}/><span>{error}</span><button onClick={() => setError('')}><X size={16}/></button></div>}
        {detail && detail.id===activeId && <>
          {detail.isDemo && <div className="alert">开源需求演示样例：用于查看操作和导出效果，未通过独立质量评审，不代表可正式交付。</div>}
          <div className={'workflow-card'+(compactFlow?' compact-map-flow':'')}>
            <div className="workflow-head"><div><span className={`status-pill ${detail.status}`}>{detail.status === 'running' && <LoaderCircle size={13} className="spin"/>}{statusLabel[detail.status] || detail.status}</span><b>生成流程</b></div><small>更新于 {new Date(detail.updated_at).toLocaleString('zh-CN')}</small></div>
            <div className="steps">{stages.map(([key, label], index) => <div className={`step ${index < currentStage ? 'done' : index === currentStage ? 'current' : ''}`} key={key}>
              <div className="step-icon">{index < currentStage ? <Check size={15}/> : index === currentStage && detail.status === 'running' ? <LoaderCircle size={15} className="spin"/> : <span>{index + 1}</span>}</div><span>{label}</span>{index < stages.length - 1 && <div className="step-line"/>}
            </div>)}</div>
            <div className="workflow-action">
              {detail.status === 'draft' && <><div><strong>准备开始分析</strong><p>{engineName(detail.engine)}将读取需求，生成需求分析与测试设计，并在人工确认点停止。</p></div><button disabled={busy} className="button accent" onClick={() => trigger('execute')}><Play size={16}/>开始分析</button></>}
              {detail.status === 'awaiting_user' && planHasLocalEdits && <p className="local-edit-note">请退出自由批注模式，核对正式计划后再批准。</p>}
              {detail.status === 'awaiting_user' && detail.canApprove && <><div><strong>测试计划等待确认</strong><p>请在思维导图中查看范围、测试点和排除项。批准后才会生成最终用例。</p></div><button disabled={busy||saving||!!planDraft||planHasLocalEdits} className="button accent" onClick={() => trigger('approve')}><ShieldCheck size={16}/>批准并生成</button></>}
              {detail.status === 'awaiting_user' && planDraft && <div><strong>计划草稿尚未提交</strong><p>到测试计划导图继续修订或放弃草稿，然后再批准。</p></div>}
              {detail.status === 'awaiting_user' && !detail.canApprove && !planDraft && <div><strong>需求或测试计划待处理</strong><p>请查看需求分析与运行记录，补充需求后创建新运行。</p></div>}
              {detail.status === 'running' && <><div><strong>{engineName(detail.engine)}正在工作</strong><p>你可以离开本页，运行状态会自动刷新。</p></div><LoaderCircle className="spin activity"/></>}
              {detail.status === 'completed' && <><div><strong>{detail.artifacts.has.casesTree?'测试用例导图已就绪':'产物需要重新校验'}</strong><p>{detail.artifacts.has.casesXmind&&detail.artifacts.has.xml?'可以直接审查或下载 XMind 和 XML。':'部分产物缺失或校验后被修改，已停止提供下载。'}</p></div><CheckCircle2 className="success-icon"/></>}
              {detail.status === 'failed' && <><div><strong>本次运行未完成</strong><p>{detail.error || '请打开事件记录查看原因。'}</p></div>
                {detail.canRetryGeneration ? <button className="button accent" disabled={busy||!detail.designSha256} onClick={()=>trigger('retry-generation')}>重试阶段二</button> : <AlertCircle className="error-icon"/>}</>}
            </div>
          </div>

          <div className="tabs">
            {[['overview','总览'],['requirement','需求分析'],['plan-map','测试计划导图'],['cases-map','测试用例导图'],['cases','用例清单']].map(([id,label]) =>
              <button key={id} className={tab === id ? 'active' : ''} onClick={() => setTab(id)}>{label}</button>)}
          </div>

          {tab === 'overview' && <Overview detail={detail} runId={activeId}/>}
          {tab === 'requirement' && detail.id===activeId &&
            <RequirementPanel key={activeId} runId={activeId} updated={detail.updated_at}
              draft={!!(detail.drafts?.plan||detail.drafts?.case)}/>}
          {canPlan&&tab==='plan-map'&&<div className="revision-bar">
            <span>{planDraft?'计划草稿已保存，尚未评审':'修改测试点将创建新运行，原计划和用例不变。'}</span>
            <button className="button primary" disabled={saving} onClick={()=>setPlanFocus('')}>{planDraft?'继续修订计划':'修订测试计划'}</button>
            {planDraft&&<button className="button secondary" disabled={saving} onClick={()=>discard(planDraft.draftId)}>放弃计划草稿</button>}
          </div>}
          {caseMutation&&!!points.length&&['cases','cases-map','overview'].includes(tab)&&<>
            <div className="revision-bar">
              <span>{caseDraft?'草稿已保存 · 正式版本未变':detail.humanReview?(missing.length?'已复核 · 保留风险':'已复核'):detail.manuallyEdited?'当前版本待人工复核':'已校验的正式用例'}
                {missing.length>0?' · 未覆盖：'+missing.join('、'):''}</span>
              {caseDraft?<>
                {caseDraft.changes&&<button className="button secondary" onClick={resumeCase} disabled={saving||(!cases.length&&caseDraft.action==='edit')}>继续编辑草稿</button>}
                <button className="button primary" disabled={saving} onClick={()=>runAction(()=>write('draft/'+caseDraft.draftId+'/publish','POST'))}>{caseDraft.action==='delete'?'确认删除 '+caseDraft.target:'确认发布草稿'}</button>
                <button className="button secondary" disabled={saving} onClick={()=>discard(caseDraft.draftId)}>放弃用例草稿</button>
              </>:<>
                <button className="button primary" disabled={saving} onClick={()=>openCase(points.find(p=>missing.includes(p.id))||points[0])}><Plus size={15}/>新增用例</button>
                {detail.manuallyEdited&&tab!=='overview'&&<button className="button secondary" onClick={()=>setTab('overview')}>覆盖与复核</button>}
              </>}
            </div>
            {tab==='overview'&&detail.manuallyEdited&&<section className="panel revision-review">
              <h3>人工复核 · 版本 {detail.revision?.slice(0,8)}</h3>
              {points.filter(p=>missing.includes(p.id)).map(p=><div className="revision-row" key={p.id}>
                <span>未覆盖 · {p.id} {p.title}</span><button disabled={saving||!!caseDraft} className="button secondary" onClick={()=>openCase(p)}>补写用例</button></div>)}
              {detail.deletedCases?.map(c=><div className="revision-row" key={c.id}>
                <span>已删除 · {c.id} {c.title}</span><button className="button secondary" disabled={saving||!!caseDraft}
                  onClick={()=>runAction(()=>write('cases','POST',{...version,action:'restore',target:c.id}))}>恢复 {c.id}</button></div>)}
              {detail.humanReview?<p>复核时间：{new Date(detail.humanReview.reviewedAt).toLocaleString('zh-CN')} {detail.humanReview.reason}</p>:
              !detail.artifacts.coverage?<p>覆盖报告不可用，请检查版本。</p>:<>
                {missing.length>0&&<label className="checkbox-field"><input type="checkbox" checked={accepted} onChange={e=>setAccepted(e.target.checked)}/>接受以上未覆盖项的剩余风险，保留缺口记录</label>}
                <label className="field"><span>{missing.length?'风险接受原因（必填）':'复核意见（选填）'}</span><input value={reason} maxLength={2000} onChange={e=>setReason(e.target.value)}/></label>
                <button className="button primary" disabled={saving||!!caseDraft||!!missing.length&&(!accepted||!reason.trim())}
                  onClick={()=>runAction(()=>write('review','POST',{...version,acceptedGaps:missing,reason}))}>{missing.length?'接受风险并完成复核':'完成人工复核'}</button>
              </>}
            </section>}
          </>}
          {planFocus!==null&&canPlan&&<PlanEditor initial={planDraft||{points,designSha256:detail.designSha256!}} focus={planFocus}
            onClose={()=>setPlanFocus(null)} onSave={submitDraft}/>}
          {editor&&<CaseDetails item={editor} selectedId={editor.id} points={points} startEditing onClose={()=>setEditor(null)} onMutate={caseMutation}/>}
          {['plan-map','cases-map'].includes(tab) && <MindMapPanel document={mindMap} kind={tab} runId={activeId} cases={cases} caseLoadError={caseLoadError} onMutate={caseMutation} onPlan={canPlan?setPlanFocus:undefined} onLocalEditsChange={tab === 'plan-map' ? setPlanHasLocalEdits : undefined}/>}
          {tab === 'cases' && <CasesPanel key={activeId} cases={filteredCases} query={query} setQuery={setQuery} error={caseLoadError} onMutate={caseMutation}/>}
        </>}
      </section>
    </main>
    {showCreate && <CreateRun projects={projects} projectId={activeProjectId} health={health} onClose={() => setShowCreate(false)} onCreated={run => {setShowCreate(false); setTab('overview'); void selectProject(run.project_id,run.id)}}/>}
    {showNewProject && <NewProjectModal onClose={() => setShowNewProject(false)} onCreated={async id => {try{setProjects(await api<Project[]>('/api/projects'))}catch(e){setError((e as Error).message)}setShowNewProject(false); selectProject(id)}}/>}
    {showSettings && <ModelSettingsModal health={health} onEngine={defaultEngine=>setHealth(current=>current?{...current,defaultEngine}:current)} onClose={()=>setShowSettings(false)} onSaved={value=>setHealth(current=>current?{...current,modelApiAvailable:value.configured,modelApiModel:value.model}:current)}/>}
  </div>
}

function Overview({detail,runId}:{detail:RunDetail;runId:string}) {
  const stats = detail.artifacts.counts
  const gaps=detail.artifacts.coverage?.gaps as {uncoveredTestPointIds?:string[];uncoveredRequirementRefs?:string[]}|undefined
  const downloads:Record<string,[string,string]> = {
    planXmind:['plan-xmind','下载计划'], casesXmind:['cases-xmind','下载用例'], xml:['xml','下载 XML'],
  }
  return <div className="overview-grid">
    {detail.manuallyEdited&&<section className="panel manual-coverage" role="status"><h2>人工审查状态</h2><p>原 AI 质量评审保留为历史记录。{detail.humanReview?'本版本已人工复核。':'本版本待人工复核。'}</p>{detail.artifacts.coverage?.coverageComplete===false?<><p>待覆盖测试点：{gaps?.uncoveredTestPointIds?.join('、')||'无'}</p><p>待覆盖需求：{gaps?.uncoveredRequirementRefs?.join('、')||'无'}</p></>:detail.artifacts.coverage?<p>当前测试点和需求覆盖完整。</p>:<p>覆盖状态未知。</p>}</section>}
    <section className="metric-row">
      <Metric icon={<GitBranch/>} value={stats.cases} label="测试用例" tone="green"/>
      <Metric icon={<FileText/>} value={stats.requirements} label="需求义务" tone="orange"/>
      <Metric icon={<Activity/>} value={stats.testPoints} label="测试点" tone="blue"/>
      <Metric icon={<ShieldCheck/>} value={detail.artifacts.has.casesXmind && detail.artifacts.has.xml ? '通过' : '待执行'} label="XMind / XML 导出" tone="violet"/>
    </section>
    <section className="panel artifact-map"><div className="panel-title"><div><h2>产物与门禁</h2><p>每个阶段的可审查证据都保存在本地运行目录。</p></div><Code2 size={20}/></div>
      <div className="artifact-list">
        {[['需求分析','requirementAnalysis','T1'],['技术影响','technicalAnalysis','T2'],['测试计划导图','planXmind','T3'],['测试用例导图','casesXmind','T4'],['无损 XML','xml','Export']].map(([label,key,code]) => { const skipped = key === 'technicalAnalysis' && detail.artifacts.has.technicalSkipped; const ready = detail.artifacts.has[key] || skipped; return <div key={key}><span className={ready ? 'file-icon ready':'file-icon'}>{ready ? <Check size={15}/>:<Circle size={14}/>}</span><b>{label}</b><code>{code}</code><span>{skipped ? '已跳过' : ready ? '已生成':'等待中'}</span>{ready && !skipped && downloads[key] ? <a className="artifact-download" href={downloadHref(runId,downloads[key][0],detail)}><Download size={13}/>{downloads[key][1]}</a> : <span/>}</div>})}
      </div>
    </section>
    <section className="panel events"><div className="panel-title"><div><h2>运行记录</h2><p>这里只展示关键状态，不显示模型思考过程。</p></div></div>
      {detail.events.length ? detail.events.map((event, i) => <div className="event" key={`${event.created_at}-${i}`}><span className={`event-dot ${event.level}`}></span><div><b>{event.message}</b><small>{new Date(event.created_at).toLocaleString('zh-CN')}</small></div></div>) : <Empty label="暂无运行事件"/>}
    </section>
  </div>
}

function Metric({icon,value,label,tone}:{icon:React.ReactNode;value:string|number;label:string;tone:string}) { return <div className="metric"><span className={`metric-icon ${tone}`}>{icon}</span><div><strong>{value}</strong><p>{label}</p></div></div> }


export function contentSignature(node:EditorNode|null|undefined):string {
  if(!node)return ''
  // Expand state and styling are view-only; text, identity, notes and structure are content.
  const data=node.data||{}
  return JSON.stringify([data.text??data.richText??'',data.uid??null,data.note??null,data.tag??null,data.kind??null,data.meta??null,
    (node.children||[]).map(contentSignature)])
}

export type ViewPreset='outline'|'review'|'full'

type SavedMap = { savedAt?:string; data?:{root?:EditorNode}; baseline?:string; edited?:boolean }

// Old caches did not record whether they contained actual edits. Preserve them
// separately and let the user recover them explicitly if the generated tree changed.
export function chooseSavedMap(generated:EditorNode,saved:SavedMap|null,legacy:SavedMap|null) {
  const baseline=contentSignature(generated)
  const previous=legacy?.data?.root
  const recoverable=Boolean(previous&&contentSignature(previous)!==baseline)
  const root=saved?.data?.root
  return {
    data:root&&(saved.edited===true||saved.baseline===baseline)?saved.data:undefined,
    recoverable,
  }
}
export const PRESET_LABELS:Record<ViewPreset,string>={outline:'大纲',review:'评审',full:'完整'}

export function shouldExpand(kind:string,preset:ViewPreset,map:'plan'|'cases'='cases'):boolean{
  if(preset==='full')return true
  if(map==='plan')return preset==='review'?kind!=='test-point':['root','section'].includes(kind)
  if(preset==='review')return kind!=='trace'
  return ['root','section','module','test-point'].includes(kind)
}

export function withPreset(node:EditorNode,preset:ViewPreset,map:'plan'|'cases'='cases'):EditorNode{
  return {data:{...node.data,expand:shouldExpand(String(node.data?.kind||''),preset,map)},
    children:(node.children||[]).map(child=>withPreset(child,preset,map))}
}

// Use the verified source tree's stable IDs. Renaming a local topic must not
// change which formal case it opens, and a newly inserted topic has no formal case.
export function indexCaseTopics(root:MindNode):Map<string,string>{
  const index=new Map<string,string>()
  const visit=(node:MindNode,parentCase?:string)=>{
    const caseId=node.kind==='test-case'?node.title.match(/^(TC-\d{3,})(?:\s|$)/)?.[1]:parentCase
    if(caseId)index.set(node.id,caseId)
    for(const child of node.children||[])visit(child,caseId)
  }
  visit(root)
  return index
}

type CaseMutationHandler=(id:string,changes?:Partial<TestCase>,draftOnly?:boolean)=>Promise<void>

export function focusMapRoot(editor:Pick<MindMapInstance,'renderer'|'view'|'resize'>,canvas:HTMLElement){
  const root=editor.renderer.root?.group?.node
  if(!root)return
  const fullscreen=!!canvas.closest('.is-fullscreen')
  editor.view.setScale(DEFAULT_MAP_SCALE)
  const page=canvas.ownerDocument
  const view=page.defaultView
  const stickyBottom=fullscreen?0:page.querySelector('.topbar')?.getBoundingClientRect().bottom||0
  if(!view)return
  const before=canvas.getBoundingClientRect()
  // Bring as much of the canvas on screen as the window holds; it often sits below the fold.
  if(!fullscreen&&!page.querySelector('.modal-backdrop, dialog[open]'))
    view.scrollBy(0,revealDistance(before.top,before.height,view.innerHeight,stickyBottom))
  editor.resize()
  const bounds=canvas.getBoundingClientRect()
  const title=root.getBoundingClientRect()
  const inset=Math.min(bounds.width*0.1,Math.max(0,bounds.width-title.width-12))
  // Centre on the part of the canvas the window actually shows, not on the whole canvas.
  const visibleCentre=(Math.max(bounds.top,stickyBottom)+Math.min(bounds.bottom,view.innerHeight))/2
  editor.view.translateXY(bounds.left+inset-title.left,visibleCentre-title.top-title.height/2)
}

function MindMapPanel({document,kind,runId,cases,caseLoadError,onMutate,onLocalEditsChange,onPlan}:{onPlan?:(id:string)=>void;document:MindMapDoc|null;kind:string;runId:string;cases:TestCase[];caseLoadError:string;onMutate?:CaseMutationHandler;onLocalEditsChange?:(value:boolean)=>void}) {
  const [personal,setPersonal]=useState(false)
  const [directEdit,setDirectEdit]=useState(false)
  const planHandler=useRef(onPlan)
  planHandler.current=onPlan
  const [fullscreen,setFullscreen]=useState(false)
  const [zoom,setZoom]=useState(DEFAULT_MAP_SCALE*100)
  const [selected,setSelected]=useState(false)
  const [selectedCaseId,setSelectedCaseId]=useState<string|null>(null)
  const [detailsOpen,setDetailsOpen]=useState(false)
  const [saveState,setSaveState]=useState<'saved'|'saving'|'error'>('saved')
  const [hasLocalEdits,setHasLocalEdits]=useState(false)
  const [hasLegacyCache,setHasLegacyCache]=useState(false)
  const [resetKey,setResetKey]=useState(0)
  const [exporting,setExporting]=useState(false)
  const [preset,setPreset]=useState<ViewPreset>('review')
  const [showShortcuts,setShowShortcuts]=useState(false)
  const [contextMenu,setContextMenu]=useState<{x:number;y:number}|null>(null)
  const [editorError,setEditorError]=useState('')
  const mapKind=kind==='plan-map'?'plan':'cases'
  const panelRef=useRef<HTMLElement>(null)
  const fullscreenButtonRef=useRef<HTMLButtonElement>(null)
  const pagePosition=useRef<{runId:string;kind:string;top:number;left:number}|null>(null)
  const canvasRef=useRef<HTMLDivElement>(null)
  const editorRef=useRef<MindMapInstance|null>(null)
  const saveTimerRef=useRef<number|null>(null)
  const discardSaved=useRef(false)
  const serverSignature=useRef('')
  const reportEdits=useRef(onLocalEditsChange)
  reportEdits.current=onLocalEditsChange
  const storageKey=document?`test-case-workbench:mindmap-edit:${runId}:${kind}:${document.sourceSha256||document.root.id}`:''
  const currentStorageKey=storageKey+':v2'
  useEffect(()=>{setPersonal(false);setFullscreen(false);setPreset('review');setSelectedCaseId(null);setDetailsOpen(false)},[runId,kind])
  const toggleFullscreen=()=>{
    // Fixed positioning can shorten the page and clamp scrollY before effects run.
    if(!fullscreen)pagePosition.current={runId,kind,top:window.scrollY,left:window.scrollX}
    setFullscreen(!fullscreen)
  }
  useLayoutEffect(()=>{
    const saved=pagePosition.current
    if(fullscreen||!saved)return
    pagePosition.current=null
    if(saved.runId!==runId||saved.kind!==kind)return
    // Reaching the toolbar may itself have scrolled the canvas below the fold.
    // Reveal the canvas without resetting the user's zoom or pan.
    const canvas=canvasRef.current
    if(!canvas)return
    const bounds=canvas.getBoundingClientRect()
    const stickyBottom=canvas.ownerDocument.querySelector('.topbar')?.getBoundingClientRect().bottom||0
    const top=bounds.top+window.scrollY-saved.top
    const offset=top>stickyBottom?revealDistance(top,bounds.height,window.innerHeight,stickyBottom):0
    window.scrollTo(saved.left,saved.top+offset)
  },[fullscreen,runId,kind])
  useEffect(()=>{
    const panel=panelRef.current
    if(!fullscreen||!panel)return
    const owner=panel.ownerDocument
    const previousFocus=owner.activeElement instanceof HTMLElement?owner.activeElement:null
    const previousOverflow=owner.body.style.overflow
    const background:Array<[HTMLElement,boolean]>=[]
    // Keep the same map mounted, but remove surrounding controls from keyboard
    // navigation and assistive technologies for the duration of immersive mode.
    let branch:HTMLElement=panel
    while(branch.parentElement){
      for(const sibling of Array.from(branch.parentElement.children)){
        if(sibling!==branch&&sibling instanceof HTMLElement){
          background.push([sibling,sibling.inert]);sibling.inert=true
        }
      }
      if(branch.parentElement===owner.body)break
      branch=branch.parentElement
    }
    owner.body.style.overflow='hidden'
    fullscreenButtonRef.current?.focus({preventScroll:true})
    const onKeyDown=(event:KeyboardEvent)=>{
      if(panel.querySelector('dialog[open]'))return
      if(event.key==='Escape'){event.preventDefault();setFullscreen(false)}
      if(event.key==='Tab'){
        const controls=Array.from(panel.querySelectorAll<HTMLElement>('button:not(:disabled), a[href]'))
        const first=controls[0],last=controls[controls.length-1]
        if(event.shiftKey&&owner.activeElement===first){event.preventDefault();last?.focus()}
        else if(!event.shiftKey&&owner.activeElement===last){event.preventDefault();first?.focus()}
      }
    }
    owner.addEventListener('keydown',onKeyDown)
    return()=>{
      owner.removeEventListener('keydown',onKeyDown)
      owner.body.style.overflow=previousOverflow
      for(const [element,inert] of background)element.inert=inert
      if(previousFocus?.isConnected)previousFocus.focus({preventScroll:true})
    }
  },[fullscreen])
  useEffect(()=>{
    setZoom(DEFAULT_MAP_SCALE*100)
    const canvas=canvasRef.current
    if(!canvas||!document)return
    setContextMenu(null);setSelected(false);setHasLocalEdits(false)
    reportEdits.current?.(personal)
    if(!personal)setHasLegacyCache(false)
    // jsdom has no layout engine; the real editor is covered by browser tests.
    if(/jsdom/i.test(navigator.userAgent)&&canvas.getBoundingClientRect().width===0)return
    let cancelled=false
    let detailClickTimer:number|undefined
    let observer:ResizeObserver|undefined
    let instance:MindMapInstance|undefined
    const generated=toEditorNode(document.root,'review',mapKind)
    const caseTopics=mapKind==='cases'?indexCaseTopics(document.root):new Map<string,string>()
    const baseline=contentSignature(generated)
    serverSignature.current=baseline
    const persistInstance=()=>{
      if(!instance||!personal)return
      const root=instance.getData()
      localStorage.setItem(currentStorageKey,JSON.stringify({savedAt:new Date().toISOString(),data:{root},baseline,
        edited:contentSignature(root)!==baseline}))
    }
    const start=async()=>{
      try{
        if(discardSaved.current){discardSaved.current=false;try{localStorage.removeItem(currentStorageKey);localStorage.removeItem(storageKey)}catch{/* Storage can be unavailable. */}}
        const [{default:MindMap},{default:Drag},{default:KeyboardNavigation},{default:Select},{default:TouchEvent},{default:ExportPlugin},{default:ExportXMind}]=await Promise.all([
          import('simple-mind-map'),
          import('simple-mind-map/src/plugins/Drag.js'),
          import('simple-mind-map/src/plugins/KeyboardNavigation.js'),
          import('simple-mind-map/src/plugins/Select.js'),
          import('simple-mind-map/src/plugins/TouchEvent.js'),
          import('simple-mind-map/src/plugins/Export.js'),
          import('simple-mind-map/src/plugins/ExportXMind.js'),
        ])
        if(cancelled)return
        MindMap.usePlugin(Drag).usePlugin(KeyboardNavigation).usePlugin(Select).usePlugin(TouchEvent).usePlugin(ExportPlugin).usePlugin(ExportXMind)
        if(!mindMapExtensionsReady){MindMap.extendNodeDataNoStylePropList(['kind','meta']);mindMapExtensionsReady=true}
        const readSaved=(key:string):SavedMap|null=>{
          try{return JSON.parse(localStorage.getItem(key)||'null')}catch{return null}
        }
        const {data:saved,recoverable}=chooseSavedMap(generated,readSaved(currentStorageKey),readSaved(storageKey))
        setHasLegacyCache(personal&&recoverable)
        const initial=personal&&saved?.root?withPreset(saved.root,'review',mapKind):generated
        instance=new MindMap({
          el:canvas,data:initial,readonly:!personal,disabledClipboard:!personal,layout:'logicalStructure',fit:false,
          enableShortcutOnlyWhenMouseInSvg:true,selectTextOnEnterEditText:true,
          enableAutoEnterTextEditWhenKeydown:true,autoEmptyTextWhenKeydownEnterEdit:false,
          defaultInsertSecondLevelNodeText:'新主题',defaultInsertBelowSecondLevelNodeText:'新主题',
          mousewheelAction:'move',mousewheelZoomActionReverse:false,
          themeConfig:{
            backgroundColor:'#f6f8f7',backgroundImage:'radial-gradient(#b8c6c1 0.7px, transparent 0.7px)',backgroundRepeat:'repeat',backgroundSize:'18px 18px',
            lineColor:'#b8c9c3',lineWidth:2,lineStyle:'straight',rootLineKeepSameInCurve:true,
            root:{fillColor:'#123f37',color:'#fff',fontSize:18,fontWeight:'bold',borderRadius:10,paddingX:18,paddingY:12},
            second:{fillColor:'#eef2f8',color:'#294a6a',fontSize:15,fontWeight:'bold',borderColor:'#b9c7d8',borderWidth:1,borderRadius:9,marginX:80,marginY:24},
            node:{fillColor:'#fff5e9',color:'#704013',fontSize:14,borderColor:'#e7bd8d',borderWidth:1,borderRadius:9,marginX:58,marginY:14},
          },
          errorHandler:(_:unknown,error:unknown)=>{console.error(error);setEditorError('导图操作失败，请重试')},
        }) as MindMapInstance
        editorRef.current=instance
        const editor=instance
        const focusInitialRoot=()=>{
          if(cancelled||!editor.renderer.root?.group?.node)return
          editor.off('node_tree_render_end',focusInitialRoot)
          focusMapRoot(editor,canvas)
        }
        editor.on('node_tree_render_end',focusInitialRoot)
        const syncEdits=()=>{
          if(!personal)return
          const edited=contentSignature(instance?.getData())!==serverSignature.current
          setHasLocalEdits(edited)
        }
        syncEdits()
        const persist=()=>{
          setSaveState('saving')
          if(saveTimerRef.current)window.clearTimeout(saveTimerRef.current)
          saveTimerRef.current=window.setTimeout(()=>{
            try{
              persistInstance()
              setSaveState('saved')
            }catch{setSaveState('error')}
          },250)
        }
        const onDataChange=()=>{if(personal){persist();syncEdits()}}
        const onViewChange=(value:{state:{scale:number}})=>setZoom(Math.round(value.state.scale*100))
        const onActive=(_:unknown,list:any[])=>{setSelected(Boolean(list?.length));setContextMenu(null)}
        const cancelCaseClick=()=>window.clearTimeout(detailClickTimer)
        const points=new Map<string,string>()
        const walk=(node:MindNode,parent?:string)=>{
          const id=node.kind==='test-point'?node.title.match(/^TP-\d+/)?.[0]:parent
          if(id)points.set(node.id,id)
          node.children.forEach(child=>walk(child,id))
        }
        if(mapKind==='plan')walk(document.root)
        const onCaseClick=(node:{getData:(key:string)=>unknown},event:MouseEvent)=>{
          cancelCaseClick()
          if(personal)return
          const uid=String(node.getData('uid'))
          const caseId=caseTopics.get(uid)
          const point=points.get(uid)
          if(point&&planHandler.current){planHandler.current(point);return}
          if(caseId)detailClickTimer=window.setTimeout(()=>{
            setDirectEdit(event.detail>1&&!!onMutate)
            setSelectedCaseId(caseId);setDetailsOpen(true)
          },event.detail>1?0:300)
        }
        const onContext=(event:MouseEvent)=>setContextMenu({x:Math.min(event.clientX,window.innerWidth-230),y:Math.min(event.clientY,window.innerHeight-170)})
        const closeMenu=()=>setContextMenu(null)
        instance.on('data_change',onDataChange)
        instance.on('view_data_change',onViewChange)
        instance.on('node_active',onActive)
        instance.on('node_click',onCaseClick)
        instance.on('node_dblclick',cancelCaseClick)
        instance.on('node_contextmenu',onContext)
        instance.on('draw_click',closeMenu)
        if(personal){
        instance.keyCommand.removeShortcut('Control+Enter')
        instance.keyCommand.removeShortcut('Control+Up')
        instance.keyCommand.removeShortcut('Control+Down')
        instance.keyCommand.addShortcut('Control+Enter',()=>instance?.execCommand('INSERT_PARENT_NODE'))
        instance.keyCommand.addShortcut('Shift+Enter',()=>{
          instance?.execCommand('INSERT_NODE',false)
          instance?.execCommand('UP_NODE')
          const node=instance?.renderer.activeNodeList[0]
          if(node)instance?.renderer.textEdit.show({node})
        })
        instance.keyCommand.addShortcut('Control+Del|Control+Backspace',()=>instance?.execCommand('REMOVE_CURRENT_NODE'))
        instance.keyCommand.addShortcut('Control+Shift+z',()=>instance?.execCommand('FORWARD'))
        instance.keyCommand.addShortcut('Control+s',()=>persist())
        instance.keyCommand.addShortcut('Alt+Up',()=>instance?.execCommand('UP_NODE'))
        instance.keyCommand.addShortcut('Alt+Down',()=>instance?.execCommand('DOWN_NODE'))
        instance.keyCommand.addShortcut('Control+/',()=>instance?.renderer.activeNodeList.forEach(node=>instance?.execCommand('SET_NODE_EXPAND',node,!node.getData('expand'))))
        instance.keyCommand.addShortcut('Control+0',()=>instance?.view.setScale(1))
        instance.keyCommand.addShortcut('Control+r',()=>instance?.renderer.setRootNodeCenter())
        instance.keyCommand.addShortcut('Spacebar',()=>{const node=instance?.renderer.activeNodeList[0];if(node)instance?.renderer.textEdit.show({node})})
        }
        observer=new ResizeObserver(()=>{
          if(!cancelled&&canvas.isConnected&&canvas.clientWidth&&canvas.clientHeight)instance?.resize()
        })
        observer.observe(canvas)
      }catch(error){console.error(error);if(!cancelled)setEditorError('可编辑导图加载失败，请刷新页面重试')}
    }
    start()
    return()=>{
      cancelled=true
      window.clearTimeout(detailClickTimer)
      observer?.disconnect()
      if(saveTimerRef.current)window.clearTimeout(saveTimerRef.current)
      try{persistInstance()}catch{/* Keep teardown safe when storage is unavailable. */}
      if(editorRef.current===instance)editorRef.current=null
      instance?.destroy()
    }
  },[document,runId,kind,resetKey,personal])
  useEffect(()=>{
    const refreshBounds=()=>{
      const canvas=canvasRef.current
      if(canvas?.isConnected&&canvas.clientWidth&&canvas.clientHeight)editorRef.current?.resize()
    }
    const frame=window.requestAnimationFrame(refreshBounds)
    window.addEventListener('scroll',refreshBounds,{passive:true})
    return()=>{window.cancelAnimationFrame(frame);window.removeEventListener('scroll',refreshBounds)}
  },[fullscreen])
  const isPlan=kind==='plan-map'
  const command=(name:string)=>{editorRef.current?.execCommand(name);setContextMenu(null)}
  const applyPreset=(next:ViewPreset)=>{
    setPreset(next)
    const editor=editorRef.current
    if(!editor)return
    try{
      const refocus=()=>{
        editor.off('node_tree_render_end',refocus)
        if(editor===editorRef.current&&canvasRef.current)focusMapRoot(editor,canvasRef.current)
      }
      editor.on('node_tree_render_end',refocus)
      editor.updateData(withPreset(editor.getData(),next,mapKind))
    }catch(error){console.error(error);setEditorError('视角切换失败，请重试')}
  }
  const restoreOriginal=()=>{
    if(!window.confirm('放弃本机的导图修改，恢复为服务端生成的原始导图？'))return
    discardSaved.current=true
    setHasLocalEdits(false)
    setResetKey(value=>value+1)
  }
  const saveNow=()=>{
    try{
      const root=editorRef.current?.getData()
      if(!root)return
      localStorage.setItem(currentStorageKey,JSON.stringify({savedAt:new Date().toISOString(),data:{root},baseline:serverSignature.current,
        edited:contentSignature(root)!==serverSignature.current}));setSaveState('saved')
    }catch{setSaveState('error')}
  }
  const recoverLegacy=()=>{
    if(hasLocalEdits&&!window.confirm('用旧版缓存替换当前本机编辑稿？'))return
    try{
      const saved:SavedMap=JSON.parse(localStorage.getItem(storageKey)||'null')
      if(!editorRef.current||!saved?.data?.root)return
      editorRef.current.updateData(withPreset(saved.data.root,preset,mapKind))
      saveNow()
      setHasLocalEdits(true)
    }catch{setSaveState('error')}
  }
  const downloadCurrent=async()=>{
    if(!editorRef.current||!document)return
    setExporting(true);setEditorError('')
    try{await editorRef.current.export('xmind',true,document.title.replace(/[\\/:*?"<>|]/g,'-'))}
    catch{setEditorError('XMind 导出失败，请重试')}
    finally{setExporting(false)}
  }
  return <section ref={panelRef} className={`panel mindmap-panel${fullscreen?' is-fullscreen':''}`} role={fullscreen?'dialog':undefined} aria-modal={fullscreen?true:undefined} aria-label={fullscreen?`${isPlan?'测试计划':'测试用例'}思维导图全屏浏览`:undefined}>
    <div className="mindmap-toolbar"><div><span className="eyebrow">EDITABLE XMIND VIEW</span><h2>{isPlan?'测试计划思维导图':'测试用例思维导图'}</h2><p>{personal?'自由批注仅保存在本机，可单独导出。':isPlan?(onPlan?'点击测试点修订计划，原版保留。':'查看已生成的计划。'):'单击查看详情，双击编辑正式用例。'}</p></div><div className="map-actions">
      <button ref={fullscreenButtonRef} className="map-text-button map-fullscreen-button" disabled={!document} aria-pressed={fullscreen} onClick={toggleFullscreen}>{fullscreen?<Minimize2 size={16}/>:<Maximize2 size={16}/>}<span>{fullscreen?'退出全屏':'全屏浏览'}</span></button>
      <button className="map-text-button" aria-pressed={personal} onClick={()=>{setPersonal(!personal);setShowShortcuts(false);setPreset('review')}}>{personal?'返回正式导图':'自由批注'}</button>
      {personal&&<button className="map-text-button" onClick={()=>setShowShortcuts(value=>!value)} aria-expanded={showShortcuts}><Keyboard size={16}/><span>快捷键</span></button>}
      <button aria-label="缩小" onClick={()=>editorRef.current?.view.narrow()}><ZoomOut size={17}/></button><span>{zoom}%</span><button aria-label="放大" onClick={()=>editorRef.current?.view.enlarge()}><ZoomIn size={17}/></button>
      <button aria-label="适应画布" title="恢复 60% 并定位根标题" onClick={()=>{if(editorRef.current&&canvasRef.current)focusMapRoot(editorRef.current,canvasRef.current)}}><Focus size={17}/></button>
      {!personal&&!isPlan&&document&&<button className="map-text-button" aria-pressed={detailsOpen} onClick={()=>{setDirectEdit(false);setDetailsOpen(value=>!value)}}><FileText size={16}/>用例详情</button>}
      <button className="button accent map-download" disabled={!document||exporting} onClick={downloadCurrent}><Download size={16}/>{exporting?'正在导出':personal?'下载批注 XMind':'下载当前 XMind'}</button>
    </div></div>
    {document&&<div className="editor-commandbar">
      {personal?<><button disabled={!selected} onClick={()=>command('INSERT_CHILD_NODE')} title="Tab"><CornerDownRight size={15}/>子主题</button>
      <button disabled={!selected} onClick={()=>command('INSERT_NODE')} title="Enter"><ListPlus size={15}/>同级主题</button>
      <span className="editor-divider"/>
      <button onClick={()=>command('BACK')} title="Ctrl/⌘ + Z"><Undo2 size={15}/>撤销</button>
      <button onClick={()=>command('FORWARD')} title="Ctrl/⌘ + Shift + Z"><Redo2 size={15}/>重做</button>
      <button disabled={!selected} className="danger" onClick={()=>command('REMOVE_NODE')} title="Delete"><Trash2 size={15}/>删除</button>
      {hasLocalEdits&&<button onClick={restoreOriginal} title="放弃本机修改"><RotateCcw size={15}/>恢复原始导图</button>}
      {hasLegacyCache&&<button onClick={recoverLegacy} title="旧版缓存可能包含编辑内容">恢复旧版缓存</button>}
      <span className="editor-spacer"/><span className={`save-state ${saveState}`}>{saveState==='saving'?'正在保存…':saveState==='error'?'保存失败':hasLocalEdits?'本机修改已自动保存':'无本机内容修改'}</span>
      <button onClick={saveNow}><Save size={15}/>保存</button>
      </>:<><span className="save-state">无本机内容修改</span><span className="editor-spacer"/></>}
      <div className="view-presets" role="group" aria-label="评审视角切换">
        {(['outline','review','full'] as ViewPreset[]).map(item=><button key={item} aria-pressed={preset===item} title={item==='outline'?(isPlan?'查看范围与模块':'只看模块与测试点'):item==='review'?(isPlan?'显示测试点标题，收起测试点详情':'展开用例内容，追溯与风险折叠'):'展开全部节点'} onClick={()=>applyPreset(item)}>{PRESET_LABELS[item]}</button>)}
      </div>
    </div>}
    {personal&&<div className="map-notice" role="status"><AlertCircle size={14}/>批注模式 · 不影响测试计划、用例清单及正式下载。修改正式内容请先返回正式导图。</div>}
    {showShortcuts&&<div className="shortcut-sheet" role="region" aria-label="XMind 快捷键说明">
      <b>XMind 常用操作</b><span><kbd>Tab</kbd> 子主题</span><span><kbd>Enter</kbd> 后置同级主题</span><span><kbd>Shift Enter</kbd> 前置同级主题</span><span><kbd>Ctrl/⌘ Enter</kbd> 父主题</span><span><kbd>Space / F2</kbd> 编辑</span><span><kbd>Delete</kbd> 删除分支</span><span><kbd>Ctrl/⌘ Delete</kbd> 仅删除当前主题</span><span><kbd>Ctrl/⌘ Z</kbd> 撤销</span><span><kbd>Ctrl/⌘ Shift Z</kbd> 重做</span><span><kbd>Ctrl/⌘ S</kbd> 保存</span><span><kbd>Alt ↑/↓</kbd> 上下移动</span><span><kbd>Ctrl/⌘ /</kbd> 折叠/展开</span><span><kbd>Ctrl/⌘ +/-</kbd> 缩放</span><span><kbd>方向键</kbd> 节点导航</span>
    </div>}
    {editorError&&<div className="map-error"><AlertCircle size={15}/>{editorError}<button onClick={()=>setEditorError('')}><X size={14}/></button></div>}
    {document
      ? <div className="map-workspace"><div className="mindmap-canvas" ref={canvasRef} aria-label={`可编辑思维导图画布：${document.title}`} onContextMenu={event=>{
          event.preventDefault()
          if(personal&&editorRef.current?.renderer.activeNodeList.length)setContextMenu({x:Math.min(event.clientX,window.innerWidth-230),y:Math.min(event.clientY,window.innerHeight-170)})
        }}/>
        {!isPlan&&detailsOpen&&<CaseDetails startEditing={directEdit} key={selectedCaseId} item={cases.find(item=>item.id===selectedCaseId)} selectedId={selectedCaseId} error={caseLoadError||(selectedCaseId&&cases.length&&!cases.some(item=>item.id===selectedCaseId)?'该节点没有对应的正式用例':'')} onClose={()=>setDetailsOpen(false)} onMutate={onMutate}/>}
      </div>
      : <Empty label={isPlan?'测试计划导图尚未生成':'测试用例导图将在批准并生成后显示'}/>}
    {contextMenu&&<div className="mindmap-context-menu" style={{left:contextMenu.x,top:contextMenu.y}} role="menu">
      <button role="menuitem" onClick={()=>command('INSERT_CHILD_NODE')}><CornerDownRight size={14}/>添加子主题 <kbd>Tab</kbd></button>
      <button role="menuitem" onClick={()=>command('INSERT_NODE')}><ListPlus size={14}/>添加同级主题 <kbd>Enter</kbd></button>
      <button role="menuitem" onClick={()=>{const node=editorRef.current?.renderer.activeNodeList[0];if(node)editorRef.current?.renderer.textEdit.show({node});setContextMenu(null)}}><Keyboard size={14}/>编辑文字 <kbd>Space</kbd></button>
      <button role="menuitem" className="danger" onClick={()=>command('REMOVE_NODE')}><Trash2 size={14}/>删除分支 <kbd>Del</kbd></button>
    </div>}
  </section>
}

export function toEditorNode(node:MindNode,preset:ViewPreset='review',map:'plan'|'cases'='cases'):EditorNode {
  const styles:Record<string,Record<string,unknown>>={
    root:{fillColor:'#123f37',color:'#fff',borderColor:'#123f37',fontWeight:'bold',fontSize:18,paddingX:18,paddingY:12},
    section:{fillColor:'#e7f1ed',borderColor:'#a7c3b9',color:'#204f44',fontWeight:'bold'},
    module:{fillColor:'#eef2f8',borderColor:'#b9c7d8',color:'#294a6a',fontWeight:'bold'},
    'test-point':{fillColor:'#fff5e9',borderColor:'#e7bd8d',color:'#704013',fontWeight:'bold'},
    'test-case':{fillColor:'#fff5e9',borderColor:'#e7bd8d',color:'#704013',fontWeight:'bold'},
    group:{fillColor:'#f1edf7',borderColor:'#c9bbdc',color:'#5e467b'},
    preconditions:{fillColor:'#f3f7fb',borderColor:'#c3d3e2',color:'#35577a',fontWeight:'bold'},
    precondition:{fillColor:'#f3f7fb',borderColor:'#c3d3e2',color:'#35577a'},
    'data-group':{fillColor:'#f3f7fb',borderColor:'#c3d3e2',color:'#35577a',fontWeight:'bold'},
    data:{fillColor:'#fff',borderColor:'#d6dfdb',color:'#4d5a56'},
    step:{fillColor:'#eef6f2',borderColor:'#bdd6cc',color:'#315c50'},
    expected:{fillColor:'#e8f4ed',borderColor:'#a8ceb9',color:'#275b3d'},
    trace:{fillColor:'#f1f3f2',borderColor:'#ccd4d1',color:'#5b6663'},
    'trace-detail':{fillColor:'#f7f8f8',borderColor:'#dde2e0',color:'#66706d'},
    exclusion:{fillColor:'#fff0ef',borderColor:'#e5b8b4',color:'#7d3833'},
    issue:{fillColor:'#fff0ef',borderColor:'#e5b8b4',color:'#7d3833'},
    detail:{fillColor:'#fff',borderColor:'#d6dfdb',color:'#4d5a56'},
  }
  const badge=node.meta?.priority||node.meta?.risk
  return {data:{text:node.title,uid:node.id,kind:node.kind,meta:node.meta||{},note:node.note||undefined,tag:badge?[String(badge).toUpperCase()]:undefined,expand:shouldExpand(node.kind,preset,map),...(styles[node.kind]||{})},children:(node.children||[]).map(child=>toEditorNode(child,preset,map))}
}

function CaseDetails({item,selectedId,error,onClose,onMutate,points,startEditing=false}:{points?:Point[];startEditing?:boolean;item?:TestCase;selectedId:string|null;error?:string;onClose:()=>void;onMutate?:CaseMutationHandler}){
  const creating=item?.id.startsWith('TP-')
  const [editing,setEditing]=useState(false)
  const [draft,setDraft]=useState<TestCase|null>(null)
  const [dataRows,setDataRows]=useState<{key:string;type:string;value:string}[]>([])
  const [pending,setPending]=useState(false)
  const [operationError,setOperationError]=useState('')
  const dialogRef=useRef<HTMLDialogElement>(null)
  useEffect(()=>{
    const dialog=dialogRef.current
    if(dialog&&!dialog.open){
      if(typeof dialog.showModal==='function')dialog.showModal()
      else dialog.setAttribute('open','')
    }
    return()=>{if(dialog?.open&&typeof dialog.close==='function')dialog.close()}
  },[])
  const startEdit=()=>{
    if(!item)return
    setDraft({...item,steps:item.steps.map(step=>({...step}))})
    setDataRows(Object.entries(item.testData||{}).map(([key,value])=>({
      key,type:typeof value==='string'?'string':typeof value==='number'?'number':typeof value==='boolean'?'boolean':'json',
      value:typeof value==='string'?value:JSON.stringify(value),
    })))
    setOperationError('');setEditing(true)
  }
  useEffect(()=>{if(startEditing&&item)startEdit()},[startEditing,item?.id])
  const requestClose=()=>{
    if(pending)return
    if(editing&&!window.confirm('放弃未保存的修改？'))return
    onClose()
  }
  const perform=async(remove=false,draftOnly=false)=>{
    if(!item||!onMutate||pending)return
    if(remove&&!window.confirm(`确认删除 ${item.id}？此操作将更新正式用例与导出文件，可能产生覆盖缺口。`))return
    setPending(true);setOperationError('')
    try{
      if(remove)await onMutate(item.id)
      else if(draft){
        const entries=dataRows.map(row=>{
          if(!row.key.trim())throw new Error('测试数据名称不能为空')
          const value=row.type==='string'?row.value:JSON.parse(row.value)
          if(row.type==='number'&&(typeof value!=='number'||!Number.isFinite(value)))throw new Error(`${row.key} 必须是有效数值`)
          if(row.type==='boolean'&&typeof value!=='boolean')throw new Error(`${row.key} 必须是布尔值`)
          return [row.key,value] as const
        })
        if(new Set(entries.map(([key])=>key)).size!==entries.length)throw new Error('测试数据名称不能重复')
        const testData=Object.fromEntries(entries)
        const {title,priority,modulePath,preconditions,steps,risk,tags}=draft
        await onMutate(creating?draft.testPointId:item.id,{title,priority,modulePath,preconditions,steps,risk,tags,testData},draftOnly)
      }
      onClose()
    }catch(e){setOperationError((e as Error).message)}
    finally{setPending(false)}
  }
  const update=(changes:Partial<TestCase>)=>setDraft(d=>d?{...d,...changes}:d)
  const lines=(value:string)=>value.split('\n').map(s=>s.trim()).filter(Boolean)
  return <dialog ref={dialogRef} className="case-details-dialog" aria-label="正式测试用例详情" onCancel={e=>{e.preventDefault();requestClose()}}>
    <header className="case-details-header">
      <div><h3>{creating?'新增用例':editing?'编辑用例':'用例详情'}</h3><small>{item?.id||'正式测试用例'} · {editing?'保存草稿不影响正式版本；保存修改时校验并发布':'已校验的正式用例'}</small></div>
      <button aria-label="关闭用例详情" disabled={pending} onClick={requestClose}><X size={20}/></button>
    </header>
    <div className="case-dialog-body">{error?<p role="alert" className="case-detail-error">无法读取正式用例：{error}</p>:!item?
      <p className="case-detail-empty">{selectedId?'正在读取用例详情…':'单击一条测试用例查看完整前置条件、步骤和预期结果。'}</p>:
      editing&&draft?<div className="case-edit-form">
        {creating&&points&&<label className="field"><span>已批准测试点</span><select value={draft.testPointId} onChange={e=>{
          const p=points.find(x=>x.id===e.target.value)!
          if(!window.confirm('切换测试点将按新测试点重置标题、前置条件、风险和步骤，是否继续？'))return
          update({testPointId:p.id,requirementRefs:p.requirementRefs,title:p.title,preconditions:p.preconditions,modulePath:p.modulePath,risk:[p.risk],tags:p.testTypes,steps:[{action:'',expected:p.oracle}]})
        }}>{points.map(p=><option key={p.id} value={p.id}>{p.id} {p.title}</option>)}</select></label>}
        <label className="field"><span>用例标题</span><input value={draft.title} onChange={e=>update({title:e.target.value})}/></label>
        <div className="case-form-row"><label className="field"><span>优先级</span><select value={draft.priority} onChange={e=>update({priority:e.target.value})}>{['P0','P1','P2','P3'].map(p=><option key={p}>{p}</option>)}</select></label>
          <label className="field"><span>模块路径（以 / 分隔）</span><input value={draft.modulePath.join(' / ')} onChange={e=>update({modulePath:e.target.value.split('/').map(v=>v.trim())})}/></label></div>
        <p className="case-detail-module">测试点 {draft.testPointId} · 需求 {draft.requirementRefs.join('、')}</p>
        <label className="field"><span>前置条件（每行一条）</span><textarea key={draft.testPointId} defaultValue={draft.preconditions.join('\n')} onChange={e=>update({preconditions:lines(e.target.value)})}/></label>
        <div className="case-step-heading"><h4>测试数据</h4><button className="button secondary" onClick={()=>setDataRows(rows=>[...rows,{key:'',type:'string',value:''}])}><Plus size={15}/>添加数据</button></div>
        {dataRows.map((row,i)=><div className="case-data-row" key={i}>
          <label className="field"><span>名称 {i+1}</span><input value={row.key} onChange={e=>setDataRows(rows=>rows.map((r,j)=>j===i?{...r,key:e.target.value}:r))}/></label>
          <label className="field"><span>类型 {i+1}</span><select value={row.type} onChange={e=>setDataRows(rows=>rows.map((r,j)=>j===i?{...r,type:e.target.value}:r))}><option value="string">文本</option><option value="number">数值</option><option value="boolean">布尔值</option><option value="json">对象 / 数组 / 空值</option></select></label>
          <label className="field"><span>值 {i+1}</span>{row.type==='boolean'?<select value={row.value} onChange={e=>setDataRows(rows=>rows.map((r,j)=>j===i?{...r,value:e.target.value}:r))}><option value="true">true</option><option value="false">false</option></select>:<input value={row.value} onChange={e=>setDataRows(rows=>rows.map((r,j)=>j===i?{...r,value:e.target.value}:r))}/>}</label>
          <button className="case-danger" aria-label={`删除测试数据 ${i+1}`} onClick={()=>setDataRows(rows=>rows.filter((_,j)=>j!==i))}><Trash2 size={15}/></button>
        </div>)}
        <div className="case-step-heading"><h4>操作步骤与预期结果</h4><button className="button secondary" onClick={()=>update({steps:[...draft.steps,{action:'',expected:''}]})}><Plus size={15}/>添加步骤</button></div>
        {draft.steps.map((step,i)=><section className="case-edit-step" key={i}>
          <div className="case-step-heading"><b>步骤 {i+1}</b><button className="case-danger" disabled={draft.steps.length===1} onClick={()=>update({steps:draft.steps.filter((_,index)=>index!==i)})}><Trash2 size={14}/>删除步骤</button></div>
          <div className="case-form-row">{(['action','expected'] as const).map(field=><label className="field" key={field}><span>{field==='action'?'操作':'预期'} {i+1}</span><textarea aria-label={`${field==='action'?'操作':'预期'} ${i+1}`} value={step[field]} onChange={e=>update({steps:draft.steps.map((value,index)=>index===i?{...value,[field]:e.target.value}:value)})}/></label>)}</div>
        </section>)}
        <div className="case-form-row"><label className="field"><span>风险（每行一条）</span><textarea key={draft.testPointId} defaultValue={draft.risk.join('\n')} onChange={e=>update({risk:lines(e.target.value)})}/></label><label className="field"><span>标签（每行一条）</span><textarea key={draft.testPointId} defaultValue={draft.tags.join('\n')} onChange={e=>update({tags:lines(e.target.value)})}/></label></div>
      </div>:
      <div className="case-detail-content">
        <div className="case-detail-identifiers"><code>{item.id}</code><span className={`priority ${item.priority}`}>{item.priority}</span></div>
        <h4>{item.title}</h4>
        <p className="case-detail-module">{item.modulePath.join(' / ')}</p>
        <section><h5>前置条件</h5>{item.preconditions?.length?<ul>{item.preconditions.map((text,i)=><li key={i}>{text}</li>)}</ul>:<p>无额外前置条件</p>}</section>
        {Object.keys(item.testData||{}).length>0&&<section><h5>测试数据</h5><dl>{Object.entries(item.testData).map(([key,value])=><div key={key}><dt>{key}</dt><dd>{JSON.stringify(value)}</dd></div>)}</dl></section>}
        <section><h5>操作步骤与预期结果</h5><ol className="case-detail-steps">{item.steps.map((step,i)=><li key={i}><p><b>操作</b>{step.action}</p><p className="case-expected"><b>预期</b>{step.expected}</p></li>)}</ol></section>
        <details><summary>追溯与风险</summary><p>{item.testPointId} · {item.requirementRefs.join('、')}</p>{item.risk?.length>0&&<p>风险：{item.risk.join('、')}</p>}{item.tags?.length>0&&<p>标签：{item.tags.join('、')}</p>}</details>
      </div>}</div>
    {operationError&&<p role="alert" className="case-detail-error">{operationError}</p>}
    <footer className="case-dialog-footer">
      {item&&onMutate&&!creating&&<button className="case-danger" disabled={pending} onClick={()=>void perform(true)}><Trash2 size={17}/>删除用例</button>}
      <span className="editor-spacer"/>
      <button className="button secondary" disabled={pending} onClick={requestClose}>{editing?'取消':'关闭'}</button>
      {item&&onMutate&&editing&&<button className="button secondary" disabled={pending} onClick={()=>void perform(false,true)}>保存草稿</button>}
      {item&&onMutate&&(editing?<button className="button primary" disabled={pending} onClick={()=>void perform()}><Save size={16}/>{pending?'正在保存…':creating?'确认新增':'保存修改'}</button>:<button className="button primary" disabled={pending} onClick={startEdit}><FileText size={16}/>编辑用例</button>)}
    </footer>
  </dialog>
}

function CasesPanel({cases,query,setQuery,error,onMutate}:{cases:TestCase[];query:string;setQuery:(v:string)=>void;error:string;onMutate?:CaseMutationHandler}) {
  const [selectedId,setSelectedId]=useState<string|null>(null)
  const [operationError,setOperationError]=useState('')
  const [pendingId,setPendingId]=useState<string|null>(null)
  const item=cases.find(item=>item.id===selectedId)
  const remove=async(item:TestCase)=>{
    if(!onMutate||pendingId||!window.confirm(`确认删除 ${item.id}？删除后会同步更新导图和下载文件，可能产生覆盖缺口。`))return
    setPendingId(item.id);setOperationError('')
    try{await onMutate(item.id);setSelectedId(null)}catch(e){setOperationError((e as Error).message)}finally{setPendingId(null)}
  }
  return <section className="panel cases-panel"><div className="case-toolbar"><div><h2>结构化测试用例</h2><p>{cases.length} 条当前可见用例</p></div><label className="search"><Search size={16}/><input value={query} onChange={e=>setQuery(e.target.value)} placeholder="搜索 ID、标题或模块"/></label></div>
    {operationError&&<p role="alert" className="case-detail-error">{operationError}</p>}
    {error?<p role="alert" className="case-detail-error">无法读取正式用例：{error}</p>:cases.length?<div className="case-list-workspace"><div className="table-wrap"><table><thead><tr><th>ID</th><th>用例标题</th><th>模块</th><th>优先级</th><th>追溯</th><th>步骤</th>{onMutate&&<th>操作</th>}</tr></thead><tbody>{cases.map(item=><tr key={item.id} className={item.id===selectedId?'case-row-selected':''} onClick={()=>setSelectedId(item.id)}><td><code>{item.id}</code></td><td><button className="case-title-button" onClick={()=>setSelectedId(item.id)}>{item.title}</button><small>{item.testPointId}</small></td><td>{item.modulePath?.join(' / ')}</td><td><span className={`priority ${item.priority}`}>{item.priority}</span></td><td>{item.requirementRefs?.join(', ')}</td><td>{item.steps?.length || 0}</td>{onMutate&&<td><button className="case-danger" disabled={!!pendingId} aria-label={`删除 ${item.id}`} onClick={e=>{e.stopPropagation();void remove(item)}}><Trash2 size={14}/></button></td>}</tr>)}</tbody></table></div>{item&&<CaseDetails key={item.id} item={item} selectedId={selectedId} onClose={()=>setSelectedId(null)} onMutate={onMutate}/>}</div>:<Empty label="暂无匹配的测试用例"/>}</section>
}

function Empty({label}:{label:string}) { return <div className="empty"><FileText size={28}/><p>{label}</p></div> }

function CreateRun({projects,projectId,health,onClose,onCreated}:{projects:Project[];projectId:string;health:Health|null;onClose:()=>void;onCreated:(run:Run)=>void}) {
  const [title,setTitle]=useState(''); const [requirement,setRequirement]=useState(''); const [project,setProject]=useState(projectId||projects[0]?.id||''); const [engine,setEngine]=useState<Engine>(health?.defaultEngine??(health?.codexAvailable?'codex':'model-api')); const [saving,setSaving]=useState(false); const [error,setError]=useState('')
  const engineReady=engine==='qoder'?health?.qoderInstalled:engine==='codex'?health?.codexAvailable:health?.modelApiAvailable
  const [reading,setReading]=useState(false)
  const importFile=(file:File)=>{
    if(!/\.(md|txt)$/i.test(file.name)){setError('仅支持 .md 或 .txt 文件');return}
    if(file.size>800004){setError('需求内容不能超过 200000 字');return}
    if(requirement.trim()&&!window.confirm('用文件内容替换当前需求？'))return
    setReading(true);setError('')
    const reader=new FileReader()
    reader.onloadend=()=>{
      setReading(false)
      if(reader.error||!reader.result){setError('文件为空或无法读取');return}
      let text:string
      try{text=new TextDecoder('utf-8',{fatal:true}).decode(reader.result as ArrayBuffer)}
      catch{setError('请导入 UTF-8 文本文件');return}
      if(!text.trim()||text.includes('\0')){setError('请导入非空文本文件');return}
      if([...text.trim()].length>200000){setError('需求内容不能超过 200000 字');return}
      setRequirement(text)
      setTitle(current=>current.trim()?current:file.name.replace(/\.[^.]+$/,'').slice(0,120))
    }
    reader.readAsArrayBuffer(file)
  }
  const submit=async()=>{setSaving(true);setError('');try{const run=await api<Run>('/api/runs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({projectId:project||projects[0]?.id,title,requirement,engine})});onCreated(run)}catch(e){setError((e as Error).message)}finally{setSaving(false)}}
  return <div className="modal-backdrop" onMouseDown={e=>{if(e.target===e.currentTarget)onClose()}}><div className="modal create-run"><div className="modal-head"><div><span className="eyebrow">NEW RUN</span><h2>创建用例生成运行</h2><p>粘贴需求或导入本地 UTF-8 文本，确认内容后创建运行。分析完成后会先让你确认测试设计。</p></div><button onClick={onClose}><X size={19}/></button></div>
    <label className="field"><span>所属项目</span><select value={project} onChange={e=>setProject(e.target.value)}>{projects.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
    <label className="field"><span>运行名称</span><input value={title} onChange={e=>setTitle(e.target.value)} placeholder="例如：登录与权限变更"/></label>
    <label className="field"><span>生成引擎</span><select value={engine} onChange={e=>setEngine(e.target.value as Engine)}>
      <option value="qoder" disabled={!health?.qoderInstalled}>Qoder CLI · Auto{health?.qoderInstalled?'':'（未安装）'}</option>
      <option value="codex" disabled={!health?.codexAvailable}>Codex CLI{health?.codexAvailable?'':'（不可用）'}</option>
      <option value="model-api" disabled={!health?.modelApiAvailable}>平台模型 API{health?.modelApiAvailable?`（${health.modelApiModel}）`:'（未配置）'}</option>
    </select></label>
    <label className="field"><span>导入需求文件（.md / .txt）</span>
      <input type="file" accept=".md,.txt" disabled={reading||saving} onChange={e=>{
        const file=e.currentTarget.files?.[0];e.currentTarget.value=''
        if(file)importFile(file)
      }}/>
    </label>
    <label className="field"><span>需求内容</span><textarea disabled={reading} value={requirement} onChange={e=>setRequirement(e.target.value)} placeholder="粘贴 PRD、验收标准、接口约束或补充说明…"/></label>
    {error&&<div className="field-error">{error}</div>}
    {!engineReady&&<div className="field-error">当前生成引擎不可用；请安装所选 CLI 或在模型设置中配置 API。</div>}
    <div className="modal-actions"><button className="button secondary" onClick={onClose}>取消</button><button className="button accent" disabled={reading||saving||!engineReady||title.trim().length<1||requirement.trim().length<10} onClick={submit}>创建运行<ArrowRight size={16}/></button></div>
  </div></div>
}

function NewProjectModal({onClose,onCreated}:{onClose:()=>void;onCreated:(id:string)=>void}) {
  const [name,setName]=useState(''); const [saving,setSaving]=useState(false); const [error,setError]=useState('')
  const submit=async()=>{setSaving(true);setError('');try{const project=await api<Project>('/api/projects',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name})});onCreated(project.id)}catch(e){setError((e as Error).message)}finally{setSaving(false)}}
  return <div className="modal-backdrop" onMouseDown={e=>{if(e.target===e.currentTarget)onClose()}}><div className="modal"><div className="modal-head"><div><span className="eyebrow">NEW PROJECT</span><h2>新建项目</h2><p>运行会归入所选项目，最近运行列表只显示当前项目的运行。</p></div><button onClick={onClose}><X size={19}/></button></div>
    <label className="field"><span>项目名称</span><input autoFocus value={name} onChange={e=>setName(e.target.value)} placeholder="例如：支付与结算"/></label>
    {error&&<div className="field-error">{error}</div>}
    <div className="modal-actions"><button className="button secondary" onClick={onClose}>取消</button><button className="button accent" disabled={saving||name.trim().length<1} onClick={submit}>创建项目<ArrowRight size={16}/></button></div>
  </div></div>
}

function ModelSettingsModal({health,onEngine,onClose,onSaved}:{health:Health|null;onEngine:(engine:Engine)=>void;onClose:()=>void;onSaved:(value:ModelSettings)=>void}) {
  const [engine,setEngine]=useState<Engine>(health?.defaultEngine??(health?.codexAvailable?'codex':'model-api'))
  const [engineMessage,setEngineMessage]=useState('')
  const configure=async(saveDefault:boolean)=>{
    setBusy(true);setEngineMessage('')
    try{
      if(!saveDefault&&engine==='qoder')await api('/api/settings/qoder/status')
      if(saveDefault){
        await api('/api/settings/engine',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({engine})})
        onEngine(engine)
      }
      setEngineMessage(saveDefault?'新运行默认使用 '+engineName(engine):'Qoder CLI 已登录 · Auto')
    }catch(e){setEngineMessage((e as Error).message)}finally{setBusy(false)}
  }
  const [value,setValue]=useState<ModelSettings>({provider:'openai-compatible',baseUrl:'',model:'',requiresApiKey:true,temperature:.2,maxTokens:12000,timeoutSeconds:180,hasApiKey:false,configured:false})
  const [apiKey,setApiKey]=useState('');const [clearApiKey,setClearApiKey]=useState(false);const [busy,setBusy]=useState(false);const [message,setMessage]=useState('');const [error,setError]=useState('')
  useEffect(()=>{api<ModelSettings>('/api/settings/model').then(setValue).catch(e=>setError(e.message))},[])
  const payload=()=>({...value,apiKey:apiKey||undefined,clearApiKey})
  const save=async()=>{setBusy(true);setError('');setMessage('');try{const saved=await api<ModelSettings>('/api/settings/model',{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload())});setValue(saved);setApiKey('');setClearApiKey(false);setMessage('设置已保存到本机');onSaved(saved)}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  const test=async()=>{setBusy(true);setError('');setMessage('');try{const result=await api<{ok:boolean;model:string}>('/api/settings/model/test',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload())});setMessage(result.ok?`连接成功：${result.model}`:'模型响应未通过连接检查')}catch(e){setError((e as Error).message)}finally{setBusy(false)}}
  return <div className="modal-backdrop" onMouseDown={e=>{if(e.target===e.currentTarget)onClose()}}><div className="modal settings-modal"><div className="modal-head"><div><span className="eyebrow">MODEL SETTINGS</span><h2>模型设置</h2><p>只影响新运行，历史任务继续使用原引擎。</p></div><button aria-label="关闭设置" onClick={onClose}><X size={19}/></button></div>
    <label className="field"><span>默认生成引擎</span>
      <select disabled={busy} value={engine} onChange={e=>{setEngine(e.target.value as Engine);setEngineMessage('')}}>
        <option value="qoder">Qoder CLI · Auto</option>
        <option value="codex">Codex CLI</option>
        <option value="model-api">平台模型 API</option>
      </select>
    </label>
    {engine==='qoder'&&<p className="settings-note">{health?.qoderInstalled?'使用本机 Qoder 账号和额度，无需填写 API Key。':'请安装 @qoder-ai/qodercli。'} 未登录时请执行 qodercli login。</p>}
    {engineMessage&&<p role="status" className="settings-note">{engineMessage}</p>}
    <div className="modal-actions">
      {engine==='qoder'&&<button className="button secondary" disabled={busy} onClick={()=>configure(false)}>检查登录</button>}
      <button className="button primary" disabled={busy||!health||(engine==='codex'&&!health.codexAvailable)||(engine==='model-api'&&!health.modelApiAvailable)} onClick={()=>configure(true)}>设为默认引擎</button>
    </div>
    <h3>模型 API 设置</h3>
    <div className="settings-note"><Server size={17}/><span>Base URL 示例：<code>https://api.openai.com/v1</code>。平台只会请求 <code>/chat/completions</code>。</span></div>
    <label className="field"><span>API Base URL</span><input value={value.baseUrl} onChange={e=>setValue({...value,baseUrl:e.target.value})} placeholder="https://api.example.com/v1"/></label>
    <label className="field"><span>模型名称</span><input value={value.model} onChange={e=>setValue({...value,model:e.target.value})} placeholder="model-name"/></label>
    <label className="field"><span>API Key</span><div className="secret-input"><KeyRound size={16}/><input type="password" autoComplete="new-password" value={apiKey} onChange={e=>{setApiKey(e.target.value);setClearApiKey(false)}} placeholder={value.hasApiKey?'已保存；留空表示不修改':'填写 API Key'}/></div></label>
    <label className="checkbox-field"><input type="checkbox" checked={value.requiresApiKey} onChange={e=>setValue({...value,requiresApiKey:e.target.checked})}/><span>该服务需要 Bearer API Key</span></label>
    {value.hasApiKey&&<label className="checkbox-field danger-text"><input type="checkbox" checked={clearApiKey} onChange={e=>setClearApiKey(e.target.checked)}/><span>保存时清除已存 API Key</span></label>}
    <div className="settings-grid"><label className="field"><span>Temperature</span><input type="number" min="0" max="1" step="0.1" value={value.temperature} onChange={e=>setValue({...value,temperature:Number(e.target.value)})}/></label><label className="field"><span>最大输出 Tokens</span><input type="number" min="1000" max="64000" value={value.maxTokens} onChange={e=>setValue({...value,maxTokens:Number(e.target.value)})}/></label><label className="field"><span>超时（秒）</span><input type="number" min="10" max="600" value={value.timeoutSeconds} onChange={e=>setValue({...value,timeoutSeconds:Number(e.target.value)})}/></label></div>
    {message&&<div className="settings-success">{message}</div>}{error&&<div className="field-error">{error}</div>}
    <div className="modal-actions"><button className="button secondary" disabled={busy||!value.baseUrl||!value.model} onClick={test}>测试连接</button><button className="button accent" disabled={busy||!value.baseUrl||!value.model} onClick={save}>{busy?'处理中…':'保存设置'}</button></div>
  </div></div>
}
