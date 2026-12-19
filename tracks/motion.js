import * as T from 'three'

const {clamp,lerp}=T.MathUtils

const ghostDepth=new T.MeshBasicMaterial({transparent:true,colorWrite:false,depthWrite:true})
const GHOST_PHYSICS=new Set(['grip-3','grip-4','grip-5','grip-6','grip-7','grip-8','grip-9','grip-10','grip-11','grip-12','grip-13','grip-14','grip-15','grip-16','grip-17','grip-18','grip-19'])
const PIT_LANES=new Set(['IN','SERVICE','OUT'])
const PIT_GUIDE_PHASES=new Set(['CLEARED','COMMITTED','INBOUND','BOX','OUTBOUND','HOLD','EXIT_LANE','MERGING'])
const _normal=new T.Vector3(),_basis=new T.Matrix4()

export function pitGhost(car,physics,lane,ghost=false){
  const active=ghost||GHOST_PHYSICS.has(physics)&&PIT_LANES.has(lane)
  if(active===!!car.ghost?.active)return
  if(!car.ghost){
    // 同一涂装的车辆共享原材质，只为进站车辆复制。 Keep the shared fleet materials untouched.
    const materials=new Map(),parts=[]
    car.traverse(mesh=>{
      if(!mesh.isMesh)return
      const {material,castShadow,renderOrder}=mesh
      if(mesh.name==='GroundShadow'){
        parts.push({mesh,visible:mesh.visible})
        return
      }
      if(!materials.has(material)){
        const tint=material.clone()
        tint.onBeforeCompile=material.onBeforeCompile
        tint.customProgramCacheKey=material.customProgramCacheKey
        tint.transparent=true
        tint.opacity*=.45
        tint.depthWrite=false
        tint.forceSinglePass=true
        if(material===car.stripes||mesh===car.rearLights)tint.color=material.color
        materials.set(material,tint)
      }
      // 先写外壳深度，避免轮胎和内部零件叠加成实色。 Blend only the nearest skin of the car.
      const depth=new T.Mesh(mesh.geometry,ghostDepth)
      depth.renderOrder=5
      parts.push({mesh,material,castShadow,renderOrder,depth})
    })
    car.ghost={materials,parts}
  }
  const {materials,parts}=car.ghost
  car.ghost.active=active
  for(const {mesh,material,castShadow,renderOrder,depth,visible} of parts){
    if(!depth){mesh.visible=!active&&visible;continue}
    mesh.material=active?materials.get(material):material
    mesh.castShadow=!active&&castShadow
    mesh.renderOrder=active?6:renderOrder
    if(active)mesh.add(depth)
    else mesh.remove(depth)
  }
}

// 使用实际灯光和雾预编译两套材质。 Warm both states under the active lights and fog.
export function prepareGhostCars(web,scene,cam,cars){
  for(const car of cars){
    const active=!!car.ghost?.active
    try{
      pitGhost(car,null,null,true)
      web.compile(car,cam,scene)
      pitGhost(car,null,null,false)
      web.compile(car,cam,scene)
    }finally{
      pitGhost(car,null,null,active)
    }
  }
}

export function releaseCar(car){
  car.rearLights?.dispose()
  car.stripes?.dispose()
  if(car.ghost)for(const m of car.ghost.materials.values())m.dispose()
}

export function rig(car,design){
  const get=name=>car.getObjectByName(name)
  car.parts={
    body:get('BODY'),steering:get('STEER_BASE'),
    wheels:['LF','RF','LR','RR'].map(pos=>get('WHEEL_'+pos)),
    wings:['WING_REAR_1','WING_REAR_2','FRONTWINGMOVING_FL_1','FRONTWINGMOVING_FL_2',
      'FRONTWINGMOVING_FR_1','FRONTWINGMOVING_FR_2'].map(get)
  }
  if(design){
    car.parts.body.position.y=design.suspension.ride_height-.04
    car.parts.wings.forEach((part,j)=>{
      const front=j>=2,wing=front?design.front_wing:design.rear_wing
      const scale=wing.width/(front?1.8:1)
      part.position.x*=scale
      part.scale.set(scale,1,wing.chord/(front?.28:.36))
      part.userData.trim=T.MathUtils.degToRad(wing.angle-(front?18:24))
    })
  }
  car.parts.ride=car.parts.body.position.y
}

