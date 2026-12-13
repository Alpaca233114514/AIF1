import assert from 'node:assert/strict'
import { readFile, mkdir } from 'node:fs/promises'
import { pathToFileURL } from 'node:url'
import { chromium } from 'playwright-core'

import { teams } from './liveries.js'
const url = pathToFileURL(process.argv[2] || 'AIF1-Garage-25.html').href
const browser = await chromium.launch({channel:process.argv[3] || 'chrome', headless:true, chromiumSandbox:true})
try {
  const page = await browser.newPage({offline:true, viewport:{width:1440,height:900}})
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', msg => {
    if (msg.type()==='error') errors.push(msg.text())
    if (msg.type()!=='log') console.log(msg.text().slice(0,300))
  })
  page.on('request', req => {
    if (req.url() !== url && !/^(blob|data):/.test(req.url())) errors.push(req.url())
  })
  await mkdir('tmp/check', {recursive:true})
  await page.goto(url)
  await page.waitForSelector('#studio[data-team]', {timeout:30000})
  const canvas = page.locator('#studio canvas')
  const snapshot = () => canvas.screenshot()
  const initial = await snapshot()
  await page.mouse.move(750,460)
  await page.mouse.down()
  await page.mouse.move(980,530,{steps:6})
  await page.mouse.up()
  const rotated = await snapshot()
  assert.ok(!initial.equals(rotated),'Drag should rotate the model')
  await canvas.evaluate(el=>el.addEventListener('wheel',()=>el.dataset.zoom='yes',{once:true}))
  await page.mouse.wheel(0,350)
  await page.waitForSelector('canvas[data-zoom="yes"]')
  assert.ok(!rotated.equals(await snapshot()),'Wheel should zoom')
  const views = []
  for (const angle of ['top','left','right','back','hero']) {
    await page.click('[data-view="'+angle+'"]')
    const frame = await snapshot()
    assert.ok(views.every(old=>!old.equals(frame)))
    views.push(frame)
  }
  const entries=Object.entries(teams)
  assert.equal(entries.length,25)
  assert.equal(new Set(entries.map(([,t])=>t.no)).size,25)
  const images=[]
  for (const [key,{no}] of [...entries,['bare',{}]]) {
    const bare=key==='bare'
    await page.click(bare?'#bare':'[data-team="'+key+'"]')
    await page.waitForSelector('#studio[data-team="'+key+'"]')
    if(!bare){
      assert.equal(await page.textContent('#number'),no)
      const frame=await snapshot()
      assert.ok(images.every(old=>!old.equals(frame)),key)
      images.push(frame)
    }
    if(['quartermaster-race','sonnet','bare','gpt','astra','fable'].includes(key))
      await page.screenshot({path:'tmp/check/show-'+key+'.png'})
    const [download]=await Promise.all([page.waitForEvent('download'),page.click('#download')])
    const name=bare?'AIF1-bare.glb':no+'-'+key+'.glb'
    assert.equal(download.suggestedFilename(),name)
    const data=await readFile(await download.path())
    assert.equal(data.toString('ascii',0,4),'glTF')
    assert.equal(data.readUInt32LE(8),data.length)
    const doc=JSON.parse(data.toString('utf8',20,20+data.readUInt32LE(12)))
    assert.equal(doc.nodes.find(n=>n.name==='AIF1').extras.livery,bare?null:key)
    assert.equal(doc.nodes.filter(n=>/^WHEEL_..$/.test(n.name)).length,4)
    const wrap=doc.materials.find(m=>m.name==='AIF1_Wrap').pbrMetallicRoughness
    assert.equal(Boolean(wrap.baseColorTexture),!bare)
    if(!bare){
      const texture=doc.textures[wrap.baseColorTexture.index]
      const image=doc.images[texture.source]
      assert.ok(doc.bufferViews[image.bufferView].byteLength>100000,key)
    }
    console.log(name,'OK')
  }
  await page.setViewportSize({width:390,height:800})
  await page.click('#prev')
  await page.waitForSelector('#studio[data-team="quartermaster-race"]')
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  await page.keyboard.press('ArrowRight')
  await page.waitForSelector('#studio[data-team="gemini"]')
  await page.click('#next')
  await page.waitForSelector('#studio[data-team="gpt"]')
  assert.ok(await page.locator('img').evaluateAll(images=>images.length===25 && images.every(i=>i.naturalWidth>0)))
  assert.deepEqual(errors,[])
  console.log('Offline checks passed')
} finally {
  await browser.close()
}
