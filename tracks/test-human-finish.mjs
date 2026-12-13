import {chromium} from 'playwright-core'
import {spawn,execFileSync} from 'node:child_process'
import {once} from 'node:events'
import {resolve} from 'node:path'
import assert from 'node:assert/strict'

const browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
const server=spawn('python',['-X','utf8','tracks/race.py','--track','monaco','--humans','1','--no-browser',
  ...(process.argv[2]?['--viewer',process.argv[2]]:[])],{windowsHide:true,stdio:['ignore','pipe','inherit']})
try{
  const [line]=await Promise.race([
    once(server.stdout,'data'),
    once(server,'exit').then(([code])=>{throw Error('race.py exited before launch: '+code)})
  ])
  const url=String(line).trim()
  const page=await browser.newPage({viewport:{width:1120,height:700}})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  page.on('response',r=>{if(!r.ok()&&!r.url().endsWith('favicon.ico'))errors.push(r.url()+' '+r.status())})
  const ready=()=>page.waitForSelector('body.live[data-track=monaco]',{state:'attached',timeout:60000})
  await page.goto(url)
  await ready()
  // 根据上一帧车速按键，全程走实时页和本机裁判。 Drive through the live UI using only key events.
  let down=true
  const finish=new Promise((resolve,reject)=>{
    page.on('response',async response=>{
      if(!response.url().endsWith('/tick'))return
      try{
        const msg=await response.json()
        if(msg.done)return resolve(msg)
        const gas=msg.frame.cars[0].v<25
        if(down!==gas){
          down=gas
          await page.keyboard[gas?'down':'up']('w')
        }
      }catch(err){reject(err)}
    })
  })
  await page.keyboard.down('w')
  await page.click('#play')
  const timer=AbortSignal.timeout(480000)
  const msg=await Promise.race([finish,new Promise((_,reject)=>timer.addEventListener('abort',()=>reject(Error('race timeout'))))])
  await page.keyboard.up('w')
  await page.waitForFunction(()=>document.querySelector('#play').textContent==='已结束')
  const summary=await page.textContent('#keys')
  console.log(msg.frame.turn,summary,msg.file)
  assert.ok(msg.frame.cars.every(c=>c.finish>0))
  assert.match(summary,/完赛顺序.*P1/)
  const replay=resolve('tracks/runs',msg.file)
  execFileSync('python',['-X','utf8','tracks/verify.py',replay],{stdio:'inherit',windowsHide:true})
  await page.reload()
  await ready()
  assert.equal(await page.textContent('#keys'),summary)
  assert.equal(await page.textContent('#play'),'已结束')
  await page.click('#restart')
  await page.waitForFunction(()=>document.querySelector('#play').textContent.includes('发车'))
  await page.waitForFunction(()=>document.querySelector('time').textContent==='0:00.0')
  await page.keyboard.down('w')
  await page.keyboard.press('Space')
  await page.waitForFunction(()=>document.querySelector('time').textContent>='0:00.5')
  await page.keyboard.press('Space')
  await page.keyboard.up('w')
  assert.ok((await page.textContent('#play')).includes('继续'))
  assert.deepEqual(errors,[])
  console.log('results, reload, restart and fresh launch OK')
}finally{
  server.kill()
  await browser.close()
}