// 有界 Hermite 插值让停车和起步时的速度连续。 Limit tangents to prevent overshoot at a stop.
function arc(a,b,v,w,seconds,t){
  const d=b-a
  if(!d)return a
  const m=clamp(v*seconds/d,0,2),n=clamp(w*seconds/d,0,2)
  return a+d*t*(m+t*(3-2*m-n+t*(m+n-2)))
}

function yawAt(a,b,seconds,t){
  if(a.yaw===undefined)return null
  const end=b.yaw??a.yaw,delta=end-a.yaw
  if(Math.abs(delta)<=Math.PI)return lerp(a.yaw,end,t)
  // 停车重置可能跨过整圈；稀疏采样里保留横摆率支持的真实旋转。 Preserve measured spins across sparse samples.
  const short=Math.atan2(Math.sin(delta),Math.cos(delta))
  const turn=(a.yaw_rate+b.yaw_rate)*.5*seconds
  if(end!==0&&Math.abs(delta-turn)<Math.abs(short-turn))return lerp(a.yaw,end,t)
  return a.yaw+short*t
}

export function motion(a,b,seconds,t,out){
  const side=(b.left-a.left)/seconds
  const speed=(a.v??0)+((b.v??0)-(a.v??0))*t
  const s=arc(a.s,b.s,a.v,b.v,seconds,t)
  const left=arc(a.left,b.left,a.lateral_v??side,b.lateral_v??side,seconds,t)
  const travel=arc(a.travel??a.s,b.travel??b.s,a.v,b.v,seconds,t)
  const res=out||{stroke:null}
  res.s=s;res.left=left;res.travel=travel;res.speed=speed
  res.side=(a.lateral_v??side)+((b.lateral_v??side)-(a.lateral_v??side))*t
  res.ax=(a.ax??0)+((b.ax??0)-(a.ax??0))*t
  res.ay=(a.ay??0)+((b.ay??0)-(a.ay??0))*t
  res.heave=a.heave===undefined?null:(a.heave??0)+((b.heave??0)-(a.heave??0))*t
  res.pitch=(a.pitch??0)+((b.pitch??0)-(a.pitch??0))*t
  res.roll=(a.roll??0)+((b.roll??0)-(a.roll??0))*t
  const sa=a.stroke_mm,sb=b.stroke_mm
  if(sa&&sb){
    const st=res.stroke||(res.stroke=[0,0,0,0])
    st[0]=(sa[0]+(sb[0]-sa[0])*t)/1000
    st[1]=(sa[1]+(sb[1]-sa[1])*t)/1000
    st[2]=(sa[2]+(sb[2]-sa[2])*t)/1000
    st[3]=(sa[3]+(sb[3]-sa[3])*t)/1000
  }else res.stroke=undefined
  res.yaw=yawAt(a,b,seconds,t)
  res.steer=a.steer===undefined?null:(a.steer??0)+((b.steer??0)-(a.steer??0))*t
  const wa=a.straight?1:0,wb=b.straight?1:0
  res.wing=wa+(wb-wa)*t
  return res
}

