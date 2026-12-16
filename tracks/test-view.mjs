import {chromium} from 'playwright-core'
import {pathToFileURL} from 'node:url'
import {mkdir,readFile,readdir} from 'node:fs/promises'
import {makeModel} from './model.mjs'
import assert from 'node:assert/strict'

const url=pathToFileURL(process.argv[2]||'AIF1-Tracks.html').href
const browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
try{
  const page=await browser.newPage({offline:true,viewport:{width:1360,height:840}})
  const errors=[]
  page.on('pageerror',e=>{errors.push(e.message);console.log(e.message)})
  page.on('console',m=>{if(m.type()==='error'){errors.push(m.text());console.log(m.text().slice(0,150))}})
  page.on('request',r=>{if(r.url()!==url&&!/^(blob:|data:)/.test(r.url()))errors.push(r.url())})
  const shots='tmp/check/view-'+Date.now()
  await mkdir(shots,{recursive:true})
  console.log(shots)
  await page.goto(url)
  const ready=id=>page.waitForSelector('body[data-track="'+id+'"]',{state:'attached',timeout:22000})
  const snap=async name=>{
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))))
    await page.screenshot({path:shots+'/track-'+name+'.jpg',quality:90})
  }
  await ready('shanghai')
  for(const id of ['shanghai','monaco','barcelona','miami']){
    await page.click('button[data-track="'+id+'"]')
    await ready(id)
    await page.click('button[data-mode=map]')
    await snap(id)
    for(const [button,ext] of [['save','glb'],['json','json']]){
      const [d]=await Promise.all([page.waitForEvent('download'),page.click('#'+button)])
      assert.equal(d.suggestedFilename(),id+'.'+ext)
      const lane=await page.evaluate(id=>window.replays[id].header.pit_lane,id)
      const expected=ext==='glb'?makeModel(JSON.parse(await readFile('tracks/'+id+'.json')),lane):await readFile('tracks/'+id+'.json')
      assert.ok((await readFile(await d.path())).equals(expected))
    }
    await page.click('button[data-mode=model]')
    await snap(id+'-model')
    await page.click('button[data-mode=chase]')
    await page.waitForFunction(()=>document.querySelector('#checkpoint').textContent.startsWith('T1 入弯'))
    if(id==='shanghai'&&await page.evaluate(()=>window.replays.shanghai.header.telemetry)){
      const read=await page.evaluate(()=>{
        const r=window.replays.shanghai,i=document.querySelector('#driver').selectedIndex
        const f=r.frames.find(f=>f.cars[i].s>4791&&f.telemetry?.[i]?.brake>0)
        const el=document.querySelector('#seek')
        el.value=f.turn*r.header.dt
        el.dispatchEvent(new Event('input'))
        return [f.cars[i].v,f.actions[i].v,f.telemetry[i].throttle,f.telemetry[i].brake]
      })
      await page.waitForFunction(()=>document.querySelector('#checkpoint').textContent.startsWith('T14'))
      assert.equal(await page.textContent('#speed'),String(Math.round(read[0]*3.6)))
      assert.equal(await page.textContent('#target'),'目标 '+Math.round(read[1]*3.6)+' km/h')
      assert.equal(await page.textContent('#throttle span'),Math.round(100*read[2])+'%')
      assert.equal(await page.textContent('#brake span'),Math.round(100*read[3])+'%')
      await snap('t14-guide')
      await page.click('#guide')
      assert.equal(await page.getAttribute('#guide','aria-pressed'),'false')
      await snap('t14-free')
      await page.click('#guide')
      await page.locator('#seek').evaluate(el=>{el.value=0;el.dispatchEvent(new Event('input'))})
    }
    if(await page.isVisible('#clips')){
      const clips=await page.locator('#clips option').allTextContents()
      for(const [label,tag,delay] of [['攻防','battle',2.0],['进站','in',4.2],['出站','out',3.5]]){
        // 精确区分进站与进站申请、许可。 Match the event title independently of its clock and driver.
        const index=clips.findIndex(c=>c.split(' · ',1)[0].replace(/^\d+:\d+\s+/,'')===label)
        if(index<0){
          if(label==='进站')assert.ok(!await page.evaluate(()=>
            window.replays[document.body.dataset.track].frames.some(f=>f.cars.some(c=>c.lane==='IN'))
          ),'Missing pit entry highlight')
          continue
        }
        // 在同一事件中暂停，避免把渲染耗时计入跳转误差。 Pause before the next frame advances playback.
        const picker=page.locator('#clips')
        await picker.evaluate(el=>el.addEventListener('change',()=>{
          const play=document.querySelector('#play')
          if(!play.textContent.includes('暂停'))throw Error('Highlight did not start playback')
          play.click()
        },{once:true}))
        await picker.selectOption({index})
        await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))))
        const time=await page.locator('#seek').evaluate((el,{label,delay})=>{
          const seat=document.querySelector('#driver').selectedIndex
          const r=window.replays[document.body.dataset.track]
          const frame=r.frames.find((f,j)=>{
            const c=f.cars[seat],old=r.frames[j-1]?.cars[seat]
            return label==='攻防'?c.overtake:label==='进站'?c.lane==='IN':c.lane==='TRACK'&&old?.lane==='OUT'
          })
          const anchor=frame.turn*r.header.dt
          const start=Math.max(0,anchor-(label==='攻防'?1.7:label==='进站'?3.2:4.5))
          const jumped=+el.value
          el.value=start+delay
          el.dispatchEvent(new Event('input'))
          return {jumped,start}
        },{label,delay})
        assert.ok(Math.abs(time.jumped-time.start)<.011,JSON.stringify(time))
        await page.waitForSelector('#energy:visible')
        if(tag!=='battle'){
          await page.waitForFunction(label=>document.querySelector('#distance').textContent.includes(label),label)
          assert.ok((await page.textContent('#pitinfo')).includes(label))
        }
        await snap(id+'-'+tag)
      }
      await page.locator('#seek').evaluate(el=>{el.value=0;el.dispatchEvent(new Event('input'))})
    }
    if(await page.isVisible('#strategy')){
      await page.locator('#seek').evaluate(el=>{
        const r=window.replays[document.body.dataset.track]
        const f=r.frames.find(f=>f.cars[document.querySelector('#driver').selectedIndex].lane==='SERVICE')
        el.value=f.turn*r.header.dt
        el.dispatchEvent(new Event('input'))
      })
      await page.waitForFunction(()=>document.querySelector('#pitinfo').textContent.includes('换胎'))
      await snap(id+'-box')
      await page.locator('#seek').evaluate(el=>{el.value=0;el.dispatchEvent(new Event('input'))})
    }
    if(id==='shanghai' && process.argv[2]?.includes('VSC')){
      const seek=async seconds=>page.locator('#seek').evaluate((el,t)=>{
        el.value=t;el.dispatchEvent(new Event('input'))
      },seconds)
      await seek(2.3)
      await page.waitForSelector('#signal.yellow:visible')
      assert.match(await page.textContent('#penalty'),/黑白旗.*追尾/)
      await snap('yellow')
      await seek(5.3)
      await page.waitForFunction(()=>document.querySelector('#signal').textContent.includes('绿旗'))
      await seek(0)
      await page.waitForSelector('#signal',{state:'hidden'})
    }
    await page.click('#play')
    await page.waitForFunction(()=>+document.querySelector('#seek').value>.1)
    await page.click('#play')
    await snap(id+'-car')
    await page.locator('#seek').evaluate(el=>{el.value=+el.max*.46;el.dispatchEvent(new Event('input'))})
    await snap(id+'-turn')
    await page.locator('#seek').evaluate(el=>{
      const replay=window.replays[document.body.dataset.track]
      const step=replay.frames.findIndex(f=>f.cars[0].s>=replay.header.checkpoints[0].s-32)
      el.value=step*replay.header.dt
      el.dispatchEvent(new Event('input'))
    })
    await snap(id+'-gate')
    await page.locator('#seek').evaluate(el=>{el.value=el.max;el.dispatchEvent(new Event('input'))})
    await page.waitForFunction(()=>document.querySelector('#checkpoint').textContent.startsWith('全部通过'))
    if(process.argv[2]?.includes('Penalties')){
      const order=await page.evaluate(()=>{
        const r=window.replays[document.body.dataset.track]
        return r.names.map((name,i)=>({name,score:r.result.score[i]})).sort((a,b)=>b.score-a.score)
      })
      const board=await page.textContent('#board')
      assert.match(board,/罚\+10s/)
      assert.ok(board.indexOf(order[0].name)>=0&&board.indexOf(order[0].name)<board.indexOf(order[1].name))
      await snap(id+'-penalties')
    }
    console.log(id,'OK')
  }
  if(process.argv[3]?.endsWith('.gz')){
    await page.setInputFiles('#load',process.argv[3])
    await page.waitForFunction(()=>+document.querySelector('#seek').max>5000)
    await page.click('button[data-mode=chase]')
    await page.locator('#seek').evaluate(el=>{el.value=el.max;el.dispatchEvent(new Event('input'))})
    await page.waitForFunction(()=>document.querySelector('#pitinfo').textContent.includes('已冲线'))
    assert.match(await page.textContent('#board'),/\+1 LAP/)
    await snap('gp-finish')
  }else if(process.argv[3]){
    const dir=process.argv[3]+'/回放'
    const files=(await readdir(dir)).filter(name=>name.endsWith('.json.gz')).sort()
    const file=files.find(name=>name.includes('monaco'))??files[3]
    await page.setInputFiles('#load',dir+'/'+file)
    await ready('monaco')
  }
  await page.setViewportSize({width:390,height:844})
  await page.click('button[data-mode=map]')
  await snap('mobile')
  if(await page.isVisible('#strategy'))assert.equal(await page.isVisible('#board'),false)
  assert.deepEqual(errors,[])
}finally{await browser.close()}
