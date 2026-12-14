// 平路、清洁气流、正常翼位。 Mirror Machine.forces and physics.aero without draft, damage or straight mode.
export function simulate(d,kmh,front=d.front_wing.angle,rear=d.rear_wing.angle,height=d.suspension.ride_height*1000) {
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
  const floor = 1.8*depth*(.45+.55*ramp)
  const spring = (d.suspension.stiffness-65)/30
  const q = .6*(kmh/3.6)**2
  const clearance = height-q*(wings+floor)/(780+360*spring)
  const gap = clearance-(24+5*sensitivity)
  const loss = gap*sensitivity/(gap<0?13:24)
  const down = q*(wings+floor/(1+loss**2))
  const drag = q*(.76+fd+rd+.135*d.cooling.intake_area/.12+.04*d.cooling.core_depth/.055+.055*sensitivity)
  const fraction = Math.min(1,Math.max(0,.48+q*bias/down))
  // 等效作用点由前后轴力矩反推。 Recover the equivalent center of pressure from the axle loads.
  return {down,drag,ratio:down/drag,front:fraction*100,cp:3400*(1-fraction),cg:250+height}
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
.rk-garage .aero-note{display:flex;align-items:center;gap:12px;padding:0 24px 12px}
.rk-garage .aero-note button{margin-left:auto;white-space:nowrap;min-height:32px;padding:4px 12px}
.rk-garage .wind{color:var(--accent)}
.rk-garage .gravity{color:light-dark(#166b80,#6ad6ed)}
.rk-garage .force-diagram text{font-weight:700;font-size:18px;fill:currentColor}
.rk-garage .force-diagram .figure{font:700 22px var(--mono)}
.rk-garage .mini-balance{display:none}
@container garage (max-width:800px){
  .rk-garage .aero-controls,.rk-garage .aero-results{grid-template-columns:repeat(2,minmax(0,1fr));gap:12px 18px;padding:10px 14px}
  .rk-garage .aero-results b{font-size:18px}
  .rk-garage .aero-note{padding:0 14px 12px}
  .rk-garage .force-diagram text{display:none}
  .rk-garage .mini-balance{display:grid;gap:4px;font-size:13px;font-weight:600;padding:0 14px 12px}
  .rk-garage .garage-head .rk-seg{order:2;margin:0}
}
`

export function addAero(slot,d) {
  if (!d?.front_wing || !d.rear_wing || !d.cooling || !d.floor || !d.suspension ||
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
      <text class="cp-label" x="405" y="386" text-anchor="middle"/>
      <text class="cp-value figure" x="405" y="418" text-anchor="middle"/>
    </g>
    <g class="gravity">
      <g class="mass">
        <path d="M0 0V69" stroke="currentColor" stroke-width="2.5" stroke-dasharray="6 4"/>
        <circle r="13" stroke="white" stroke-width="5" fill="white"/>
        <circle r="13" stroke="currentColor" stroke-width="2.5" fill="none"/>
        <path d="M0 0V-13A13 13 0 0 1 13 0ZM0 0V13A13 13 0 0 1-13 0Z" fill="currentColor"/>
      </g>
      <text x="807" y="386" text-anchor="middle">重心高度 · 配重 48 ∶ 52</text>
      <text class="cg-value figure" x="807" y="418" text-anchor="middle"/>
    </g>`
  blueprint.querySelector('svg').append(diagram)
  const controls = document.createElement('div')
  const inputs = [['车速',50,340,200,'km/h'],['前翼攻角',0,35,d.front_wing.angle,'°'],
    ['尾翼攻角',0,40,d.rear_wing.angle,'°'],['离地间隙',30,75,Math.round(d.suspension.ride_height*1000),'mm']]
  const metrics = [['down','下压力',' N',1],['drag','空气阻力',' N',1],['ratio','下压力 / 阻力','',3],['front','前轴下压力占比','%',2]]
  controls.innerHTML = `<div class="mini-balance"><span class="wind"></span><span class="gravity"></span></div>
    <div class="aero-results">${metrics.map(([key,label])=>`<div data-metric="${key}">${label}<b></b><small></small></div>`).join('')}</div>
    <div class="aero-controls">${inputs.map(([name,min,max,initial])=>
      `<label>${name}<output></output><input aria-label="${name}" type="range" min="${min}" max="${max}" value="${initial}"></label>`).join('')}</div>
    <div class="aero-note"><small>平路、无尾流、常规翼位。差值对比同车速下的原设定，试调仅用于预览。</small><button type="button">恢复原设定</button></div>`
  blueprint.append(controls)
  slot.querySelector('style').textContent += styles
  const sliders = [...controls.querySelectorAll('input')]
  function update() {
    const values = sliders.map((input,i)=>{
      input.previousElementSibling.textContent = input.value+' '+inputs[i][4]
      return input.valueAsNumber
    })
    const base = simulate(d,values[0]), current = simulate(d,...values)
    metrics.forEach(([key,,unit,precision],i)=>{
      const target = controls.querySelector('[data-metric="'+key+'"]')
      target.querySelector('b').textContent = current[key].toFixed(precision)+unit
      const delta = +(current[key]-base[key]).toFixed(precision)
      target.querySelector('small').textContent = 'Δ '+(delta>0?'+':'')+delta.toFixed(precision)+(i===3?' 个百分点':unit)
    })
    const shift = Math.round(current.cp-base.cp)
    const cp = '气动中心 · 距前轴'
    const position = Math.round(current.cp)+' mm'+(shift?'  '+(shift>0?'后移 ':'前移 ')+Math.abs(shift)+' mm':'')
    const cg = Math.round(current.cg)+' mm'
    diagram.querySelector('.cp-label').textContent = cp
    diagram.querySelector('.cp-value').textContent = position
    diagram.querySelector('.cg-value').textContent = cg
    controls.querySelector('.wind').textContent = cp+' '+position
    controls.querySelector('.gravity').textContent = '重心高度 '+cg+' · 配重 48 ∶ 52'
    // 图中的轴心在 249 和 894。 Match the drawing's wheel centers to the simulated wheelbase.
    const scale = 645/3400
    diagram.querySelector('.pressure').setAttribute('transform','translate('+(249+current.cp*scale)+',0)')
    diagram.querySelector('.mass').setAttribute('transform','translate('+(249+645*.52)+','+(333-current.cg*scale)+')')
    const length = 25+Math.min(90,current.down/165)
    diagram.querySelector('.load').setAttribute('d',`M-5 ${128-length}H5V109H15L0 132L-15 109H-5Z`)
    const end = 795+Math.min(280,current.drag/45)
    diagram.querySelector('.drag').setAttribute('d',`M755 80H${end-20}V71L${end} 85L${end-20} 99V90H755Z`)
  }
  controls.oninput = update
  controls.querySelector('button').onclick = ()=>{
    sliders.forEach((input,i)=>{if (i) input.value = input.defaultValue})
    update()
  }
  function toggle(active) {
    for (const group of blueprint.querySelectorAll('.callout,.part-list')) group.style.display = active?'none':''
    for (const part of [controls,diagram]) part.style.display = active?'':'none'
    for (const [i,button] of [...menu.children].entries()) button.setAttribute('aria-pressed',i===Number(active))
    if (active) update()
  }
  menu.firstChild.onclick = ()=>toggle(false)
  menu.lastChild.onclick = ()=>toggle(true)
  toggle(false)
}