export function place(car,point,state){
  const {p,forward,left,curve}=point
  const {speed,side,travel,ax,ay,wing}=state
  const normal=_normal.crossVectors(forward,left)
  const steer=state.steer??Math.atan(3.4*curve)
  const yaw=state.yaw??(Math.asin(clamp(side/Math.max(4,speed),-.36,.36))-.34*steer)
  car.position.copy(p).addScaledVector(normal,.019)
  car.setRotationFromMatrix(_basis.makeBasis(left,normal,forward))
  car.rotateY(yaw)
  const parts=car.parts
  if(state.heave!=null){
    parts.body.position.y=parts.ride-state.heave
    parts.body.rotation.x=state.pitch
    parts.body.rotation.z=state.roll
  }else if(state.stroke){
    const [fl,fr,rl,rr]=state.stroke
    parts.body.position.y=parts.ride-(fl+fr+rl+rr)/4
    parts.body.rotation.x=Math.atan((fl+fr-rl-rr)/6.8)
    parts.body.rotation.z=Math.atan((fr+rr-fl-rl)/3.24)
  }else{
    parts.body.rotation.x=clamp(-ax*.00036,-.009,.015)
    parts.body.rotation.z=clamp(ay*.00051,-.024,.024)
  }
  parts.steering.rotation.z=steer*7
  const wheels=parts.wheels,tanSteer=Math.tan(steer)
  for(let j=0;j<wheels.length;j++){
    const wheel=wheels[j]
    const angle=j<2?Math.atan2(tanSteer,1-wheel.position.x*tanSteer/3.4):0
    wheel.rotation.set((travel/wheel.position.y)%(2*Math.PI),angle,0,'YXZ')
  }
  const wings=parts.wings
  for(let j=0;j<wings.length;j++){
    const part=wings[j]
    part.rotation.x=(part.userData.trim??0)+wing*(j<2?-.27:-.14)
  }
}

export function powerStatus(c){
  if(c.attack_ticks===undefined)return null
  const percent=c.energy_kj>=800?100:clamp(Math.round(c.energy_kj/8),0,99)
  const mode=c.overtake?'超车释放':c.regen_kw>2?'制动回收':c.attack_ticks&&percent?'超车就绪':
             c.deployment_kw>1?'电力增压':c.straight?'直道减阻':'常规'
  const color=c.overtake?'#ffce69':c.regen_kw>2?'#6ff5ff':c.deployment_kw>1?'#ffce69':'#b6e6ff'
  return {percent,color,text:(c.straight&&mode!=='直道减阻'?'减阻 · ':'')+mode}
}

const causes={
  traction_recovery:'牵引恢复',cooldown:'冲线靠边',pit_brake:'维修区制动',contact:'车辆接触',wall:'碰撞护栏',track_limits:'驶出白线',slip:'轮胎侧滑',retired:'已退赛',
  guard:'保护制动',saturation:'侧向过载保护',recovery:'抓地恢复',off:'越界减速',
  driver:'指令制动',grip:'抓地受限',edge:'赛道边界',gate:'漏门停车',vsc:'VSC 限速',pit:'进站控制',
  traffic:'前车限位',impact:'追尾停车',lateral:'并排限位',finish:'已冲线',black:'黑旗'
}

const rulings={collision_loss:'碰撞致损',repeat_contact:'重复撞击',no_return:'未按时还位',rear_end:'追尾',yellow_pass:'黄旗超车',vsc_pass:'VSC 超车',vsc_delta:'VSC 用时不足',
  pit_line:'越过分隔线',unsafe_pit_crossing:'危险横切',unserved_penalty:'未执行强制处罚',yellow_speed:'黄旗未减速',pit_speed:'进站超速',track_limits:'赛道界限',tyre_rule:'未使用两种配方',
  stopped:'停车退赛',wall:'撞护栏',contact:'车辆接触',squeeze:'持续挤压',
  weaving:'反复变线封堵',blue_flag:'蓝旗未让行',slow_driving:'持续慢驶',race_time_limit:'比赛时间到 · 未完赛',driver_retired:'车手程序终止'}

function pitSpeedLabel(prior,recent,i,lane){
  if(!Number.isFinite(lane?.limit))return '维修区超速'
  const limit='限速 '+Math.round(lane.limit*3.6)+' km/h'
  let prev=prior
  for(const f of recent){
    const a=prev.cars[i],b=f.cars[i]
    if(b.strikes>a.strikes&&b.reason==='pit_speed'){
      // 仅用相邻帧复算入口速度。 Only interpolate adjacent entry frames.
      const line=b.pit?.line+lane.entry
      if(f.turn===prev.turn+1&&a.lane==='TRACK'&&b.lane==='IN'&&a.s<line&&line<=b.s){
        const v=a.v+(b.v-a.v)*(line-a.s)/(b.s-a.s)
        if(v>lane.limit+.01)return '入口超速 '+(v*3.6).toFixed(1)+' km/h · '+limit
      }
    }
    prev=f
  }
  return '维修区超速 · '+limit
}

