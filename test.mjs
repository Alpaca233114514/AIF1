import { chromium } from 'playwright-core'
import { once } from 'node:events'
import { mkdir, writeFile, access } from 'node:fs/promises'
import { existsSync } from 'node:fs'
import { serve } from './server.mjs'
import assert from 'node:assert/strict'

const server=serve(0)
await once(server,'listening')
let browser
try {
  browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
  const page=await browser.newPage({viewport:{width:1440,height:900}})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.on('console',msg=>{if(msg.type()==='error')errors.push(msg.text()); console.log(msg.text().slice(0,220))})
  await mkdir('tmp/check',{recursive:true})
  await page.goto('http://127.0.0.1:'+server.address().port)
  await page.waitForSelector('#studio[data-team]',{timeout:20000})
  const build=process.argv.includes('--build')
  if(build)await mkdir('models',{recursive:true})
  for(const key of ['gemini','gpt','claude']){
    await page.click('[data-team="'+key+'"]')
    await page.waitForSelector('#studio[data-team="'+key+'"]')
    const {teams}=await import('./liveries.js')
    const path='models/'+teams[key].no+'-'+key+'.glb'
    for(const angle of (key==='gemini'?['hero','left','right','top','back']:['hero','left'])){
      await page.click('[data-view="'+angle+'"]')
      await page.screenshot({path:'tmp/check/'+key+'-'+angle+'.png'})
    }
    if(build&&!existsSync(path)){
      const bytes=await page.evaluate(async key=>{
        const {createCar}=await import('./car.js')
        const {GLTFExporter}=await import('three/addons/exporters/GLTFExporter.js')
        const {car,setLivery}=await createCar()
        await setLivery(key)
        const data=await new GLTFExporter().parseAsync(car,{binary:true})
        return await new Promise(resolve=>{
          const r=new FileReader()
          r.onload=()=>resolve(r.result.split(',')[1])
          r.readAsDataURL(new Blob([data]))
        })
      },key)
      await writeFile(path,Buffer.from(bytes,'base64'),{flag:'wx'})
    }
    if(build||!process.argv.includes('--preview')){
      await access(path)
      const meta=await page.evaluate(async path=>{
        const {GLTFLoader}=await import('three/addons/loaders/GLTFLoader.js')
        const T=await import('three')
        const {scene}=await new GLTFLoader().loadAsync(path)
        let triangles=0,wraps=0,wheels=0
        scene.traverse(o=>{
          if(/^WHEEL_..$/.test(o.name))wheels++
          if(!o.isMesh)return
          triangles+=o.geometry.index.count/3
          if(o.material.name==='AIF1_Wrap'&&o.geometry.attributes.uv&&o.material.map)wraps++
        })
        return {wheels,wraps,triangles,size:new T.Box3().setFromObject(scene,true).getSize(new T.Vector3()).toArray(),team:scene.getObjectByName('AIF1').userData.livery}
      },path)
      console.log(meta)
      assert.equal(meta.team,key)
      assert.equal(meta.wheels,4)
      assert.ok(meta.wraps>0&&meta.triangles>100000)
    }
  }
  const check=await page.evaluate(async()=>{
    const {createCar,teams}=await import('./car.js')
    const {car,setLivery,paint}=await createCar()
    car.position.set(1,2,3)
    const mesh=car.getObjectByName('WHEEL_LF')
    await setLivery('gemini')
    let disposed=false
    paint.map.addEventListener('dispose',()=>{disposed=true})
    const pending=setLivery('sol')
    await setLivery('sonnet')
    const stale=await pending
    const final=car.userData.livery
    await setLivery(null)
    return [Object.keys(teams).length,disposed,stale,final,paint.map,car.position.toArray(),car.getObjectByName('WHEEL_LF')===mesh]
  })
  assert.deepEqual(check,[25,true,false,'sonnet',null,[1,2,3],true])
  await page.setViewportSize({width:390,height:800})
  await page.click('[data-view="hero"]')
  await page.screenshot({path:'tmp/check/mobile.png'})
  assert.deepEqual(errors,[])
}finally{await browser?.close();server.close()}
