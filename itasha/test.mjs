// node itasha/test.mjs [private-cover.png|private-cover.jpg]
import {chromium} from 'playwright-core'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {mkdir,mkdtemp,readFile} from 'node:fs/promises'
import {pathToFileURL} from 'node:url'
import {packCars} from '../tracks/pack-cars.mjs'
import {carIndex,defaultDriver} from '../tracks/motion.js'
import {credit} from './autumn.js'

const cover=process.argv[2]
await mkdir('tmp/check',{recursive:true})
const folder=await mkdtemp('tmp/check/autumn-')
const show=folder+'/show.html'
execFileSync(process.execPath,['garage/pack.mjs',show,'--autumn',...(cover?[cover]:[]),'--race'])
const browser=await chromium.launch({channel:process.env.AIF1_BROWSER||'chrome',headless:true,chromiumSandbox:true})
try{
  const page=await browser.newPage({offline:true,viewport:{width:1440,height:900}})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.on('request',r=>{if(!/^(file|blob|data):/.test(r.url()))errors.push(r.url())})
  await page.goto(pathToFileURL(show).href)
  await page.waitForSelector('body[data-ready][data-cam=hero][data-team=adachi-autumn]',{state:'attached',timeout:60000})
  assert.equal(await page.getAttribute('#race','href'),'./adachi-race.html?driver=adachi&view=orbit&angle=side')
  assert.equal(await page.locator('h1').innerText(),'安達としまむら')
  const source=await readFile(cover||'assets/community/adachi.webp')
  const original=await page.locator('#thumb').evaluate(async el=>{
    await el.decode()
    const blob=await (await fetch(el.src)).blob()
    return [blob.type,blob.size,el.naturalWidth,el.naturalHeight]
  })
  const mime=cover?(source[0]===0xff?'image/jpeg':'image/png'):'image/webp'
  assert.deepEqual(original.slice(0,2),[mime,source.length])
  if(!cover)assert.deepEqual(original.slice(2),[1420,710])
  const byline=await page.textContent('#portrait small')
  assert.ok(byline.includes(credit))
  if(!cover)assert.ok(byline.includes('soyo174'))
  await page.click('#art')
  await page.waitForSelector('dialog[open]')
  await page.keyboard.press('Escape')
  assert.ok(await page.isVisible('#change'))
  await page.click('#bare')
  await page.waitForSelector('body[data-team=bare]',{state:'attached'})
  await page.click('#strip [data-team=adachi-autumn]')
  await page.waitForSelector('#thumb:visible')
  for(const view of ['hero','left','right','aft','top','crest']){
    await page.selectOption('#poses',view)
    assert.equal(await page.getAttribute('body','data-cam'),view)
    if(view==='left'||view==='right'){
      // A material with stale vertex colours renders a black shell, even
      // though a GLB with a fully valid colour texture can still be exported.
      const pixels=await page.locator('#stage').screenshot()
      const ink=await page.evaluate(async png=>{
        const canvas=await createImageBitmap(new Blob([Uint8Array.from(atob(png),c=>c.charCodeAt(0))]))
        const c=document.createElement('canvas')
        c.width=640;c.height=320
        const g=c.getContext('2d')
        g.drawImage(canvas,0,0,c.width,c.height)
        canvas.close()
        const {data}=g.getImageData(183,100,274,130)
        let red=0
        for(let i=0;i<data.length;i+=4)
          if(data[i+3]>245&&data[i]>135&&data[i]>data[i+1]*1.65&&data[i]>data[i+2]*1.2)red++
        return red
      },pixels.toString('base64'))
      assert.ok(ink>90,`${view} side lost the red sidepod graphics (${ink} px)`)
    }
    await page.mouse.move(1,1)
    await page.screenshot({path:folder+'/'+view+'.jpg',quality:96})
  }
  for(const width of [320,390,780,1024]){
    await page.setViewportSize({width,height:820})
    await page.click('#reset')
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await page.screenshot({path:folder+'/'+width+'.jpg',quality:92})
  }
  const download=async (id,filename)=>{
    const [d]=await Promise.all([page.waitForEvent('download'),page.click(id)])
    assert.equal(d.suggestedFilename(),filename)
    const path=folder+'/'+filename
    await d.saveAs(path)
    return path
  }
  const webp=await readFile(await download('#panel','adachi.webp'))
  if(!cover)assert.ok(webp.equals(source))
  assert.equal(webp.toString('ascii',8,12),'WEBP')
  assert.deepEqual(await page.evaluate(async data=>{
    const image=await createImageBitmap(new Blob([Uint8Array.from(atob(data),c=>c.charCodeAt(0))]))
    return [image.width,image.height]
  },webp.toString('base64')),[1420,710])
  const model=await download('#download','00-adachi-autumn.glb')
  const glb=await readFile(model)
  const json=JSON.parse(glb.toString('utf8',20,20+glb.readUInt32LE(12)))
  assert.equal(json.nodes.find(n=>n.name==='AIF1').extras.livery,'adachi-autumn')
  assert.equal(json.nodes.filter(n=>/^WHEEL_..$/.test(n.name)).length,4)
  assert.equal(json.nodes.filter(n=>/^WHEEL_.._BAND$/.test(n.name)).length,4)
  const mesh=name=>json.meshes[json.nodes.find(n=>n.name===name).mesh].primitives[0]
  assert.equal(json.materials[mesh('BODY_6').material].name,'Optics · lenses')
  assert.equal(json.materials[mesh('BODY_1').material].name,'AIF1_Wrap')
  assert.ok(json.accessors[mesh('BODY_1').attributes.TEXCOORD_0].count>100000)
  assert.equal(mesh('BODY_1').material,mesh('WING_REAR_2').material)
  assert.ok(json.nodes.find(n=>n.name==='AIF1').extras.credits.includes(byline))
  const cars=new Map()
  const {liveryDriver:driver}=await packCars((k,v)=>cars.set(k,v),['--livery','adachi',model])
  assert.equal(cars.size,5)
  assert.equal(driver,'adachi')
  assert.equal(carIndex(driver,2,driver),3)
  assert.equal(carIndex('Swift',3,driver),0)
  assert.equal(defaultDriver({names:['Vector',driver]},'?driver=adachi'),1)
  assert.equal(defaultDriver({names:['Vector',driver],humans:1},'?driver=adachi'),0)
  await assert.rejects(packCars(()=>{},['--livery','adachi']),/Expected --livery/)
  await assert.rejects(packCars(()=>{},['--livery','adachi',show]),/Invalid garage GLB/)
  const prior=await page.getAttribute('#thumb','src')
  await page.setInputFiles('#local',{name:'bad.png',mimeType:'image/png',buffer:Buffer.from('invalid')})
  await page.waitForSelector('#message:visible')
  assert.equal(await page.getAttribute('#thumb','src'),prior)
  assert.ok(await page.locator('#download').isEnabled())
  const fixture=await page.locator('#stage').screenshot()
  await page.setInputFiles('#local',{name:'fixture.png',mimeType:'image/png',buffer:fixture})
  await page.waitForFunction(()=>document.querySelector('#portrait small').textContent==='本地原画')
  assert.notEqual(await page.getAttribute('#thumb','src'),prior)
  assert.deepEqual(errors,[])
  console.log(folder,'OK')
}finally{await browser.close()}