export function sportingFlags(frame,prior,focus,name,signal,penalty,recent=[frame],lane){
  const {cars,control}=frame,c=cars[focus],before=prior.cars[focus]
  const local=c.race_flag==='DOUBLE_YELLOW'?'双黄旗 · 大幅减速':c.race_flag==='YELLOW'?'黄旗 · 减速':''
  let message=''
  if(control.vsc){
    const delta=c.vsc_delta
    message=(control.ending_ticks?'VSC 即将结束':'VSC')+' · 禁止超车'
    if(Number.isFinite(delta))message+='　Δ '+(delta>=0?'+':'')+delta.toFixed(2)+' s'
    if(local)message+='　'+local
  }else if(local){
    message=local+' · 禁止超车'
  }else if(c.blue_for!=null){
    message='蓝旗　尽快让行 · '+name(c.blue_for)
  }else if(before.race_flag!=='GREEN'||prior.control?.vsc){
    message='绿旗　恢复比赛'
  }else if(!control.reviews && control.incidents.length){
    const z=control.incidents[0]
    message='局部'+(z.double?'双黄旗':'黄旗')+'　'+Math.round(z.s)+' m · '+(rulings[z.reason]||'事故')
  }
  if(signal.textContent!==message)signal.textContent=message
  const sigClass=message.startsWith('绿旗')?'':'yellow'
  if(signal.className!==sigClass)signal.className=sigClass
  const sigBg=message.startsWith('蓝旗')?'#68c1ff':''
  if(signal.style&&signal.style.backgroundColor!==sigBg)signal.style.backgroundColor=sigBg
  signal.hidden=!message
  const alerts=[]
  cars.forEach((car,i)=>{
    const old=prior.cars[i]
    if(car.flag==='BLACK'&&old.flag!=='BLACK')alerts.push(name(i)+'　黑旗 · '+rulings[car.reason])
    else if(car.flag==='RETIRED'&&old.flag!=='RETIRED')alerts.push(name(i)+'　'+(rulings[car.reason]||'退赛'))
    else if(car.flag==='BLACK_WHITE'&&car.reason==='slow_driving'&&(i===focus||old.reason!==car.reason))
      alerts.push(name(i)+'　黑白旗 · 持续慢驶')
    else if(car.strikes>old.strikes){
      const reason=car.reason==='pit_speed'?pitSpeedLabel(prior,recent,i,lane):rulings[car.reason]||'罚时'
      const ticket=car.pending_penalties?.find(t=>t.type!=='TIME'&&!old.pending_penalties?.some(a=>a.id===t.id))
      const seconds=car.penalty_s-old.penalty_s+(car.finish_adjustment_s||0)-(old.finish_adjustment_s||0)
      const ruling=ticket?(ticket.type==='DRIVE_THROUGH'?'DT':'SG')+' #'+ticket.id:'+'+seconds+' s'
      alerts.push(name(i)+'　'+reason+' '+ruling)
    }
    else if(car.limits_count===3&&old.limits_count<3)alerts.push(name(i)+'　黑白旗 · 赛道界限')
  })
  for(const order of control.give_back||[]){
    alerts.unshift(name(order.seat)+' → '+name(order.other)+'　责令还位 · '+(order.ticks_left/10).toFixed(1)+' s')
  }
  const resolved=new Set()
  for(const f of [...recent].reverse()){
    for(const r of [...(f.control?.reviews||[])].reverse()){
      if(r.reason==='weaving')continue
      if(r.reason==='blue_flag'){
        if(r.seat===focus&&r.decision==='warning')alerts.push(name(r.seat)+'　蓝旗让行警告')
        continue
      }
      const key=r.seat+'-'+r.other
      if(r.decision==='investigation'&&resolved.has(key))continue
      resolved.add(key)
      if(r.seat!==focus && r.other!==focus)continue
      if(r.decision==='investigation')alerts.push(name(r.seat)+' / '+name(r.other)+'　碰撞调查中')
      else if(r.decision==='returned')alerts.push(name(r.seat)+'　已还位给 '+name(r.other))
      else if(r.decision==='cancelled')alerts.push(name(r.seat)+'　还位指令解除')
      else if(r.decision==='racing_incident')alerts.push(name(r.seat)+' / '+name(r.other)+'　比赛接触 · 不处罚')
      else if(r.decision==='no_action')alerts.push(name(r.seat)+'　碰撞护栏 · 不处罚')
      else if(r.decision==='obstruction')alerts.push(name(r.seat)+(r.reason==='sideways'?'　横车占道':'　停车占道'))
      else if(r.intent==='suspected')alerts.push('疑似主动撞击')
    }
  }
  const penText=alerts.slice(0,2).join('　')
  if(penalty.textContent!==penText)penalty.textContent=penText
  if(penalty.className!=='penalty')penalty.className='penalty'
  penalty.hidden=!alerts.length
}

