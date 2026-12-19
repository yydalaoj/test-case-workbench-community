import {act, cleanup, fireEvent, render, screen, within} from '@testing-library/react'
import {afterEach, expect, it, vi} from 'vitest'
import {RequirementPanel} from './RequirementPanel'

const items = Array.from({length:10},(_,i)=>({
  id:'REQ-'+String(i+1).padStart(3,'0'),title:'要求'+(i+1),statement:'正文'+(i+1),
  line:i+1,lines:i===9?[]:[1],questions:[],reasons:i===8?['缺少具体验收判据']:[],
  points:i<8?[{id:'TP-'+i,title:'点'+i}]:[],
  cases:i<7?[{id:'TC-'+i,title:'用例'+i}]:[],
}))
const data={items,source:'文档第一行\n下文',analysis:'原有 T1 内容',questions:[],warnings:[],
  hasPlan:true,hasCases:true,awaitingInput:false}
const response=(value:unknown)=>({ok:true,json:async()=>value}) as Response
const panel=(id='a')=><RequirementPanel runId={id} updated="1" draft={false}/>
const button=(name:string)=>screen.getByRole('button',{name})
afterEach(()=>{cleanup();vi.unstubAllGlobals()})

it('compares T1 vs plan vs formal cases and preserves the original text',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue(response(data)))
  render(panel())
  await screen.findByText('8 / 10')
  expect(screen.getByText('7 / 10')).toBeTruthy()
  expect(screen.getByText('文档第一行')).toBeTruthy()
  fireEvent.click(button('无测试点 2'))
  expect(within(screen.getByLabelText('需求列表')).getAllByRole('button')).toHaveLength(2)
  expect(screen.getByText(/缺少具体验收判据/)).toBeTruthy()
  fireEvent.click(button('有点无用例 1'))
  expect(screen.getByText('未关联正式用例')).toBeTruthy()
  fireEvent.click(button('原文待核对 1'))
  fireEvent.click(button('对照需求原文'))
  expect(screen.getByText(/文档第一行 下文/)).toBeTruthy()
  fireEvent.click(screen.getByLabelText(/仅看未引用正文行/))
  expect(screen.getByText('L2 下文')).toBeTruthy()
  expect(screen.queryByText(/文档第一行/)).toBeNull()
  fireEvent.click(button('T1 分析'))
  expect(screen.getByText('原有 T1 内容')).toBeTruthy()
  fireEvent.click(button('清单'))
  fireEvent.click(button('全部 10'))
  fireEvent.change(screen.getByLabelText('搜索需求、测试点或用例'),{target:{value:'tc-6'}})
  expect(screen.getByRole('heading',{name:'要求7'})).toBeTruthy()
})

it('does not report gaps before approval artifacts exist and shows pending questions',async()=>{
  vi.stubGlobal('fetch',vi.fn().mockResolvedValue(response({...data,hasPlan:false,hasCases:false,
    items:[items[9]],awaitingInput:true,questions:[{id:'CL-001',critical:'true',question:'如何验收？'}]})))
  render(panel())
  await screen.findByText(/如何验收/)
  expect(button('无测试点 —').hasAttribute('disabled')).toBe(true)
  expect(button('有点无用例 —').hasAttribute('disabled')).toBe(true)
  expect(screen.queryByText('未关联测试点')).toBeNull()
})

it('ignores late responses from a previous run and exposes unparsed T1',async()=>{
  let resolve!:(result:Response)=>void
  const pending=new Promise<Response>(done=>{resolve=done})
  vi.stubGlobal('fetch',vi.fn().mockReturnValueOnce(pending).mockResolvedValue(response({...data,items:[]})))
  const view=render(panel())
  view.rerender(panel('b'))
  await screen.findByText(/未识别到标准原子需求/)
  await act(async()=>resolve(response(data)))
  expect(screen.queryByText('8 / 10')).toBeNull()
  fireEvent.click(button('T1 分析'))
  expect(screen.getByText('原有 T1 内容')).toBeTruthy()
})
