import {chromium} from 'playwright-core'
import {pathToFileURL} from 'node:url'
import {mkdir,stat,writeFile} from 'node:fs/promises'
import assert from 'node:assert/strict'

const files=process.argv.slice(2)
assert(files.length,'Supply viewer HTML files')
const width=Number(process.env.WIDTH||1600),height=Math.round(width*9/16)
const rounds=Number(process.env.ROUNDS||5),frames=Number(process.env.FRAMES||36)
const playback=process.env.PLAYBACK==='1'
const output='tmp/render-'+Date.now()
await mkdir(output,{recursive:true})
console.log(output)
const browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
const results=[]
try{
  for(const file of files){
    const page=await browser.newPage({offline:true,viewport:{width,height}})
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text())})
    const url=pathToFileURL(file).href+(process.env.NATIVE==='1'?'?native=1':'')
    page.on('request',r=>{if(r.url()!==url&&!/^(blob:|data:)/.test(r.url()))errors.push(r.url())})
    // 保留实际回放循环，手动送入固定时间序列。 Step the viewer's own loop on a fixed timeline.
    await page.addInitScript(()=>{
      const schedule=window.requestAnimationFrame.bind(window)
      window.requestAnimationFrame=fn=>fn.name==='loop'?(window.stepReplay=fn,0):schedule(fn)
    })
    const start=Date.now()
    await page.goto(url,{waitUntil:'domcontentloaded'})
    await page.waitForFunction(()=>window.stepReplay&&document.body.dataset.track,null,{timeout:90000})
    const report={file,bytes:(await stat(file)).size,readyMs:Date.now()-start,playback,width,height,frames,rounds,tests:{}}
    console.log(file,report.readyMs)
    const ids=await page.evaluate(()=>Object.keys(window.replays))
    results.push({page,report,ids,errors})
  }
  for(const id of new Set(results.flatMap(r=>r.ids))){
    const group=results.filter(r=>r.ids.includes(id))
    for(const {page,report} of group){
      await page.evaluate(id=>document.querySelector('button[data-track="'+id+'"]').click(),id)
      await page.waitForFunction(id=>document.body.dataset.track===id&&document.querySelector('#status').hidden,id)
      report.tests[id]=await page.evaluate(({frames,playback})=>{
        document.querySelector('button[data-mode=chase]').click()
        const canvas=document.querySelector('#scene canvas'),gl=canvas.getContext('webgl2')
        const seek=document.querySelector('#seek'),buf=new Uint8Array(4)
        const flush=()=>gl.readPixels(0,0,1,1,gl.RGBA,gl.UNSIGNED_BYTE,buf)
        const draw=t=>{
          seek.value=t
          seek.dispatchEvent(new Event('input'))
          window.stepReplay(performance.now())
        }
        const replay=window.replays[document.body.dataset.track],seat=document.querySelector('#driver').selectedIndex
        const turn=replay.header.checkpoints.find(c=>c.phase==='apex'&&c.turn===(replay.header.track==='baku'?8:1))
        const bend=replay.frames.find(f=>f.cars[seat].s>=turn.s).turn*replay.header.dt
        const runs={}
        for(const [key,at] of [['grid',0],['corner',bend-.5]])runs[key]={at,times:[]}
        window.measure=key=>{
          const at=runs[key].at
          // 逐帧拖动会暂停并切换画质。 Benchmark uninterrupted playback separately from seeking.
          if(playback){
            draw(at)
            document.querySelector('#play').click()
          }
          const start=performance.now()
          const step=i=>playback?window.stepReplay(start+i*1000/60):draw(at+i/60)
          for(let i=0;i<4;i++)step(i)
          flush()
          const t=performance.now()
          for(let i=0;i<frames;i++)step(playback?i+4:i)
          flush()
          const ms=(performance.now()-t)/frames
          if(gl.isContextLost()||gl.getError())throw Error('WebGL error')
          return ms
        }
        draw(0);flush()
        if(playback){
          window.measure('grid')
          window.measure('corner')
        }
        const info=gl.getExtension('WEBGL_debug_renderer_info')
        return {gpu:gl.getParameter(info?.UNMASKED_RENDERER_WEBGL||gl.RENDERER),
          pixels:[canvas.width,canvas.height],cars:replay.names,driver:seat,
          guide:document.querySelector('#guide')?.getAttribute('aria-pressed'),
          rules:replay.header.rules,turns:replay.frames.at(-1).turn,runs}
      },{frames,playback})
    }
    // 交替顺序使同一机位共享设备负载变化。 Alternate order to pair samples under similar GPU load.
    for(const key of ['grid','corner']){
      for(let k=0;k<rounds;k++){
        for(const {page,report} of k%2?[...group].reverse():group){
          const test=report.tests[id],base=group[0].report.tests[id]
          if(!playback)assert.deepEqual(test.pixels,base.pixels)
          assert.deepEqual(test.cars,base.cars)
          for(const field of ['driver','guide','rules','turns'])assert.equal(test[field],base[field],field)
          assert.equal(test.runs[key].at,base.runs[key].at)
          test.runs[key].times.push(await page.evaluate(key=>window.measure(key),key))
        }
      }
      for(const {report} of group){
        const run=report.tests[id].runs[key]
        run.median=[...run.times].sort((a,b)=>a-b)[Math.floor(rounds/2)]
      }
      console.log(id,key,group.map(r=>r.report.tests[id].runs[key].median.toFixed(2)))
    }
    for(const item of group){
      const {page,errors}=item
      await page.evaluate(()=>{const e=document.querySelector('#seek');e.dispatchEvent(new Event('input'));window.stepReplay(performance.now())})
      await page.screenshot({path:output+'/'+results.indexOf(item)+'-'+id+'.jpg',quality:94})
      assert.deepEqual(errors,[])
    }
  }
  for(const [i,{report}] of results.entries()){
    await writeFile(output+'/'+(i+1)+'.json',JSON.stringify(report,null,2))
  }
  const candidate=results.at(-1).report
  for(const {report} of results.slice(0,-1)){
    const pairs=Object.keys(report.tests).filter(id=>candidate.tests[id]).flatMap(id=>
      ['grid','corner'].map(key=>[report.tests[id].runs[key].median,candidate.tests[id].runs[key].median]))
    const avg=i=>pairs.reduce((n,row)=>n+row[i],0)/pairs.length
    const pct=x=>((x-1)*100).toFixed(1)+'%'
    console.log(candidate.file,'vs',report.file,pairs.length,'views',avg(0).toFixed(2),'->',avg(1).toFixed(2),
      'ms/frame',pct(avg(1)/avg(0)),'worst',pct(Math.max(...pairs.map(([a,b])=>b/a))))
  }
}finally{await browser.close()}