export function interventions(trace){
  // 正常滚动也有轮胎损耗。 Scrub work alone does not imply sliding.
  const labels=Array.isArray(trace?.reasons)?trace.reasons.map(k=>causes[k]).filter(Boolean):[]
  if(trace?.kerb)labels.push('压路肩')
  return labels
}

let telDom,telCache
export function showTelemetry(frame,seat){
  // 抽屉收起时跳过遥测 DOM 更新。 Skip hidden telemetry DOM writes during playback.
  if(typeof document!=='undefined'&&document.body?.classList&&!document.body.classList.contains('telemetry'))return
  if(!telDom){
    const get=id=>document.getElementById(id)
    const loads=get('loads')
    telDom={
      target:get('target'),throttle:get('throttle'),brake:get('brake'),
      offset:get('offset'),loads,steering:get('steering'),balance:get('balance'),
      force:get('force'),intervention:get('intervention'),
      cells:loads?[...loads.querySelectorAll('b')]:[]
    }
    telCache={}
  }
  const set=(key,el,value)=>{
    if(telCache[key]!==value){telCache[key]=value;el.textContent=value}
  }
  const car=frame.cars[seat],action=frame.actions?.[seat],trace=frame.telemetry?.[seat]
  const target=Number.isFinite(action?.v)?Math.round(action.v*3.6):'—'
  set('target',telDom.target,Number.isFinite(trace?.pit_target)?'通道目标 '+Math.round(trace.pit_target*3.6)+' km/h':Number.isFinite(action?.pedal)?
    (action.pedal<0?'制动请求 ':action.pedal>0?'油门请求 ':'滑行 ')+Math.round(Math.abs(action.pedal)*100)+'%':
    '目标 '+target+' km/h')
  for(const key of ['throttle','brake']){
    const meter=telDom[key],value=trace?.[key]
    const pct=Number.isFinite(value)?Math.round(clamp(value,0,1)*100)+'%':'—'
    const lvl=pct==='—'?'0%':pct
    if(telCache[key+'L']!==lvl){telCache[key+'L']=lvl;meter.style.setProperty('--level',lvl)}
    if(telCache[key+'T']!==pct){telCache[key+'T']=pct;meter.lastElementChild.textContent=pct}
  }
  const side=x=>Number.isFinite(x)?(Math.abs(x)<.05?'0.0':(x<0?'右':'左')+Math.abs(x).toFixed(1)):'—'
  set('offset',telDom.offset,'走线 '+side(car.left)+' / 目标 '+side(action?.left)+' m')
  const loads=telDom.loads
  const noLoads=!car.wheel_load
  if(loads.hidden!==noLoads)loads.hidden=noLoads
  if(car.wheel_load){
    const [fl,fr,rl,rr]=car.wheel_load
    const pct=Math.round((fl+fr)*100/(fl+fr+rl+rr))
    set('steering',telDom.steering,'前轮 '+(car.steer*180/Math.PI).toFixed(2)+'°')
    set('balance',telDom.balance,'前轴 '+pct+'%')
    const fPct=pct+'%'
    if(telCache.front!==fPct){telCache.front=fPct;loads.style.setProperty('--front',fPct)}
    for(let j=0;j<telDom.cells.length;j++){
      const v=(car.wheel_load[j]/1000).toFixed(2)
      if(telCache['c'+j]!==v){telCache['c'+j]=v;telDom.cells[j].textContent=v}
    }
  }
  set('force',telDom.force,Number.isFinite(trace?.brake_n)?(trace.brake_n/1000).toFixed(1)+' kN':'')
  const labels=interventions(trace)
  set('intervention',telDom.intervention,labels.join(' · ')||(!frame.turn?'待发车':!trace?'无踏板记录':'无干预'))
}

