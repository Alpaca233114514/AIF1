const $=s=>document.querySelector(s)
const icons={
  flag:'M5 21V4Q9 1 13 4T21 4V14Q17 17 13 14T5 14',
  down:'m5 9 7 7 7-7', close:'M5 5l14 14M19 5 5 19',
  upload:'M4 15v5h16v-5M12 15V3m-5 5 5-5 5 5',
  download:'M4 15v5h16v-5M12 3v12m-5-5 5 5 5-5',
  edit:'m4 16 12-12 4 4-12 12-5 1zM13 7l4 4',
  play:'M6 4v16l13-8z', undo:'M4 5v6h6M4 11a8 8 0 1 1 2 7',
  info:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v6m0-10v.5'
}
const drawings=[
  'M2 10v15l15 2h14l15-2V10h-3v5l-14 3-2-12h-6l-2 12-14-3v-5zM5 21l15 2M43 21l-15 2M19 18l2 4h6l2-4',
  'M5 6h38v15H5zM5 11h38M5 16h38M2 4v20M46 4v20M20 21l-2 7h12l-2-7',
  'M5 24 16 7h19l9 17-4 4H9zM5 24h39M12 20l6-10M36 20l-4-10M20 20l2-10M28 20l-2-10',
  'M24 2v4M16 6h16M16 11l16-3M16 16l16-3M16 21l16-3M16 26l16-3M16 28h16M24 28v3M19 6v4M29 24v4',
  'M4 11h6v12H4zM10 17h4M14 8h20l4 4v12l-4 3H20l-6-6zM38 16l6-4v12l-6-4M24 8V4m-5 0h11M29 11l-6 7h6l-6 6',
  'M6 6h36v21H6zM10 9v15M15 9v15M20 9v15M25 9v15M30 9v15M35 9v15M39 9v15M10 6V3h6v3M34 27v3h5v-3'
]
const parts=['前翼','尾翼','底板','悬挂','动力系统','散热系统']
const tips=[
  '加大前翼能提高前轴抓地力。前翼太强、尾翼跟不上时，过弯反而会变慢。',
  '尾翼越大，高速弯越稳，但直道阻力也会增加。注意与前翼保持平衡。',
  '提高底板负荷会增加阻力。气动中心偏移取正值时，底板下压力向后轴转移。',
  '增加前轴配重使重心前移。抬高重心会加大制动和转弯时的载荷转移。',
  '峰值包含电机功率。超过 100 kW 时放电损耗上升，超车释放仍可用到 1.65 倍功率。超过 108°C 开始降功率。',
  '更大的进气口能减轻过热，但会增大阻力。散热芯越厚，车也越重。'
]
const labels=['极速','加速','低速弯','高速弯','轮胎保护','散热能力']
const money=n=>(n/10000).toLocaleString('zh-CN',{maximumFractionDigits:2})+' 万'
const time=n=>n==null?'未完赛':Math.floor(n/60)+':'+(n%60).toFixed(3).padStart(6,'0')
const icon=(path,view='0 0 24 24')=>'<svg aria-hidden="true" viewBox="'+view+'"><path d="'+path+'"/></svg>'
document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(icons[el.dataset.icon]))
const defaultTeam='AIF1'
let team=defaultTeam, design, baseline, card, state, quote, catalog, keys, tracks, slot=0
let version=0, timer, messageTimer, reshape=()=>{}
const el=(tag,txt='',cls='')=>{
  const e=document.createElement(tag)
  e.textContent=txt
  e.className=cls
  return e
}
function notice(message){
  clearTimeout(messageTimer)
  $('#message').textContent=message
  $('#message').hidden=false
  messageTimer=setTimeout(()=>$('#message').hidden=true,4000)
}
function dialog(title,action,handler){
  $('#subject').textContent=title
  $('#content').replaceChildren()
  $('#confirm').textContent=action
  $('#confirm').onclick=()=>{
    $('#dialog').close()
    if(handler)handler()
  }
  $('#dialog').showModal()
}
$('#close').onclick=()=>$('#dialog').close()
function row(label,value){
  const item=el('div','','row')
  item.append(el('span',label),el('strong',value))
  $('#content').append(item)
}
const note=t=>$('#content').append(el('p',t))
function drawFields(){
  document.querySelectorAll('#parts button').forEach((b,i)=>b.setAttribute('aria-pressed',i===slot))
  const part=keys[slot]
  $('#fields').replaceChildren()
  for(const [key,[name,unit,min,max,step,,setup]] of Object.entries(catalog.fields[part])){
    const box=el('div','','param'), heading=el('div','','row'), label=el('label',name)
    const control=el('input'),value=el('output'),bounds=el('div','','row bounds')
    Object.assign(control,{id:key,name:key,type:'range',min,max,step,value:design[part][key]})
    label.htmlFor=key
    label.append(el('small',setup?'免费调校':'结构设计'))
    value.setAttribute('for',key)
    heading.append(label,value)
    bounds.append(el('span',min+unit),el('span',max+unit))
    function show(){
      value.value=control.value+' '+unit
      control.setAttribute('aria-valuetext',value.value)
    }
    control.oninput=()=>{
      design[part][key]=control.valueAsNumber
      show()
      reshape()
      changed()
    }
    show()
    box.append(heading,control,bounds)
    $('#fields').append(box)
  }
  $('#tip').textContent=tips[slot]
}
function paint(){
  const {mass,power,drag,downforce,scores}=card
  const idea=drag<2500?'低阻取向 · 优先直道速度':downforce>6200?'高下压力 · 优先高速弯':'均衡取向 · 兼顾直道与弯道'
  $('#idea').textContent=idea
  $('#metrics').replaceChildren()
  ;[['整车质量',mass,'kg'],['峰值功率',power,'kW'],['空阻 · 200 km/h',drag,'N'],['下压力 · 200 km/h',downforce,'N']].forEach(([title,n,u])=>{
    const item=el('div',title)
    item.append(el('br'),el('strong',n.toLocaleString('zh-CN')),u)
    $('#metrics').append(item)
  })
  $('#scores').replaceChildren()
  scores.forEach((score,i)=>{
    const item=el('div','','score'),bar=el('div','','track'),fill=el('i')
    fill.style.width=score+'%'
    bar.append(fill)
    item.append(el('span',labels[i]),bar,el('strong',score))
    $('#scores').append(item)
  })
  $('#priceLabel').textContent=quote.action+'费用'
  $('#price').textContent=money(quote.price)
  $('#budget').textContent=money(state.budget)
  $('#build').textContent=({制造:'制造赛车',升级:'升级赛车',调校:'保存调校'})[quote.action]
  tracks=state.calendar
  const done=state.phase>tracks.length
  $('#phase').textContent=done?'赛季结束':state.phase?catalog.tracks[tracks[state.phase-1]].name+'站':'季前研发'
  $('#quota').textContent='剩余 '+state.tests+' 次'
  if(state.phase && !done)$('#track').value=tracks[state.phase-1]
  $('#track').disabled=!!state.phase
  $('#test').disabled=!state.tests
  $('#weekend').disabled=state.tests<2
  $('#build').disabled=done
  $('#last').hidden=!state.last
  if(state.last)$('#last').textContent='上次 · '+catalog.tracks[state.last.track].name+' '+time(state.last.finish)+'  ›'
  drawTrack()
}
function drawTrack(){
  const data=catalog.tracks[$('#track').value]
  $('#length').textContent=(data.length/1000).toFixed(3)+' km · '+data.turns+' 弯'
  const xs=data.points.map(p=>p[0]),ys=data.points.map(p=>p[1])
  const x=Math.min(...xs),y=Math.min(...ys)
  $('#map').setAttribute('viewBox',[x-40,y-40,Math.max(...xs)-x+80,Math.max(...ys)-y+80].join(' '))
  $('#map polygon').setAttribute('points',data.points.join(' '))
}
function changed(){
  $('#preset').value='custom'
  $('#build').disabled=true
  clearTimeout(timer)
  version++
  timer=setTimeout(()=>run('preview',design),100)
}
async function run(action,raw,reset=false,newTeam=team,reserve=0){
  const id=++version
  clearTimeout(timer)
  const busy=action!=='preview'||reset
  if(busy)document.body.inert=true
  try{
    const response=await fetch('/workshop',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({action,team:newTeam,design:raw,track:$('#track').value,revision:state?.revision,reserve})})
    const data=await response.json()
    if(id!==version)return
    if(!response.ok)throw Error(data.error)
    team=newTeam
    ;({card,state,quote,design}=data)
    if(reset || action==='build'){
      baseline=structuredClone(design)
      $('#carName').value=design.car_name
      const index=catalog.presets.findIndex(d=>JSON.stringify(d)===JSON.stringify(design))
      $('#preset').value=index<0?'custom':String(index)
      drawFields()
      reshape()
    }
    paint()
    if(action==='test'||action==='weekend')result()
    if(action==='build')notice('已登记 '+design.car_name+'，剩余预算 '+money(state.budget))
    if(action==='advance')notice('已进入'+$('#phase').textContent)
  }catch(error){
    notice(error.message)
  }finally{
    if(busy)document.body.inert=false
  }
}
function result(){
  const r=state.last
  dialog(catalog.tracks[r.track].name+' · '+r.name,'返回工坊')
  row(r.race?'排位时间':'单圈时间',time(r.finish))
  if(r.race){
    row('带入正赛的电量',Math.round(r.carry.energy_kj)+' kJ')
    row('正赛时间',time(r.race.finish))
    row('正赛最高温度',r.race.temperature+' °C')
    row('正赛降功率',r.race.reduced+' s')
    note('两圈均为单车静止发车，正赛继承排位结束时的温度、胎耗和剩余电量。同场比赛中，排位还会决定发车位置。')
    return
  }
  r.splits.forEach((s,i)=>row('第 '+(i+1)+' 计时段',(s-(r.splits[i-1]||0)).toFixed(3)+' s'))
  row('最高车速',r.peak+' km/h')
  row('最高温度',r.temperature+' °C')
  row('过热降功率',r.reduced+' s')
  note(r.reduced?'动力系统超过 108°C。可增大进气面积，或降低峰值功率后复测。':'统一试车手，静止起步，单车无尾流。')
}
$('#last').onclick=result
$('#test').onclick=()=>run('test',design)
$('#weekend').onclick=()=>{
  const reserve=el('select')
  reserve.setAttribute('aria-label','正赛预留电量')
  for(const n of [0,400,800])reserve.add(new Option(['排位全力冲刺','留一半给正赛','全部留给正赛'][n/400],n))
  dialog('排位 + 正赛','模拟两圈 · 消耗 2 次',()=>run('weekend',design,false,team,+reserve.value))
  note('两圈使用同一套硬件与调校，共用 800 kJ 电量。排位跑得越激进，正赛起步时电量可能越少，温度也可能更高。')
  $('#content').append(reserve)
}
$('#track').onchange=drawTrack
$('#carName').onchange=e=>{
  design.car_name=e.target.value.trim()||design.car_name
  e.target.value=design.car_name
  changed()
}
$('#preset').onchange=e=>run('preview',catalog.presets[+e.target.value],true)
$('#restore').onclick=()=>{
  design[keys[slot]]=structuredClone(baseline[keys[slot]])
  drawFields()
  reshape()
  changed()
}
$('#tune').onsubmit=e=>{
  e.preventDefault()
  if($('#build').disabled)return
  dialog($('#build').textContent,'确认'+quote.action,()=>run('build',design))
  row(design.car_name,money(quote.price))
  if(quote.action==='制造')row('统一底盘与基础件',money(15000000))
  quote.parts.forEach(k=>row(parts[keys.indexOf(k)],money(card.costs[k])))
  note(quote.action==='升级'?'本次消耗 1 次重大升级，剩余 '+state.upgrades+' 次可用。':'登记后可免费调整翼角、底板负荷和气动中心、悬挂、重心与增压释放。')
}
$('#details').onclick=()=>{
  dialog('标准测试','知道了')
  const names=['60 秒末直线车速','3 秒末车速','40 m 弯抓地上限','125 m 弯抓地上限','轮胎磨损系数','60 秒末温度']
  card.values.forEach((v,i)=>row(names[i],v+([' km/h',' km/h',' km/h',' km/h','',' °C'][i])))
  row('重心距前轴 / 离地高度',card.cg_mm+' / '+card.cg_height_mm+' mm')
  row('气动中心距前轴 · 200 km/h',card.cp_mm+' mm')
  note('磨损系数和温度越低越好。弯速仅按抓地力计算，实际还受动力限制。标准测试不占赛道试车额度。')
}
$('#season').onclick=()=>{
  const phase=state.phase
  const next=phase<tracks.length?'进入'+catalog.tracks[tracks[phase]].name+'站':phase===tracks.length?'封存本站并结束':'关闭'
  dialog('赛季管理',next,phase>tracks.length?null:()=>run('advance',null,true))
  const input=el('input'),line=el('div','','row'),button=el('button','切换'),label=el('label','车队')
  input.id='team'
  label.htmlFor=input.id
  input.placeholder='默认车队'
  input.value=team===defaultTeam?'':team
  button.onclick=()=>{$('#dialog').close();run('preview',null,true,input.value.trim()||defaultTeam)}
  line.append(label,input,button)
  $('#content').append(line)
  row('已登记赛车',state.registered?.car_name||'尚未制造')
  row('剩余升级',state.upgrades+' / 3')
  row('可用预算',money(state.budget))
  for(const [k,d] of Object.entries(state.locked))row(catalog.tracks[k].name+' · 已封存',d.car_name)
  if(state.registered){
    const load=el('button','载入已登记设计')
    load.onclick=()=>{$('#dialog').close();run('preview',null,true)}
    $('#content').append(load)
  }
  if(phase<=tracks.length)note((phase?'将封存本站已登记设计，排位和正赛共用，无法回退。':'请先制造赛车。进入分站后每站可试车 20 次。')+'未登记草稿和剩余测试次数不会带入下一阶段。')
}
$('#import').onclick=()=>$('#file').click()
$('#file').onchange=async e=>{
  const file=e.target.files[0]
  if(!file)return
  try{
    if(file.size>16384)throw Error('设计稿需小于 16 KB')
    await run('preview',JSON.parse(await file.text()),true)
  }catch(error){notice(error.message)}
  e.target.value=''
}
$('#export').onclick=()=>{
  const a=el('a')
  a.href=URL.createObjectURL(new Blob([JSON.stringify(design,null,2)],{type:'application/json'}))
  a.download=design.car_name+'.json'
  a.click()
  setTimeout(()=>URL.revokeObjectURL(a.href),1000)
}
async function init(){
  catalog=await (await fetch('/catalog')).json()
  keys=Object.keys(catalog.fields)
  tracks=Object.keys(catalog.tracks)
  tracks.forEach(k=>$('#track').add(new Option(catalog.tracks[k].name,k)))
  catalog.presets.forEach((d,i)=>$('#preset').add(new Option(['均衡方案','低阻方案','高下压力方案'][i],i)))
  const custom=new Option('自定义方案','custom')
  custom.disabled=true
  $('#preset').add(custom)
  parts.forEach((name,i)=>{
    const b=el('button')
    b.innerHTML=icon(drawings[i],'0 0 48 32')
    b.append(name)
    b.onclick=()=>{slot=i;drawFields()}
    $('#parts').append(b)
  })
  await run('preview',null,true)
  try{reshape=await (await import('./model.js')).mount($('#scene'),()=>design)}
  catch(error){$('#loading').textContent='模型加载失败，请检查 WebGL 2 和本地资源';console.error(error)}
}
init().catch(e=>notice(e.message))
