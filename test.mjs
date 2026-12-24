import {chromium} from 'playwright-core'
import {once} from 'node:events'
import {mkdir,writeFile,readFile} from 'node:fs/promises'
import {existsSync} from 'node:fs'
import {build} from 'esbuild-wasm'
import assert from 'node:assert/strict'
import {serve} from './server.mjs'
import {teams} from './liveries.js'
import {selectCar,download,checkModel} from './garage/checks.mjs'
import {packCars} from './tracks/pack-cars.mjs'

const server=serve(0)
await once(server,'listening')
let browser
try{
  browser=await chromium.launch({channel:process.env.AIF1_BROWSER||'chrome',headless:true,chromiumSandbox:true})
  const page=await browser.newPage({viewport:{width:1440,height:900}})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text())})
  const base='http://127.0.0.1:'+server.address().port
  await page.goto(base+'/?livery=gemini#left')
  await page.waitForSelector('body[data-ready][data-team=gemini][data-cam=left]',{state:'attached',timeout:60000})
  const writing=process.argv.includes('--build')
  if(writing)await mkdir('models',{recursive:true})
  await mkdir('tmp/check',{recursive:true})
  for(const key of ['gemini','gpt','claude']){
    await selectCar(page,key)
    assert.equal(await page.getAttribute('body','data-cam'),'left')
    await page.screenshot({path:'tmp/check/'+key+'-left.png'})
    const name=teams[key].no+'-'+key+'.glb'
    const bytes=await download(page,'#download',name)
    const meta=checkModel(bytes,key)
    assert.equal(meta.numbered,!existsSync('assets/'+key+'.png')&&!existsSync('tmp/meow-wraps/'+key+'.webp'))
    const path='models/'+name
    if(writing&&!existsSync(path))await writeFile(path,bytes,{flag:'wx'})
    console.log(name,bytes.length,'bytes')
  }
  if(writing){
    const cars=new Map()
    await packCars((key,data)=>cars.set(key,data),[])
    assert.deepEqual([...cars.keys()],['chassis','04-gemini','06-gpt','03-claude'])
    for(const [key,asset] of cars)if(key!=='chassis')assert.equal(asset.toString('ascii',1,4),'PNG')
  }
  // Exercise the public car API with and without an image, independently of
  // local artwork. Keep the test harness out of the distributed studio.
  await page.goto('about:blank')
  const api=await build({stdin:{contents:'export * from "./car.js";export {drawWrap,panelRect} from "./itasha/autumn.js";export {Box3,Vector3} from "three"',resolveDir:process.cwd()},
    platform:'browser',target:'es2022',bundle:true,write:false,format:'iife',globalName:'garage'})
  await page.addScriptTag({content:api.outputFiles[0].text})
  const check=await page.evaluate(async encoded=>{
    const {createCar,teams,Box3,Vector3}=window.garage
    const glb=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0)).buffer
    const png=await new Promise(resolve=>document.createElement('canvas').toBlob(resolve))
    const {car,setLivery,paint,snapshot}=await createCar({glb,artwork:async key=>key==='sol'?png:null})
    const size=new Box3().setFromObject(car,true).getSize(new Vector3()).toArray()
    const wheel=car.getObjectByName('WHEEL_LF')
    const wheelbase=wheel.getWorldPosition(new Vector3()).z-car.getObjectByName('WHEEL_LR').getWorldPosition(new Vector3()).z
    const shell=car.getObjectByName('BODY_1'),original=shell.geometry
    await setLivery('gemini')
    const numbers=shell.geometry
    if(numbers===original)throw Error('Missing numbered layout')
    const ctx=paint.map.image.getContext('2d')
    const mask=x=>ctx.getImageData(x-150,600,300,340).data.filter((v,i)=>i%4===0).map(v=>+(v>253))
    const left=mask(1060),right=mask(3072-1060)
    if(!left.some(Boolean)||left.some((v,i)=>v!==right[i]))throw Error('Side numbers differ')
    await setLivery('sol')
    const art=shell.geometry
    if(art===numbers||car.userData.numbered)throw Error('Missing artwork layout')
    await setLivery('adachi-autumn')
    if(shell.geometry===art||paint.vertexColors)throw Error('Missing autumn layout')
    // Compare the actual reading direction on the car, including the small
    // title under the number. The UV regression checks which half each side uses.
    const {drawWrap,panelRect}=window.garage
    // The top hatch and the two side walls meet on a zigzag of duplicated
    // vertices. Compare the actual paint at both UVs of every shared point.
    const {position:p,uv}=shell.geometry.attributes,seam=new Map()
    for(let i=0;i<p.count;i++){
      const x=p.getX(i),y=p.getY(i),z=p.getZ(i)
      if(z<.62||y<.247||Math.abs(x)>.245)continue
      const u=uv.getX(i)*4096,v=uv.getY(i)*3072
      const part=u<1890&&v>1240&&v<2070?'hatch':u>3088&&v<499?'wall':null
      if(!part)continue
      const key=[x,y,z].join('/')
      if(!seam.has(key))seam.set(key,{})
      seam.get(key)[part]=[u,v]
    }
    const pairs=[...seam.values()].filter(p=>p.hatch&&p.wall)
    if(pairs.length<400)throw Error('Missing nose seam samples')
    function checkAutumnPrint(canvas,scale){
      const g=canvas.getContext('2d'),center=(panelRect[0]+630)*scale
      const sample=([u,v])=>g.getImageData(u*scale,v*scale,1,1).data.join(',')
      for(const {hatch,wall} of pairs){
        if(sample(hatch)!==sample(wall))throw Error('Autumn nose seam at '+hatch+' / '+wall)
      }
      const w=500*scale
      for(const [offset,height] of [[168,300],[490,76]]){
        const h=height*scale,top=(panelRect[1]+offset)*scale
        const side=x=>g.getImageData(x+center-w/2,top,w,h).data
        const a=side(0),b=side(canvas.width/2)
        let lit=0,error=0
        for(let y=0;y<h;y++)for(let x=0;x<w;x++){
          const l=a[4*(y*w+x)],r=b[4*(y*w+w-1-x)]
          if(l>180)lit++
          error+=Math.abs(l-r)
        }
        if(lit<w*h*.06||error>w*h*10)throw Error('Missing or reversed autumn print at '+offset)
      }
    }
    const stock=paint.map.image
    checkAutumnPrint(stock,1)
    // An asymmetric portrait catches a horizontal reflection even without
    // the private cover. Verify the two colour fields at both resolutions.
    const portrait=document.createElement('canvas')
    portrait.width=750;portrait.height=1334
    const brush=portrait.getContext('2d')
    brush.fillStyle='#f32';brush.fillRect(0,0,375,1334)
    brush.fillStyle='#16c';brush.fillRect(375,0,375,1334)
    for(const scale of [1,.5]){
      const canvas=drawWrap(portrait,{scale})
      const g=canvas.getContext('2d')
      for(const s of [1,-1]){
        const center=(panelRect[0]+630)*scale+(s<0?canvas.width/2:0)
        const pixel=x=>g.getImageData(center+x*s*scale,(panelRect[1]+319)*scale,1,1).data
        if(pixel(-132)[0]<240||pixel(132)[2]<190)throw Error('Reflected or covered autumn portrait')
      }
      canvas.width=0
    }
    const panel=document.createElement('canvas')
    panel.width=panelRect[2];panel.height=panelRect[3]
    panel.getContext('2d').drawImage(stock,...panelRect,0,0,panel.width,panel.height)
    const blob=await new Promise(resolve=>panel.toBlob(resolve,'image/webp',.97))
    await setLivery('adachi-autumn',{blob})
    checkAutumnPrint(paint.map.image,1)
    const image=await createImageBitmap(blob)
    checkAutumnPrint(drawWrap(image,{panel:true,scale:.5}),.5)
    image.close()
    await setLivery('sol')
    if(shell.geometry!==art)throw Error('Artwork layout drift')
    car.position.set(1,2,3)
    await setLivery('gemini')
    if(shell.geometry!==numbers)throw Error('Numbered layout drift')
    let disposed=false
    paint.map.addEventListener('dispose',()=>{disposed=true})
    const pending=setLivery('sol')
    await setLivery('sonnet')
    const stale=await pending
    const final=car.userData.livery
    await setLivery(null)
    return {size,wheelbase,result:[Object.keys(teams).length,disposed,stale,final,paint.map,car.position.toArray(),
      car.getObjectByName('WHEEL_LF')===wheel,shell.geometry===original,await snapshot()===glb]}
  },(await readFile('assets/chassis-low.glb')).toString('base64'))
  assert.deepEqual(check.result,[25,true,false,'sonnet',null,[1,2,3],true,true,true])
  assert.deepEqual(errors,[])
  console.log('LC26 dimensions',check.size,'wheelbase',check.wheelbase)
  console.log('Garage service and livery checks OK')
}finally{await browser?.close();server.close()}