export function carIndex(name,seat,owner){
  if(owner&&name===owner)return 3
  const i=['Attack','Pace','Cruise'].indexOf(name)
  return i<0?seat%3:i
}

export function defaultDriver(replay,search=globalThis.location?.search){
  if(replay.humans||replay.human_seats)return 0
  const requested=new URLSearchParams(search).get('driver')??globalThis.liveryDriver??Object.values(globalThis.special??{}).find(name=>replay.names.includes(name))
  if(requested && replay.names.includes(requested))return replay.names.indexOf(requested)
  const vector=replay.names.findIndex(name=>name.toLowerCase()==='vector')
  return vector<0?Math.max(0,replay.names.indexOf('Attack')):vector
}

export function highlights(replay){
  const clips=[],lastAttack=new Map()
  const {frames,header,names}=replay
  const apexes=header.checkpoints?.filter(g=>g.phase==='apex')||[]
  const shown=new Set()
  for(let j=1;j<frames.length;j++){
    const frame=frames[j],time=frame.turn*header.dt
    frame.cars.forEach((c,i)=>{
      const old=frames[j-1].cars[i]
      let title,lead
      if(frame.telemetry?.[i]?.reasons?.some(k=>k==='wall'||k==='contact') &&
         !frames[j-1].telemetry?.[i]?.reasons?.some(k=>k==='wall'||k==='contact')){
        title='碰撞';lead=2
      }else if(c.lane==='IN'&&old.lane==='TRACK'){
        title='进站';lead=3.2
      }else if(old.lane==='OUT'&&c.lane==='TRACK'){
        title='出站';lead=4.5
      }else if(c.overtake&&!old.overtake&&time-(lastAttack.get(i)??-99)>15){
        title='攻防';lead=1.7;lastAttack.set(i,time)
      }else if(frame.telemetry?.[i]?.kerb && !c.completed){
        const gate=apexes.find(g=>Math.abs(c.s-g.s)<10)
        if(!gate||shown.has(gate.turn))return
        shown.add(gate.turn)
        title='T'+gate.turn+' 压路肩';lead=4.5
      }else return
      const at=Math.max(0,time-lead)
      const clock=Math.floor(at/60)+':'+String(Math.floor(at%60)).padStart(2,'0')
      clips.push({at,seat:i,label:clock+'  '+title+' · '+names[i]})
    })
  }
  for(const e of replay.result?.stats?.pit_events||[]){
    const label=({APPROACH:'进站申请',CLEARED:'进站许可',DENIED:'拒绝进站',PENDING:'罚单',SERVING:'开始服罚',
      SERVED:'服罚完毕',HOLD:'出口等待',EXIT_LANE:'恢复实体',MERGING:'安全汇入'})[e.event]
    if(!label)continue
    const at=Math.max(0,e.turn*header.dt-1)
    clips.push({at,seat:e.seat,label:Math.floor(at/60)+':'+String(Math.floor(at%60)).padStart(2,'0')+'  '+label+(e.id?' #'+e.id:'')+' · '+names[e.seat]})
  }
  return clips.sort((a,b)=>a.at-b.at)
}

export function pitGuide(path,length,geometry){
  const {notice,ribbon}=geometry
  return path.map((point,i)=>{
    const [y,tone]=point
    const s=i*length/path.length
    const k=(s>length/2?s-length:s)-notice
    if(k<0||k>=ribbon.length-1)return point
    const j=Math.floor(k),[a,u,phase]=ribbon[j],[b,v]=ribbon[j+1]
    const weight=lerp(u,v,k-j)
    return [lerp(y,lerp(a,b,k-j),weight),...(weight>.02?[phase]:point.slice(1))]
  })
}

