// Run from the repository root with Playwright on NODE_PATH and a local Chrome.
import {createRequire} from 'node:module'
import {spawn,execFileSync} from 'node:child_process'
import {createServer} from 'node:http'
import {mkdtempSync,realpathSync,readFileSync} from 'node:fs'
import {tmpdir} from 'node:os'
import path from 'node:path'
import assert from 'node:assert/strict'
import {analysis, review, cases, caseReview} from '../test-case-workbench/desktop/scripts/model-fixture.mjs'
const {chromium}=createRequire(import.meta.url)('playwright')
const scratch=realpathSync(mkdtempSync(path.join(tmpdir(),'workbench-p0-')))
const replay=process.env.WORKBENCH_UPLOAD_REPLAY
const readFixture=name=>JSON.parse(readFileSync(path.join(replay,name),'utf8'))
let replayCases
if(replay){
  const {testPoints}=readFixture('reports/design-validation-attempt-2.json')
  replayCases=readFixture('output/test-cases.json')
  Object.assign(analysis,{
    requirementId:'UPLOAD-027',title:'文件上传功能测试',testPoints,
    atomicRequirements:[...new Set(testPoints.flatMap(p=>p.requirementRefs))].map(id=>({
      ...analysis.atomicRequirements[0],id,title:id,statement:'上传样本回放'
    })),
  })
}
const fixture=createServer(async(req,res)=>{
  let body=''
  for await(const chunk of req)body+=chunk
  const [system,prompt]=JSON.parse(body).messages.map(m=>m.content)
  let result=review
  if(system.includes('architect'))result=analysis
  if(system.includes('case quality'))result=caseReview
  if(system.includes('case author')){
    const design=prompt.split('APPROVED DESIGN:').at(-1)
    result={...cases,testCases:[...design.matchAll(/^### TP-(\d+) (.+)$/gm)].map(([,n,title])=>({
      ...cases.testCases[0],id:'TC-'+n,testPointId:'TP-'+n,title,
      steps:[{action:'验证 '+title,expected:'首页显示账号 '+n}]
    }))}
  }
  if(replay&&system.includes('case author'))result=replayCases
  res.end(JSON.stringify({choices:[{message:{content:JSON.stringify(result)}}]}))
})
await new Promise(resolve=>fixture.listen(0,'127.0.0.1',resolve))
const service=spawn(process.env.WORKBENCH_PYTHON||'test-case-workbench/.venv/bin/python',
  ['-m','uvicorn','app.main:app','--app-dir','test-case-workbench/backend','--port','0','--no-access-log'],
  {env:{...process.env,WORKBENCH_DATA_ROOT:scratch,WORKBENCH_MODEL_API_KEY:''}})
