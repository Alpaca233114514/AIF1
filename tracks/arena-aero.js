// 同速两车，正间距表示前方有车。 Positive gap means the other car leads.
export function airflow(kmh,gap,offset) {
  const alignment = Math.max(0,1-Math.abs(offset)/2.8)
  const strength = alignment*Math.min(1,Math.abs(gap)/5.394)*Math.min(1,kmh/144)**2
  const ramp = n=>strength*Math.min(1,Math.max(0,n))
  return gap>0 ? [ramp((55-gap)/42),0] : [0,ramp((18+gap)/12)]
}

export function ersLimits(motor,kmh) {
  const boost=motor*Math.max(0,Math.min(1,(340-kmh)/50))
  return [0,.6*boost,boost,1.55*motor*Math.max(0,Math.min(1,(350-kmh)/13)),
          1.15*motor*Math.max(0,Math.min(1,(345-kmh)/35))]
}

export function battery(kw,rating=100) {
  const draw=kw*(1+.0025*Math.max(0,kw*100/rating-100))
  return {draw,seconds:800/draw}
}

// 平路、正常翼位。 Mirror Machine.forces and physics.aero on level ground.
export function simulate(d,kmh,front=d.front_wing.angle,rear=d.rear_wing.angle,height=d.suspension.ride_height*1000,
                         gapM=0,offset=0) {
  const wing = (w,angle)=>{
    const area = w.width*w.chord, s = Math.sin(angle*Math.PI/180)
    return [.8*area*(.32+4.6*s),area*(.08+5*s*s)]
  }
  const [fl,fd] = wing(d.front_wing,front)
  const [rl,rd] = wing(d.rear_wing,rear)
  const depth = d.floor.channel_depth/.08, ramp = d.floor.diffuser_angle/10
  const sensitivity = depth*ramp
  const bias = fl-.51*(fl+rl)
  const wings = fl+rl-1.3*Math.abs(bias)
  const load = (d.floor.load_pct??100)/100
  const floor = 1.8*depth*(.45+.55*ramp)*load
  const spring = (d.suspension.stiffness-65)/30
  const q = .6*(kmh/3.6)**2
  const clearance = height-q*(wings+floor)/(780+360*spring)
  const gap = clearance-(24+5*sensitivity)
  const loss = gap*sensitivity/(gap<0?13:24)
  const [draft,relief] = airflow(kmh,gapM,offset)
  const floorLoad = q*floor/(1+loss**2)
  const clean = q*wings+floorLoad
  const down = clean*(1-.12*draft)
  const drag = q*(.76+fd+rd+.135*d.cooling.intake_area/.12+.04*d.cooling.core_depth/.055+
    .08*((fl/d.front_wing.width)**2+(rl/d.rear_wing.width)**2)+
    .055*sensitivity*load**2+.35*sensitivity*(load**2-1)+
    .12*Math.max(0,d.cooling.core_depth/.055-1)**2)*(1-.14*draft)*(1-.025*relief)
  const moment = q*bias-(d.floor.cp_offset_mm??0)/3400*floorLoad
  const f = Math.min(1,Math.max(0,.48+(clean?moment/clean:0)))
  const fraction = f*(1-.12*draft*(1-f))
  const weight = d.suspension.front_weight??48
  const cg = 250+height+(d.suspension.cg_offset_mm??0)
  const area = w=>w.width*w.chord
  const mass = Math.max(800,762+12*(area(d.front_wing)+area(d.rear_wing))+6*depth+
    .065*(d.power_unit.power_kw-600)+.05*d.power_unit.boost_kw+14*d.cooling.intake_area/.12*d.cooling.core_depth/.055)
  const frontN = mass*9.81*weight/100+fraction*down
  return {down,drag,ratio:drag?down/drag:0,front:fraction*100,cp:3400*(1-fraction),cg,weight,x:3400*(1-weight/100),
    frontN,rearN:mass*9.81+down-frontN,transfer:mass*9.81*cg/3400,draft,relief}
}