const guideTones=['#36ff9b','#ffda36','#ff4335'].map(c=>new T.Color(c))

function updateGuide(mesh,speed){
  if(!Number.isFinite(speed)||mesh.guideSpeed===speed)return
  mesh.guideSpeed=speed
  const color=mesh.geometry.attributes.color
  let changed=false
  // 每个箭头有十二个顶点，只更新变色的箭头。 Reuse the mesh and recolour changed chevrons.
  for(let i=0;i<mesh.guideLimits.length;i++){
    const limit=mesh.guideLimits[i]
    if(!limit)continue
    const phase=speed>limit+1?2:speed>=limit-3?1:0
    if(phase===mesh.guidePhases[i])continue
    mesh.guidePhases[i]=phase
    const tone=guideTones[phase]
    for(let j=i*12;j<i*12+12;j++)color.setXYZ(j,tone.r,tone.g,tone.b)
    changed=true
  }
  if(changed)color.needsUpdate=true
}

export function showGuide(circuit,pose,path,enabled,lane,phase,speed){
  const pit=lane?.geometry?.ribbon&&PIT_GUIDE_PHASES.has(phase)
  const key=pit?'pitArrows':'raceArrows'
  if(circuit.guide)circuit.guide.visible=false
  circuit.guide=circuit[key]
  if(!enabled||!path){
    if(circuit.guide)circuit.guide.visible=false
    return
  }
  if(circuit.guide){circuit.guide.visible=true;updateGuide(circuit.guide,speed);return}
  const track=circuit.t,ds=track.length/path.length
  if(pit)path=pitGuide(path,track.length,lane.geometry)
  const positions=[],colors=[]
  const limits=[],phases=[]
  // 箭头两翼分别贴合道路，避免急弯内侧穿出路面。 Sample both wings on the curved road surface.
  for(let i=0;i<path.length;i+=2){
    const vertex=(d,x,h)=>{
      const u=i+d/ds,j=Math.floor(u),n=path.length
      const offset=lerp(path[(j+n)%n][0],path[(j+1)%n][0],u-j)
      const {p,left,forward}=pose(track,u*ds,offset+x,pit)
      return p.addScaledVector(forward.cross(left).normalize(),h)
    }
    const a=vertex(.72,0,.09),d=vertex(.06,0,.09),tone=guideTones[path[i][1]]
    limits.push(path[i][2])
    phases.push(path[i][1])
    for(const x of [-.48,.48]){
      const b=vertex(.08,x,.09),c=vertex(-.58,x,.09)
      for(const p of [a,b,c,a,c,d]){
        positions.push(p.x,p.y,p.z)
        colors.push(tone.r,tone.g,tone.b)
      }
    }
  }
  const geometry=new T.BufferGeometry()
  geometry.setAttribute('position',new T.Float32BufferAttribute(positions,3))
  geometry.setAttribute('color',new T.Float32BufferAttribute(colors,3))
  const material=new T.MeshBasicMaterial({vertexColors:true,side:T.DoubleSide,toneMapped:false,
    transparent:true,opacity:.48,depthWrite:false,forceSinglePass:true})
  // 透视投影下 1/w 是视空间深度，淡出车尾下方的箭头。 Fade near chevrons using perspective depth.
  material.onBeforeCompile=shader=>{
    shader.fragmentShader=shader.fragmentShader.replace('#include <opaque_fragment>',
      'diffuseColor.a *= smoothstep(6.5, 12.0, 1.0 / gl_FragCoord.w);\n#include <opaque_fragment>')
  }
  circuit.guide=circuit[key]=new T.Mesh(geometry,material)
  circuit.guide.guideLimits=limits
  circuit.guide.guidePhases=phases
  updateGuide(circuit.guide,speed)
  circuit.root.add(circuit.guide)
}

export function releaseCircuit(circuit){
  circuit.stream?.dispose()
  for(const url of circuit.downloads)URL.revokeObjectURL(url)
  circuit.root.traverse(o=>{
    if(!o.isMesh)return
    o.geometry.dispose()
    o.material.map?.dispose()
    o.material.dispose()
  })
}
