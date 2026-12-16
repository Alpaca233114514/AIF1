import {chromium} from 'playwright-core'
import {pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'

const browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
try{
  const page=await browser.newPage({offline:true,viewport:{width:1130,height:774},deviceScaleFactor:2})
  const errors=[]
  page.on('pageerror',e=>{errors.push(e.message);console.log(e.stack?.slice(0,350))})
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,180))})
  // 首站仍在加载时改选第二站，延迟后者以复现首帧竞态。 Hold the new track until the stale request completes.
  await page.addInitScript(()=>{
    const timer=setInterval(()=>{
      const button=document.querySelector('nav [data-track=barcelona]')
      if(!button?.onclick)return
      clearInterval(timer)
      const unpack=window.unpack
      const gate=new Promise(resolve=>window.releaseTrack=resolve)
      window.unpack=async id=>{
        if(id==='barcelona')await gate
        return unpack(id)
      }
      button.click()
    },5)
  })
  const url=pathToFileURL(process.argv[2])
  url.search='?track=shanghai&view=orbit'
  await page.goto(url.href,{timeout:90000})
  await page.waitForFunction(()=>window.releaseTrack!==undefined,null,{timeout:60000})
  await page.waitForTimeout(3500)
  await page.evaluate(()=>window.releaseTrack())
  await page.waitForSelector('body[data-track=barcelona]',{state:'attached',timeout:60000})
  await page.waitForFunction(()=>document.querySelector('#gear b').textContent==='1'&&
    document.querySelector('#position').textContent&&document.querySelector('time').textContent)
  assert.equal(await page.getAttribute('body','data-mode'),'orbit')
  const state=()=>page.evaluate(()=>[document.body.dataset.track,document.body.dataset.mode,...['time','#gear b','#speed','#position'].map(s=>document.querySelector(s).textContent)])
  assert.equal(await page.locator('#route #mapInfo').count(),0)
  const grid=page.locator('#strategy #startGrid')
  assert.equal(await page.locator('#startSlot small').innerText(),'GRID')
  assert.equal(await grid.innerText(),'01')
  await page.selectOption('#driver',{index:1})
  await page.waitForFunction(()=>document.querySelector('#startGrid').textContent==='02')
  await page.selectOption('#driver',{index:0})
  console.log('first',await state())
  assert.deepEqual(errors,[])
  await page.click('#play')
  await page.waitForFunction(()=>+document.querySelector('#speed').textContent>10)
  console.log('moving',await state())
  await page.click('#play')
  await page.click('nav [data-track=shanghai]')
  await page.waitForSelector('body[data-track=shanghai]',{state:'attached',timeout:60000})
  await page.waitForFunction(()=>document.querySelector('#speed').textContent==='0')
  console.log('return',await state())
  assert.deepEqual(errors,[])
}finally{await browser.close()}
