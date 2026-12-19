import { useEffect, useState } from 'react'
import { AlertCircle, CheckCircle2, FileText, Search } from 'lucide-react'
import './requirements.css'

type Link = {id:string; title:string}
type Item = Link & {
  line:number; statement?:string; acceptanceCriteria?:string; risk?:string; sourceRefs?:string
  lines:number[]; reasons:string[]; questions:string[]; points:Link[]; cases:Link[]
}
type Inventory = {
  items:Item[]; source:string; analysis:string; warnings:string[]
  questions:{id:string; question?:string; title?:string; critical?:string; status?:string; answer?:string; relatedRequirements?:string}[]
  hasPlan:boolean; hasCases:boolean; awaitingInput:boolean
}
type Props = {runId:string; updated:string; draft:boolean}

export function RequirementPanel({runId, updated, draft}:Props) {
  const [data,setData] = useState<Inventory>()
  const [error,setError] = useState(false)
  const [attempt,retry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setError(false)
    fetch('/api/runs/'+encodeURIComponent(runId)+'/requirements',{signal:controller.signal})
      .then(response => {
        if (!response.ok) throw Error()
        return response.json()
      }).then(result => {
        if (!Array.isArray(result.items)) throw Error()
        if (!controller.signal.aborted) setData(result)
      }).catch(() => { if (!controller.signal.aborted) setError(true) })
    return () => controller.abort()
  },[runId,updated,attempt])
  if (error) return <div role="alert" className="alert">需求清单加载失败
    <button onClick={()=>retry(n=>n+1)}>重新加载</button></div>
  if (!data) return <section className="panel" role="status">正在核对需求…</section>
  return <InventoryView data={data} draft={draft}/>
}

function Links({label,ready,entries}:{label:string;ready:boolean;entries:Link[]}) {
  return <section><h4>{label} {ready && entries.length}</h4>
    {!ready ? <p>暂无可核对版本</p> : entries.length ? entries.map(row=>
      <p key={row.id}><code>{row.id}</code> {row.title}</p>) : <p className="req-warn">未关联{label}</p>}
  </section>
}