const styles = `
.rk-garage .garage-head .rk-seg{margin-left:8px}
.rk-garage .garage-head .rk-seg button{margin:0}
.rk-garage .aero-controls,.rk-garage .aero-results{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px 30px;padding:13px 24px}
.rk-garage .aero-results{border-bottom:1px solid var(--line);background:var(--paper)}
.rk-garage .aero-controls label,.rk-garage .aero-results div{font-size:14px;font-weight:600}
.rk-garage .aero-controls output{float:right;color:var(--accent);font:700 15px/1.5 var(--mono)}
.rk-garage .aero-controls input{display:block;width:100%;accent-color:var(--accent);cursor:pointer;height:24px;margin:5px 0 0}
.rk-garage .aero-results b{display:block;font:700 22px/1.5 var(--mono)}
.rk-garage .aero-results small{font:13px var(--mono)}
.rk-garage .aero-note{display:flex;align-items:center;gap:8px;flex-wrap:wrap;padding:10px 24px 16px}
.rk-garage .aero-note small{flex:1 1 230px}
.rk-garage .flow-options{display:flex;align-items:center;gap:8px;padding:12px 24px 0;flex-wrap:wrap;border-top:1px solid var(--line)}
.rk-garage .flow-options button{padding:5px 12px;border-radius:8px;font-weight:600}
.rk-garage .flow-options button[aria-pressed=true]{background:var(--ink);color:var(--paper)}
.rk-garage .flow-options span{font:600 14px var(--mono)}
.rk-garage .aero-controls .flow-param[hidden]{display:none}
.rk-garage .aero-summary{display:flex;flex-wrap:wrap;justify-content:space-between;gap:6px 14px;padding:10px 24px;font:600 14px/1.6 var(--mono);background:var(--paper)}
.rk-garage .aero-note .apply{background:var(--accent);color:var(--paper);border-radius:8px}
.rk-garage .aero-note button{white-space:nowrap;min-height:32px;padding:4px 12px}
.rk-garage .wind{color:var(--accent)}
.rk-garage .gravity{color:light-dark(#166b80,#6ad6ed)}
.rk-garage .force-diagram text{font-weight:700;font-size:18px;fill:currentColor}
.rk-garage .force-diagram .figure{font:700 22px var(--mono)}
.rk-garage .mini-balance{display:none}
@container garage (max-width:800px){
  .rk-garage .aero-controls,.rk-garage .aero-results{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 18px;padding:10px 14px}
  .rk-garage .aero-results b{font-size:18px}
  .rk-garage .aero-note,.rk-garage .aero-summary,.rk-garage .flow-options{padding:10px 14px}
  .rk-garage .aero-note small{flex-basis:100%}
  .rk-garage .aero-note button{padding:5px 7px;font-size:13px}
  .rk-garage .aero-controls output{font-size:13px}
  .rk-garage .aero-summary{font-size:12px;gap:2px}
  .rk-garage .aero-summary span{flex:1 1 100%}
  .rk-garage .flow-options button{font-size:13px}
  .rk-garage .force-diagram text{display:none}
  .rk-garage .mini-balance{display:grid;gap:4px;font-size:13px;font-weight:600;padding:0 14px 12px}
  .rk-garage .garage-head .rk-seg{order:2;margin:0}
}
`

