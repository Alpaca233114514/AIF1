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
  const api=await build({stdin:{contents:'export * from "./car.js";export {Box3,Vector3} from "three"',resolveDir:process.cwd()},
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
