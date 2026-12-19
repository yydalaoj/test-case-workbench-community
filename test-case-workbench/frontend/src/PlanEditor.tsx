import { useEffect, useRef, useState } from 'react'

export type Point = {
  id:string; title:string; requirementRefs:string[]; modulePath:string[]; oracle:string;
  testTypes:string[]; methods:string[]; layer:string; risk:string; preconditions:string[]; exclusions:string[]
}
export type PlanDraft = {designSha256:string; points:Point[]; draftId?:string}

const values = (text:string) => text.split(/[,，、]/).map(v=>v.trim()).filter(Boolean)
const layers = ['ui','api','integration','unit','e2e']
const risks = ['low','medium','high','critical']

export function PlanEditor({initial,focus,onSave,onClose}:{
  initial:PlanDraft; focus:string; onSave:(plan:PlanDraft,publish:boolean)=>Promise<void>; onClose:()=>void
}) {
  const [points,setPoints]=useState(initial.points)
  const [selected,setSelected]=useState(focus || points[0].id)
  const [error,setError]=useState('')
  const [pending,setPending]=useState(false)
  const ref=useRef<HTMLDialogElement>(null)
  useEffect(()=>{
    const el=ref.current!
    if(el.showModal)el.showModal()
    else el.setAttribute('open','')
    return ()=>el.close?.()
  },[])
  const point=points.find(p=>p.id===selected) || points[0]
  const change=(fields:Partial<Point>)=>setPoints(points.map(p=>p===point?{...p,...fields}:p))
  const add=()=>{
    const id='TP-'+String(1+Math.max(...[...initial.points,...points].map(p=>Number(p.id.slice(3))))).padStart(3,'0')
    setPoints([...points,{...point,id,title:'',oracle:'',exclusions:[]}])
    setSelected(id)
  }
  const save=async(publish:boolean)=>{
    setPending(true);setError('')
    try{
      if(publish && points.some(p=>!p.title.trim() || !p.oracle.trim() || !p.requirementRefs.length))
        throw new Error('每个测试点都需要标题、需求追溯和预期结果')
      await onSave({...initial,points},publish)
      onClose()
    }catch(e){setError((e as Error).message)}finally{setPending(false)}
  }
  const close=()=>{if(!pending && (JSON.stringify(points)===JSON.stringify(initial.points)||window.confirm('放弃尚未保存的测试点修改？')))onClose()}
  return <dialog ref={ref} className="case-details-dialog" aria-label="修订测试计划" onCancel={e=>{e.preventDefault();close()}}>
    <header className="case-details-header"><div><h3>修订测试计划</h3><small>保留原运行。提交后使用原引擎重新评审，新版本需重新批准。</small></div><button onClick={close} aria-label="关闭计划">×</button></header>
    <div className="case-dialog-body plan-body">
      <aside><button className="button secondary" onClick={add}>＋ 新增测试点</button>
        {points.map(p=><button key={p.id} aria-pressed={p===point} onClick={()=>setSelected(p.id)}>{p.id} {p.title||'未命名'}</button>)}</aside>
      <div key={point.id} className="case-edit-form">
        <label className="field"><span>测试点标题 · {point.id}</span><input value={point.title} onChange={e=>change({title:e.target.value})}/></label>
        <div className="case-form-row">
          <label className="field"><span>需求追溯（逗号分隔）</span><input defaultValue={point.requirementRefs.join(', ')} onChange={e=>change({requirementRefs:values(e.target.value)})}/></label>
          <label className="field"><span>模块路径</span><input defaultValue={point.modulePath.join(' / ')} onChange={e=>change({modulePath:e.target.value.split('/').map(v=>v.trim()).filter(Boolean)})}/></label>
        </div>
        <div className="case-form-row">
          <label className="field"><span>风险</span><select value={point.risk} onChange={e=>change({risk:e.target.value})}>{risks.map(r=><option key={r}>{r}</option>)}</select></label>
          <label className="field"><span>测试层级</span><select value={point.layer} onChange={e=>change({layer:e.target.value})}>{layers.map(l=><option key={l}>{l}</option>)}</select></label>
        </div>
        <label className="field"><span>前置条件（分号分隔）</span><input defaultValue={point.preconditions.join('；')} onChange={e=>change({preconditions:e.target.value.split(/[;；]/).map(v=>v.trim()).filter(Boolean)})}/></label>
        <label className="field"><span>预期结果</span><input value={point.oracle} onChange={e=>change({oracle:e.target.value})}/></label>
        <label className="field"><span>排除项（分号分隔）</span><input defaultValue={point.exclusions.join('；')} onChange={e=>change({exclusions:e.target.value.split(/[;；]/).map(v=>v.trim()).filter(Boolean)})}/></label>
        <label className="field"><span>设计方法（逗号分隔）</span><input defaultValue={point.methods.join(', ')} onChange={e=>change({methods:values(e.target.value)})}/></label>
        <label className="field"><span>测试类型（逗号分隔）</span><input defaultValue={point.testTypes.join(', ')} onChange={e=>change({testTypes:values(e.target.value)})}/></label>
      </div>
    </div>
    {error&&<p className="case-detail-error" role="alert">{error}</p>}
    <footer className="case-dialog-footer">
      <button className="case-danger" disabled={pending||points.length===1} onClick={()=>{
        if(!window.confirm('移除 '+point.id+'？请确保其他测试点仍覆盖该需求。'))return
        const rest=points.filter(p=>p!==point);setPoints(rest);setSelected(rest[0].id)
      }}>移除测试点</button>
      <span className="editor-spacer"/>
      <button className="button secondary" disabled={pending} onClick={()=>save(false)}>保存计划草稿</button>
      <button className="button primary" disabled={pending} onClick={()=>save(true)}>提交修订并评审</button>
    </footer>
  </dialog>
}
