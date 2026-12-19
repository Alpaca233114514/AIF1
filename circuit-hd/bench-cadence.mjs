import assert from 'node:assert/strict'
import {chromium} from 'playwright-core'
import {pathToFileURL} from 'node:url'
import {mkdir,writeFile} from 'node:fs/promises'

const files=process.argv.slice(2)
assert(files.length,'Supply one or more replay HTML files')
const width=Number(process.env.WIDTH||1600),height=Math.round(width*9/16)
const rounds=Number(process.env.ROUNDS||3),seconds=Number(process.env.SECONDS||6)
const track=process.env.TRACK||'shanghai'
assert.ok(Number.isInteger(rounds)&&rounds>0&&Number.isFinite(seconds)&&seconds>0)
if(process.env.DRIVER!=null)assert.ok(/^(?:[0-9]|1[0-9]|2[01])$/.test(process.env.DRIVER))
const dir='tmp/cadence-'+Date.now()
await mkdir(dir,{recursive:true})
console.log(dir)
const browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
const pages=[],errors=[]
try{
  for(const file of files){
    const page=await browser.newPage({offline:true,viewport:{width,height}})
    page.on('pageerror',e=>errors.push(e.message))
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,200))})
    const url=pathToFileURL(file)
    url.searchParams.set('track',track)
    if(process.env.NATIVE==='1')url.searchParams.set('native','1')
    await page.goto(url.href,{timeout:90000})
    await page.waitForFunction(id=>document.body.dataset.track===id&&document.querySelector('#status').hidden,track,{timeout:90000})
    const config=await page.evaluate(({track,driver})=>{
      const $=s=>document.querySelector(s),race=window.replays[track]
      const seek=$('#seek'),play=$('#play'),canvas=$('#scene canvas')
      const jump=t=>{seek.value=t;seek.dispatchEvent(new Event('input'))}
      jump(0)
      if(driver!=null){
        $('#driver').selectedIndex=+driver
        $('#driver').dispatchEvent(new Event('change'))
      }
      $('button[data-mode=chase]').click()
      const seat=$('#driver').selectedIndex
      const gate=race.header.checkpoints.find(g=>g.phase==='apex'&&g.turn===(track==='baku'?8:1))
      const corner=race.frames.find(f=>f.cars[seat].s>=gate.s).turn*race.header.dt-.5
      const raf=()=>new Promise(resolve=>requestAnimationFrame(resolve))
      window.runScene=async(at,seconds)=>{
        jump(at);play.click()
        const pixels=[canvas.width,canvas.height]
        const start=await raf(),times=[]
        let prev=start
        while(prev-start<seconds*1000){
          const t=await raf()
          times.push(t-prev)
          prev=t
          if(canvas.width!==pixels[0]||canvas.height!==pixels[1])throw Error('Resolution changed during playback')
        }
        if(+seek.value<at+seconds-.1||canvas.getContext('webgl2').isContextLost())throw Error('Playback interrupted')
        jump(at)
        await raf()
        return {pixels,times}
      }
      return {track,quality:document.body.dataset.quality,seat,names:race.names,corner,
        turns:race.frames.at(-1).turn,rate:$('#rate').value,guide:$('#guide')?.getAttribute('aria-pressed')}
    },{track,driver:process.env.DRIVER})
    assert.equal(config.names.length,22)
    assert.notEqual(config.quality,'fuhd','Use the FUHD pacing tests for frame-limited rendering')
    assert.equal(parseFloat(config.rate),1)
    if(pages.length)assert.deepEqual(config,pages[0].config)
    pages.push({file,page,config,runs:[]})
  }
  let pixels
  for(const [name,at] of [['grid',0],['corner',pages[0].config.corner]]){
    // 保留真实 RAF 与合成，交替顺序并排除首次着色器编译。 Warm up before alternating real playback.
    for(let i=-1;i<rounds;i++)for(const item of i%2?[...pages].reverse():pages){
      await item.page.bringToFront()
      const run=await item.page.evaluate(([t,s])=>window.runScene(t,s),[at,i<0?1:seconds])
      pixels??=run.pixels
      assert.deepEqual(run.pixels,pixels)
      if(i<0)continue
      const sorted=[...run.times].sort((a,b)=>a-b)
      const fps=1000*sorted.length/sorted.reduce((a,b)=>a+b,0)
      const p95=sorted[Math.ceil(.95*sorted.length)-1]
      const slow=sorted.filter(t=>t>18).length/sorted.length
      item.runs.push({name,at,fps,p95,slow,...run})
      console.log(name,i,item.file,pixels.join('x'),fps.toFixed(1),'fps',p95.toFixed(1),'ms P95',(100*slow).toFixed(1)+'% >18ms')
      assert.deepEqual(errors,[])
    }
  }
  await writeFile(dir+'/runs.json',JSON.stringify(pages.map(({page,...report})=>report)))
}finally{await browser.close()}
