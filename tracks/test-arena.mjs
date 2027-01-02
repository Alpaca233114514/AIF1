import {chromium} from 'playwright-core'
import {readFile} from 'node:fs/promises'
import {pathToFileURL} from 'node:url'
import {gzipSync,gunzipSync} from 'node:zlib'
import assert from 'node:assert/strict'
import {ersLimits} from './arena-aero.js'

assert.deepEqual(ersLimits(100,290).map(Math.round),[0,60,100,155,115])
assert.deepEqual(ersLimits(100,315).map(Math.round),[0,30,50,155,99])
assert.equal(ersLimits(100,337)[3],155)
assert.equal(ersLimits(100,340)[2],0)
assert.deepEqual(ersLimits(100,350),[0,0,0,0,0])

const source = await readFile(new URL('./aif1-arena.js',import.meta.url),'utf8')
const garage = await readFile(new URL('./arena-garage.js',import.meta.url),'utf8')
const design = JSON.parse(await readFile(new URL('./designs/apex.json',import.meta.url),'utf8'))
const browser = await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
try {
  const page = await browser.newPage({offline:true})
  const errors = []
  page.on('pageerror',e=>errors.push(e.message))
  page.on('console',m=>{if(m.text().startsWith('AIF1 3D'))console.log(m.text().slice(0,380))})
  page.setDefaultTimeout(5000)
  const origin = 'https://aif1.invalid/'
  const teams = ['A / 甲#1','B','C']
  const start = teams.map((team,i)=>({team,version:2,place:i+1,grid:i+1,finish:82+i}))
  const fixture = {
    board:{standings:teams.map((team,i)=>({team,version:2,rank:i+1,rating:1600-i*100,races:i+1})),
      poles:[[teams[0],2]],reliability:[{team:'B',rate:.75}],peak_kmh:[['B',305]]},
    events:[
      {id:'old',track:'shanghai',cars:[{...start[0],version:1},start[1]]},
      {id:'race/1',track:'shanghai',cars:start,records:[
        {kind:'lap',seat:1,start:0,time:1,lap:1,elapsed:1,current:false},
        {kind:'lap',seat:0,start:1,time:1.9,lap:2,elapsed:.9,current:true,gain:.1},
        {kind:'race',seat:2,start:0,time:3,lap:3,elapsed:3,current:true}
      ],playback:{names:teams,moments:[{kind:'penalty',ticket:7,time:2.9,seat:1,turn:29,
        crossTime:2.4,entryTime:2.8,label:'B · 分隔线越线 +5s'}],designs:[null,design,null],frames:[[0,-8,0,1],[1,10,20,30],[3,400,395,392]],
        poseKeys:['finish'],poses:[[[null],[null],[null]],[[null],[null],[null]],[[3],[null],[null]]]}}
    ],
    result:{names:[...teams,'DNF'],score:[2,2,0,3],stats:{track:'shanghai',cars:[
      {finish:82},{finish:82},{flag:'BLACK'},{flag:'RETIRED',classified:true,lap_start:80}]}},
    layouts:{shanghai:{length:400,path:[[0,0],[100,0],[100,100],[0,100]],guide:[[0,2,25],[0,0,25],[0,1,25],[0,2,25]]}},
    myId:'B',links:{submit:'javascript:alert(1)'}
  }
  fixture.board.standings[1].discipline={suspended:true,window:10,races:4,violations:3,violation_limit:5,
    collisions:3,collision_limit:3,triggers:['多次有责碰撞'],notice:'修正后请重新提交',
    incidents:[{race:'race/1',track:'shanghai',seconds:1.5,turn:15,reason:'rear_end',collision:true}]}
  let requests = 0, newYearRequests = 0
  await page.route('**/*',async r=>{
    const path = r.request().url().slice(origin.length)
    if (path.startsWith('rank/')) {
      const own = path.startsWith('rank/aif1/')
      return r.fulfill({contentType:'text/html',body:'<!doctype html><meta charset="utf-8"><body><main id="page">'+
        '<script src="/arena.js" data-rank-base="/rank/aif1/" data-episode-url="/ep-test/" '+
        (own ? 'data-view="rank" data-src="/feed"' : '')+'></script></main>'})
    }
    if (path==='') return r.fulfill({contentType:'text/html',body:'<!doctype html><meta charset="utf-8"><body><script src="/arena.js" data-view="episode" data-router="demo" data-src="/feed"></script>'})
    if (path==='arena.js') return r.fulfill({contentType:'text/javascript',body:source})
    if (path==='aif1-3d/arena-newyear.js') {
      newYearRequests++
      return r.fulfill({contentType:'text/javascript',body:await readFile(new URL('./arena-newyear.js',import.meta.url))})
    }
    if (path==='aif1-3d/arena-garage.js') return r.fulfill({contentType:'text/javascript',body:garage})
    if (path==='aif1-3d/arena-aero.js') return r.fulfill({contentType:'text/javascript',body:await readFile(new URL('./arena-aero.js',import.meta.url))})
    if (path==='aif1-3d/art.js') return r.fulfill({contentType:'text/javascript',
      body:'const icon="data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22/%3E"; export const art={botan:icon,saki:icon,adachi:icon}'})
    if (['aif1-3d/legacy.js','aif1-3d/liveries.js'].includes(path))
      return r.fulfill({contentType:'text/javascript',body:await readFile(new URL('../'+path.split('/')[1],import.meta.url))})
    if (path==='feed') return ++requests===1 ? r.fulfill({status:503}) : r.fulfill({json:fixture})
    return r.abort()
  })
  const panel = page.locator('aif1-arena')
  const pick = s => panel.locator(s)
  const visit = async label=>panel.getByText(label,{exact:true}).first().click()
  // Wait for the mocked feed separately from the 5 s UI render deadline.
  async function expectFeed(status,trigger) {
    const [response] = await Promise.all([
      page.waitForResponse(origin+'feed',{timeout:15000}),
      trigger()
    ])
    assert.equal(response.status(),status)
  }
  await expectFeed(503,()=>page.goto(origin))
  await expectFeed(200,()=>visit('重试'))
  await pick('#race tbody').waitFor()
  assert.deepEqual(await pick('#race tbody td:first-child').allTextContents(),['1','1','—','—'])
  assert.deepEqual(await pick('#race tbody td:last-child').allTextContents().then(values=>values.slice(2)),['DNF','DSQ'])
  assert.equal(await pick('#rank').isVisible(),false)
  await visit('排位总榜')
  await pick('#rows tbody').waitFor()
  assert.equal(await pick('#rows .wr').count(),2)
  assert.equal(await pick('a[href^="javascript:"]').count(),0)
  assert.equal(await pick('#episode').isVisible(),false)
  await pick('.matrix summary').click()
  assert.equal(await pick('.matrix tbody tr:first-child td:nth-child(3)').innerText(),'1/0/0')
  await pick('th button').filter({hasText:'场次'}).click()
  assert.equal(await pick('#rows tbody tr:first-child td:first-child').innerText(),'3')
  await pick('input[type=search]').fill('甲')
  assert.equal(await pick('#rows tbody tr').count(),1)
  await pick('#rows .name').click()
  await pick('#rank h1').filter({hasText:teams[0]}).waitFor()
  assert.match(await pick('.wr-link').innerText(),/单圈/)
  assert.equal(await pick('.rk-garage').count(),0)
  assert.equal(await pick('[role=status]').innerText(),'')
  assert.equal(await pick('.rk-sheet .rk-cell').count(),1)
  await visit('v1')
  assert.match(await pick('.rk-sheet .rk-cell').innerText(),/old/)
  await visit('按对手')
  await pick('section section summary').first().click()
  assert.match(await pick('section section details').first().innerText(),/查看对手档案/)
  await visit('按时间')
  await visit('v2')
  await pick('.rk-sheet .rk-cell').first().click()
  await pick('.stage').waitFor()
  const slider = pick('.stage input')
  assert.equal(await pick('.stage .legend').count(),0)
  const order=()=>pick('.rk-runner').evaluateAll(rows=>rows.map(row=>row.dataset.seat))
  assert.deepEqual(await order(),['2','1','0'])
  await pick('.rk-tower').getByRole('button',{name:'最终成绩'}).click()
  assert.deepEqual(await order(),['0','1','2'])
  await pick('.rk-runner[data-seat="2"]').click()
  await slider.fill('3')
  assert.deepEqual(await order(),['0','1','2'])
  await visit('实时排名')
  assert.equal(await slider.inputValue(),'3')
  assert.equal(await pick('.rk-runner[aria-pressed=true]').getAttribute('data-seat'),'2')
  assert.deepEqual(await order(),['0','1','2'])
  await slider.fill('0')
  assert.deepEqual(await order(),['2','1','0'])
  const stewards=pick('.rk-watch button').filter({hasText:'裁判'})
  await stewards.click()
  await pick('.rk-stewards .rk-crossing').click()
  assert.equal(await slider.inputValue(),'0.4')
  await stewards.click()
  await slider.fill('0')
  const crossing=pick('.moments .rk-crossing')
  assert.match(await crossing.innerText(),/越线 0:02.400\s+受保护车确认进站 0:02.800\s+开罚 0:02.900/)
  await crossing.click()
  assert.equal(await slider.inputValue(),'0.4')
  assert.equal(await pick('.rk-runner[aria-pressed=true]').getAttribute('data-seat'),'1')
  assert.equal(await pick('.wr-pin').count(),3)
  await pick('.wr-pin').last().click()
  assert.equal(await pick('.rk-runner[data-seat="2"]').getAttribute('aria-pressed'),'true')
  await pick('.wr-pin').nth(1).click()
  await slider.fill('2')
  assert.match(await pick('.wr-flash').innerText(),/单圈/)
  await slider.fill('0')
  assert.equal(await pick('.wr-flash').isVisible(),false)
  const lineColor=()=>pick('.stage svg g[aria-label] path').evaluateAll(parts=>parts.filter(p=>p.getAttribute('d')).map(p=>p.getAttribute('stroke')))
  assert.deepEqual(await lineColor(),['#36ff9b'])
  const pacing=await slider.evaluate(input=>{
    const root=input.getRootNode(),raf=window.requestAnimationFrame,cancel=window.cancelAnimationFrame
    const start=performance.now()
    let callback
    try {
      performance.now=()=>start
      window.requestAnimationFrame=fn=>{callback=fn;return 1}
      window.cancelAnimationFrame=()=>{}
      const play=root.querySelector('.stage [aria-label="播放"]')
      play.click()
      callback(start+20)
      const before=+input.value
      callback(start+160)
      const hitch=+input.value
      for(let i=1;i<=50;i++)callback(start+160+i*20)
      const caught=+input.value
      callback(start+1300)
      play.click()
      play.click()
      callback(performance.now()+20)
      play.click()
      return {before,hitch,caught,resumed:+input.value}
    } finally {
      delete performance.now
      window.requestAnimationFrame=raf
      window.cancelAnimationFrame=cancel
    }
  })
  assert.deepEqual(pacing,{before:.02,hitch:.07,caught:1.16,resumed:1.23})
  await slider.fill('0')
  await pick('.stage .controls [aria-label="播放"]').click()
  await page.waitForFunction(()=>Number(document.querySelector('aif1-arena').shadowRoot.querySelector('.stage input').value)>0)
  await slider.fill('2')
  assert.deepEqual(await lineColor(),['#ff4335'])
  assert.equal(await pick('.stage .controls [aria-label="播放"]').count(),1)
  await pick('[aria-label="前进一步"]').click()
  assert.equal(await slider.inputValue(),'3')
  // Focused markers draw last. Check each car's opacity in grid order.
  const opacity=()=>pick('.stage svg[aria-label] > g > g').evaluateAll(nodes=>
    nodes.sort((a,b)=>Number(a.textContent)-Number(b.textContent)).map(n=>+n.getAttribute('opacity')))
  assert.deepEqual(await opacity(),[.45,1,1])
  await pick('[aria-label="后退一步"]').click()
  assert.equal(await slider.inputValue(),'1')
  assert.deepEqual(await opacity(),[1,1,1])
  await slider.fill('0')
  await pick('.rk-runner[data-seat="2"]').click()
  assert.deepEqual(await lineColor(),['#ff4335'])
  await pick('.rk-runner[data-seat="0"]').click()
  assert.deepEqual(await lineColor(),['#36ff9b'])
  await visit('导出战报图')
  assert.equal(await pick('dialog[open] canvas').count(),1)
  await visit('关闭')
  assert.equal(await panel.getByText('导出回放',{exact:true}).count(),0)
  // 导出的回放只留公开状态，新增字段默认不外带。 Every private or unknown column must be dropped.
  const keys=['v','left','yaw','compound','part_damage','steer','heave','aero_front','wheel_speed','energy_kj','gear',
    'pit_request','life_u8','future_sensor']
  const state=v=>[v,1.5,.1,'SOFT',[0,0],...keys.slice(5).map(()=>987654)]
  await panel.evaluate((el,[data,playback])=>{
    data.events[1].playback=playback
    el.data=data
  },[fixture,{names:teams,track:'shanghai',dt:.1,laps:2,physics:'grip-20',rules:'constructor-gp-11-short12',seed:987654,
    designs:[design,design,design],timings:[{p99:987654}],score:[3,2,1],duration:.2,poseKeys:keys,
    surface:{version:'surface-3',weather:'mixed'},moments:[],
    packed:gzipSync(JSON.stringify({frames:[[0,0,-5,-10],[.1,1,-4,-9],[.2,3,-2,-7]],flags:['GREEN','VSC','GREEN'],
      surface:{version:'surface-3',weather:'mixed',rain:[false,true,true]},
      poses:[10,20,30].map(v=>teams.map(()=>state(v))),telemetry:[[[987654]]]})).toString('base64')}])
  const saved=page.waitForEvent('download')
  await visit('导出回放')
  const shared=JSON.parse(gunzipSync(await readFile(await (await saved).path())))
  const car=(s,v)=>({s,v,left:1.5,yaw:.1,compound:'SOFT',part_damage:[0,0]})
  assert.deepEqual(shared,{
    header:{format:'AIF1/1',track:'shanghai',length:400,dt:.1,physics:'grip-20',rules:'constructor-gp-11-short12',
      laps:2,redacted:1,mode:'short',surface:{version:'surface-3',weather:'mixed'}},
    names:teams,stride:1,result:{names:teams,score:[3,2,1]},
    frames:[
      {turn:0,control:{flag:'GREEN',vsc:false},cars:[0,-5,-10].map(s=>car(s,10)),surface:{raining:false}},
      {turn:1,control:{flag:'VSC',vsc:true},cars:[1,-4,-9].map(s=>car(s,20)),surface:{raining:true}},
      {turn:2,control:{flag:'GREEN',vsc:false},cars:[3,-2,-7].map(s=>car(s,30)),surface:{raining:true}}
    ]})
  await panel.evaluate((el,data)=>{
    data.events[1].records[2].time=1.5
    data.events[1].cars[1].place=1
    data.events[1].playback={
      names:data.events[1].playback.names,laps:2,
      frames:[[0,0,-5,-10],[1,800,795,805],[2,800,800,810],[3,800,800,810]],
      poseKeys:['completed','finish'],score:[10,10,5],
      poses:[[[0,null],[0,null],[0,null]],[[2,.8],[1,null],[1,.9]],
        [[2,.8],[2,1.1],[1,.9]],[[2,.8],[2,1.1],[1,.9]]]
    }
    el.data=data
  },fixture)
  await pick('.rk-runner[data-seat="1"]').click()
  for (const t of [1,2,3,1]) {
    await slider.fill(String(t))
    assert.equal(await pick('.rk-pos').textContent(),'P2')
    assert.equal(await pick('.rk-runner[aria-pressed=true] b').textContent(),'P2')
    assert.deepEqual(await order(),['0','1','2'])
    if (t===2) {
      assert.match(await pick('.wr-flash').innerText(),/单圈/)
      await slider.fill('1.8')
      assert.equal(await pick('.rk-runner[data-seat="0"] .wr').isVisible(),false)
      await slider.fill('1.95')
      assert.equal(await pick('.rk-runner[data-seat="0"] .wr').isVisible(),true)
    }
  }
  await pick('.rk-tower').getByRole('button',{name:'最终成绩'}).click()
  assert.equal(await pick('.rk-pos').textContent(),'P1')
  await visit('实时排名')
  assert.equal(await pick('.rk-pos').textContent(),'P2')
  await page.reload()
  await pick('.stage').waitFor()
  await visit('排位总榜')
  await pick('input[type=search]').fill('race/1')
  await pick('input[type=search]').press('Enter')
  await pick('.stage').waitFor()
  await page.goBack()
  await pick('#rank .toolbar').waitFor()
  await panel.evaluate(el=>{
    el.writes=[]
    el.services={saveLivery:async payload=>{
      el.writes.push(payload)
      if(payload.livery==='botan')return {ok:false}
    }}
  })
  await visit('我的 Bot')
  assert.match(await pick('#rank .rk-kv').innerText(),/75.0%/)
  assert.match(await pick('#rank').innerText(),/已暂停天梯匹配/)
  await pick('#rank').getByText(/1[.]5 秒 · 追尾（有责碰撞）/).click()
  await pick('.stage').waitFor()
  assert.equal(await slider.inputValue(),'1.5')
  await page.goBack()
  const garagePanel = pick('.rk-garage')
  const paint = garagePanel.locator('select')
  await paint.waitFor()
  assert.equal(await garagePanel.locator('.callout').count(),8)
  const gaps=await garagePanel.locator('textPath').evaluateAll(labels=>labels.map(label=>{
    const stripe=label.closest('g').querySelector('.tyre-stripes')
    const box=label.getBBox()
    const point=stripe.ownerSVGElement.createSVGPoint()
    point.x=41; point.y=-41
    if(!stripe.isPointInStroke(point))return false
    // 两端各保留 3 个单位的间距。 Check both ends of the lettering on each tyre.
    for(point.x=box.x-3;point.x<=box.x+box.width+3;point.x+=.5){
      point.y=-Math.sqrt(58**2-point.x**2)
      if(stripe.isPointInStroke(point))return false
    }
    return true
  }))
  assert.deepEqual(gaps,[true,true])
  assert.equal(await garagePanel.locator('optgroup[label="官方车衣"] option').count(),25)
  assert.equal(await garagePanel.locator('optgroup[label="社区车衣"] option').count(),3)
  await paint.selectOption('saki')
  assert.equal(await paint.locator('option:checked').innerText(),'74 · 绫濑沙季')
  assert.equal(await garagePanel.locator('.garage-tools strong').innerText(),'社区车衣')
  const byline = garagePanel.locator('.livery-picker small')
  assert.equal(await byline.innerText(),'Alpaca233114514')
  assert.deepEqual(await panel.evaluate(el=>el.writes),[{botId:'B',livery:'saki'}])
  assert.deepEqual(await page.evaluate(async url=>{
    const garage=await import(url)
    const draw=(id,livery,saveLivery)=>{
      const slot=document.body.appendChild(document.createElement('div'))
      garage.drawGarage(slot,{id,livery,saveLivery})
      return slot
    }
    const shown=slot=>slot.querySelector('select').value
    const settle=()=>new Promise(done=>setTimeout(done,50))
    const writes=[],out={},save=async p=>{writes.push(p)}
    // 旧选择只在本机时补传一次，服务器已有记录时不覆盖。 Migrate once, never overwrite the host.
    localStorage.setItem('aif1.livery.old','saki')
    out.local=shown(draw('old',null,save))
    await settle()
    draw('old',null,save)
    localStorage.setItem('aif1.livery.kept','saki')
    out.server=shown(draw('kept','astra',save))
    await settle()
    out.writes=writes
    const set=Storage.prototype.setItem
    Storage.prototype.setItem=()=>{throw new DOMException('full','QuotaExceededError')}
    const full=draw('full',null)
    full.querySelector('[data-key="gpt"]').click()
    await settle()
    Storage.prototype.setItem=set
    out.full=shown(full)
    const note=full.querySelector('[role=status]')
    out.warned=!note.hidden&&note.textContent.includes('刷新后会变回默认车衣')
    document.querySelectorAll('body > div').forEach(el=>{if(el.querySelector('.garage-head'))el.remove()})
    return out
  },new URL('aif1-3d/arena-garage.js',origin).href),
  {local:'saki',server:'astra',writes:[{botId:'old',livery:'saki'}],full:'gpt',warned:true})
  await paint.selectOption('botan')
  await garagePanel.getByText('车衣保存失败，请重试').waitFor()
  assert.equal(await paint.inputValue(),'saki')
  await paint.selectOption('adachi')
  assert.equal(await paint.locator('option:checked').innerText(),'00 · 安达与岛村')
  assert.equal(await byline.innerText(),'soyo174')
  await paint.selectOption('astra')
  assert.ok(await byline.isHidden())
  assert.match(await garagePanel.innerText(),/Apex-03/)
  assert.match(await garagePanel.innerText(),/735 kW/)
  await visit('气动模拟')
  const results = garagePanel.locator('.aero-results')
  assert.match(await results.innerText(),/7464\.2 N/)
  assert.match(await results.innerText(),/4514\.4 N/)
  await garagePanel.getByLabel('前翼攻角',{exact:true}).fill('30')
  assert.match(await results.innerText(),/7531\.5 N/)
  assert.match(await results.innerText(),/4762\.2 N/)
  assert.match(await garagePanel.locator('.cp-value').textContent(),/前移 40 mm/)
  await garagePanel.getByLabel('离地间隙',{exact:true}).fill('35')
  const cg = garagePanel.locator('.cg-value')
  assert.equal(await cg.textContent(),'1768 mm · 高 285 mm')
  const cp = await garagePanel.locator('.cp-value').textContent()
  await garagePanel.getByRole('slider',{name:'前轴配重'}).fill('51')
  await garagePanel.getByRole('slider',{name:'重心高度微调'}).fill('-15')
  assert.equal(await cg.textContent(),'1666 mm · 高 270 mm')
  assert.equal(await garagePanel.locator('.cp-value').textContent(),cp)
  await garagePanel.getByRole('slider',{name:'底板中心偏移'}).fill('-150')
  assert.notEqual(await garagePanel.locator('.cp-value').textContent(),cp)
  const down = async ()=>parseFloat(await results.locator('[data-metric="down"] b').innerText())
  const single = await down()
  await visit('我在后车')
  assert.ok(Math.abs(await down()-.88*single)<.1)
  await garagePanel.getByRole('slider',{name:'横向错位'}).fill('3')
  assert.equal(await down(),single)
  await visit('单车')
  await visit('保存到本机')
  await visit('恢复原设定')
  assert.match(await results.innerText(),/7464\.2 N/)
  await visit('部件参数')
  await paint.selectOption('astra')
  await page.reload()
  await paint.waitFor()
  assert.equal(await paint.inputValue(),'astra')
  await visit('气动模拟')
  assert.equal(await garagePanel.getByRole('slider',{name:'前轴配重'}).inputValue(),'51')
  await visit('部件参数')
  await garagePanel.locator('[data-key="gpt"]').click()
  assert.equal(await paint.inputValue(),'gpt')
  assert.deepEqual(await garagePanel.locator('.garage-head > :is(a,button)').allTextContents(),['进入 3D 车库'])
  await pick('.rk-sheet .rk-cell').first().click()
  await pick('.rk-tower [data-livery="gpt"]').filter({hasText:'B'}).waitFor()
  await page.goBack()
  await paint.waitFor()
  await panel.evaluate(el=>{el.data={me:null,links:{login:'/signin'}}})
  assert.equal(await pick('.panel a').getAttribute('href'),origin+'signin')
  await panel.evaluate(el=>{el.data={me:{bot:null},links:{studio:'/studio'}}})
  assert.equal(await pick('.panel a').getAttribute('href'),origin+'studio')
  await panel.evaluate(el=>{el.data={me:{bot:{id:'abc'}},entries:[{name:'Team',bot_id:'abc',
    rating:1700,version_no:2,versions:[{version_no:3,version_id:'v3',state:'queued',queue_ahead:2},
      {version_no:2,version_id:'v2'}],rating_snapshots:[{version_id:'v2',rating:1650,games_played:1},
        {version_id:'v2',rating:1700,games_played:2}]}]}})
  assert.match(await pick('#rank').innerText(),/最新提交 v3/)
  assert.equal(await pick('#rank polyline').count(),1)
  await visit('v3')
  await garagePanel.getByText('暂无设计数据').waitFor()
  assert.equal(await pick('#rank polyline').count(),0)
  assert.match(await pick('#rank').innerText(),/出战中 v2/)
  await panel.evaluate(el=>{
    el.services={restore:async ({botId,versionId})=>{
      el.requested=[botId,versionId]
      return {...el.data,entries:[{...el.data.entries[0],version_no:1}]}
    }}
    el.data.entries[0].versions.push({version_no:1,version_id:'v1',state:'superseded'})
    el.data=el.data
  })
  page.once('dialog',d=>d.accept())
  await visit('换回')
  await pick('.rk-bot-head').filter({hasText:'出战中 v1'}).waitFor()
  assert.deepEqual(await panel.evaluate(el=>el.requested),['abc','v1'])
  await panel.evaluate(el=>{
    el.removeAttribute('router')
    el.setAttribute('view','rank')
    el.data={entries:Array.from({length:201},(_,i)=>({name:'<img>'+i,bot_id:'id/'+i,rank:i+1,rating:100-i,author_nick:'Alice'})),
      links:{bot:'/bot.html'}}
  })
  assert.equal(await pick('#rows tbody tr').count(),200)
  await visit('加载更多')
  assert.equal(await pick('#rows tbody tr').count(),201)
  assert.equal(await pick('#rows img').count(),0)
  assert.equal(await pick('#rows a').first().getAttribute('href'),origin+'bot.html#id%2F0')
  await panel.evaluate(el=>{el.reload();el.data={standings:[]}})
  await page.waitForLoadState('networkidle')
  assert.equal(await pick('.empty').count(),1)
  assert.equal(await pick('.rk-cursor').count(),0)
  await panel.evaluate(el=>{el.data={boardLabel:'AIF1 · 12 车天梯',standings:[]}})
  const cursor=pick('.rk-cursor'), party=page.locator('.ny-show')
  assert.equal(await pick('.rk-splash').getAttribute('aria-label'),'Happy New Year!')
  assert.equal((await cursor.boundingBox()).width,44)
  assert.ok(await pick('.rk-wordmark').evaluate(mark=>{
    const dot=new DOMPoint(80.5,6.5).matrixTransform(mark.querySelector('.rk-splash').getScreenCTM())
    const arrow=mark.querySelector('.rk-cursor svg').getScreenCTM()
    const tip=new DOMPoint(1,0).matrixTransform(arrow)
    const grip=new DOMPoint(8,16.89).matrixTransform(arrow)
    const slope=(grip.x-tip.x)/(grip.y-tip.y)
    return tip.y>dot.y && Math.abs(tip.x-dot.x-(tip.y-dot.y)*slope)<1
  }))
  assert.equal(newYearRequests,0)
  await cursor.click()
  await party.locator('canvas').waitFor()
  assert.equal(newYearRequests,1)
  await party.getByLabel('静音').click()
  await party.getByLabel('开启声音').click()
  await party.getByLabel('暂停').click()
  const poster=()=>party.locator('canvas').evaluate(canvas=>canvas.toDataURL('image/jpeg',.2))
  const still=await poster()
  await panel.evaluate(el=>{el.data={...el.data,standings:[{team:'A',rank:1,rating:1580}]}})
  assert.equal(await pick('#rows tbody tr').count(),1)
  assert.equal(await poster(),still)
  await party.getByLabel('继续播放').click()
  await party.locator('.boost').focus()
  await page.keyboard.down('Space')
  assert.equal(await party.locator('.boost').getAttribute('aria-pressed'),'true')
  await page.keyboard.up('Space')
  assert.equal(await party.locator('.boost').getAttribute('aria-pressed'),'false')
  await page.keyboard.press('Escape')
  await party.waitFor({state:'detached'})
  assert.ok(await cursor.evaluate(e=>e.matches(':focus')))
  await page.emulateMedia({reducedMotion:'reduce'})
  await cursor.click()
  await party.getByLabel('继续播放').waitFor()
  await panel.evaluate(el=>el.setAttribute('view','episode'))
  await party.waitFor({state:'detached'})
  await page.emulateMedia({reducedMotion:'no-preference'})
  assert.deepEqual(errors,[])
  console.log('New year lazy import, controls, score refresh, reduced motion and cleanup passed')
  await panel.evaluate((el,fixture)=>{
    el.services = {
      local:true,
      async run(payload) {
        el.lastRun = payload
        return {message:'试跑回调完成',stderr:'log-123',layout:fixture.layouts.shanghai,event:fixture.events[1]}
      },
      async submit(payload) {el.lastSubmit=payload;return {message:'模拟提交已接收'}}
    }
    el.data = fixture
    el.setAttribute('view','studio')
  },fixture)
  await page.setViewportSize({width:1280,height:820})
  const run=pick('.st-try>button')
  assert.ok(await run.isVisible())
  assert.ok(await pick('.st-submit>button').isVisible())
  await pick('.st-split').press('ArrowRight')
  assert.equal(await pick('.st-split').getAttribute('aria-valuenow'),'46')
  await pick('.editor').fill('print(100)')
  assert.equal(await pick('.syntax').innerText().then(t=>t.trim()),'print(100)')
  await pick('.editor').press('Control+Enter')
  await pick('.st-result').filter({hasText:'试跑回调完成'}).waitFor()
  assert.equal(await panel.evaluate(el=>el.lastRun.source),'print(100)')
  assert.equal(await panel.evaluate(el=>el.lastRun.design.suspension.front_weight),51)
  await visit('私密 stderr')
  assert.match(await pick('.st-pane').innerText(),/log-123/)
  page.once('dialog',d=>d.dismiss())
  await pick('.editor').press('Control+Shift+Enter')
  assert.equal(await panel.evaluate(el=>el.lastSubmit),undefined)
  page.once('dialog',d=>d.accept())
  await pick('.editor').press('Control+Shift+Enter')
  await pick('.st-result').filter({hasText:'模拟提交已接收'}).waitFor()
  assert.equal(await panel.evaluate(el=>el.lastSubmit.source),'print(100)')
  await page.setViewportSize({width:390,height:844})
  assert.equal(await run.isVisible(),false)
  assert.ok(await pick('.st-mdock').isVisible())
  await visit('舞台')
  assert.ok(await pick('.rk-stage').isVisible())
  await visit('诊断')
  assert.ok(await pick('.st-tabs').isVisible())
  await visit('代码')
  assert.ok(await pick('.editor').isVisible())
  await page.setViewportSize({width:1280,height:820})
  assert.deepEqual(errors,[])
  console.log('Arena navigation, matrix, sorting, playback, isolation and pagination passed')

  async function insertHost() {
    await page.evaluate(()=>{
      const bar=document.createElement('header')
      bar.id='rk-hdr'
      bar.innerHTML='<nav class="rk-gsw"><a data-game="soccer" aria-current="true">足球</a><a data-game="boomerang">回旋镖</a></nav>'+
        '<nav class="rk-nav"><a data-nav="board">排位总榜</a><a data-nav="me" aria-current="page">我的 Bot</a>'+
        '<a data-nav="studio">写 Bot</a><a data-nav="forum" href="/rank/forum/">讨论</a><a data-nav="guide">新手指引</a></nav>'+
        '<button class="mw-theme">主题</button><div id="rk-acct">用户</div>'
      document.body.prepend(bar)
      document.querySelector('.mw-theme').onclick=()=>document.documentElement.dataset.theme='light'
      document.querySelector('#rk-acct').onclick=e=>e.target.textContent='账号菜单'
    })
  }
  await page.goto(origin+'rank/soccer/bot.html#me')
  await insertHost()
  const host=page.locator('#rk-hdr')
  assert.equal(await host.locator('[data-game="aif1"]').getAttribute('href'),origin+'rank/aif1/bot.html#me')
  assert.equal(await host.locator('[data-game][aria-current]').getAttribute('data-game'),'soccer')
  assert.equal(await panel.count(),0)
  await page.goto(origin+'rank/aif1/')
  await insertHost()
  await pick('#rows tbody').waitFor()
  assert.equal(await pick('.rk-hdr,#rank .head nav').count(),0)
  assert.equal(await host.locator('[data-game][aria-current]').getAttribute('data-game'),'aif1')
  assert.equal(await host.locator('[data-nav][aria-current]').getAttribute('data-nav'),'board')
  assert.equal(await host.locator('[data-nav="me"]').getAttribute('href'),origin+'rank/aif1/bot.html#me')
  assert.equal(await host.locator('[data-nav="forum"]').getAttribute('href'),'/rank/forum/')
  assert.equal(await pick('#rows .name').first().getAttribute('href'),origin+'rank/aif1/bot.html#'+encodeURIComponent(teams[0]))
  await host.locator('.mw-theme').click()
  await host.locator('#rk-acct').click()
  assert.equal(await page.locator('html').getAttribute('data-theme'),'light')
  assert.equal(await host.locator('#rk-acct').innerText(),'账号菜单')
  await host.locator('.rk-gsw').evaluate(g=>g.replaceChildren(g.firstChild))
  await host.locator('[data-game="aif1"]').waitFor()
  assert.equal(await host.locator('[data-game="aif1"]').count(),1)
  assert.deepEqual(errors,[])
  console.log('Meow shell registration, dynamic remount, account and theme ownership passed')

  if (process.argv[2]) {
    await page.unrouteAll()
    page.setDefaultTimeout(20000)
    await page.goto(pathToFileURL(process.argv[2]).href)
    const tab = id => pick('.rk-nav [data-nav="'+id+'"]')
    await panel.evaluate(async arena=>{
      const garage=await arena.loadGarage()
      const names=['yakumo','saigyouji','mimo','qwen','yakumo','adachi']
      const host=document.createElement('div')
      host.style.cssText='position:fixed;inset:0'
      document.body.append(host)
      const controller=new AbortController()
      try{
        const viewer=await arena.viewer3D({host,trackId:'shanghai',signal:controller.signal,
          replay:{names,physics:'grip-20',frames:[[0,100,90,80,70,60,50],[1,130,120,110,100,90,80]]},
          colors:names.map(()=>'#ffffff'),liveries:names.map(k=>garage.livery(k,k,false)),
          onError:()=>{throw Error('S01 WebGL context lost')}})
        for(const [i,level] of ['standard','hd','uhd'].entries()){
          viewer.render({lo:0,hi:1,f:.5,rate:1},i,'chase',level,false)
        }
        const canvas=host.querySelector('canvas[data-liveries]')
        if(canvas.dataset.liveries!==names.join(',')||canvas.getContext('webgl2').getError())throw Error('S01 replay')
      }finally{controller.abort();host.remove()}
    })
    let checks=0
    const checkStage = async () => {
      const canvas = pick('.rk-stage[data-mode="3d"] .rk-webgl>canvas:first-child')
      await canvas.waitFor()
      await pick('.fm-mini').waitFor()
      await pick('.fm-strategy #startGrid').waitFor()
      assert.match(await pick('.fm-strategy #startGrid').innerText(),/^\d{2}$/)
      assert.match(await pick('.fm-strategy #pitinfo').innerText(),/PIT .*上圈.*最佳/s)
      assert.ok(await canvas.evaluate(el=>el.width>200 && el.getContext('webgl2')!==null))
      const url = page.url()
      const range = pick('.stage input[type=range]')
      const quality=pick('.rk-quality select')
      assert.equal(await quality.inputValue(),'uhd')
      assert.equal(await canvas.getAttribute('data-quality'),'uhd')
      if (!checks++) {
        const batches=Number(await canvas.getAttribute('data-batches'))
        assert.deepEqual(await quality.locator('option').allTextContents(),['UHD','HD','标准'])
        for(const level of ['hd','standard','uhd']){
          await quality.selectOption(level)
          assert.equal(await canvas.getAttribute('data-quality'),level)
          const count=Number(await canvas.getAttribute('data-batches'))
          if (level!=='uhd')assert.ok(count<batches)
          assert.equal(await canvas.evaluate(el=>el.getContext('webgl2').getError()),0)
        }
        await pick('.rk-watch button').nth(2).click()
        const incident=pick('.rk-stewards [data-kind=penalty]').first()
        if (await incident.count()) {
          await incident.click()
          assert.ok(Number(await range.inputValue())>0)
        }
        await pick('.rk-watch button').nth(2).click()
      }
      await range.fill('30')
      await visit('遥测')
      assert.match(await pick('.rk-lap').innerText(),/12 圈/)
      assert.ok(Number(await pick('.rk-kmh').innerText())>0)
      assert.match(await pick('.fm-gauge #energy').textContent(),/ERS \d+%/)
      assert.match(await pick('.rk-wheels').innerText(),/kN.*°C/)
      assert.match(await pick('.rk-inputs').innerText(),/%/)
      await visit('遥测')
      if (await pick('.rk-tower').count()) await pick('.rk-runner[data-seat="1"]').click()
      else await pick('.rk-pick').selectOption('1')
      await visit('4×')
      const old = await canvas.elementHandle()
      await visit('2D')
      await visit('赛车线')
      assert.equal(await pick('g[aria-label="示范赛车线"]').isVisible(),false)
      await visit('赛车线')
      assert.ok(await pick('g[aria-label="示范赛车线"]').isVisible())
      assert.equal(await pick('.rk-stage .rk-webgl>canvas:first-child').isVisible(),false)
      assert.equal(await range.inputValue(),'30')
      await visit('3D')
      await canvas.waitFor()
      assert.ok(await canvas.evaluate((el,before)=>el===before,old))
      assert.equal(await range.inputValue(),'30')
      assert.equal(await pick('.rk-vmode [aria-pressed=true]').innerText(),'3D')
      assert.equal(await pick('.controls .rk-seg').first().locator('[aria-pressed=true]').innerText(),'4×')
      assert.match(await pick('.focus3d').innerText(),/^2 · /)
      await pick('.rk-theater').click()
      await pick('.arena-theater[open] .rk-webgl>canvas:first-child').waitFor()
      await pick('.fm-gauge').waitFor()
      assert.ok(await canvas.evaluate(el=>el.clientWidth>=innerWidth*.9))
      await visit('航拍')
      await visit('自由')
      const tag=pick('.rk-follow-tag')
      await tag.waitFor()
      const selected=await pick('.focus3d').innerText()
      assert.ok((await tag.innerText()).startsWith(selected.slice(4,18)))
      const box=await canvas.boundingBox()
      const x=box.x+box.width/2,y=box.y+box.height/2
      await page.mouse.move(x,y)
      await page.mouse.down()
      await page.mouse.move(x+85,y-12,{steps:4})
      await page.mouse.up()
      await range.fill('33')
      assert.ok(await tag.isVisible())
      assert.equal(await pick('.camera-row [aria-pressed=true]').innerText(),'自由')
      await range.fill('30')
      await visit('环绕')
      assert.ok(await tag.isHidden())
      const styles=await pick('.arena-theater .rk-watch select').evaluateAll(selects=>selects.map(el=>{
        const css=getComputedStyle(el)
        return [el.offsetHeight,css.backgroundColor,css.border,css.borderRadius,css.font,css.padding]
      }))
      assert.equal(styles.length,2)
      assert.ok(styles[0][0]>=32)
      assert.deepEqual(styles[0],styles[1])
      await page.keyboard.press('Escape')
      await pick('.rk-theater[aria-label="剧场模式"]').waitFor()
      assert.equal(await range.inputValue(),'30')
      assert.equal(await canvas.evaluate((el,before)=>el===before,old),true)
      assert.equal(page.url(),url)
      await visit('跟车')
    }
    await tab('board').click()
    await pick('#rows tbody').waitFor()
    for (const width of [320,390,840,945,1024,1110,1280,1440]) {
      await page.setViewportSize({width,height:850})
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
      assert.ok(await pick('.rk-hdr-in').evaluate(el=>el.scrollWidth<=el.clientWidth))
      assert.ok(await pick('#rows .box').evaluate(el=>el.scrollWidth<=el.clientWidth))
    }
    await pick('.mw-theme').click()
    assert.equal(await pick('article').evaluate(el=>getComputedStyle(el).colorScheme),'dark')
    await tab('studio').click()
    await checkStage()
    await pick('.st-tools select').selectOption('cpp')
    assert.match(await pick('.editor').inputValue(),/#include/)
    await pick('.st-tools select').selectOption('python')
    await pick('.editor').fill('print(1)')
    await tab('guide').click()
    await pick('#rank h1').filter({hasText:'新手指引'}).waitFor()
    await tab('studio').click()
    assert.equal(await pick('.editor').inputValue(),'print(1)')
    await tab('me').click()
    for(const key of ['yakumo','saigyouji']){
      await paint.selectOption(key)
      assert.equal(await garagePanel.locator('.garage-tools strong').innerText(),'社区车衣')
      assert.match(await garagePanel.locator('.livery-picker small').innerText(),/Subitto/)
    }
    await paint.selectOption('astra')
    await garagePanel.getByRole('button',{name:'进入 3D 车库'}).click()
    const studio=garagePanel.frameLocator('iframe')
    await studio.locator('body[data-ready][data-team="astra"] #download:enabled').waitFor()
    for(const key of ['mimo','qwen','saigyouji','yakumo']){
      await studio.locator('#strip [data-team="'+key+'"]').click()
      await paint.locator('option[value="'+key+'"]:checked').waitFor({state:'attached'})
      assert.equal(await studio.locator('body').getAttribute('data-triangles'),
        ['mimo','qwen'].includes(key)?'536563':'554927')
    }
    await studio.locator('#bare').click()
    await studio.locator('body[data-team="bare"]').waitFor()
    assert.equal(await paint.inputValue(),'yakumo')
    await studio.locator('#strip [data-team="astra"]').click()
    await paint.locator('option[value=astra]:checked').waitFor({state:'attached'})
    await garagePanel.getByRole('button',{name:'‹ 我的 Bot'}).click()
    for (const width of [320,390,780,940,1280]) {
      await page.setViewportSize({width,height:850})
      assert.ok(await garagePanel.evaluate(el=>el.scrollWidth<=el.clientWidth))
    }
    assert.deepEqual(await garagePanel.locator('.garage-head > :is(a,button)').allTextContents(),['进入 3D 车库'])
    await pick('.rk-sheet .rk-cell').first().click()
    const wrapped = pick('.rk-stage[data-mode="3d"] .rk-webgl>canvas:first-child')
    await wrapped.waitFor()
    const me = await panel.evaluate(el=>el.data.myId)
    const seat = await panel.evaluate(el=>el.data.events.find(e=>String(e.id)===location.hash.split('/').at(-1)).playback.names.indexOf(el.data.myId))
    assert.equal((await wrapped.getAttribute('data-liveries')).split(',')[seat],'astra')
    if(process.env.AIF1_CHECK_WRAPS==='1'){
      const grid=await wrapped.getAttribute('data-liveries')
      assert.ok(grid)
      assert.equal(await wrapped.getAttribute('data-baked'),grid)
    }
    assert.ok((await pick('.focus3d').innerText()).endsWith(me))
    await tab('me').click()
    await pick('.rk-nav [data-nav="me"][aria-current]').waitFor()
    assert.match(await pick('.rk-gsw [data-game="soccer"]').getAttribute('href'),/soccer\/bot.html#me$/)
    await pick('.rk-me-menu summary').click()
    await pick('.rk-menu').waitFor()
    await tab('board').click()
    await pick('#rows .name').first().click()
    await pick('.rk-sheet .rk-cell').first().click()
    await pick('.stage').waitFor()
    await checkStage()
    assert.ok(await pick('.rk-stepst').isVisible())
    await pick('.moments button').last().click()
    assert.ok(Number(await pick('.stage input').inputValue())>0)
    await visit('导出战报图')
    const download=page.waitForEvent('download')
    await visit('下载 PNG')
    assert.match((await download).suggestedFilename(),/\.png$/)
    await visit('关闭')
    await pick('.stage input').fill('5')
    await pick('.rk-arena').click()
    await visit('看赛道回放')
    await pick('.stage').waitFor()
    assert.equal(await pick('.rk-pick option').count(),8)
    await pick('.rk-pick').selectOption('0')
    assert.equal(await pick('.stage svg g').last().textContent(),'1')
    await checkStage()
    assert.equal(await pick('.stage a').count(),0)
    assert.deepEqual(await panel.evaluate(el=>[el.data.featured.names.length,el.data.result.stats.winner_laps]),[8,12])
    assert.deepEqual(errors,[])
    console.log('Inline Studio, match and Shanghai 8 × 12 replay, WebGL and theater controls passed')
  }
  if (process.argv[3]) {
    const root = process.argv[3]
    const requests = []
    await page.unrouteAll()
    await page.route('**/*',r=>{
      const url=new URL(r.request().url())
      if (url.origin!=='https://aif1.invalid' || !/^\/(?:aif1-3d\/)?[\w.-]+$/.test(url.pathname)) return r.abort()
      requests.push(url.pathname)
      return r.fulfill({path:root+url.pathname,...(/\.m?js$/.test(url.pathname)?{contentType:'text/javascript'}:{})})
    })
    page.setDefaultTimeout(30000)
    await page.goto(origin+'index.html#aif1/rank')
    await pick('#rows tbody').waitFor()
    assert.ok(!requests.some(p=>p.endsWith('.gz')))
    assert.ok(!requests.some(p=>p.startsWith('/aif1-3d/')))
    await panel.evaluate(el=>{
      el.services = {
        async run({track}) {
          const event = el.data.events.find(e=>e.track===track)
          return {event,layout:el.data.layouts[track],message:'试跑回调 · '+track}
        }
      }
    })
    await pick('[data-nav="studio"]').click()
    const canvas = pick('.rk-stage[data-mode="3d"] .rk-webgl>canvas:first-child')
    await canvas.waitFor()
    const old=await canvas.elementHandle()
    await pick('.st-try select').nth(1).selectOption('shanghai')
    await pick('.st-try>button').click()
    await pick('.st-result').filter({hasText:'shanghai'}).waitFor()
    await canvas.waitFor()
    assert.ok(await canvas.evaluate((el,prior)=>el!==prior,old))
    assert.ok(requests.includes('/aif1-3d/shanghai.json'))
    await pick('.stage input[type=range]').fill('20')
    await visit('2D')
    await pick('.st-try>button').click()
    await pick('.rk-stage[data-mode="2d"]').waitFor()
    assert.equal(await canvas.count(),0)
    await visit('3D')
    await canvas.waitFor()
    await page.setViewportSize({width:390,height:844})
    await pick('.st-mtabs button').nth(1).click()
    await pick('.rk-theater').click()
    await pick('.arena-theater[open] .rk-webgl>canvas:first-child').waitFor()
    await visit('2D')
    await visit('3D')
    assert.ok(await pick('.stage').evaluate(el=>el.scrollWidth<=el.clientWidth))
    await pick('.rk-theater').click()
    await pick('.rk-theater[aria-label="剧场模式"]').waitFor()
    await page.setViewportSize({width:1280,height:850})
    await visit('2D')
    const archived = await panel.evaluate(el=>el.data.events.find(e=>e.playback)?.id)
    assert.ok(archived != null)
    await page.goto(origin+'index.html#aif1/match/'+encodeURIComponent(archived))
    await pick('.rk-stage[data-mode="2d"]').waitFor()
    await visit('3D')
    await canvas.waitFor()
    assert.deepEqual(errors,[])
    assert.ok(!requests.includes('/aif1-3d/arena-driver.mjs'))
    console.log('Hosted modules, Studio callback, track replacement, 2D preference and mobile theater passed')
    await page.goto(origin+'index.html#aif1/rank')
    await pick('#rows tbody').waitFor()
    const samples=await page.evaluate(async()=>{
      const {createViewer}=await import('./aif1-3d/arena-3d.js')
      const host=document.createElement('div'),controller=new AbortController()
      host.style.cssText='position:fixed;width:1100px;height:620px'
      document.body.append(host)
      const replay={names:['red'],frames:[]}
      try {
        const viewer=await createViewer({host,trackId:'shanghai',replay,colors:['red'],signal:controller.signal})
        const gl=host.querySelector('canvas').getContext('webgl2')
        function draw(s,quality){
          replay.frames=[[0,s],[1,s]]
          viewer.render({lo:0,hi:1,f:0},0,'chase',quality,false)
        }
        // 固定跟车视角下，前方约 110 米的路中和维修楼阴影。 Sample sunlit and shaded asphalt 110 m ahead.
        function green(x){
          const pixels=new Uint8Array(3*3*4)
          gl.readPixels(x-1,620-248-2,3,3,gl.RGBA,gl.UNSIGNED_BYTE,pixels)
          return pixels.filter((_,i)=>i%4===1).reduce((a,b)=>a+b,0)/9
        }
        function probe(){
          draw(-145,'uhd')
          return [green(550),green(580)]
        }
        const start=probe()
        draw(2000,'uhd')
        const seek=probe()
        draw(0,'standard')
        return [start,seek,probe()]
      } finally {
        controller.abort()
        host.remove()
      }
    })
    for(const [sun,shade] of samples)assert.ok(shade>0&&shade<sun*.85,JSON.stringify(samples))
    assert.deepEqual(errors,[])
    console.log('Shanghai distant pit shadow on load, seek and quality switch passed',samples)
  }
} finally {
  await browser.close()
}
