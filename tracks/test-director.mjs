import {chromium} from 'playwright-core'
import {mkdir,readFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {pathToFileURL} from 'node:url'
import {gunzipSync} from 'node:zlib'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import assert from 'node:assert/strict'

const viewer=resolve(process.argv[2]||'AIF1-UHD.html')
const folder=resolve('tmp/film-'+Date.now())
await mkdir(folder,{recursive:true})
console.log(folder)
const browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
let server
try{
  const page=await browser.newPage({viewport:{width:1440,height:810}})
  page.setDefaultTimeout(90000)
  const errors=[]
  page.on('pageerror',e=>{errors.push(e.message);console.error(e.message.slice(0,300))})
  page.on('console',m=>{if(m.type()==='error')console.error(m.text().slice(0,300))})
  page.on('dialog',async d=>{errors.push(d.message());await d.dismiss()})
  const ready=id=>page.waitForSelector('body[data-track="'+id+'"]',{state:'attached'})
  async function save(selector,name){
    const event=page.waitForEvent('download')
    await page.click(selector)
    const download=await event
    if (name.endsWith('.mp4')) assert.match(download.suggestedFilename(),/^AIF1-/)
    assert.ok(download.suggestedFilename().endsWith(name.slice(name.indexOf('.'))))
    const path=resolve(folder,name)
    await download.saveAs(path)
    return path
  }
  await page.goto(pathToFileURL(viewer).href,{waitUntil:'domcontentloaded'})
  await page.waitForSelector('body[data-track]',{state:'attached'})
  if(await page.getAttribute('body','data-track')!=='shanghai')await page.click('nav [data-track=shanghai]')
  await ready('shanghai')
  const original=await page.evaluate(()=>replays.shanghai.frames.length)
  await page.click('[data-mode=chase]')
  for(const width of [360,390,1280]){
    await page.setViewportSize({width,height:800})
    assert.ok(await page.locator('#film').evaluate(el=>el.getBoundingClientRect().right<=innerWidth))
  }
  await page.click('#film')
  await page.keyboard.press('h')
  assert.ok(await page.locator('header').isHidden())
  await page.keyboard.press('Escape')
  await page.fill('#inTime','4')
  await page.fill('#outTime','2')
  await page.click('#appendShot')
  assert.equal(await page.locator('#takes li').count(),0)
  const span=Number(process.argv[3]||.4)
  const plan=[['fly',1],['duel',4],['chase',8],['pan',13],['orbit',17]]
  for(const [kind,at] of plan){
    await page.selectOption('#angle',kind)
    await page.fill('#inTime',String(at))
    await page.fill('#outTime',String(at+span))
    if(kind==='orbit')await page.selectOption('#tempo','0.5')
    await page.click('#appendShot')
  }
  await page.screenshot({path:resolve(folder,'editor.png')})
  const race=await save('#exportReplay','race.json.gz')
  const doc=JSON.parse(gunzipSync(await readFile(race)))
  assert.equal(doc.frames.length,original)
  assert.equal(doc.filming.shots.length,5)
  assert.ok(!doc.stints&&!doc.guide&&doc.result)
  console.log('export',original,doc.names,doc.header.physics)
  await page.click('#closeFilm')
  await page.click('nav [data-track=monaco]')
  await ready('monaco')
  await page.setInputFiles('#load',race)
  await ready('shanghai')
  await page.click('#film')
  assert.equal(await page.locator('#takes li').count(),5)
  await page.click('#preview')
  await page.waitForSelector('body.filming',{state:'attached'})
  await page.click('#stopFilm')
  await page.waitForSelector('#director')
  assert.equal(await page.textContent('#filmNote'),'已停止')
  const fps=Number(process.argv[4]||30)
  await page.selectOption('#fps',String(fps))
  const video=await save('#encode','film.mp4')
  const bytes=await readFile(video)
  assert.equal(bytes.toString('ascii',4,8),'ftyp')
  assert.ok(bytes.length>10000)
  assert.match(await page.textContent('#filmNote'),new RegExp(Math.round(span*6*fps)+' 帧'))
  console.log('video',video,bytes.length)
  assert.deepEqual(errors,[])
  await page.goto('about:blank')
  server=spawn('python',['-X','utf8','tracks/race.py','--mode','gp','--humans','2','--no-browser','--viewer',viewer],
    {windowsHide:true,stdio:['ignore','pipe','inherit']})
  const [line]=await once(server.stdout,'data')
  await page.goto(String(line).trim())
  await ready('shanghai')
  await page.keyboard.down('w')
  await page.click('#play')
  await page.waitForFunction(()=>document.querySelector('time').textContent>='0:01.2')
  const partial=JSON.parse(gunzipSync(await readFile(await save('#exportReplay','partial.json.gz'))))
  assert.equal(partial.partial,true)
  assert.equal(partial.human_seats,2)
  assert.equal(partial.frames[0].turn,0)
  assert.equal(partial.actions.length,partial.frames.at(-1).turn)
  assert.ok(partial.actions.length>=12)
  console.log('live GP',partial.actions.length)
  assert.deepEqual(errors,[])
}finally{
  if(server)server.kill()
  await browser.close()
}
