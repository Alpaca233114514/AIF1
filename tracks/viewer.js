import {clock,initViewerHUD,mountStrategy,section,drawTrackMap,compoundColor,standings,startingGrid,sectors as colors,describeTrack,gridColors,mapDot,selectDot,drawMinimap,raceTime,penaltyLabel,pitStatus,resultLabel,liveResults} from 'hud'
import {cameras,chaseView,chaseViewInto,following,pose,poseInto,freeOffset,markDriver} from 'camera'
import {director,frameAt,filmView} from 'director'
import {shadowAtlas} from 'shadows'
import {rig,motion,place,pitGhost,prepareGhostCars,releaseCar,powerStatus,highlights,releaseCircuit,showTelemetry,showGuide,sportingFlags,defaultDriver} from 'motion'
import * as T from 'three'
import {loadFleet} from './fleet.js'
import {updateDetail,bindRearLights,updateRearLights} from './car-detail.js'
import {GLTFLoader} from 'loader'
import {OrbitControls} from 'orbit'
import {RoomEnvironment} from 'room'

const $=s=>document.querySelector(s)
const dom={
  driver:$('#driver'),rate:$('#rate'),guide:$('#guide'),distance:$('#distance'),
  checkpoint:$('#checkpoint'),time:$('time'),seek:$('#seek'),
  signal:$('#signal'),penalty:$('#penalty'),stints:$('#stints'),labels:$('#labels'),
  dash0:$('#dash0'),dash1:$('#dash1'),hud:$('#hud'),play:$('#play'),status:$('#status')
}
function write(el,value){
  const text=String(value)
  if(el.textContent!==text)el.textContent=text
}
let playbackRate=parseFloat(dom.rate.value)||1
dom.rate.onchange=()=>{playbackRate=parseFloat(dom.rate.value)||1}
const _lightCenter=new T.Vector3(),_poseOut={p:new T.Vector3(),left:new T.Vector3(),forward:new T.Vector3(),curve:0}
const _gateOut={p:new T.Vector3(),left:new T.Vector3(),forward:new T.Vector3(),curve:0}
const _stateOut={stroke:null},_views=[],_viewEyes=[new T.Vector3(),new T.Vector3()],_viewTargets=[new T.Vector3(),new T.Vector3()]
const _ranking=[],_ranks=[],_scores=[],_headNose=new T.Vector3()
let _hudReplay=null,_hudIdx=-1,_hudFocus=-1,_hudAtEnd=null,_hudClock='',_lastLabelsHidden=null
let _lastProgress='',_lastSeekVal=-1,_lastMissed=null
const _stintNodes=[]
const speedometer=initViewerHUD(),updateStrategy=mountStrategy($('#strategy'))
dom.speed=$('#speed')
dom.focusTag=$('#focusTag')
const V=T.Vector3,up=new V(0,1,0)
const web=new T.WebGLRenderer({antialias:true,alpha:true})
web.setPixelRatio(Math.min(2,devicePixelRatio))
$('#scene').append(web.domElement)
const scene=new T.Scene(),cam=new T.PerspectiveCamera(),ctrl=new OrbitControls(cam,web.domElement)
const camera=cameras(ctrl,cam,document.body.dataset.live==='1')
const env=new T.PMREMGenerator(web),room=new RoomEnvironment()
scene.environment=env.fromScene(room,.05).texture
env.dispose();room.dispose()
scene.environmentIntensity=.57
const sun=new T.DirectionalLight(0xfff5dc,2.1)
sun.position.set(180,380,260)
web.shadowMap.enabled=true
web.shadowMap.type=T.PCFShadowMap
sun.castShadow=true
sun.shadow.mapSize.set(2048,2048)
sun.shadow.bias=-.00018
sun.shadow.normalBias=.042
Object.assign(sun.shadow.camera,{near:.5,far:500,left:-105,right:105,top:105,bottom:-105})
sun.shadow.camera.updateProjectionMatrix()
const sunlight=sun.position.clone().normalize()
function lightView(s){
  if(mode==='map')return
  updateDetail(vehicles,cam)
  atlas.prepare(circuit,s,sunlight,split)
  const center=following(mode)?cam.getWorldDirection(_lightCenter).multiplyScalar(18).add(cam.position):ctrl.target
  sun.position.copy(center).addScaledVector(sunlight,240)
  sun.target.position.copy(center)
}
scene.add(sun,sun.target,new T.HemisphereLight(0xf6faff,0x9890a2,.64))
const atlas=shadowAtlas(web)
const loader=new GLTFLoader(),cache=new Map()
let showProfile
const ids=['shanghai','monaco','barcelona','miami']
const makeCar=await loadFleet(loader,unpack,atlas,window.liveryDriver,window.special,window.stockArt)
let circuit,track,replay,mode='map',playing=false,now=0,duration=0,request=0,last=0,dirty=true
const live=document.body.dataset.live==='1',pressed=new Set()
const pads=[],startHeld=[]
const orders=[0,0]
const corners=['FL','FR','RL','RR'].map(name=>{
  const cell=document.createElement('div')
  cell.innerHTML=name+'<strong></strong><span></span><i></i>'
  $('#wheels').append(cell)
  return cell
})
let padWarning='',lastHelp=''
let humans=0,pending=false,finished=false,split=false,nextTick=0
async function post(path,data){
  const r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
  if(!r.ok)throw Error('local referee '+r.status)
  return r.json()
}
function keys(i){
  const names=i===0?['KeyW','KeyS','KeyA','KeyD','ShiftLeft']:['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','ShiftRight']
  const [gas,brake,left,right,boost]=names.map(code=>pressed.has(code))
  const pad=pads[i]
  if(!pad)return {gas,brake,left,right,boost}
  const value=j=>pad.buttons[j]?.value||0
  const dead=(v,d)=>Math.min(1,Math.max(0,(v-d)/(1-d)))
  const x=pad.axes[0]||0
  const digital=left||right||value(14)>.5||value(15)>.5||Math.abs(x)<=.10
  return {gas:gas?1:dead(value(7),.04), brake:brake||dead(value(6),.04),
          left:digital?left||value(14)>.5:dead(-x,.10),right:digital?right||value(15)>.5:dead(x,.10),
          boost:boost||value(0)>.5}
}
function disconnect(index){
  const slot=pads.findIndex(p=>p?.index===index)
  if(slot<0)return
  pads[slot]=null;startHeld[slot]=false
  padWarning='P'+(slot+1)+' 手柄已断开，可用键盘继续'
  pressed.clear();setPlay(false)
}
function pollPads(){
  if(!humans||finished)return
  let found=[]
  try{found=Array.from(navigator.getGamepads?.()||[]).filter(p=>p&&p.connected)}catch{}
  const standard=found.filter(p=>p.mapping==='standard')
  // 保留座位分配，拔出 P1 时不移动 P2。 Preserve the other player's slot on disconnect.
  for(const p of pads)if(p&&!standard.some(q=>q.index===p.index))disconnect(p.index)
  for(const pad of standard){
    let slot=pads.findIndex(p=>p?.index===pad.index)
    if(slot===-1){
      slot=Array.from({length:humans},(_,i)=>i).find(i=>!pads[i])
      if(slot===undefined)continue
      padWarning=''
    }
    pads[slot]=pad
    const start=!!pad.buttons[9]?.pressed
    if(start&&!startHeld[slot]&&!document.hidden&&document.hasFocus()&&(playing||!pending))$('#play').click()
    startHeld[slot]=start
  }
  let help=split?'P1　WASD + 左 Shift　　P2　方向键 + 右 Shift':'W 加速　S 刹车　A / D 走线　左 Shift 增压　·　手柄按任意键连接'
  if(pads.some(Boolean)){
    const seats=pads.map((p,i)=>p?'P'+(i+1):'').filter(Boolean)
    help=seats.join(' / ')+' 手柄　左杆走线　RT 油门　LT 刹车　A / × 增压　Start 发车或暂停'
  }else if(found.length)help='手柄未识别为标准布局，请切至标准模式或使用键盘'
  if(padWarning)help=padWarning
  if(replay?.header.mode){
    help+=split?'　换胎 1–4 / 7–0':'　1 软　2 中　3 硬　4 取消'
    if(!replay.frames.at(-1).turn){
      const tyres=orders.slice(0,humans).map(n=>['中','软','中','硬','中'][n])
      help+='　起步胎 '+tyres.join(' / ')
    }
  }
  if(help!==lastHelp){$('#keys').textContent=help;lastHelp=help}
}
function connectionError(e){
  setPlay(false)
  $('#status').hidden=false
  $('#status').textContent='裁判连接中断，请检查本地比赛窗口并刷新网页。'
  console.error(e)
}
async function startLive(id){
  if(pending)return
  pending=true
  try{
    setPlay(false)
    const match=await post(id?'/start':'/session',id?{track:id}:{})
    humans=match.humans;finished=!!match.done
    padWarning='';lastHelp=''
    split=humans===2
    document.body.classList.add('live')
    document.body.classList.toggle('split',split)
    $('#keys').textContent=split?'P1　WASD + 左 Shift　　　 P2　方向键 + 右 Shift':'W 加速　S 刹车　A / D 走线　左 Shift 增压'
    if(!humans)$('#keys').textContent='AI 实时赛'
    mode=humans?'chase':'map'
    await choose(match.header.track,match)
    now=duration
    setPlay(false)
    if(finished)$('#keys').textContent=liveResults(replay,match.result.score)
    dirty=true
  }finally{pending=false}
}
async function tick(){
  pending=true
  try{
    const inputs=Array.from({length:humans},(_,i)=>({...keys(i),pit:orders[i]}))
    orders.fill(0)
    const msg=await post('/tick',{turn:replay.frames.at(-1).turn,inputs})
    if(replay.header.mode)recordStints(msg.frame)
    if(replay.header.mode==='gp'&&replay.frames.length>300)replay.frames.splice(0,100)
    replay.frames.push(msg.frame);duration=msg.frame.turn*replay.header.dt
    finished=msg.done
    if(finished){
      setPlay(false);now=duration
      $('#keys').textContent=liveResults(replay,msg.score)
    }
    dirty=true
  }catch(e){connectionError(e)}finally{pending=false}
}
const vehicles=[],dots=[]
const group=new T.Group()
scene.add(group)
const map=$('#map'),ctx=map.getContext('2d'),mini=document.createElement('canvas')
mini.width=map.width;mini.height=map.height
let toMap,carColors,grid
async function load(id){
  const [data,glb]=await Promise.all([unpack(id+'.json'),unpack(id)])
  const t=JSON.parse(new TextDecoder().decode(data))
  const model=(await loader.parseAsync(glb,'')).scene
  model.traverse(o=>{
    if(!o.isMesh)return
    o.receiveShadow=true
    o.castShadow=!['Asphalt','Ground','Urban','Dry','Verge','Gravel','Water','Lane','Rubber'].includes(o.material.name)
    atlas.receive(o.material)
  })
  const ribbon=new T.Group(),box=new T.Box3(),parts=[[],[],[]]
  const row=t.samples
  for(const [i,a] of row.entries()){
    const b=row[(i+1)%row.length],out=parts[section(t,a[0])]
    const edge=(r,h)=>[r[1]+h*r[6],r[2]+1.1,r[3]-h*r[4]]
    const w=t.id==='monaco'?6.2:9.3
    out.push(...edge(a,-w),...edge(b,-w),...edge(b,w),...edge(a,-w),...edge(b,w),...edge(a,w))
    box.expandByPoint(new V(a[1],a[2],a[3]))
  }
  parts.forEach((v,i)=>{
    const geo=new T.BufferGeometry()
    geo.setAttribute('position',new T.Float32BufferAttribute(v,3))
    const obj=new T.Mesh(geo,new T.MeshBasicMaterial({color:colors[i],side:T.DoubleSide,depthTest:false,depthWrite:false}))
    obj.renderOrder=2;ribbon.add(obj)
  })
  const root=new T.Group()
  root.add(model,ribbon)
  const downloads=[glb,data].map((v,i)=>URL.createObjectURL(new Blob([v],{type:i?'application/json':'model/gltf-binary'})))
  return {root,model,ribbon,t,box,downloads}
}
function updateMap(){
  toMap=drawTrackMap(mini,track,circuit.box)
}
function setPlay(on){
  if(on)padWarning=''
  playing=on;last=performance.now()
  $('#play').textContent=on?'Ⅱ 暂停':live?(finished?'已结束':now?'▶ 继续':'▶ 发车'):'▶ 播放'
}
let loopStarted=false
async function choose(id,custom){
  const ticket=++request
  studio.loading()
  setPlay(false)
  $('#status').hidden=false
  $('#status').textContent='正在装载赛道…'
  const loading=cache.get(id)??load(id)
  cache.delete(id);cache.set(id,loading)
  const next=await loading
  if(ticket!==request)return
  if(circuit)scene.remove(circuit.root)
  circuit=next;track=next.t;scene.add(circuit.root)
  atlas.reset(circuit)
  while(cache.size>2){
    const [key,old]=cache.entries().next().value
    cache.delete(key)
    old.then(releaseCircuit,()=>{})
  }
  replay=custom||replays[id]
  orders.fill(0)
  document.body.classList.toggle('gp',!!replay.header.mode)
  if(replay.header.mode){
    replay.stints=replay.names.map(()=>[])
    replay.frames.forEach(f=>recordStints(f))
  }
  circuit.model.getObjectByName('Checkpoint').visible=!!replay.header.checkpoints
  now=0;duration=replay.frames.at(-1).turn*replay.header.dt;$('#seek').max=duration
  $('#duration').textContent='/ '+clock(duration)
  const which=ids.indexOf(id)
  showProfile=describeTrack(track,which+1,ids.length)
  document.querySelector('nav [data-track="'+id+'"]').scrollIntoView({inline:'nearest',block:'nearest'})
  document.querySelectorAll('[data-track]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.track===id))
  for(const [i,key] of ['#save','#json'].entries()){
    $(key).href=next.downloads[i];$(key).download=id+(i?'.json':'.glb')
  }
  for(const car of vehicles)releaseCar(car)
  for(const dot of dots){dot.material.map.dispose();dot.material.dispose()}
  group.clear();vehicles.length=0;dots.length=0
  $('#driver').replaceChildren()
  carColors=gridColors(replay.names)
  grid=startingGrid(replay.frames[0].cars)
  replay.names.forEach((name,i)=>{
    $('#driver').add(new Option(name,i))
    const car=makeCar(name,i)
    if(replay.header.mode){
      car.stripes=new T.MeshBasicMaterial()
      for(const pos of ['LF','RF','LR','RR']){
        const wheel=car.getObjectByName('WHEEL_'+pos)
        for(const mesh of wheel?.children||[])if(mesh.isMesh&&(!mesh.material.name||mesh.material.name.endsWith('sidewall stripe')))mesh.material=car.stripes
      }
    }
    rig(car,['grip-5','grip-6','grip-7','grip-8','grip-9','grip-10','grip-11','grip-12','grip-13','grip-14','grip-15','grip-16','grip-17','grip-18','grip-19'].includes(replay.header.physics)?replay.header.designs?.[i]:null)
    bindRearLights(car)
    vehicles.push(car)
    const dot=mapDot(carColors[i])
    dots.push(dot)
    group.add(dot,car)
  })
  $('#driver').selectedIndex=defaultDriver(replay)
  const clips=live?[]:highlights(replay),jump=$('#clips')
  jump.hidden=!clips.length
  jump.replaceChildren(new Option('精彩片段',''),...clips.map((clip,j)=>new Option(clip.label,j)))
  jump.onchange=()=>{
    if(!jump.value)return
    const clip=clips[+jump.value]
    $('#driver').selectedIndex=clip.seat
    $('#rate').value='1×';playbackRate=1
    now=clip.at
    jump.value=''
    view('chase');setPlay(true)
  }
  $('#labels').replaceChildren()
  for(const [i,label] of ['起点','S2','S3'].entries()){
    const el=document.createElement('span')
    el.textContent=label;el.style.setProperty('--c',i?colors[i]:'#15203b')
    $('#labels').append(el)
  }
  _lastLabelsHidden=null;_hudReplay=null;_stintNodes.length=0;dom.stints.replaceChildren()
  _lastProgress='';_lastSeekVal=-1;_lastMissed=null;_hudClock=''
  updateMap();view(mode)
  $('#status').hidden=true
  document.body.dataset.track=id
  studio.ready()
  // 首站请求可能已被切站取代。 Only the first completed selection starts the render loop.
  if(!loopStarted){
    loopStarted=true
    requestAnimationFrame(loop)
  }
}
function view(key){
  if(!track)return
  mode=key
  const W=innerWidth,H=innerHeight,chase=following(mode),top=mode==='map'
  document.body.classList.toggle('chase',chase)
  document.querySelectorAll('button[data-mode]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.mode===key))
  camera.select(mode)
  web.setSize(W,H);cam.aspect=W/H/(split?2:1);cam.clearViewOffset()
  cam.near=chase?.12:.45;cam.far=12000;cam.fov=chase?(split?71:W<H?68:56):mode==='free'?52:32
  cam.updateProjectionMatrix()
  scene.background=chase||mode==='free'?new T.Color(0xc6dff6):null
  scene.fog=chase?new T.Fog(0xc6dff6,210,1350):null
  circuit.ribbon.visible=top
  circuit.model.visible=!top
  const center=circuit.box.getCenter(new V()),size=circuit.box.getSize(new V())
  if(mode==='free'){
    const focus=$('#driver').selectedIndex,car=vehicles[focus]
    const start=pose(track,replay.frames[0].cars[focus].s)
    ctrl.target.copy(now?car.position:start.p)
    const forward=now?car.getWorldDirection(new V()):start.forward
    cam.position.copy(ctrl.target).add(freeOffset(forward))
    ctrl.update()
  }else if(!chase){
    const wide=W>950&&H>600,small=!wide&&H>550
    const gpMap=top&&!!replay.header.mode
    const freeW=wide?W*(gpMap?.495:.61):W*.88
    const freeH=H-(wide?220:small?(gpMap?510:410):148)
    const span=Math.max(size.x/freeW,(top?size.z:size.z*.71)/Math.max(freeH,H*.32))
    const range=span*H/(2*Math.tan(cam.fov*Math.PI/360))*(top?1.04:1.2)
    if(top)cam.setViewOffset(W,H,wide?-W*(gpMap?.027:.128):0,small?(gpMap?16:-65):0,W,H)
    ctrl.maxDistance=range*2.5
    if(top){
      ctrl.target.copy(center)
      cam.position.copy(center).addScaledVector(new V(0,1,.06).normalize(),range)
    }else{
      const start=pose(track,-14)
      ctrl.target.copy(start.p)
      const zoom=small?1.55:1
      cam.position.copy(start.p).addScaledVector(start.forward,-71*zoom).addScaledVector(start.left,44*zoom).addScaledVector(up,57*zoom)
    }
    ctrl.update()
  }
  if(!top&&vehicles.length){
    const variant=scene.fog?.type??'clear'
    if(vehicles[0].ghostVariant!==variant){
      prepareGhostCars(web,scene,cam,vehicles)
      for(const car of vehicles)car.ghostVariant=variant
    }
  }
  document.body.dataset.mode=key;dirty=true
}
const reasons={missed_gate:'漏门',rear_end:'追尾',obstruction:'停车阻塞',squeeze:'持续挤压',recovery_timeout:'挪车超时',tyre_rule:'未使用两种配方'}
function recordStints(frame){
  if(!frame.turn)return
  frame.cars.forEach((c,i)=>{
    const last=replay.stints[i].at(-1)
    if(!last||last.stops!==c.stops)replay.stints[i].push({turn:frame.turn,compound:c.compound,stops:c.stops})
  })
}
function showStrategy(c,focus,turn){
  const t=c.tyres,shade=compoundColor[c.compound]
  corners.forEach((cell,i)=>{
    const pct=Math.round(100*t.life[i])+'%'
    cell.children[0].textContent=pct
    cell.children[1].textContent=Math.round(t.temperature[i])+'°'
    cell.style.setProperty('--life',pct)
    cell.style.setProperty('--color',t.life[i]<.2?'#ff5959':shade)
  })
  const list=replay.stints[focus]
  let n=0
  for(let i=0;i<list.length;i++){
    const s=list[i]
    if(s.turn>turn)break
    let el=_stintNodes[n]
    if(!el){el=document.createElement('span');_stintNodes.push(el);dom.stints.append(el)}
    const nextTurn=i+1<list.length&&list[i+1].turn<=turn?list[i+1].turn:turn+1
    write(el,s.compound[0])
    el.style.flex=nextTurn-s.turn
    el.style.setProperty('--compound',compoundColor[s.compound])
    el.hidden=false
    n++
  }
  for(let i=n;i<_stintNodes.length;i++)_stintNodes[i].hidden=true

}
function flags(idx,focus){
  const {cars,control}=replay.frames[idx],prior=replay.frames[Math.max(0,idx-20)]
  const signal=$('#signal'),penalty=$('#penalty')
  signal.hidden=penalty.hidden=true
  if(!control)return
  const name=i=>replay.names[i]?.slice(0,12)
  if(control.ending_ticks!==undefined)return sportingFlags(replay.frames[idx],prior,focus,name,signal,penalty,
    replay.frames.slice(Math.max(0,idx-19),idx+1),replay.header.pit_lane)
  if(control.vsc){
    const list=control.incidents
    const r=list.find(r=>r.seat===focus)||list[0]
    const who=r?name(r.seat)+(list.length>1?' 等'+list.length+'车':'')+' 挪车 '+(r.ticks*replay.header.dt).toFixed(1)+' s':'保持车序'
    signal.textContent='黄旗 VSC　'+Math.round(control.speed_limit*3.6)+' km/h　禁止超车　'+who
    signal.className='yellow'
    signal.hidden=false
  }else if(prior.control?.vsc){
    signal.textContent='绿旗　恢复比赛'
    signal.className=''
    signal.hidden=false
  }
  const alerts=cars.map((c,i)=>i).filter(i=>{
    const c=cars[i],p=prior.cars[i]
    return c.flag==='BLACK'?p.flag!=='BLACK'||i===focus||i<humans:c.strikes>p.strikes
  })
  if(alerts.length){
    penalty.textContent=alerts.slice(0,2).map(i=>{
      const c=cars[i]
      return name(i)+'　'+(c.flag==='BLACK'?'黑旗退赛':'黑白旗 '+c.strikes+'/3')+' · '+reasons[c.reason]+penaltyLabel(c)
    }).join('　')
    penalty.className=alerts.some(i=>cars[i].flag==='BLACK')?'penalty black':'penalty'
    penalty.hidden=false
  }
}
const guideButton=$('#guide')
guideButton.onclick=()=>{
  const on=guideButton.getAttribute('aria-pressed')!=='true'
  guideButton.setAttribute('aria-pressed',String(on))
  dirty=true
}
function render(take){
  const {idx,a,b,seconds,fraction}=frameAt(replay,now)
  const raining=replay.frames[idx].surface?.raining??(replay.header.surface?.weather==='lasting')
  updateRearLights(vehicles,now,raining,track.id==='abudhabi')
  const focus=take?.seat??dom.driver.selectedIndex
  const bodyClean=document.body.classList.contains('clean')
  const isFollowing=following(mode)
  showGuide(circuit,pose,replays[track.id].guide,!take&&!bodyClean&&isFollowing &&
    dom.guide.getAttribute('aria-pressed')==='true' && (a[focus].pit?.phase||!a[focus].lane||a[focus].lane==='TRACK'),
    replay.header.pit_lane,a[focus].pit?.phase,
    a[focus].v+fraction*(b[focus].v-a[focus].v))
  const checkpoints=replay.header.checkpoints
  const atEnd=live?finished:idx===replay.frames.length-1
  const gp=!!replay.header.mode
  const nowClock=clock(now)
  const sampleDirty=_hudReplay!==replay||_hudIdx!==idx||_hudFocus!==focus||_hudAtEnd!==atEnd
  if(sampleDirty){
    _hudReplay=replay;_hudIdx=idx;_hudFocus=focus;_hudAtEnd=atEnd
    flags(idx,focus)
    const progress=c=>c.flag==='BLACK'?-Infinity:gp?(atEnd?(c.classified?(c.completed+1)*10000-raceTime(c):0):c.ghost&&c.finish?c.completed*track.length-raceTime(c)*.00001:c.s-(c.finish||0)*.00001):c.finish?track.length+301-raceTime(c):atEnd&&checkpoints?(checkpoints[c.passed-1]?.s??0):c.s
    _ranking.length=a.length;_scores.length=a.length;_ranks.length=a.length
    for(let i=0;i<a.length;i++){_ranking[i]=i;_scores[i]=progress(a[i])}
    _ranking.sort((i,j)=>_scores[j]-_scores[i])
    let r=1
    for(let j=0;j<_ranking.length;j++){
      if(j>0&&_scores[_ranking[j]]!==_scores[_ranking[j-1]])r=j+1
      _ranks[_ranking[j]]=r
    }
    standings({cars:a,names:replay.names,carColors,ranking:_ranking,rank:i=>_ranks[i],focus,progress,gp,atEnd,compoundColor})
    if(gp)showStrategy(a[focus],focus,replay.frames[idx].turn)
  }
  if(sampleDirty||(gp&&_hudClock!==nowClock)){
    updateStrategy(a[focus],grid[focus],replay.header.laps,now,replay.header.pit_lane?.limit,gp,atEnd,replay.frames[idx].control?.vsc)
  }
  _views.length=0
  let nextGate
  const isMap=mode==='map',isOrbit=mode==='orbit'
  const dist=isMap?ctrl.getDistance():1
  for(let i=0;i<vehicles.length;i++){
    const car=vehicles[i],ai=a[i],bi=b[i],chosen=i===focus
    if(car.stripes)car.stripes.color.set(compoundColor[ai.compound])
    pitGhost(car,replay.header.physics,ai.lane,!!ai.ghost)
    const state=motion(ai,bi,seconds,fraction,_stateOut)
    const {s,left}=state
    const point=poseInto(_poseOut,track,s,left,ai.lane==='OUT'),p=point.p
    if(!isMap||chosen)place(car,point,state)
    const showCar=!isMap&&(ai.ghost||(!['BLACK','RETIRED'].includes(ai.flag)&&(chosen||split&&i<2||!ai.finish)))
    car.visible=showCar
    const dot=dots[i]
    const showDot=isMap&&(ai.ghost||(!['BLACK','RETIRED'].includes(ai.flag)&&(chosen||!ai.finish)))
    dot.visible=showDot
    dot.position.set(p.x,p.y+3,p.z)
    dot.material.opacity=car.ghost?.active?.45:1
    if(chosen&&!take){
      camera.follow(p,point.forward,state.speed,now)
      if(isMap)showProfile(ai.finish?track.length:s-(ai.completed||0)*track.length,p.y)
    }
    if(isMap)selectDot(dot,chosen,dist,car,cam)
    else if(chosen){
      _headNose.set(0,0,1).applyQuaternion(car.quaternion)
      dot.userData.heading=Math.atan2(_headNose.z,_headNose.x)
      if(!dot.userData.selected)selectDot(dot,true,1,car,cam)
    }
    if(take&&chosen){
      _views.push(filmView(take,now,pose,track,point,state,cam,a,b,seconds,fraction))
    }else if(isFollowing&&(split?i<2:chosen)){
      const slot=_views.length
      const vs=chaseViewInto(_viewEyes[slot],_viewTargets[slot],pose,track,point,s,isOrbit?camera.offset:null)
      _views.push([_viewEyes[slot],_viewTargets[slot],vs])
    }
    if(!chosen&&!(split&&i<2)&&i>=humans)continue
    const v=ai.v+(bi.v-ai.v)*fraction
    const power=powerStatus(ai)
    const energy=power?power.percent+'%  '+power.text:Math.round(ai.boost??0)/10+' s 增压'
    const speed=Math.round(v*3.6)
    const local=s-(ai.completed||0)*track.length
    const info=atEnd&&(live||replay.result)?resultLabel(ai,gp):ai.flag==='BLACK'?'DSQ · 黑旗退赛':ai.flag==='RETIRED'?'DNF · 已退赛':ai.finish?raceTime(ai).toFixed(3)+' s'+penaltyLabel(ai):gp&&ai.lane==='SERVICE'?pitStatus(ai):(gp?'L'+ai.lap+' '+ai.compound[0]+' '+(pitStatus(ai)||ai.lane)+'　':'')+'S'+(section(track,local)+1)+'　'+Math.round(local)+' m'+(power&&!split?'':'　'+energy)
    const gate=checkpoints?.[ai.passed]
    const missed=ai.misses>replay.frames[Math.max(0,idx-10)].cars[i].misses
    const label=gate?'T'+gate.turn+' '+({entry:'入弯',apex:'弯心',exit:'出弯'})[gate.phase]+'　'+Math.max(0,Math.ceil(gate.s-local))+' m':'全部通过'
    const cp=checkpoints?(missed&&gate?'漏门，向内回正再过门':label)+'　'+ai.passed+'/'+checkpoints.length:''
    if(i<humans){
      const ds=track.length/track.samples.length
      let advisory=96
      for(let d=0;d<250;d+=ds){
        const at=Math.floor((s+d+track.length)%track.length/ds)
        const curve=Math.abs(track.samples[at][8])
        const limit2=power?19.6/Math.max(curve-.0036,.0001):29/Math.max(curve,.001)
        advisory=Math.min(advisory,Math.sqrt(limit2+46*Math.max(0,d-18)))
      }
      const braking=v>advisory+.3&&!ai.finish
      const el=split?(i===0?dom.dash0:dom.dash1):dom.hud
      el.style.borderColor=braking?'#ff674f':'var(--accent)'
      el.dataset.brake=braking?'1':'0'
    }
    if(split&&i<2){
      const request=gp&&ai.lane==='TRACK'&&!atEnd?ai.pit?.request:0
      const strategy=request?'　预约 '+['','软','中','硬'][request]+'胎':''
      write(i===0?dom.dash0:dom.dash1,'P'+(i+1)+'　'+speed+' km/h　#'+_ranks[i]+'\n'+info+strategy+'\n'+cp)
    }
    if(chosen){
      speedometer(speed,power,ai,bi,fraction)
      showTelemetry(replay.frames[idx],i)
      write(dom.distance,info)
      write(dom.checkpoint,cp)
      if(_lastMissed!==missed){_lastMissed=missed;dom.checkpoint.classList.toggle('missed',missed)}
      if(gate)nextGate=poseInto(_gateOut,track,gate.s).p
    }
  }
  if((_views.length||mode==='free')&&!bodyClean)drawMinimap(ctx,mini,toMap,vehicles,dots,focus,nextGate)
  if(_views.length){
    const width=web.domElement.width/web.getPixelRatio()/_views.length,height=web.domElement.height/web.getPixelRatio()
    web.setScissorTest(split)
    for(let i=0;i<_views.length;i++){
      const [eye,target,s]=_views[i]
      cam.position.copy(eye);cam.lookAt(target)
      web.setViewport(width*i,0,width,height)
      web.setScissor(width*i,0,width,height)
      lightView(s);atlas.draw(scene,cam,sun,vehicles)
    }
    web.setScissorTest(false);web.setViewport(0,0,width*_views.length,height)
  }else {lightView();web.render(scene,cam)}
  if(mode==='free'&&!take)markDriver(dom.focusTag,cam,vehicles[focus],camera.locked,carColors[focus],replay.names[focus],dom.speed.textContent,innerWidth,innerHeight)
  const labels=dom.labels.children
  if(isMap){
    _lastLabelsHidden=false
    const gates=[0,track.sectors[0],track.sectors[0]+track.sectors[1]]
    for(let i=0;i<labels.length;i++){
      const el=labels[i],p=poseInto(_gateOut,track,gates[i]).p.project(cam)
      el.hidden=p.z>1||Math.abs(p.x)>1||Math.abs(p.y)>1
      el.style.left=(p.x+1)*innerWidth/2+'px'
      el.style.top=(1-p.y)*innerHeight/2-33+'px'
    }
  }else if(_lastLabelsHidden!==true){
    _lastLabelsHidden=true
    for(let i=0;i<labels.length;i++)labels[i].hidden=true
  }
  if(_hudClock!==nowClock){_hudClock=nowClock;write(dom.time,nowClock)}
  const prog=(duration?now/duration*100:0).toFixed(2)+'%'
  if(_lastProgress!==prog){_lastProgress=prog;dom.seek.style.setProperty('--progress',prog)}
  if(_lastSeekVal!==now){_lastSeekVal=now;dom.seek.value=now}
}
const studio=director({live,web,cam,ctrl,pose,view,setPlay,
  state:()=>({replay,track,mode,now,duration,pending}),
  draw:(time,take)=>{now=time;render(take)},
  seek:time=>{now=time;dirty=true}
})
function loop(t){
  if(studio.busy)return requestAnimationFrame(loop)
  camera.move(t)
  if(live)pollPads()
  if(playing&&live){
    if(!pending&&t>=nextTick){
      const step=replay.header.dt*1000
      nextTick=Math.max(nextTick+step,t+.75*step)
      tick()
    }
    now=Math.min(duration,now+Math.max(0,t-last)*.001)
    last=t;dirty=true
  }else if(playing){
    now=Math.min(duration,now+Math.max(0,t-last)*.001*playbackRate)
    last=t
    if(now>=duration)setPlay(false)
    dirty=true
  }
  if(dirty){render();dirty=false}
  requestAnimationFrame(loop)
}
ctrl.addEventListener('change',()=>dirty=true)
$('#seek').oninput=e=>{setPlay(false);now=Math.abs(+e.target.value-duration)<1e-7?duration:+e.target.value;dirty=true}
$('#driver').onchange=()=>{
  if(mode==='free')camera.refocus()
  else if(mode==='orbit')dirty=true
  else view('chase')
}
$('#play').onclick=()=>{if(live&&finished)return;if(!live&&now>=duration)now=0;setPlay(!playing)}
document.querySelectorAll('button[data-track]').forEach(b=>b.onclick=()=>live?restart(b.dataset.track):choose(b.dataset.track))
document.querySelectorAll('button[data-mode]').forEach(b=>b.onclick=()=>view(b.dataset.mode))
web.domElement.ondblclick=()=>view(mode)
window.onresize=()=>{
  if(studio.busy)return
  if(mode!=='free'&&mode!=='orbit')return view(mode)
  web.setSize(innerWidth,innerHeight)
  cam.aspect=innerWidth/innerHeight
  if(mode==='orbit')cam.fov=innerWidth<innerHeight?68:56
  cam.updateProjectionMatrix()
  dirty=true
}
$('label').onkeydown=e=>{if(e.key==='Enter')$('#load').click()}
$('#load').onchange=async e=>{
  const file=e.target.files[0]
  if(!file)return
  try{
    const stream=/\.gz$/i.test(file.name)?file.stream().pipeThrough(new DecompressionStream('gzip')):file.stream()
    const r=await new Response(stream).json()
    if(r.stride===0){alert('这是天梯动作记录。请先用 verify.py --expand 导出观赛回放。');return}
    if(r.header.format!=='AIF1/1'||!ids.includes(r.header.track)||r.header.dt!==.1||
      !Array.isArray(r.names)||!r.names.length||r.names.length>22||!r.names.every(n=>typeof n==='string')||
      !Array.isArray(r.frames)||!r.frames.length||!r.frames.every((f,i)=>Number.isSafeInteger(f.turn)&&(i?f.turn>r.frames[i-1].turn:f.turn===0)&&Array.isArray(f.cars)&&f.cars.length===r.names.length&&
      f.cars.every(c=>[c.s,c.left,c.v].every(Number.isFinite))))throw Error('format')
    await choose(r.header.track,r)
  }catch{alert('无法读取该文件。请选择 AIF1 裁判生成的 JSON 或 JSON.GZ 回放。')}
  e.target.value=''
}
async function restart(id){
  if(!track)return
  setPlay(false)
  while(pending)await new Promise(r=>setTimeout(r,20))
  await startLive(id).catch(connectionError)
}
if(live){
  window.addEventListener('gamepaddisconnected',e=>disconnect(e.gamepad.index))
  $('#restart').onclick=()=>restart(track.id)
  window.addEventListener('keydown',e=>{
    if(humans&&!finished&&replay?.header.mode&&!e.repeat){
      const n=['Digit1','Digit2','Digit3','Digit4','Digit7','Digit8','Digit9','Digit0'].indexOf(e.code)
      if(n>=0&&n<humans*4)orders[Math.floor(n/4)]=n%4+1
    }
    if(e.code==='Space'){e.preventDefault();if(!e.repeat)$('#play').click();return}
    if(humans&&/^(Key[WASD]|Arrow(Up|Down|Left|Right)|Shift(Left|Right))$/.test(e.code)){
      e.preventDefault()
      pressed.add(e.code)
    }
  })
  window.addEventListener('keyup',e=>pressed.delete(e.code))
  window.addEventListener('blur',()=>{pressed.clear();setPlay(false)})
  await startLive()
}else{
  const params=new URLSearchParams(location.search)
  const featured=window.liveryDriver||Object.keys(window.special).length
  const initial=params.get('view')??(featured?'orbit':null)
  if([...document.querySelectorAll('button[data-mode]')].some(b=>b.dataset.mode===initial))mode=initial
  await choose(ids.includes(params.get('track'))?params.get('track'):'shanghai')
}
