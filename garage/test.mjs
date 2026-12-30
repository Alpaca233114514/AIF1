// npm run test:garage -- [output.html] [chrome|msedge] [--photo]
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import {pathToFileURL} from 'node:url'
import {chromium} from 'playwright-core'
import {teams} from '../liveries.js'
import {selectCar,download,checkModel} from './checks.mjs'

const args=process.argv.slice(2).filter(arg=>!arg.startsWith('--'))
const checkWraps=process.argv.includes('--check-wraps')
const url=pathToFileURL(args[0]||'AIF1-Garage.html').href+(checkWraps?'?livery=bare':'')
const browser=await chromium.launch({channel:args[1]||process.env.AIF1_BROWSER||'chrome',headless:true,chromiumSandbox:true})
try{
  const errors=[]
  const page=await browser.newPage({offline:true,viewport:{width:1280,height:720}})
  page.on('pageerror',error=>errors.push(error.message))
  page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text())})
  page.on('request',req=>{
    if(req.url()!==url&&!/^(blob|data):/.test(req.url()))errors.push(req.url())
  })
  const dimensions=png=>[png.readUInt32BE(16),png.readUInt32BE(20)]
  const body=page.locator('body')
  const selected=key=>page.waitForSelector('body[data-team="'+key+'"] #download:enabled')
  const snapshot=()=>page.screenshot({clip:{x:300,y:227,width:680,height:282}})
  await page.goto(url)
  await page.waitForSelector('body[data-ready][data-rt="on"]',{state:'attached',timeout:60000})
  assert.equal(await body.getAttribute('data-triangles'),'536563')
  assert.equal(await page.title(),'AIF1 · 车库')
  assert.equal(await page.locator('#rt,#compare').count(),0)
  if(checkWraps){
    assert.equal(await page.locator('[id^="wrap-"]').count(),25)
    await page.evaluate(()=>document.querySelectorAll('[id^="art-"][type="application/octet-stream"]').forEach(el=>el.remove()))
  }
  const initial=await snapshot()
  await page.mouse.move(650,350)
  await page.mouse.down()
  await page.mouse.move(890,400,{steps:5})
  await page.mouse.up()
  const rotated=await snapshot()
  assert.ok(!initial.equals(rotated),'Drag should rotate the car')
  const before=await body.getAttribute('data-frame')
  await page.mouse.wheel(0,320)
  await page.waitForFunction(old=>document.body.dataset.frame!==old,before)
  assert.ok(!rotated.equals(await snapshot()),'Scroll should zoom')
  const poses=await page.locator('#poses option').evaluateAll(opts=>opts.map(o=>o.value))
  assert.equal(poses.length,11)
  const views=[]
  for(const id of poses){
    await page.selectOption('#poses',id)
    assert.equal(await body.getAttribute('data-cam'),id)
    const shot=await snapshot()
    assert.ok(views.every(v=>!v.equals(shot)),id)
    views.push(shot)
  }
  await page.click('#reset')
  await page.keyboard.press('ArrowRight')
  assert.equal(await body.getAttribute('data-cam'),'left')
  await page.click('#catalog')
  const community=[
    ['duet','52','@wenhe-p'],['wink','53','@wenhe-p'],
    ['lindverne','66','@yumegrid'],
    ['geminitwins','27','@sumimumu'],
    ['yakumo','08','Subitto'],['saigyouji','09','Subitto'],
    ['bokuyaba','71','Alpaca233114514'],['bloom-into-you','72','Alpaca233114514'],
    ['404','75','Alpaca233114514 · Codex'],['irreel','45','renellis-dev'],['botan','73','Alpaca233114514'],['saki','74','Alpaca233114514']
  ]
  assert.equal(await page.locator('#grid button').count(),Object.keys(teams).length+community.length+2)
  await page.click('#grid [data-team="adachi-autumn"]')
  await selected('adachi-autumn')
  assert.equal(await page.isVisible('#art-tools'),true)
  assert.equal(await page.isVisible('#thumb'),true)
  assert.ok((await download(page,'#panel','adachi.webp')).equals(await readFile('assets/community/adachi.webp')))
  assert.equal(await page.isVisible('#race'),false)
  assert.equal(await page.isVisible('#gallery'),false)
  if(!checkWraps){
    for(const [key,no,artist] of community){
      await selectCar(page,key)
      assert.equal(await page.textContent('#variant'),'社区车衣 · '+artist)
      const data=await download(page,'#download',no+'-'+key+'.glb')
      if(['duet','wink','lindverne','geminitwins'].includes(key)){
        assert.ok(data.equals(await readFile('models/'+no+'-'+key+'.glb')),key)
        continue
      }
      if(key==='yakumo'||key==='saigyouji'){
        assert.ok(data.equals(await readFile('assets/'+no+'/s01.glb')),key)
        assert.equal(await body.getAttribute('data-triangles'),'554927')
        continue
      }
      assert.equal(await body.getAttribute('data-triangles'),'536563')
      const meta=checkModel(data,key)
      assert.ok(meta.credits.includes(artist))
      assert.equal(meta.numbered,false)
    }
  }
  const entries=Object.entries(teams)
  assert.equal(entries.length,25)
  assert.equal(new Set(entries.map(([,t])=>t.no)).size,25)
  const frames=[]
  for(const [key,{no}] of entries){
    await selectCar(page,key)
    assert.equal(await body.getAttribute('data-cam'),'left')
    assert.equal(await page.textContent('#number'),no)
    const shot=await snapshot()
    assert.ok(frames.every(f=>!f.equals(shot)),key+' unchanged')
    frames.push(shot)
    const bytes=await download(page,'#download',no+'-'+key+'.glb')
    let atlas
    const meta=checkModel(bytes,key,data=>{atlas=data})
    if(checkWraps){
      assert.equal(meta.numbered,false,key)
      const source=await readFile('assets/'+key+'.png').catch(error=>{
        if(error.code!=='ENOENT')throw error
        return readFile('tmp/meow-wraps/'+key+'.webp')
      })
      // 从 GLB 取实际侧箱，与原画中心比对。 Compare the exported sidepod to the source portrait.
      const error=await page.evaluate(async ([wrap,portrait])=>{
        const decode=data=>createImageBitmap(new Blob([Uint8Array.fromBase64?
          Uint8Array.fromBase64(data):Uint8Array.from(atob(data),c=>c.charCodeAt(0))]))
        const [map,art]=await Promise.all([decode(wrap),decode(portrait)])
        const canvas=document.createElement('canvas')
        canvas.width=1420;canvas.height=710
        const ctx=canvas.getContext('2d',{willReadFrequently:true})
        ctx.drawImage(map,-1420,-376)
        const actual=ctx.getImageData(410,205,600,300).data
        ctx.clearRect(0,0,1420,710)
        ctx.drawImage(art,0,0,1420,710)
        const expected=ctx.getImageData(410,205,600,300).data
        map.close();art.close()
        let sum=0,count=0
        for(let i=0;i<actual.length;i+=4)if(expected[i+3]===255){
          for(let j=0;j<3;j++)sum+=Math.abs(actual[i+j]-expected[i+j])
          count++
        }
        return count>1000?sum/(count*3):Infinity
      },[atlas.toString('base64'),source.toString('base64')])
      assert.ok(error<12,key+' portrait RGB error '+error)
      console.log(key,'RGB error',error.toFixed(2))
    }
    if(frames.length%5===0)console.log(frames.length,'liveries checked')
  }
  await selectCar(page,'bare')
  assert.ok((await download(page,'#download','AIF1-chassis-low.glb')).equals(await readFile('assets/chassis-low.glb')))
  console.log('25 liveries, bare chassis, 11 views and GLB exports OK')
  await page.keyboard.press('a')
  await selected('adachi-autumn')
  await page.click('#next')
  await selected('claude')
  await page.click('#reset')
  await page.click('#hide')
  assert.ok(await page.isHidden('#ui'))
  await page.keyboard.press('h')
  assert.ok(await page.isVisible('#ui'))
  await page.click('#capture')
  await page.waitForSelector('#photo[open]')
  assert.deepEqual(await page.locator('[data-samples]').allTextContents(),['8','32','128','256'])
  assert.equal(await page.textContent('[data-samples][aria-pressed=true]'),'32')
  await page.keyboard.press('ArrowLeft')
  assert.equal(await body.getAttribute('data-cam'),'hero')
  for(const edge of [3840,2560,1920]){
    await page.click('[data-edge="'+edge+'"]')
    assert.deepEqual(dimensions(await download(page,'#photo-quick')),[edge,edge*9/16])
  }
  await page.click('#photo-run')
  await page.click('#photo-run')
  assert.equal(await page.textContent('#photo-state'),'已停止')
  if(process.argv.includes('--photo')){
    await page.click('[data-samples="8"]')
    await page.click('#photo-run')
    await page.waitForSelector('#photo-run[data-busy="false"]',{timeout:600000})
    assert.ok(await page.isEnabled('#photo-save'),await page.textContent('#photo-state'))
    assert.equal(await page.textContent('#photo-badge'),'8 / 8 次采样')
    assert.deepEqual(dimensions(await download(page,'#photo-save','03-claude-hero-night-1920x1080-8spp.png')),[1920,1080])
    // The near plane used for interactive depth precision must not clip the
    // floor. Both edges of the studio should be lit.
    const [top,bottom,variation]=await page.locator('#photo-image').evaluate(canvas=>{
      const ctx=canvas.getContext('2d')
      function row(y){
        const data=ctx.getImageData(0,Math.floor(canvas.height*y),canvas.width,1).data
        const gray=[]
        for(let i=0;i<data.length;i+=4)gray.push((data[i]+data[i+1]+data[i+2])/3)
        return [gray.reduce((v,n)=>v+n,0)/gray.length,Math.max(...gray)-Math.min(...gray)]
      }
      return [row(.06)[0],...row(.965)]
    })
    assert.ok(top>10&&bottom>10&&variation>5,'Unlit or clipped studio backdrop')
    console.log('Photograph OK')
  }
  await page.keyboard.press('Escape')
  await page.waitForSelector('#photo',{state:'hidden'})
  for(const [width,height] of [[320,650],[390,844],[844,390],[1024,768]]){
    await page.setViewportSize({width,height})
    await page.click('#lamp')
    await page.click('#catalog')
    await page.click('#grid [data-team=gpt]')
    await selected('gpt')
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    assert.ok(await page.locator('#capture').isVisible())
    await page.keyboard.press('a')
    await selected('claude')
  }
  assert.deepEqual(errors,[])
  console.log('Offline garage OK')
}finally{await browser.close()}
