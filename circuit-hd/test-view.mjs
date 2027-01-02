import {chromium} from 'playwright-core'
import {pathToFileURL} from 'node:url'
import {mkdir,readFile,readdir} from 'node:fs/promises'
import {makeModel} from './model.mjs'
import assert from 'node:assert/strict'

const url=pathToFileURL(process.argv[2]||'circuit-hd/AIF1-Circuits.html').href
const browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
try{
  const page=await browser.newPage({offline:true,viewport:{width:1360,height:840}})
  const errors=[]
  page.on('pageerror',e=>{errors.push(e.message);console.log(e.message)})
  page.on('console',m=>{if(m.type()==='error'){errors.push(m.text());console.log(m.text().slice(0,150))}})
  page.on('request',r=>{if(r.url()!==url&&!/^(blob:|data:)/.test(r.url()))errors.push(r.url())})
  const shots='circuit-hd/check-'+Date.now()
  await mkdir(shots,{recursive:true})
  console.log(shots)
  await page.goto(url,{timeout:60000})
  const ready=id=>page.waitForSelector('body[data-track="'+id+'"]',{state:'attached',timeout:60000})
  const snap=async name=>{
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))))
    await page.screenshot({path:shots+'/track-'+name+'.jpg',quality:90})
  }
  await ready('baku')
  const quality=await page.locator('body').getAttribute('data-quality')
  const fuhd=quality==='fuhd',uhd=fuhd||quality==='uhd'
  const largeCanvas=async()=>{
    const canvas=page.locator('#scene canvas')
    const smooth=await canvas.getAttribute('data-profile')==='smooth'
    assert.deepEqual(await canvas.evaluate(el=>[el.width,el.height]),smooth?[1440,810]:[3840,2160])
  }
  assert.equal(await page.textContent('#shots [aria-pressed=true]'),'T8 城堡弯')
  if(quality==='uhd'){
    const state=()=>page.evaluate(()=>[document.body.dataset.track,document.body.dataset.mode,
      document.querySelector('#driver').selectedIndex,document.querySelector('#seek').value])
    const before=await state()
    for(const [level,width] of [['standard',1020],['hd',1360],['uhd',2040]]){
      await page.selectOption('#quality',level)
      await page.waitForFunction(w=>document.querySelector('#scene canvas').width===w,width)
      assert.deepEqual(await state(),before)
      assert.equal(await page.locator('body').getAttribute('data-quality'),level)
    }
    await page.click('#play')
    await page.waitForFunction(()=>document.querySelector('#scene canvas').width===1360)
    await page.click('#play')
    await page.waitForFunction(()=>document.querySelector('#scene canvas').width===2040)
    await page.locator('#seek').fill(before[3])
  }
  await snap('baku-opening')
  if(uhd){
    assert.match(await page.title(),/UHD/)
    assert.deepEqual(await page.evaluate(()=>Object.keys(replays).filter(id=>replays[id])),['baku'])
    await page.setViewportSize({width:3840,height:2160})
    await snap('baku-4k')
    await largeCanvas()
  }
  await page.setViewportSize({width:390,height:844})
  await snap('baku-mobile')
  await page.setViewportSize({width:1360,height:840})
  await page.click('button[data-mode=chase]')
  await page.waitForFunction(()=>document.querySelector('#checkpoint').textContent.startsWith('T8 '))
  await snap('baku-approach')
  await page.locator('#seek').evaluate(el=>{el.value=+el.value+.85;el.dispatchEvent(new Event('input'))})
  await snap('baku-apex')
  const extra=['monza','silverstone','suzuka','spa','abudhabi','bahrain','nordschleife']
  const ids=['shanghai','monaco','barcelona','miami','baku',...extra]
  assert.deepEqual(await page.locator('nav button').evaluateAll(nodes=>nodes.map(b=>b.dataset.track)),ids)
  for(const id of ids){
    await page.click('button[data-track="'+id+'"]')
    await ready(id)
    if(uhd)assert.ok(await page.evaluate(()=>Object.values(replays).filter(Boolean).length<=2))
    if(process.argv.includes('--preview')){
      await page.click('button[data-mode=model]')
      await page.locator('#shots button').first().click()
      await snap(id+'-model')
      for(const index of [1,2]){await page.locator('#shots button').nth(index).click();await snap(id+'-view'+index)}
      await page.click('button[data-mode=chase]')
      await snap(id+'-start')
      await page.locator('#seek').evaluate(el=>{
        const r=window.replays[document.body.dataset.track]
        const f=r.frames.find(f=>f.cars[0].s>r.header.checkpoints[0].s+9)
        el.value=f.turn*r.header.dt;el.dispatchEvent(new Event('input'))
      })
      await snap(id+'-bend')
      continue
    }
    await page.click('button[data-mode=map]')
    await snap(id)
    for(const [button,ext] of [['save','glb'],['json','json']]){
      const [d]=await Promise.all([page.waitForEvent('download'),page.click('#'+button)])
      assert.equal(d.suggestedFilename(),id+'.'+ext)
      const lane=await page.evaluate(id=>window.replays[id].header.pit_lane,id)
      const json=await readFile((id==='baku'?'circuit-hd/baku/':'tracks/')+id+'.json')
      const expected=ext==='glb'?makeModel(JSON.parse(json),lane,true,uhd,undefined,fuhd):json
      assert.ok((await readFile(await d.path())).equals(expected))
    }
    await page.click('button[data-mode=model]')
    await snap(id+'-model')
    for(const index of [1,2]){
      const btn=page.locator('#shots button').nth(index)
      await btn.click()
      assert.equal(await btn.getAttribute('aria-pressed'),'true')
      await snap(id+'-view'+index)
      if(uhd&&extra.includes(id)&&index===(['spa','monza'].includes(id)?1:2)){
        assert.ok(+await page.inputValue('#seek')>0)
        await page.setViewportSize({width:3840,height:2160})
        await snap(id+'-4k')
        await largeCanvas()
        await page.setViewportSize({width:1360,height:840})
      }
    }
    if(id==='baku'||extra.includes(id))await page.locator('#shots button').first().click()
    await page.click('button[data-mode=chase]')
    await page.waitForFunction(()=>document.querySelector('#checkpoint').textContent.startsWith('T1 入弯'))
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
    if(id==='suzuka'){
      for(const [s,tag] of [[2530,'under'],[4925,'over']]){
        await page.locator('#seek').evaluate((el,s)=>{
          const r=window.replays.suzuka,seat=document.querySelector('#driver').selectedIndex
          el.value=r.frames.find(f=>f.cars[seat].s>=s).turn*r.header.dt
          el.dispatchEvent(new Event('input'))
        },s)
        await snap(id+'-'+tag)
      }
    }
    await page.locator('#seek').evaluate(el=>{el.value=el.max;el.dispatchEvent(new Event('input'))})
    await page.waitForFunction(()=>document.querySelector('#checkpoint').textContent.startsWith('全部通过'))
    console.log(id,'OK')
  }
  if(process.argv[3]&&!process.argv.includes('--preview')){
    const dir=process.argv[3]+'/回放'
    const file=(await readdir(dir)).find(name=>name.includes('monaco')&&name.endsWith('.json.gz'))
    await page.setInputFiles('#load',dir+'/'+file)
    await ready('monaco')
  }
  await page.setViewportSize({width:390,height:844})
  await page.click('button[data-mode=model]')
  await snap('mobile-model')
  await page.click('button[data-mode=map]')
  await snap('mobile')
  assert.deepEqual(errors,[])
}finally{await browser.close()}
