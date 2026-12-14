import {chromium} from 'playwright-core'
import {readFile} from 'node:fs/promises'
import {pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'

const source = await readFile(new URL('./aif1-arena.js',import.meta.url),'utf8')
const browser = await chromium.launch({channel:'chrome',headless:true,chromiumSandbox:true})
try {
  const page = await browser.newPage({offline:true})
  const errors = []
  page.on('pageerror',e=>errors.push(e.message))
  page.setDefaultTimeout(5000)
  const origin = 'https://aif1.invalid/'
  const teams = ['A / 甲#1','B','C']
  const start = teams.map((team,i)=>({team,version:2,place:i+1,grid:i+1,finish:82+i}))
  const fixture = {
    board:{standings:teams.map((team,i)=>({team,version:2,rank:i+1,rating:1600-i*100,races:i+1})),
      poles:[[teams[0],2]],reliability:[{team:'B',rate:.75}],peak_kmh:[['B',305]]},
    events:[
      {id:'old',track:'shanghai',cars:[{...start[0],version:1},start[1]]},
      {id:'race/1',track:'shanghai',cars:start,playback:{names:teams,frames:[[0,-8,0,1],[1,10,20,30],[3,400,395,392]]}}
    ],
    result:{names:teams,score:[2,2,0],stats:{track:'shanghai',cars:[{finish:82},{finish:82},{flag:'BLACK'}]}},
    layouts:{shanghai:{length:400,path:[[0,0],[100,0],[100,100],[0,100]]}},
    myId:'B',links:{submit:'javascript:alert(1)'}
  }
  let requests = 0
  await page.route('**/*',r=>{
    const path = r.request().url().slice(origin.length)
    if (path==='') return r.fulfill({contentType:'text/html',body:'<!doctype html><meta charset="utf-8"><body><script src="/arena.js" data-view="episode" data-router="demo" data-src="/feed"></script>'})
    if (path==='arena.js') return r.fulfill({contentType:'text/javascript',body:source})
    if (path==='feed') return ++requests===1 ? r.fulfill({status:503}) : r.fulfill({json:fixture})
    return r.abort()
  })
  const panel = page.locator('aif1-arena')
  const pick = s => panel.locator(s)
  const visit = async label=>panel.getByText(label,{exact:true}).first().click()
  await page.goto(origin)
  await visit('重试')
  await pick('#race tbody').waitFor()
  assert.deepEqual(await pick('#race tbody td:first-child').allTextContents(),['1','1','—'])
  assert.equal(await pick('#rank').isVisible(),false)
  await visit('排位总榜')
  await pick('#rows tbody').waitFor()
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
  assert.equal(await pick('[role=status]').innerText(),'')
  assert.equal(await pick('#rank tbody tr').count(),1)
  await visit('v1')
  assert.match(await pick('#rank tbody tr').innerText(),/old/)
  await visit('按对手')
  await pick('section section summary').first().click()
  assert.match(await pick('section section details').first().innerText(),/查看对手档案/)
  await visit('按场次')
  await visit('v2 · 出战中')
  await pick('#rank tbody .name').first().click()
  await pick('.stage').waitFor()
  const slider = pick('.stage input')
  await pick('.stage .controls button').click()
  await page.waitForFunction(()=>Number(document.querySelector('aif1-arena').shadowRoot.querySelector('.stage input').value)>0)
  await slider.fill('2')
  assert.equal(await pick('.stage .controls button').innerText(),'播放')
  await page.reload()
  await pick('.stage').waitFor()
  await visit('排位总榜')
  await pick('input[type=search]').fill('race/1')
  await pick('input[type=search]').press('Enter')
  await pick('.stage').waitFor()
  await page.goBack()
  await pick('#rank .toolbar').waitFor()
  await visit('我的 Bot')
  assert.match(await pick('#rank .panel').first().innerText(),/75.0%/)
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
  assert.equal(await pick('#rank polyline').count(),0)
  assert.match(await pick('#rank').innerText(),/出战中 v2/)
  await panel.evaluate(el=>{
    el.removeAttribute('router')
    el.setAttribute('view','rank')
    el.data={entries:Array.from({length:51},(_,i)=>({name:'<img>'+i,bot_id:'id/'+i,rank:i+1,rating:100-i,author_nick:'Alice'})),
      links:{bot:'/bot.html'}}
  })
  assert.equal(await pick('#rows tbody tr').count(),50)
  await visit('加载更多')
  assert.equal(await pick('#rows tbody tr').count(),51)
  assert.equal(await pick('#rows img').count(),0)
  assert.equal(await pick('#rows a').first().getAttribute('href'),origin+'bot.html#id%2F0')
  await panel.evaluate(el=>{el.reload();el.data={standings:[]}})
  await page.waitForLoadState('networkidle')
  assert.equal(await pick('.empty').count(),1)
  assert.deepEqual(errors,[])
  console.log('Arena navigation, matrix, sorting, playback, isolation and pagination passed')

  if (process.argv[2]) {
    await page.unrouteAll()
    await page.goto(pathToFileURL(process.argv[2]).href)
    await visit('排位总榜')
    await pick('#rows tbody').waitFor()
    for (const width of [320,390,840,1280]) {
      await page.setViewportSize({width,height:850})
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
      assert.ok(await pick('#rows .box').evaluate(el=>el.scrollWidth<=el.clientWidth))
    }
    await page.locator('header select').selectOption('dark')
    assert.equal(await pick('article').evaluate(el=>getComputedStyle(el).colorScheme),'dark')
    await pick('#rows .name').first().click()
    await pick('#rank tbody .name').first().click()
    await pick('.stage').waitFor()
    await pick('.stage input').fill('5')
    await visit('节目首页')
    await visit('看赛道回放')
    await pick('.stage').waitFor()
    assert.equal(await pick('.legend button').count(),8)
    await pick('.legend button').first().click()
    assert.equal(await pick('.stage svg g').last().textContent(),'1')
    await visit('节目首页')
    await panel.getByText('打开 3D 回放').click({timeout:20000})
    await page.waitForSelector('body[data-track="shanghai"]',{state:'attached',timeout:40000})
    assert.deepEqual(await page.evaluate(()=>[window.replays.shanghai.names.length,window.replays.shanghai.header.laps]),[8,12])
    assert.deepEqual(errors,[])
    console.log('Offline preview and Shanghai 8 × 12 viewer passed')
  }
} finally {
  await browser.close()
}
