// npm run test:garage -- [output.html] [chrome|msedge] [--photo]
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {pathToFileURL} from 'node:url'
import {chromium} from 'playwright-core'

const args=process.argv.slice(2).filter(arg=>!arg.startsWith('--'))
const url=pathToFileURL(args[0]||'AIF1-Garage-RT.html').href
const browser=await chromium.launch({channel:args[1]||'chrome',headless:true,chromiumSandbox:true})
try{
  const errors=[]
  const page=await browser.newPage({offline:true,viewport:{width:1280,height:720}})
  page.on('pageerror',error=>errors.push(error.message))
  page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text())})
  page.on('request',req=>{
    if(req.url()!==url&&!/^(blob|data):/.test(req.url()))errors.push(req.url())
  })
  const download=async button=>{
    const [file]=await Promise.all([page.waitForEvent('download'),page.click(button)])
    return readFile(await file.path())
  }
  const dimensions=png=>[png.readUInt32BE(16),png.readUInt32BE(20)]
  const body=page.locator('body')
  await page.goto(url)
  await page.waitForSelector('body[data-ready][data-rt="on"]',{state:'attached',timeout:60000})
  assert.equal(await body.getAttribute('data-triangles'),'536563')
  assert.ok((await download('#download')).equals(await readFile('assets/chassis-low.glb')))
  const stage=page.locator('#stage')
  const initial=await stage.screenshot()
  await page.keyboard.down('v')
  assert.equal(await body.getAttribute('data-rt'),'off')
  await page.keyboard.up('v')
  assert.equal(await body.getAttribute('data-rt'),'on')
  await page.keyboard.press('ArrowRight')
  assert.ok(!initial.equals(await stage.screenshot()))
  await page.click('#reset')
  assert.equal(await body.getAttribute('data-cam'),'hero')
  await page.click('#capture')
  await page.waitForSelector('#photo[open]')
  await page.keyboard.press('ArrowLeft')
  assert.equal(await body.getAttribute('data-cam'),'hero')
  for(const edge of [3840,2560,1920]){
    await page.click('[data-edge="'+edge+'"]')
    assert.deepEqual(dimensions(await download('#photo-quick')),[edge,edge*9/16])
  }
  if(process.argv.includes('--photo')){
    await page.click('[data-samples="8"]')
    await page.click('#photo-run')
    await page.waitForSelector('#photo-run[data-busy="false"]',{timeout:600000})
    assert.ok(await page.isEnabled('#photo-save'),await page.textContent('#photo-state'))
    assert.deepEqual(dimensions(await download('#photo-save')),[1920,1080])
    // Check the upper wall where mixing raw normal encodings darkens the backdrop.
    const brightness=await page.locator('#photo-image').evaluate(canvas=>{
      const ctx=canvas.getContext('2d')
      const row=ctx.getImageData(0,Math.floor(canvas.height*.06),canvas.width,1).data
      let sum=0
      for(let i=0;i<row.length;i+=4)sum+=row[i]+row[i+1]+row[i+2]
      return sum/(canvas.width*3)
    })
    assert.ok(brightness>10,'Unlit studio backdrop')
  }
  await page.keyboard.press('Escape')
  await page.waitForSelector('#photo',{state:'hidden'})
  await page.setViewportSize({width:360,height:740})
  await page.click('#lamp')
  assert.equal(await body.getAttribute('data-dark'),'false')
  assert.deepEqual(errors,[])
  console.log('Offline garage OK')
}finally{
  await browser.close()
}
