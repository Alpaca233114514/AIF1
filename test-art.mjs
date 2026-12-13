import {chromium} from 'playwright-core'
import {readFile,mkdir} from 'node:fs/promises'
import {pathToFileURL,fileURLToPath} from 'node:url'
import {join} from 'node:path'
import assert from 'node:assert/strict'
import {teams} from './liveries.js'

const dir=process.argv[2]||'AIF1-Art'
const browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
try{
  const page=await browser.newPage({offline:true,viewport:{width:1280,height:800}})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.on('requestfailed',req=>errors.push(req.url()))
  await page.goto(pathToFileURL(join(dir,'index.html')).href)
  await mkdir('tmp/check',{recursive:true})
  for(const i of [0,1,2]){
    await page.locator('nav button').nth(i).click()
    const sizes=await page.locator('article img').evaluateAll(async images=>{
      for(const img of images){
        img.loading='eager'
        await img.decode()
      }
      return images.map(img=>[img.naturalWidth,img.naturalHeight])
    })
    if(i===0)assert.equal(sizes.length,Object.keys(teams).length)
    if(i===2)assert.equal(sizes.length,2)
    else assert.ok(sizes.every(([w,h])=>w===h*2))
    console.log(i,sizes.length,sizes[0])
    if(i===0)await page.screenshot({path:'tmp/check/art.png'})
  }
  const originals=await Promise.all(['full','avatar'].map(async k=>
    'data:image/png;base64,'+(await readFile('assets/quartermaster-race-'+k+'.png')).toString('base64')))
  const alpha=await page.evaluate(urls=>Promise.all(urls.map(async src=>{
    const img=new Image()
    img.src=src
    await img.decode()
    const canvas=document.createElement('canvas')
    canvas.width=canvas.height=64
    const ctx=canvas.getContext('2d')
    ctx.drawImage(img,0,0,64,64)
    return [ctx.getImageData(0,0,1,1).data[3],ctx.getImageData(32,32,1,1).data[3]]
  })),originals)
  assert.ok(alpha.every(([corner,center])=>corner===0 && center>=250))
  await page.setViewportSize({width:390,height:800})
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  await page.fill('input','Kimi')
  assert.equal(await page.locator('article').count(),2)
  await page.locator('article button').first().click()
  await page.keyboard.press('ArrowRight')
  assert.equal(await page.textContent('dialog strong'),'Kimi · 小')
  await page.keyboard.press('ArrowLeft')
  const [original]=await Promise.all([page.context().waitForEvent('page',{timeout:5000}),page.click('dialog a')])
  await original.waitForLoadState()
  assert.ok((await readFile(fileURLToPath(original.url()))).equals(await readFile('assets/kimi.png')))
  await original.close()
  await page.keyboard.press('Escape')
  assert.equal(await page.locator('dialog').isVisible(),false)
  assert.deepEqual(errors,[])
  console.log('Art checks passed')
}finally{await browser.close()}
