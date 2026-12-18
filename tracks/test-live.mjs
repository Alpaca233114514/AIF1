import {chromium} from 'playwright-core'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {mkdir} from 'node:fs/promises'
import assert from 'node:assert/strict'
const browser=await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
try{
  const shots='tmp/check/live-'+Date.now()
  await mkdir(shots,{recursive:true})
  const gp=process.argv[3]==='short'
  const daily=['attack','pace','vector']
  for(const [h,drivers] of [[2,[]],[1,[]],[0,[]],...(gp?[[0,daily]]:[])]){
    const server=spawn('python',['-X','utf8','tracks/race.py','--mode',gp?'short':'sprint','--live','--humans',String(h),'--no-browser','--viewer',process.argv[2]||'AIF1-UHD.html',...drivers.map(name=>'tracks/drivers/'+name+'.py')],{windowsHide:true})
    server.stderr.on('data',s=>console.log(String(s)))
    try{
      const url=String((await once(server.stdout,'data'))[0]).trim()
      const page=await browser.newPage({viewport:{width:1360,height:840}})
      await page.addInitScript(()=>{
        window.simPads=[]
        Object.defineProperty(navigator,'getGamepads',{value:()=>window.simPads})
      })
      const errors=[]
      page.on('pageerror',e=>{console.error(e);errors.push(e.message)})
      page.on('console',m=>{if(m.type()==='error')console.log(m.text().slice(0,200))})
      await page.goto(url,{timeout:60000})
      await page.waitForSelector('body[data-track=shanghai]',{state:'attached'})
      await page.keyboard.down('w')
      await page.keyboard.down('ShiftLeft')
      if(h===2)await page.keyboard.down('ArrowUp')
      if(gp&&h)await page.keyboard.press('1')
      if(gp&&h===2)await page.keyboard.press('9')
      if(gp&&h)await page.waitForFunction(count=>document.querySelector('#keys').textContent.includes(
        count===2?'起步胎 软 / 硬':'起步胎 软'),h)
      await page.click('#play')
      await page.waitForFunction(()=>document.querySelector('time').textContent>='0:01.0')
      await page.click('#play')
      await page.keyboard.up('w');await page.keyboard.up('ShiftLeft')
      if(h===2)await page.keyboard.up('ArrowUp')
      await page.screenshot({path:shots+'/track-live'+(drivers.length?'daily':h)+'.jpg'})
      const state=await page.evaluate(async()=>await (await fetch('/session',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})).json())
      const cars=state.frames.at(-1).cars
      if(gp&&h)assert.equal(cars[0].compound,'SOFT')
      if(gp&&h===2)assert.equal(cars[1].compound,'HARD')
      assert.equal(cars.length,drivers.length||2)
      if(drivers.length){
        assert.deepEqual(state.names,daily)
        assert.equal(state.header.laps,12)
      }
      assert.equal(await page.locator('#driver').evaluate(el=>el.selectedIndex),h?0:state.names.indexOf('vector'))
      assert.ok(cars.every(c=>c.v>5))
      if(h)assert.ok(cars[0].boost<80)
      if(h===2)assert.equal(cars[1].boost,80)
      if(gp&&h===2){
        await page.keyboard.press('3')
        await page.keyboard.press('7')
        await page.keyboard.press('Space')
        await page.waitForFunction(()=>document.querySelector('#dash0').textContent.includes('预约 硬胎')&&
          document.querySelector('#dash1').textContent.includes('预约 软胎'))
        await page.keyboard.press('4')
        await page.keyboard.press('0')
        await page.waitForFunction(()=>!document.querySelector('#dash0').textContent.includes('预约')&&
          !document.querySelector('#dash1').textContent.includes('预约'))
        await page.keyboard.press('Space')
      }
      await page.click('button[data-track=monaco]')
      await page.waitForSelector('body[data-track=monaco]',{state:'attached'})
      assert.match(await page.textContent('#play'),/发车/)
      if(h){
        // 切站后先等新一帧清零，避免读取上一站的计时。 Wait for the new track's clock before starting.
        await page.waitForFunction(()=>document.querySelector('time').textContent==='0:00.0')
        await page.evaluate(count=>{
          window.simPads=Array.from({length:count},(_,index)=>({
            index,connected:true,mapping:'standard',axes:[index?-.7:.57,0],
            buttons:Array.from({length:17},(_,j)=>({value:j===7?.5:j===0||j===9?1:0,pressed:j===9||j===0}))
          }))
          if(count===2)window.simPads[1].buttons[9].pressed=false
        },h)
        await page.waitForFunction(()=>document.querySelector('time').textContent>='0:00.7',{timeout:6000})
        const check=()=>page.evaluate(async()=>await (await fetch('/session',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})).json())
        const analog=await check(),a=analog.frames[1].actions[0]
        assert.equal(a.boost,1)
        assert.ok(a.left>1.92&&a.left<1.98)
        assert.ok(Math.abs(a.pedal-(.5-.04)/.96)<1e-6)
        assert.ok(Math.abs(analog.frames[1].telemetry[0].throttle-a.pedal)<.001)
        if(h===2)assert.ok(analog.frames[1].actions[1].left>-2)
        await page.evaluate(()=>{
          const p=simPads[0];p.buttons[9].pressed=false;p.buttons[6].value=.5;p.axes[0]=.09
        })
        await page.waitForFunction(turn=>parseFloat(document.querySelector('time').textContent.split(':')[1])>=(turn+3)/10,
          analog.frames.at(-1).turn)
        const brakingFrames=(await check()).frames,braked=brakingFrames.at(-1)
        assert.ok(braked.cars[0].v<analog.frames.at(-1).cars[0].v)
        const release=brakingFrames.findIndex(f=>f.actions?.[0]?.pedal<0)
        assert.ok(release>0)
        const held=brakingFrames[release-1].cars[0].left
        for(let i=release;i<brakingFrames.length;i++){
          const previous=brakingFrames[i-1].cars[0]
          assert.ok(Math.abs(brakingFrames[i].actions[0].left-(held-.24*previous.lateral_v))<1e-6)
        }
        assert.ok(Math.abs(braked.cars[0].lateral_v)<Math.abs(analog.frames.at(-1).cars[0].lateral_v))
        await page.evaluate(()=>{window.simPads[0]=null})
        await page.waitForFunction(()=>document.querySelector('#keys').textContent.includes('断开'))
        assert.ok((await page.textContent('#play')).includes('继续'))
        await page.keyboard.press('Space')
        await page.waitForTimeout(380)
        await page.keyboard.press('Space')
        if(h===2){
          const last=(await check()).frames.at(-1).actions
          assert.equal(last[0].boost,0)
          assert.equal(last[1].boost,1)
        }
        console.log('simulated standard gamepad',h,'OK')
      }
      if(h===1&&await page.locator('body').getAttribute('data-quality')==='uhd'){
        for(const id of ['baku','monza','silverstone','suzuka','spa']){
          await page.click('button[data-track="'+id+'"]')
          await page.waitForSelector('body[data-track="'+id+'"]',{state:'attached',timeout:60000})
          const header=await page.evaluate(async()=> (await (await fetch('/session',{method:'POST',body:'{}',headers:{'Content-Type':'application/json'}})).json()).header)
          assert.equal(header.track,id)
          assert.equal(header.physics,'grip-19')
        }
      }
      assert.deepEqual(errors,[])
      console.log('live',h,'humans OK',cars.map(c=>c.v))
      await page.close()
    }finally{server.kill()}
  }
}finally{await browser.close()}