export function addAero(slot,d,{saved,saveSetup,specs}) {
  if (!d?.power_unit || !d.front_wing || !d.rear_wing || !d.cooling || !d.floor || !d.suspension ||
      !Object.values(simulate(d,200)).every(Number.isFinite)) return
  const menu = document.createElement('div')
  menu.className = 'rk-seg'
  menu.innerHTML = '<button type="button">部件参数</button><button type="button">气动模拟</button>'
  slot.querySelector('.garage-head small').after(menu)
  const blueprint = slot.querySelector('.blueprint')
  const diagram = document.createElementNS('http://www.w3.org/2000/svg','g')
  diagram.classList.add('force-diagram')
  diagram.innerHTML = `
    <g class="wind">
      <path d="M48 141H124L112 133M65 159H165L153 151M48 177H124L112 169" stroke="currentColor" fill="none" stroke-width="3"/>
      <text x="48" y="114">相对气流</text>
      <g class="pressure" text-anchor="middle">
        <text x="-27" y="83" text-anchor="end">下压力</text>
        <path d="M0 115V344" stroke="currentColor" stroke-width="2.5" stroke-dasharray="6 5"/>
        <path class="load" fill="currentColor" stroke="var(--paper)" stroke-width="1.5"/>
        <circle cy="341" r="6" fill="currentColor" stroke="var(--paper)" stroke-width="2"/>
      </g>
      <path class="drag" fill="currentColor"/>
      <text x="755" y="58">空气阻力</text>
      <text class="cp-label" x="313" y="386" text-anchor="middle"/>
      <text class="cp-value figure" x="313" y="418" text-anchor="middle"/>
    </g>
    <g class="gravity">
      <g class="mass">
        <path d="M0 0V69" stroke="currentColor" stroke-width="2.5" stroke-dasharray="6 4"/>
        <circle r="13" stroke="white" stroke-width="5" fill="white"/>
        <circle r="13" stroke="currentColor" stroke-width="2.5" fill="none"/>
        <path d="M0 0V-13A13 13 0 0 1 13 0ZM0 0V13A13 13 0 0 1-13 0Z" fill="currentColor"/>
      </g>
      <text class="cg-label" x="807" y="386" text-anchor="middle">重心</text>
      <text class="cg-value figure" x="807" y="418" text-anchor="middle"/>
    </g>`
  blueprint.querySelector('svg').append(diagram)
  const controls = document.createElement('div')
  const inputs = [
    ['前翼攻角',0,35,1,'°','front_wing','angle'],
    ['尾翼攻角',0,40,1,'°','rear_wing','angle'],
    ['底板负荷',85,115,1,'%','floor','load_pct',100],
    ['底板中心偏移',-200,200,5,'mm','floor','cp_offset_mm',0],
    ['前轴配重',44,52,.5,'%','suspension','front_weight',48],
    ['重心高度微调',-40,40,1,'mm','suspension','cg_offset_mm',0],
    ['离地间隙',30,75,1,'mm','suspension','ride_height',40,1000],
    ['增压释放',30,100,1,'%','power_unit','deploy'],
    ['车速',50,350,1,'km/h',null,null,200],
    ['车心间距',6,65,1,'m',null,null,10],
    ['横向错位',0,3,.1,'m',null,null,0]]
  const metrics = [['down','下压力',' N',1],['drag','空气阻力',' N',1],['ratio','下压力 / 阻力','',3],['front','前轴下压力占比','%',2]]
  const original = inputs.map(([,,,,,part,key,fallback,scale=1])=>part ? (d[part][key]??fallback)*scale : fallback)
  controls.innerHTML = `<div class="mini-balance"><span class="wind"></span><span class="gravity"></span></div>
    <div class="aero-results">${metrics.map(([key,label])=>`<div data-metric="${key}">${label}<b></b><small></small></div>`).join('')}</div>
    <div class="aero-summary"><span class="axle"></span><span class="electric"></span></div>
    <div class="aero-controls">${inputs.map(([name,min,max,step],i)=>
      `<label class="${i>=9?'flow-param':''}">${name}<output></output><input aria-label="${name}" type="range" min="${min}" max="${max}" step="${step}" value="${original[i]}"></label>`).join('')}</div>
    <div class="flow-options"><button type="button">单车</button><button type="button">我在后车</button><button type="button">我在前车</button><span></span></div>
    <div class="aero-note"><small role="status"></small><button type="button" class="reset">恢复原设定</button>
      <button type="button" class="export">导出 JSON</button><button type="button" class="apply">保存到本机</button></div>`
  blueprint.append(controls)
  slot.querySelector('style').textContent += styles
  const sliders = [...controls.querySelectorAll('input')]
  const choices = [...controls.querySelectorAll('.flow-options button')]
  const status = controls.querySelector('[role=status]')
  const help = '平路常规翼位，差值对比同速单车原设定。底板中心正值向后。'
  const car = structuredClone(d)
  let mode = 0
  if (saved && saved.car_name===d.car_name) {
    inputs.forEach(([,,,,,part,key,,scale=1],i)=>{
      const value = saved[part]?.[key]
      if (part && Number.isFinite(value)) sliders[i].value=value*scale
    })
  }
  function update() {
    sliders.forEach((input,i)=>{
      const [,,,,unit,part,key,,scale=1] = inputs[i]
      input.previousElementSibling.textContent = input.value+' '+unit
      if (part) car[part][key] = input.valueAsNumber/scale
    })
    const [speed,distance,offset] = sliders.slice(8).map(input=>input.valueAsNumber)
    const base = simulate(d,speed)
    const current = simulate(car,speed,car.front_wing.angle,car.rear_wing.angle,car.suspension.ride_height*1000,mode*distance,offset)
    choices.forEach((btn,i)=>btn.setAttribute('aria-pressed',mode===[0,1,-1][i]))
    for (const el of controls.querySelectorAll('.flow-param')) el.hidden=!mode
    controls.querySelector('.flow-options span').textContent = mode===1 ?
      '尾流强度 '+Math.round(current.draft*100)+'% · 前轴受扰更大' : mode===-1 ?
      '后车使阻力降低 '+(current.relief*2.5).toFixed(2)+'%' : '清洁气流'
    controls.querySelector('.axle').textContent = '前 / 后轴 '+Math.round(current.frontN)+' / '+Math.round(current.rearN)+
      ' N　1 g 制动前移 '+Math.round(current.transfer)+' N'
    const motor = car.power_unit.boost_kw*car.power_unit.deploy/100
    const [,normal,boost,attack,chase] = ersLimits(motor,speed).map(kw=>battery(kw,car.power_unit.boost_kw).draw.toFixed(1))
    controls.querySelector('.electric').textContent = `满电放电上限 · 常规 ${normal} / 增压 ${boost} / 追击 ${chase} / 超车 ${attack} kW`
    metrics.forEach(([key,,unit,precision],i)=>{
      const target = controls.querySelector('[data-metric="'+key+'"]')
      target.querySelector('b').textContent = current[key].toFixed(precision)+unit
      const delta = +(current[key]-base[key]).toFixed(precision)
      target.querySelector('small').textContent = 'Δ '+(delta>0?'+':'')+delta.toFixed(precision)+(i===3?' 个百分点':unit)
    })
    const shift = Math.round(current.cp-base.cp)
    const cp = '气动中心 · 距前轴'
    const position = Math.round(current.cp)+' mm'+(shift?'  '+(shift>0?'后移 ':'前移 ')+Math.abs(shift)+' mm':'')
    const cg = Math.round(current.x)+' mm · 高 '+Math.round(current.cg)+' mm'
    const label = '重心距前轴 · 配重 '+current.weight+' ∶ '+(100-current.weight)
    diagram.querySelector('.cg-label').textContent = label
    diagram.querySelector('.cp-label').textContent = cp
    diagram.querySelector('.cp-value').textContent = position
    diagram.querySelector('.cg-value').textContent = cg
    controls.querySelector('.wind').textContent = cp+' '+position
    controls.querySelector('.gravity').textContent = label+'　'+cg
    // 图中的轴心在 249 和 894。 Match the drawing's wheel centers to the simulated wheelbase.
    const scale = 645/3400
    diagram.querySelector('.pressure').setAttribute('transform','translate('+(249+current.cp*scale)+',0)')
    diagram.querySelector('.mass').setAttribute('transform','translate('+(249+current.x*scale)+','+(333-current.cg*scale)+')')
    const length = 25+Math.min(90,current.down/165)
    diagram.querySelector('.load').setAttribute('d',`M-5 ${128-length}H5V109H15L0 132L-15 109H-5Z`)
    const end = 795+Math.min(280,current.drag/45)
    diagram.querySelector('.drag').setAttribute('d',`M755 80H${end-20}V71L${end} 85L${end-20} 99V90H755Z`)
  }
  status.textContent = saved ? '已载入本机设定。'+help : help
  controls.oninput = ()=>{update();status.textContent=help}
  choices.forEach((btn,i)=>btn.onclick=()=>{mode=[0,1,-1][i];update()})
  controls.querySelector('.reset').onclick = ()=>{
    sliders.forEach((input,i)=>{if (inputs[i][5]) input.value = input.defaultValue})
    update()
    status.textContent='已恢复原参数，保存后用于本机试跑。'
  }
  controls.querySelector('.apply').onclick = ()=>{
    try {
      saveSetup(car)
      status.textContent='已保存到此浏览器。本机裁判试跑读取当前版本，离线页可导出 JSON。'
    } catch {status.textContent='浏览器无法保存，请导出 JSON。'}
  }
  controls.querySelector('.export').onclick = ()=>{
    const link=document.createElement('a')
    link.href=URL.createObjectURL(new Blob([JSON.stringify(car,null,2)],{type:'application/json'}))
    link.download='FM-setup.json'
    link.click()
    setTimeout(()=>URL.revokeObjectURL(link.href),1000)
  }
  update()
  function toggle(active) {
    if (!active) specs(car)
    for (const group of blueprint.querySelectorAll('.leaders,.part-list')) group.style.display = active?'none':''
    for (const part of [controls,diagram]) part.style.display = active?'':'none'
    for (const [i,button] of [...menu.children].entries()) button.setAttribute('aria-pressed',i===Number(active))
    if (active) update()
  }
  menu.firstChild.onclick = ()=>toggle(false)
  menu.lastChild.onclick = ()=>toggle(true)
  toggle(false)
}
