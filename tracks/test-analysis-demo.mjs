import {chromium} from 'playwright-core'
import {pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'

const browser=await chromium.launch({channel:'chrome',chromiumSandbox:true})
try {
  const page=await browser.newPage({offline:true,colorScheme:'dark',viewport:{width:1280,height:1200}})
  page.setDefaultTimeout(6500)
  const errors=[]
  page.on('pageerror',e=>{errors.push(e.message);console.error(e.message)})
  await page.goto(pathToFileURL(process.argv[2]).href)
  const card=page.locator('.rk-garage')
  const panel=card.locator('.eng')
  await panel.waitFor().catch(async e=>{console.log(await page.locator('aif1-arena').evaluate(el=>el.shadowRoot.innerText?.slice(-400) || el.shadowRoot.textContent.slice(-400)));throw e})
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))
  const header=card.locator('.garage-head')
  assert.ok(await header.evaluate(el=>{
    const r=el.getBoundingClientRect()
    return el.contains(el.getRootNode().elementFromPoint(r.left+25,r.top+20))
  }))
  await card.screenshot({path:process.argv[3]})
  await panel.locator('.focus button').nth(1).click()
  const sector=await panel.locator('.detail strong').first().innerText()
  await panel.locator('.row[data-id]').nth(1).locator('button').first().click()
  assert.equal(await panel.locator('.detail strong').first().innerText(),sector)
  await panel.locator('.row[data-id]').first().locator('[data-j="4"]').click()
  assert.match(await panel.locator('.detail').innerText(),/S05/)
  await panel.locator('.map path').nth(6).dispatchEvent('click')
  assert.match(await panel.locator('.detail').innerText(),/S07/)
  for(const tab of ['气动模拟','部件参数','数据分析']) {
    await card.getByText(tab,{exact:true}).click()
    assert.equal(await panel.isVisible(),tab==='数据分析')
  }
  const track=panel.locator('select').first(), race=panel.locator('select').last()
  let count=0
  for(const key of await track.locator('option').evaluateAll(rows=>rows.map(o=>o.value))){
    await track.selectOption(key)
    for(let i=0;i<await race.locator('option').count();i++){
      await race.selectOption({index:i})
      count++
      assert.doesNotMatch(await panel.innerText(),/NaN|undefined/)
      if(await panel.locator('.split').count()){
        await panel.locator('.split button').first().click()
        assert.match(await panel.locator('.detail').innerText(),/S01/)
      }
    }
  }
  assert.equal(count,29)
  await page.setViewportSize({width:390,height:844})
  await page.emulateMedia({colorScheme:'light'})
  assert.ok(await panel.evaluate(e=>e.scrollWidth<=e.clientWidth))
  await card.screenshot({path:process.argv[3].replace('.png','-mobile.png')})
  assert.deepEqual(errors,[])
  console.log('29 races passed')
} finally {await browser.close()}
