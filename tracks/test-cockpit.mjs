import {chromium} from 'playwright-core'
import {pathToFileURL} from 'node:url'
import {mkdir} from 'node:fs/promises'
import assert from 'node:assert/strict'

const url=pathToFileURL(process.argv[2]).href
const dir='tmp/check/cockpit-'+Date.now()
await mkdir(dir,{recursive:true})
console.log(dir)
const browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
try{
  const page=await browser.newPage({offline:true,viewport:{width:1360,height:840}})
  const errors=[]
  page.on('pageerror',e=>{errors.push(e.message);console.error(e)})
  page.on('console',m=>{if(m.type()==='error')console.error(m.text().slice(0,250))})
  await page.goto(url,{timeout:60000})
  await page.waitForSelector('body[data-track]',{state:'attached',timeout:60000})
  const mode=key=>page.click('button[data-mode="'+key+'"]')
  const snap=async name=>{
    await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve()))))
    return page.screenshot({path:dir+'/'+name+'.jpg',quality:93})
  }
  if(await page.locator('body').getAttribute('data-track')!=='shanghai'){
    await page.click('button[data-track=shanghai]')
    await page.waitForSelector('body[data-track=shanghai]',{state:'attached',timeout:60000})
  }
  await snap('opening')
  await mode('chase')
  // The focused colour must remain visible above the rest of the grid.
  const driver=page.locator('#driver')
  const original=await driver.evaluate(el=>el.selectedIndex)
  const count=await driver.locator('option').count()
  for(const seat of new Set([original,(original+1)%count])){
    await driver.selectOption({index:seat})
    await page.waitForFunction(seat=>{
      const selected=document.querySelector('#board .selected')
      if(selected?.querySelector('span').textContent!==document.querySelector('#driver').options[seat].text.slice(0,14))return false
      const color=parseInt(selected.style.getPropertyValue('--car-color').slice(1),16)
      const map=document.querySelector('#map')
      const data=map.getContext('2d').getImageData(0,0,map.width,map.height).data
      let pixels=0
      for(let i=0;i<data.length;i+=4){
        if(((data[i]<<16)|(data[i+1]<<8)|data[i+2])===color)pixels++
      }
      return pixels>115 && pixels<220
    },seat)
  }
  const colors=await page.locator('#board>div').evaluateAll(rows=>rows.map(r=>r.style.getPropertyValue('--car-color')))
  assert.equal(new Set(colors).size,count)
  await driver.selectOption({index:original})
  await checkDial()
  await page.locator('#seek').evaluate(el=>{el.value=47.1;el.dispatchEvent(new Event('input'))})
  await snap('chase')
  async function checkDial(){
    if(!await page.isVisible('#energy'))return
    const data=await page.locator('#energy').evaluate(el=>{
      const speed=document.querySelector('#speed').getBoundingClientRect()
      const ers=el.querySelector('div').getBoundingClientRect()
      return {
        clear:ers.right<speed.left||ers.top>=speed.bottom,
        singleLine:ers.height<=parseFloat(getComputedStyle(el.querySelector('div')).lineHeight)+1,
        gear:document.querySelector('#gear b').textContent,
        unit:document.querySelector('#readout small').textContent,
        ticks:document.querySelectorAll('#ticks text').length,
        label:el.querySelector('strong').textContent,
        charge:parseFloat(document.querySelector('#charge').getAttribute('stroke-dasharray')),
        color:getComputedStyle(el.querySelector('strong')).color
      }
    })
    assert.ok(data.clear)
    assert.ok(data.singleLine)
    assert.match(data.gear,/^[1-8]$/)
    assert.equal(data.unit,'KM/H')
    assert.equal(data.ticks,11)
    assert.equal(data.label,'ERS '+data.charge+'%')
    assert.ok(data.charge>=0&&data.charge<=100)
    assert.ok(['rgb(255, 206, 105)','rgb(111, 245, 255)','rgb(182, 230, 255)'].includes(data.color))
  }
  await checkDial()
  await page.click('#guide')
  assert.equal(await page.getAttribute('#guide','aria-pressed'),'false')
  await page.click('#details')
  assert.ok(await page.isVisible('#throttle'))
  if(await page.evaluate(()=>['grip-6','grip-7','grip-8','grip-9','grip-10','grip-11','grip-12','grip-13','grip-14','grip-15','grip-16','grip-17','grip-18','grip-19'].includes(window.replays.shanghai.header.physics))){
    assert.ok(await page.isVisible('#loads'))
    assert.match(await page.textContent('#steering'),/前轮 -?\d+\.\d{2}°/)
    assert.equal(await page.locator('#loads b').count(),4)
  }
  await snap('details')
  await page.click('#guide')
  await page.click('#details')
  const drag=async()=>{
    await page.mouse.move(650,400)
    await page.mouse.down()
    await page.mouse.move(840,430,{steps:5})
    await page.mouse.up()
    await page.mouse.wheel(0,-100)
    await page.mouse.move(5,500)
  }
  for(const key of ['orbit','free']){
    await mode(key)
    const before=await snap(key)
    await drag()
    assert.ok(!(await snap(key+'-drag')).equals(before))
    await page.selectOption('#driver',{index:0})
    assert.equal(await page.getAttribute('body','data-mode'),key)
    await page.locator('#seek').evaluate(el=>{el.value=53;el.dispatchEvent(new Event('input'))})
    await snap(key+'-seek')
    if(key==='free'){
      const lock=page.locator('#trackLock')
      const tag=page.locator('#focusTag')
      assert.equal(await lock.getAttribute('aria-pressed'),'true')
      assert.ok(await tag.isVisible())
      const still=await snap('still')
      await page.keyboard.down('w')
      await page.waitForTimeout(400)
      await page.keyboard.up('w')
      assert.ok(!(await snap('move')).equals(still))
      assert.equal(await lock.getAttribute('aria-pressed'),'false')
      await page.keyboard.press('f')
      await tag.waitFor({state:'visible'})
      assert.equal(await lock.getAttribute('aria-pressed'),'true')
      await lock.click()
      await page.locator('#board>div[data-seat="'+(1%count)+'"]').click()
      assert.equal(await driver.evaluate(el=>el.selectedIndex),1%count)
      assert.equal(await page.getAttribute('body','data-mode'),'free')
      assert.equal(await lock.getAttribute('aria-pressed'),'true')
      await page.click('#play')
      await page.waitForFunction(()=>+document.querySelector('#seek').value>53.3)
      await page.click('#play')
      const box=await tag.boundingBox()
      assert.ok(box&&Math.abs(box.x+box.width/2-680)<200&&box.y>100&&box.y<610)
    }
  }
  await mode('map')
  await snap('map')
  await mode('chase')
  for(const [width,height] of [[390,844],[844,390],[1024,720],[1280,720]]){
    await page.setViewportSize({width,height})
    await snap('chase-'+width)
    await checkDial()
    const overflow=await page.evaluate(()=>[...document.querySelectorAll('header button,header a,footer button,footer select')].filter(el=>{
      const r=el.getBoundingClientRect()
      return r.width>0&&(r.left<0||r.right>innerWidth||r.bottom>innerHeight||r.top<0)
    }).map(el=>el.textContent))
    assert.deepEqual(overflow,[])
  }
  assert.deepEqual(errors,[])
}finally{await browser.close()}
