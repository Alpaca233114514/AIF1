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
  await page.locator('#seek').evaluate(el=>{el.value=47.1;el.dispatchEvent(new Event('input'))})
  await snap('chase')
  await page.click('#guide')
  assert.equal(await page.getAttribute('#guide','aria-pressed'),'false')
  await page.click('#details')
  assert.ok(await page.isVisible('#throttle'))
  if(await page.evaluate(()=>['grip-6','grip-7','grip-8','grip-9','grip-10','grip-11','grip-12'].includes(window.replays.shanghai.header.physics))){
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
      const still=await snap('still')
      await page.keyboard.down('w')
      await page.waitForTimeout(400)
      await page.keyboard.up('w')
      assert.ok(!(await snap('move')).equals(still))
    }
  }
  await mode('map')
  await snap('map')
  await mode('chase')
  for(const [width,height] of [[390,844],[844,390],[1024,720],[1280,720]]){
    await page.setViewportSize({width,height})
    await snap('chase-'+width)
    const overflow=await page.evaluate(()=>[...document.querySelectorAll('header button,header a,footer button,footer select')].filter(el=>{
      const r=el.getBoundingClientRect()
      return r.width>0&&(r.left<0||r.right>innerWidth||r.bottom>innerHeight||r.top<0)
    }).map(el=>el.textContent))
    assert.deepEqual(overflow,[])
  }
  assert.deepEqual(errors,[])
}finally{await browser.close()}