function InventoryView({data,draft}:{data:Inventory;draft:boolean}) {
  const {items,source,hasPlan,hasCases,questions} = data
  const [query,setQuery] = useState('')
  const [filter,setFilter] = useState('全部')
  const [selected,select] = useState('')
  const [view,changeView] = useState('清单')
  const [onlyUnlinked,showUnlinked] = useState(false)
  const unplanned = (r:Item) => hasPlan && !r.points.length
  const untested = (r:Item) => hasCases && !!r.points.length && !r.cases.length
  const filters = [
    {label:'全部', match:()=>true},
    {label:'无测试点', match:unplanned, ready:hasPlan},
    {label:'有点无用例', match:untested, ready:hasCases},
    {label:'判据待确认', match:(r:Item)=>!!r.reasons.length},
    {label:'原文待核对', match:(r:Item)=>!r.lines.length},
  ]
  const needle = query.trim().toLowerCase()
  const visible = items.filter(filters.find(f=>f.label===filter)!.match).filter(r=>
    [r.id,r.title,r.statement,r.acceptanceCriteria,...r.points.flatMap(l=>[l.id,l.title]),
      ...r.cases.flatMap(l=>[l.id,l.title])].join(' ').toLowerCase().includes(needle))
  const active = visible.find(r=>r.id===selected) ?? visible[0]
  const planned = items.filter(r=>r.points.length).length
  const tested = items.filter(r=>r.cases.length).length
  const lines = source.split(/\r\n?|\n/)
  const cited = new Set(items.flatMap(r=>r.lines))
  const unlinked = lines.map((text,i)=>({text,n:i+1})).filter(({text,n})=>
    text.trim() && !/^\s*#{1,6}\s/.test(text) && !cited.has(n))
  const ratio = (count:number,ready:boolean) => ready && items.length ? count+' / '+items.length : '—'
  const issues = (r:Item) => [unplanned(r)&&'无测试点',untested(r)&&'有点无用例',r.reasons.length>0&&'判据待确认',!r.lines.length&&'原文待核对'].filter(Boolean)
  return <section className="panel req-panel" aria-label="独立需求清单">
    <div className="panel-title">
      <div><h2>独立需求清单</h2><p>按 T1 登记的需求核对，不代表原文已全部识别。只读检查，不影响审批。</p></div>
      <div className="req-views">{['清单','需求原文','T1 分析'].map(v=>
        <button key={v} aria-pressed={view===v} onClick={()=>changeView(v)}>{v}</button>)}</div>
    </div>
    {view!=='清单' ? <div className="document-panel">
      {view==='需求原文' && source && <div className="req-muted">
        <p>仅对照 T1 明示的行号。未引用的正文可能是背景或缺少行号，不一定是遗漏的需求。</p>
        <label><input type="checkbox" checked={onlyUnlinked} onChange={e=>showUnlinked(e.target.checked)}/>
          仅看未引用正文行（{unlinked.length}）</label>
      </div>}
      {view==='需求原文' && onlyUnlinked && source
        ? <pre>{unlinked.map(({text,n})=>'L'+n+'  '+text).join('\n')||'没有未引用的正文行'}</pre>
        : <pre>{(view==='需求原文'?source:data.analysis)||'暂无可查看的内容'}</pre>}
    </div> : <>
      {data.warnings.map((text,i)=><p key={i} className="req-note"><AlertCircle size={14}/>{text}</p>)}
      {draft && <p className="req-note">有未发布的草稿，下方仅核对已校验版本。</p>}
      {data.awaitingInput && <p className="req-note">运行正在等待补充输入，请核对澄清问题和 T1 分析。</p>}
      {questions.length>0 && <details className="req-questions" open={data.awaitingInput}>
        <summary>澄清问题 · {questions.length}</summary>
        {questions.map((q,i)=><p key={i}><b>{q.id} {q.critical==='true'?'· 关键':''}</b> {q.question||q.title} {q.relatedRequirements}
          {q.answer && <span>　答复：{q.answer}</span>}</p>)}
      </details>}
      {!items.length ? <div className="empty"><FileText/><p>{data.analysis?'未识别到标准原子需求，请查看 T1 分析。':'需求分析尚未生成或暂不可读。'}</p></div> : <>
        <div className="req-stats">
          <span>登记需求 <strong>{items.length}</strong></span>
          <span>已关联测试点 <strong>{ratio(planned,hasPlan)}</strong></span>
          <span>已关联正式用例 <strong>{ratio(tested,hasCases)}</strong></span>
          {hasPlan && <div className="req-graph">
            <div className="req-track" aria-hidden="true">
              <i className="tested" style={{flex:tested}}/><i className="planned" style={{flex:planned-tested}}/>
              <i className="missing" style={{flex:items.length-planned}}/>
            </div>
            <div className="req-key">{hasCases && <span>有关联用例</span>}<span>{hasCases?'仅有测试点':'有测试点'}</span><span>无测试点</span></div>
          </div>}
        </div>
        {(!hasPlan||!hasCases) && <p className="req-muted">{!hasPlan?'暂无可核对的测试计划，暂不统计缺口。':'暂无可核对的正式用例，暂不统计用例缺口。'}</p>}
        <div className="req-filters">
          {filters.map(f=><button key={f.label} aria-pressed={filter===f.label} disabled={f.ready===false}
            onClick={()=>{setFilter(f.label);select('')}}>{f.label} <b>{f.ready===false?'—':items.filter(f.match).length}</b></button>)}
          <label className="search"><Search size={15}/><input aria-label="搜索需求、测试点或用例" placeholder="需求、测试点或用例" value={query} onChange={e=>setQuery(e.target.value)}/></label>
        </div>
        {active ? <div className="req-body">
          <div className="req-list" aria-label="需求列表">
            {visible.map(r=><button key={r.id} aria-pressed={r.id===active.id} onClick={()=>select(r.id)}>
              <code>{r.id}</code><strong>{r.title||r.statement||'未命名需求'}</strong>
              <span>{hasPlan?r.points.length+' 个测试点':'计划待核对'}{hasCases?' · '+r.cases.length+' 条用例':''}</span>
              {issues(r).length>0 && <small>{issues(r).join(' · ')}</small>}
            </button>)}
          </div>
          <article className="req-detail" key={active.id}>
            <div className="req-heading"><code>{active.id}</code><span>T1 第 {active.line} 行</span></div>
            <h3>{active.title||active.statement}</h3>
            {active.statement!==active.title && <p>{active.statement}</p>}
            <h4>验收判据</h4><p>{active.acceptanceCriteria||'未提供'}</p>
            {active.reasons.length>0 && <p className="req-warn">{active.reasons.join(' · ')} {active.questions.join('、')}</p>}
            <h4>原文依据 <span>{active.sourceRefs}</span></h4>
            {active.lines.length ? <blockquote>{active.lines.map(n=><p key={n}><code>L{n}</code> {lines[n-1]}</p>)}</blockquote> :
              <p className="req-muted">没有可核对的原文行号。{source && <button onClick={()=>changeView('需求原文')}>对照需求原文</button>}</p>}
            <Links label="测试点" ready={hasPlan} entries={active.points}/>
            <Links label="正式用例" ready={hasCases} entries={active.cases}/>
            {!issues(active).length && hasCases && <p className="req-ok"><CheckCircle2 size={14}/>追溯链路已关联，业务判据仍需人工复核。</p>}
          </article>
        </div> : <div className="empty"><Search/><p>没有符合条件的需求</p>
          <button className="button secondary" onClick={()=>{setQuery('');setFilter('全部')}}>重置筛选</button></div>}
      </>}
    </>}
  </section>
}
