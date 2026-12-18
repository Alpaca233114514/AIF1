import assert from 'node:assert/strict'
import {pathToFileURL} from 'node:url'
import {chromium} from 'playwright-core'

const files=process.argv.slice(2)
assert.ok(files.length,'Pass one or more offline UHD viewer paths')
const browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
try{
  for(const width of [1280,3840])for(const file of files){
    const page=await browser.newPage({offline:true,viewport:{width,height:width*9/16}})
    const errors=[]
    page.on('pageerror',error=>errors.push(error.message))
    await page.goto(pathToFileURL(file).href+'?track=abudhabi&view=chase',{timeout:90000})
    await page.waitForSelector('body[data-track="abudhabi"]',{state:'attached',timeout:90000})
    const result=await page.evaluate(async()=>{
      const canvas=document.querySelector('#scene canvas'),gl=canvas.getContext('webgl2')
      const frame=()=>new Promise(requestAnimationFrame)
      document.querySelector('#play').click()
      for(let i=0;i<18;i++)await frame()
      const start=await frame(),times=[]
      let last=start
      for(let i=0;i<120;i++){
        const now=await frame()
        times.push(now-last)
        last=now
      }
      document.querySelector('#play').click()
      times.sort((a,b)=>a-b)
      return {pixels:[canvas.width,canvas.height],msaa:gl.getContextAttributes().antialias,
        fps:Math.round(1200000/(last-start))/10,p95ms:Math.round(times[113]*10)/10,
        seconds:Number(document.querySelector('#seek').value)}
    })
    console.log(file,result)
    assert.deepEqual(errors,[])
    assert.ok(result.seconds>0)
    assert.deepEqual(result.pixels,width===3840?[3840,2160]:[1920,1080])
    await page.close()
  }
}finally{await browser.close()}