const host=await new Promise((resolve,reject)=>{
  service.on('exit',code=>reject(Error('工作台启动失败 '+code)))
  service.stderr.on('data',buf=>{
    const match=String(buf).match(/http:\/\/127.0.0.1:\d+/)
    if(match)resolve(match[0])
    else if(!String(buf).startsWith('INFO'))console.error(String(buf))
  })
})
let browser,page
try{
  browser=await chromium.launch({channel:'chrome',headless:true})
  page=await browser.newPage({viewport:{width:1024,height:700},baseURL:host})
  page.setDefaultTimeout(9000)
  page.on('dialog',d=>d.accept())
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  const request=async(url,method='GET',data)=>{
    const response=await page.request.fetch('/api/'+url,{method,data})
    assert(response.ok(),await response.text())
    return response.json()
  }
  const button=name=>page.getByRole('button',{name,exact:true})
  const click=async name=>button(name).click()
  const label=name=>page.getByLabel(name,{exact:true})
  const node=text=>page.locator('.smm-node').filter({hasText:text}).first()
  async function rootVisible(title){
    const root=node(title)
    await root.waitFor()
    await page.getByText('60%',{exact:true}).waitFor()
    await page.waitForFunction(text=>{
      const el=[...document.querySelectorAll('.smm-node')].find(el=>el.textContent.includes(text))
      if(!el)return false
      const r=el.getBoundingClientRect(),b=document.querySelector('.mindmap-canvas').getBoundingClientRect()
      const top=Math.max(b.top,document.querySelector('.topbar').getBoundingClientRect().bottom)
      const bottom=Math.min(innerHeight,b.bottom)
      return r.left>=b.left&&r.right<=Math.min(innerWidth,b.right)&&r.top>=top&&r.bottom<=bottom&&Math.abs(r.top+r.bottom-top-bottom)<6
    },title,{timeout:5000})
  }
  await request('settings/model','PUT',{baseUrl:'http://127.0.0.1:'+fixture.address().port+'/v1',model:'fixture',requiresApiKey:false})
  const original=await request('runs','POST',{title:'P0 登录测试',projectId:'project-demo',engine:'model-api',requirement:'有效的账号和密码可以登录系统，进入用户首页。'})
  await request('runs/'+original.id+'/execute','POST')
  await page.goto('/')
  await rootVisible('测试计划 ·')
  async function checkPresets(title){
    for(const name of ['大纲','完整','评审','适应画布']){
      await click('放大')
      await page.getByText('80%',{exact:true}).waitFor()
      await click(name)
      await rootVisible(title)
      if(title==='测试计划 ·'){
        const details=page.locator('.smm-node').filter({hasText:'预期结果：'})
        assert.equal(await details.count()>0,name==='完整')
      }
    }
  }
  await checkPresets('测试计划 ·')
  async function checkFullscreen(title){
    await click('全屏浏览')
    await button('退出全屏').waitFor()
    await page.waitForFunction(()=>document.body.style.overflow==='hidden')
    await page.getByText('60%',{exact:true}).waitFor()
    if(title==='测试计划 ·')await page.keyboard.press('Escape')
    else await click('退出全屏')
    await button('全屏浏览').waitFor()
    await rootVisible(title)
  }
  let id
  const current=()=>request('runs/'+id+'/artifacts/json').then(x=>x.data.testCases)
  if(replay){
    await click('批准并生成')
    await rootVisible('测试用例 ·')
    await checkPresets('测试用例 ·')
    await downloads(2,'青帆')
    await click('用例清单')
    await click(replayCases.testCases[0].title)
    await click('编辑用例')
    await label('用例标题').fill('大图验证修改')
    await click('保存修改')
    await button('大图验证修改').waitFor()
    await downloads(2,'大图验证修改')
    await click('删除 TC-002')
    await page.getByText(/未覆盖：TP-002/).waitFor()
    await downloads(1,'大图验证修改')
    for(const [width,height] of [[1470,801],[1280,800],[1024,700]]){
      await page.setViewportSize({width,height})
      await click('测试计划导图')
      await rootVisible('测试计划 ·')
      await checkFullscreen('测试计划 ·')
      await click('测试用例导图')
      await rootVisible('测试用例 ·')
      await checkFullscreen('测试用例 ·')
    }
    await node('大图验证修改').waitFor()
    assert.equal(await node('TC-002').count(),0)
    assert.deepEqual(errors,[])
    console.log('PASS 16 条上传用例回放，三种分辨率、正式编辑、删除与连续下载')
  }else{
  await click('修订测试计划')
  await click('＋ 新增测试点')
  await label('测试点标题 · TP-002').fill('人工添加的身份核对')
  await label('预期结果').fill('显示对应用户')
  await click('保存计划草稿')
  await button('继续修订计划').waitFor()
  await page.reload()
  await click('继续修订计划')
  await click('提交修订并评审')
  await page.getByRole('heading',{name:'P0 登录测试 · 修订',exact:true}).waitFor()
  await node('人工添加的身份核对').waitFor()
  await click('批准并生成')
  await rootVisible('测试用例 ·')
  await checkPresets('测试用例 ·')
  id=(await request('runs'))[0].id
  assert.notEqual(id,original.id)
  assert.equal((await current())[1].testPointId,'TP-002')
  console.log('PASS 修订、独立评审、批准生成和新增点追溯')
  for(const [width,height] of [[1470,801],[1280,800],[1024,700]]){
    await page.setViewportSize({width,height})
    await click('测试计划导图')
    await rootVisible('测试计划 ·')
    await checkFullscreen('测试计划 ·')
    await click('测试用例导图')
    await rootVisible('测试用例 ·')
    await checkFullscreen('测试用例 ·')
    console.log('PASS 两张导图首屏 60% 居中',width,height)
  }
  }
  async function downloads(count,marker){
    for(const name of ['XML','测试用例 XMind']){
      const [file]=await Promise.all([page.waitForEvent('download'),page.locator('.topbar a[title="'+name+'"]').click()])
      const location=await file.path()
      const content=name==='XML'?readFileSync(location,'utf8'):execFileSync('unzip',['-p',location,'content.json'],{encoding:'utf8'})
      assert(content.includes(marker),name+' 缺少 '+marker)
      assert.equal(content.includes('TC-002'),count===2)
    }
  }
  if(!replay){
  await downloads(2,'有效账号登录成功')
  await click('适应画布')
  await node('TC-001').dblclick()
  await label('用例标题').fill('浏览器回归用例')
  await label('预期 1').fill('验证当前账号')
  await click('保存草稿')
  await button('继续编辑草稿').waitFor()
  await page.reload()
  await downloads(2,'有效账号登录成功')
  await click('继续编辑草稿')
  assert.equal(await label('用例标题').inputValue(),'浏览器回归用例')
  await click('保存修改')
  await node('浏览器回归用例').waitFor()
  await downloads(2,'浏览器回归用例')
  await click('用例清单')
  await button('浏览器回归用例').waitFor()
  await click('删除 TC-002')
  await page.getByText(/未覆盖：TP-002/).waitFor()
  await downloads(1,'验证当前账号')
  console.log('PASS 草稿隔离、正式编辑、删除和同一浏览器连续下载')
  await click('覆盖与复核')
  assert(await button('接受风险并完成复核').isDisabled())
  await page.getByRole('checkbox').check()
  await label('风险接受原因（必填）').fill('已由专项回归跟进')
  await click('接受风险并完成复核')
  await page.getByText(/已复核 · 保留风险/).waitFor()
  await click('恢复 TC-002')
  await click('完成人工复核')
  await page.getByText(/本版本已人工复核/).waitFor()
  await click('用例清单')
  await click('删除 TC-002')
  await page.getByText(/未覆盖：TP-002/).waitFor()
  await click('覆盖与复核')
  await click('补写用例')
  await label('用例标题').fill('人工补写')
  await label('操作 1').fill('核实首页用户名')
  await click('确认新增')
  await button('完成人工复核').waitFor()
  await click('测试用例导图')
  await node('人工补写').waitFor()
  assert.equal((await current())[1].id,'TC-003')
  assert.equal((await current())[1].testPointId,'TP-002')
  assert.deepEqual(errors,[])
  console.log('PASS 风险接受、恢复、复核失效、补写用例')
  const fields=['订单号','支付金额','实付金额','订单状态','创建时间','发货时间','部门','负责人','币种','渠道']
  analysis.atomicRequirements=fields.map((field,i)=>({
    ...analysis.atomicRequirements[0],id:'REQ-'+String(i+1).padStart(3,'0'),title:'导出保留'+field,
    statement:'订单导出须逐行保留'+field,acceptanceCriteria:'按订单号逐行核对'+field+'与详情一致。'
  }))
  analysis.testPoints=analysis.atomicRequirements.slice(0,8).map((r,i)=>({
    ...analysis.testPoints[0],id:'TP-00'+(i+1),title:r.title,requirementRefs:[r.id],
    modulePath:['订单','导出'],oracle:r.acceptanceCriteria
  }))
  const gap=await request('runs','POST',{title:'订单导出 · 缺口验收',projectId:'project-demo',engine:'model-api',
    requirement:analysis.atomicRequirements.map(r=>r.statement+'，值与同一订单详情一致。').join('\n')})
  await request('runs/'+gap.id+'/execute','POST')
  await page.reload()
  await button('批准并生成').waitFor()
  await click('需求分析')
  await page.getByText('8 / 10',{exact:true}).waitFor()
  await click('无测试点 2')
  assert.equal(await page.locator('.req-list button').count(),2)
  await page.getByRole('button',{name:/REQ-010/}).click()
  await page.getByText('按订单号逐行核对渠道与详情一致。',{exact:true}).waitFor()
  for(const width of [1470,1024,390]){
    await page.setViewportSize({width,height:width===390?1350:960})
    await page.waitForFunction(()=>innerWidth>760 || document.querySelector('.sidebar').getBoundingClientRect().right<=0)
    await page.evaluate(()=>window.scrollTo(0,document.querySelector('.tabs').getBoundingClientRect().top+scrollY-90))
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'需求清单横向溢出 '+width)
    if(process.env.INVENTORY_SHOTS)await page.screenshot({path:path.join(process.env.INVENTORY_SHOTS,'inventory-'+width+'.png'),animations:'disabled'})
  }
  await click('对照需求原文')
  assert((await page.locator('.document-panel pre').innerText()).includes('订单导出须逐行保留币种'))
  await page.getByLabel(/仅看未引用正文行/).check()
  assert.match(await page.locator('.document-panel pre').innerText(),/L12 +订单导出须逐行保留渠道/)
  await click('T1 分析')
  assert((await page.locator('.document-panel pre').innerText()).includes('REQ-010'))
  assert.equal((await request('runs/'+gap.id)).canApprove,true)
  assert.deepEqual(errors,[])
  console.log('PASS 只读清单 8/10、筛选、详情、原文、审批不变、三种宽度')
  }
} catch(error){
  if(page){
    await page.screenshot({path:path.join(scratch,'failure.png')})
    console.error(scratch,(await page.locator('body').innerText()).slice(0,1300))
  }
  throw error
} finally{
  await browser?.close()
  service.kill()
  fixture.close()
}
