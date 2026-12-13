import assert from 'node:assert/strict'
import { readFile, mkdir } from 'node:fs/promises'
import { pathToFileURL } from 'node:url'
import { chromium } from 'playwright-core'

const url = pathToFileURL(process.argv[2] || 'AIF1.html').href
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
  await page.waitForSelector('#studio[data-team]', {timeout:15000})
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
  const skins = []
  for (const [key,no] of [['gemini','04'],['gpt','06'],['claude','03']]) {
    await page.click('[data-team="'+key+'"]')
    await page.waitForSelector('#studio[data-team="'+key+'"]')
    const frame = await snapshot()
    assert.ok(skins.every(old => !old.equals(frame)))
    skins.push(frame)
    await page.screenshot({path:'tmp/check/show-'+key+'.png'})
    const [download] = await Promise.all([page.waitForEvent('download'),page.click('#download')])
    const name = no+'-'+key+'.glb'
    assert.equal(download.suggestedFilename(), name)
    assert.ok((await readFile(await download.path())).equals(await readFile('models/'+name)),name)
    console.log(name, 'OK')
  }
  assert.ok(await page.locator('img').evaluateAll(images=>images.length===3 && images.every(i=>i.naturalWidth>0)))
  assert.deepEqual(errors,[])
  console.log('Offline checks passed')
} finally {
  await browser.close()
}
