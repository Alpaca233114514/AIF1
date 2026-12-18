import {clock,speedometer,standings,gridColors,mapDot,selectDot,drawMinimap,raceTime,penaltyLabel,resultLabel,liveResults} from 'hud'
import {cameras,chaseViewInto,following,pose,poseInto} from 'camera'
import {director,frameAt,filmView} from 'director'
import {shadowAtlas} from 'shadows'
import {rig,motion,place,pitGhost,releaseCar,powerStatus,highlights,releaseCircuit,showTelemetry,showGuide,sportingFlags,defaultDriver} from 'motion'
import * as T from 'three'
import {GLTFLoader} from 'loader'
import {OrbitControls} from 'orbit'
import {RoomEnvironment} from 'room'
import {detail,skyDome} from 'detail'
import {fuhdLighting,playbackBudget} from './fuhd.js'
import {previewDistances} from './stream.js'
import {seatDriver,bindDriver} from 'driver'

const $=s=>document.querySelector(s)
const V=T.Vector3,up=new V(0,1,0)
const quality=document.body.dataset.quality
const smooth=quality==='fuhd'&&new URLSearchParams(location.search).get('native')!=='1'
const budget=smooth?playbackBudget(document.body.dataset.live==='1'?60:30):null
const web=new T.WebGLRenderer({antialias:true,alpha:true})
function fitPixels(){
  const ratio=budget?budget.ratio(innerWidth,innerHeight,devicePixelRatio):Math.min(2,devicePixelRatio)
  if(web.getPixelRatio()!==ratio)web.setPixelRatio(ratio)
}
fitPixels()
if(quality==='fuhd')web.domElement.dataset.profile=smooth?'smooth':'native'
$('#scene').append(web.domElement)
const scene=new T.Scene(),cam=new T.PerspectiveCamera(),ctrl=new OrbitControls(cam,web.domElement)
const camera=cameras(ctrl,cam,document.body.dataset.live==='1')
if(quality!=='fuhd'){
  const env=new T.PMREMGenerator(web),room=new RoomEnvironment()
  scene.environment=env.fromScene(room,.05).texture
  env.dispose();room.dispose()
}
scene.environmentIntensity=.36
web.shadowMap.enabled=true
web.shadowMap.type=T.PCFShadowMap
web.toneMapping=T.ACESFilmicToneMapping
web.toneMappingExposure=1.05
const sun=new T.DirectionalLight(0xffefd2,2.65)
sun.castShadow=true
sun.shadow.mapSize.set(2048,2048)
Object.assign(sun.shadow.camera,{near:.5,far:500})
sun.shadow.bias=-.00018
sun.shadow.normalBias=.042
sun.shadow.radius=2
scene.add(sun,sun.target,new T.HemisphereLight(0xebf3ff,0x999586,1.02))
const sky=skyDome(T)
scene.add(sky)
const uhd=['uhd','fuhd'].includes(quality)?detail(T,web,scene,sun,sky):null
const film=quality==='fuhd'?fuhdLighting(web,scene,sun,sky,smooth):null
function drawScene(frame){
  if(film&&mode!=='map')film.draw(scene,cam,frame)
  else web.render(scene,cam)
}
const _lightCenter=new V()
const _poseOut={p:new V(),left:new V(),forward:new V(),curve:0}
const _gateOut={p:new V(),left:new V(),forward:new V(),curve:0}
const _labelOut={p:new V(),left:new V(),forward:new V(),curve:0}
const _chaseEye0=new V(),_chaseTgt0=new V(),_chaseEye1=new V(),_chaseTgt1=new V()
const _chaseEyes=[_chaseEye0,_chaseEye1],_chaseTgts=[_chaseTgt0,_chaseTgt1]
function lightView(s,ahead=[]){
  if(mode==='map')return
  const chase=following(mode)
  const close=film&&mode==='chase'&&!studio.busy?film.chaseShadows(atlas):null
  if(film&&!close)atlas.range.set(23,32)
  const center=chase?cam.getWorldDirection(_lightCenter).multiplyScalar(close?.lead??(film?7:18)).add(cam.position):_lightCenter.copy(ctrl.target)
  const span=close?.span??(chase?(uhd?40:105):Math.max(uhd?38:47,Math.min(135,ctrl.getDistance()*.83)))
  const light=sky.material.uniforms.light.value
  atlas.prepare(circuit,s,light,split,film&&!live?ahead:undefined)
  if(uhd&&!film)uhd.visibility(circuit.model,cam,chase)
  if(uhd)uhd.align(center,span)
  sun.position.copy(center).addScaledVector(light,240)
  sun.target.position.copy(center)
  Object.assign(sun.shadow.camera,{left:-span,right:span,top:span,bottom:-span})
  sun.shadow.camera.updateProjectionMatrix()
  sky.position.copy(cam.position)
  circuit.stream?.view(cam,sun,s,ahead)
}
const atlas=shadowAtlas(web,film?{nearEnd:23,farStart:32,filter:uhd.shadow.filter}:uhd?.shadow)
const loader=new GLTFLoader(),cache=new Map()
const colors=['#ff674f','#53c7ff','#ffd254']
const ids=[...document.querySelectorAll('nav button')].map(b=>b.dataset.track)
const skin=['04-gemini','06-gpt','03-claude']
const fleet=await Promise.all(skin.map(async name=>{
  const car=(await loader.parseAsync(await unpack(name),'')).scene
  if(film)seatDriver(car)
  car.traverse(o=>{if(o.isMesh){o.castShadow=o.receiveShadow=true;atlas.receive(o.material)}if(o.material?.map)o.material.map.anisotropy=4})
  if(uhd){uhd.car(car);film?.paint(car,atlas);return car}
  const contact=new T.Mesh(new T.CircleGeometry(1,32),new T.MeshBasicMaterial({color:0,transparent:true,opacity:.38,depthWrite:false}))
  contact.name='GroundShadow'
  contact.scale.set(1.04,2.63,1);contact.rotation.x=-Math.PI/2;contact.position.y=.012
  car.add(contact)
  return car
}))
let circuit,track,replay,mode='model',playing=false,now=0,duration=0,request=0,last=0,dirty=true
const live=document.body.dataset.live==='1',pressed=new Set()
const pads=[],startHeld=[]
const orders=[0,0],compoundColor={SOFT:'#ff5959',MEDIUM:'#ffd44d',HARD:'#f0f5ff'}
const tyreName={SOFT:'软胎',MEDIUM:'中性胎',HARD:'硬胎'}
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
let toMap,carColors
function section(t,s){
  return s<t.sectors[0]?0:s<t.sectors[0]+t.sectors[1]?1:2
}
async function load(id){
  const [data,glb,demo]=await Promise.all([unpack(id+'.json'),unpack(id),
    unpack('race-'+id).then(bytes=>JSON.parse(new TextDecoder().decode(bytes)))])
  const t=JSON.parse(new TextDecoder().decode(data))
  const model=(await loader.parseAsync(glb,'')).scene
  if(uhd)uhd.scenery(model)
  model.traverse(o=>{
    if(!o.isMesh)return
    const mat=o.material
    if(!mat.transparent)atlas.receive(mat)
    if(mat.map)mat.map.anisotropy=Math.min(uhd?uhd.samples(mat):8,web.capabilities.getMaxAnisotropy())
    if(mat.transparent){mat.depthWrite=false;mat.forceSinglePass=true}
    o.receiveShadow=!mat.transparent
    o.castShadow=!mat.transparent&&!['Asphalt','Pit','Ground','Urban','Dry','Verge','Gravel','Water','Lane','Audience'].includes(mat.name)
  })
  const stream=film?.scenery(model,atlas,t)
  const ribbon=new T.Group(),box=new T.Box3(),parts=[[],[],[]]
  const row=t.samples
  for(const [i,a] of row.entries()){
    const b=row[(i+1)%row.length],out=parts[section(t,a[0])]
    const edge=(r,h)=>[r[1]+h*r[6],r[2]+1.1,r[3]-h*r[4]]
    const w=t.id==='monaco'?5.7:8.1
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
  return {root,model,ribbon,t,box,downloads,demo,stream}
}
function updateMap(){
  const c=mini.getContext('2d'),center=circuit.box.getCenter(new V()),size=circuit.box.getSize(new V())
  const scale=Math.min(385/size.x,247/size.z)
  toMap=v=>[220+(v.x-center.x)*scale,150+(v.z-center.z)*scale]
  c.clearRect(0,0,440,300)
  c.lineWidth=7;c.lineJoin='round';c.lineCap='round'
  for(let i=0;i<3;i++){
    c.beginPath()
    for(const r of track.samples)if(section(track,r[0])===i)c.lineTo(...toMap(new V(r[1],r[2],r[3])))
    c.strokeStyle='#fff';c.stroke()
  }
}
function setPlay(on){
  budget?.reset()
  film?.reset?.()
  if(on)padWarning=''
  playing=on;last=performance.now()
  $('#play').textContent=on?'Ⅱ 暂停':live?(finished?'已结束':now?'▶ 继续':'▶ 发车'):'▶ 播放'
}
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
    replays[key]=null
    old.then(releaseCircuit,()=>{})
  }
  replays[id]=next.demo
  replay=custom||replays[id]
  orders.fill(0)
  document.body.classList.toggle('gp',!!replay.header.mode)
  $('#strategy').hidden=!replay.header.mode
  if(replay.header.mode){
    replay.stints=replay.names.map(()=>[])
    replay.frames.forEach(f=>recordStints(f))
  }
  circuit.model.getObjectByName('Checkpoint').visible=!!replay.header.checkpoints
  now=0;duration=replay.frames.at(-1).turn*replay.header.dt;$('#seek').max=duration
  $('#duration').textContent='/ '+clock(duration)
  const which=ids.indexOf(id)
  $('#round').textContent=(film?'AIF1 FUHD':uhd?'AIF1 UHD':'AIF1')+'   /   ROUND  0'+(which+1)
  $('h1').textContent=track.cn
  $('p').textContent=track.name
  document.querySelector('nav [data-track="'+id+'"]').scrollIntoView({inline:'nearest',block:'nearest'})
  $('#stats').innerHTML='<div><b>'+(track.length/1000).toFixed(3)+'</b><em>km</em></div><div><b>'+track.turns.length+'</b><em>弯道</em></div>'
  $('#sectors').innerHTML=track.sectors.map((len,i)=>'<div class="row" style="--c:'+colors[i]+'">S'+(i+1)+'　'+(len/1000).toFixed(3)+' km</div>').join('')
  document.querySelectorAll('[data-track]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.track===id))
  for(const [i,key] of ['#save','#json'].entries()){
    $(key).href=next.downloads[i];$(key).download=id+(i?'.json':'.glb')
  }
  for(const car of vehicles)releaseCar(car)
  for(const dot of dots){dot.material.map.dispose();dot.material.dispose()}
  group.clear();vehicles.length=0;dots.length=0
  $('#driver').replaceChildren()
  carColors=gridColors(replay.names)
  replay.names.forEach((name,i)=>{
    $('#driver').add(new Option(name,i))
    const j=['Attack','Pace','Cruise'].indexOf(name)
    const car=fleet[j<0?i%3:j].clone()
    if(replay.header.mode){
      car.stripes=new T.MeshBasicMaterial()
      for(const pos of ['LF','RF','LR','RR']){
        const wheel=car.getObjectByName('WHEEL_'+pos)
        for(const mesh of wheel?.children||[])if(mesh.isMesh&&!mesh.material.name)mesh.material=car.stripes
      }
    }
    rig(car,['grip-5','grip-6','grip-7','grip-8','grip-9','grip-10','grip-11','grip-12','grip-13'].includes(replay.header.physics)?replay.header.designs?.[i]:null)
    uhd?.bindShadows(car)
    if(film)car.driverPose=bindDriver(car)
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
    dom.driver.selectedIndex=clip.seat
    dom.rate.value='1×'
    playbackRate=1
    now=clip.at
    jump.value=''
    view('chase');setPlay(true)
  }
  $('#labels').replaceChildren()
  labelEls=[];labelsHidden=false
  lastStintFocus=-1;lastStintCount=-1;lastStintTurn=-1;stintNodes.length=0;dom.stints.replaceChildren()
  for(const [i,label] of ['起点','S2','S3'].entries()){
    const el=document.createElement('span')
    el.textContent=label;el.style.background=i?colors[i]:'#fff'
    $('#labels').append(el)
    labelEls.push(el)
  }
  shot=id==='baku'&&!custom?1:0
  if(shot&&mode==='model')seekShot(shot)
  $('#shots').replaceChildren(...['发车区',...shots[track.id].map(row=>row[0])].map((name,i)=>{
    const b=document.createElement('button')
    b.textContent=name;b.onclick=()=>{if(!live&&(['baku','monza','silverstone','suzuka','spa'].includes(id)))seekShot(i);selectShot(i)}
    return b
  }))
  updateMap();view(mode)
  $('#status').hidden=true
  document.body.dataset.track=id
  studio.ready()
}
let shot=0
const shots={
  shanghai:[['一号弯',617,-35,-16,12],['跨道桥',114,-68,3,14]],
  monaco:[['港湾',2140,-58,-46,38],['隧道',1510,-37,0,2.8]],
  barcelona:[['一号弯',813,-44,-14,13],['山坡看台',1220,-42,-10,8]],
  miami:[['一号弯',337,-41,-9,12],['体育场',0,-118,110,91]],
  monza:[['第一减速弯',942,-31,-46,45],['阿斯卡里',4020,-73,-36,37]],
  silverstone:[['科普斯弯',3080,-65,-27,23],['马格茨连弯',3740,-103,-54,58]],
  suzuka:[['连续 S 弯',1310,-100,52,66],['8 字立交',4925,-58,-37,36]],
  spa:[['红河上坡',1120,-112,-31,34],['双左弯',3910,-90,-44,45]],
  baku:[['T8 城堡弯',2739,-27,-14,11],['古城上坡',2772,-32,-11,17]]
}
function seekShot(i){
  const seat=$('#driver').selectedIndex
  const s=track.id==='baku'?(i===1?track.turns[7]-7:track.turns[8]+10):shots[track.id][i-1]?.[1]
  const frame=i&&replay.frames.find(f=>f.cars[seat].s>=s)
  setPlay(false)
  now=frame?frame.turn*replay.header.dt:0
}
function selectShot(i){
  shot=i
  document.querySelectorAll('#shots button').forEach((b,j)=>b.setAttribute('aria-pressed',j===i))
  const small=innerWidth<=950
  const [,s,back,side,h]=i?shots[track.id][i-1]:['',-8,-47,track.id==='monaco'?-9:track.id==='baku'?12:-12,10.9]
  const start=pose(track,s),zoom=small?1.34:1
  ctrl.target.copy(start.p)
  if(i===2&&track.id==='miami')ctrl.target.set(-77,17,111)
  if(i===2&&track.id==='shanghai')ctrl.target.y+=12
  if(i===1&&track.id==='monaco')ctrl.target.set(260,5,-149)
  cam.fov=small?57:44;cam.updateProjectionMatrix()
  cam.position.copy(start.p).addScaledVector(start.forward,back*zoom).addScaledVector(start.left,side*zoom).addScaledVector(up,h*zoom)
  if(i===2&&track.id==='miami')cam.position.set(94,171,376)
  if(i===1&&track.id==='monaco')cam.position.set(363,77,-2)
  if(track.id==='baku'&&i){
    if(i===1){
      ctrl.target.set(-1244,small?8:10,394)
      cam.position.set(-1219,17,413)
      cam.fov=small?66:61
      cam.updateProjectionMatrix()
    }else{
      ctrl.target.y+=2
      cam.position.set(-1245,40,389)
    }
  }
  ctrl.update();dirty=true
}
function view(key){
  if(!track)return
  film?.reset?.()
  mode=key
  const W=innerWidth,H=innerHeight,chase=following(mode),top=mode==='map'
  document.body.classList.toggle('chase',chase)
  document.querySelectorAll('button[data-mode]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.mode===key))
  camera.select(mode)
  fitPixels()
  web.setSize(W,H);cam.aspect=W/H/(split?2:1);cam.clearViewOffset()
  cam.near=chase&&!(film&&mode==='chase')?.12:.45;cam.far=12000;cam.fov=chase?(split?71:W<H?68:56):mode==='free'?52:32
  cam.updateProjectionMatrix()
  sky.visible=!top
  const haze=sky.material.uniforms.haze.value.setHex(track.id==='barcelona'?0xfbe7ce:track.id==='miami'?0xc7ecff:0xd7e5f0)
  const startPose=pose(track,0)
  sky.material.uniforms.light.value.copy(startPose.left).multiplyScalar(-.75).addScaledVector(startPose.forward,-.52).addScaledVector(up,.92).normalize()
  if(uhd)uhd.sunlight(startPose,!!film)
  scene.fog=top?null:new T.Fog(haze,chase?210:280,chase?1350:1700)
  if(film){
    if(top)scene.background=null
    else film.illuminate(track.id)
  }
  circuit.ribbon.visible=top
  circuit.model.visible=!top
  const center=circuit.box.getCenter(new V()),size=circuit.box.getSize(new V())
  if(mode==='free'){
    const focus=$('#driver').selectedIndex,car=vehicles[focus]
    const start=pose(track,replay.frames[0].cars[focus].s)
    ctrl.target.copy(now?car.position:start.p)
    cam.position.copy(ctrl.target).addScaledVector(now?car.getWorldDirection(new V()):start.forward,-23).addScaledVector(up,12)
    ctrl.update()
  }else if(!chase){
    const wide=W>950&&H>600,small=!wide&&H>550
    const gpMap=top&&!!replay.header.mode
    const freeW=wide?W*(gpMap?.51:.625):W*.9
    const freeH=H-(wide?220:small?(gpMap?510:410):148)
    const span=Math.max(size.x/freeW,(top?size.z:size.z*.71)/Math.max(freeH,H*.32))
    const range=span*H/(2*Math.tan(cam.fov*Math.PI/360))*(top?1.04:1.2)
    if(top)cam.setViewOffset(W,H,wide?-W*(gpMap?.043:.133):0,small?(gpMap?16:-65):0,W,H)
    ctrl.maxDistance=range*2.5
    if(top){
      ctrl.target.copy(center)
      cam.position.copy(center).addScaledVector(new V(0,1,.06).normalize(),range)
    }else{
      selectShot(shot)
    }
    ctrl.update()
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
const dom={
  driver:$('#driver'),rate:$('#rate'),seek:$('#seek'),time:$('time'),
  signal:$('#signal'),penalty:$('#penalty'),energy:$('#energy'),
  energySpan:$('#energy span'),energyStrong:$('#energy strong'),
  distance:$('#distance'),checkpoint:$('#checkpoint'),
  lap:$('#lap'),laps:$('#laps'),laptime:$('#laptime'),
  compound:$('#compound'),pitinfo:$('#pitinfo'),stints:$('#stints'),
  labels:$('#labels'),hud:$('#hud'),dash:[$('#dash0'),$('#dash1')]
}
const uiCache={}
function setUI(key,el,val){
  const text=String(val)
  if(uiCache[key]!==text){uiCache[key]=text;el.textContent=text}
}
function setProp(key,el,prop,val){
  if(uiCache[key]!==val){uiCache[key]=val;el.style.setProperty(prop,val)}
}
let playbackRate=parseFloat(dom.rate.value)||1
dom.rate.addEventListener('change',()=>{playbackRate=parseFloat(dom.rate.value)||1})
let labelEls=[],labelsHidden=false
const stintNodes=[]
let lastStintFocus=-1,lastStintCount=-1,lastStintTurn=-1
const _progress=[],_ranking=[],_ranks=[],_alerts=[],_recentFrames=[]
function showStrategy(c,focus,turn){
  const t=c.tyres,shade=compoundColor[c.compound]
  setUI('lap',dom.lap,String(c.lap).padStart(2,'0'))
  setUI('laps',dom.laps,'/ '+String(replay.header.laps).padStart(2,'0'))
  setUI('laptime',dom.laptime,clock(c.finish?c.last_lap:Math.max(0,now-c.lap_start)))
  setUI('compound',dom.compound,tyreName[c.compound]+' · '+c.age+' 圈')
  if(uiCache.compoundColor!==shade){uiCache.compoundColor=shade;dom.compound.style.color=shade}
  for(let i=0;i<corners.length;i++){
    const cell=corners[i],pct=Math.round(100*t.life[i])+'%',temp=Math.round(t.temperature[i])+'°'
    const cColor=t.life[i]<.2?'#ff5959':shade
    setUI('wcL'+i,cell.children[0],pct)
    setUI('wcT'+i,cell.children[1],temp)
    setProp('wcP'+i,cell,'--life',pct)
    setProp('wcC'+i,cell,'--color',cColor)
  }
  const allStints=replay.stints[focus]
  let count=0
  while(count<allStints.length&&allStints[count].turn<=turn)count++
  if(focus!==lastStintFocus||count!==lastStintCount){
    lastStintFocus=focus;lastStintCount=count;lastStintTurn=-1
    while(stintNodes.length<count){
      const el=document.createElement('span')
      stintNodes.push(el)
      dom.stints.appendChild(el)
    }
    for(let i=0;i<stintNodes.length;i++){
      const el=stintNodes[i],show=i<count
      el.hidden=!show
      if(show){
        const s=allStints[i]
        el.textContent=s.compound[0]
        el.style.setProperty('--compound',compoundColor[s.compound])
        el.style.flex=(i+1<count?allStints[i+1].turn:turn+1)-s.turn
      }
    }
  }else if(count>0&&lastStintTurn!==turn){
    stintNodes[count-1].style.flex=(turn+1)-allStints[count-1].turn
  }
  lastStintTurn=turn
  const state={IN:'进站',SERVICE:c.pit.serving?'执行罚时 '+(c.pit.serving*.1).toFixed(1)+' s':'换胎 '+(c.pit.wait*.1).toFixed(1)+' s',OUT:'出站',TRACK:c.pit.request?'预约 '+['','软胎','中性胎','硬胎'][c.pit.request]:'赛道上'}
  setUI('pitinfo',dom.pitinfo,'PIT '+c.stops+'　'+(c.finish?'已冲线':['BLACK','RETIRED'].includes(c.flag)?'已退赛':state[c.lane])+'\n上圈 '+(c.last_lap?.toFixed(3)??'—')+'　最佳 '+(c.best_lap?.toFixed(3)??'—'))
}
function flags(idx,focus){
  const {cars,control}=replay.frames[idx],prior=replay.frames[Math.max(0,idx-20)]
  const signal=dom.signal,penalty=dom.penalty
  signal.hidden=penalty.hidden=true
  if(!control)return
  const name=i=>replay.names[i]?.slice(0,12)
  if(control.ending_ticks!==undefined){
    uiCache.signal=uiCache.penalty=undefined
    _recentFrames.length=0
    for(let k=Math.max(0,idx-19);k<=idx;k++)_recentFrames.push(replay.frames[k])
    return sportingFlags(replay.frames[idx],prior,focus,name,signal,penalty,_recentFrames)
  }
  if(control.vsc){
    const list=control.incidents
    const r=list.find(r=>r.seat===focus)||list[0]
    const who=r?name(r.seat)+(list.length>1?' 等'+list.length+'车':'')+' 挪车 '+(r.ticks*replay.header.dt).toFixed(1)+' s':'保持车序'
    setUI('signal',signal,'黄旗 VSC　'+Math.round(control.speed_limit*3.6)+' km/h　禁止超车　'+who)
    signal.className='yellow'
    signal.hidden=false
  }else if(prior.control?.vsc){
    setUI('signal',signal,'绿旗　恢复比赛')
    signal.className=''
    signal.hidden=false
  }
  _alerts.length=0
  for(let i=0;i<cars.length;i++){
    const c=cars[i],p=prior.cars[i]
    if(c.flag==='BLACK'?p.flag!=='BLACK'||i===focus||i<humans:c.strikes>p.strikes)_alerts.push(i)
  }
  if(_alerts.length){
    let hasBlack=false
    const parts=[]
    const lim=Math.min(2,_alerts.length)
    for(let k=0;k<lim;k++){
      const i=_alerts[k],c=cars[i]
      if(c.flag==='BLACK')hasBlack=true
      parts.push(name(i)+'　'+(c.flag==='BLACK'?'黑旗退赛':'黑白旗 '+c.strikes+'/3')+' · '+reasons[c.reason]+penaltyLabel(c))
    }
    setUI('penalty',penalty,parts.join('　'))
    penalty.className=hasBlack?'penalty black':'penalty'
    penalty.hidden=false
  }
}
const guideButton=$('#guide')
let guideOn=guideButton.getAttribute('aria-pressed')==='true'
guideButton.onclick=()=>{
  guideOn=!guideOn
  guideButton.setAttribute('aria-pressed',String(guideOn))
  dirty=true
}
function render(take){
  const {idx,a,b,seconds,fraction}=frameAt(replay,now)
  const focus=take?.seat??dom.driver.selectedIndex
  const isClean=document.body.classList.contains('clean')
  const isMap=mode==='map',isFollow=following(mode),isOrbit=mode==='orbit'
  showGuide(circuit,pose,replays[track.id].guide,!take&&!isClean&&isFollow &&
    guideOn && (!a[focus].lane||a[focus].lane==='TRACK'))
  flags(idx,focus)
  const checkpoints=replay.header.checkpoints
  const atEnd=live?finished:idx===replay.frames.length-1
  const gp=!!replay.header.mode
  const len=track.length,nCars=a.length
  _progress.length=nCars;_ranking.length=nCars;_ranks.length=nCars
  for(let i=0;i<nCars;i++){
    const c=a[i]
    _progress[i]=c.flag==='BLACK'?-Infinity:gp?(atEnd?(c.classified?(c.completed+1)*10000-raceTime(c):0):c.ghost&&c.finish?c.completed*len-raceTime(c)*.00001:c.s-(c.finish||0)*.00001):c.finish?len+301-raceTime(c):atEnd&&checkpoints?(checkpoints[c.passed-1]?.s??0):c.s
    _ranking[i]=i
  }
  _ranking.sort((i,j)=>_progress[j]-_progress[i])
  for(let j=0;j<nCars;j++){
    const seat=_ranking[j]
    _ranks[seat]=j>0&&_progress[seat]===_progress[_ranking[j-1]]?_ranks[_ranking[j-1]]:j+1
  }
  const rank=i=>_ranks[i]
  const progressFn=c=>{
    const i=a.indexOf(c)
    return i>=0?_progress[i]:0
  }
  standings({cars:a,names:replay.names,carColors,ranking:_ranking,rank,focus,progress:progressFn,gp,atEnd,compoundColor})
  if(gp)showStrategy(a[focus],focus,replay.frames[idx].turn)
  const views=[]
  let nextGate
  const priorCars=replay.frames[Math.max(0,idx-10)].cars
  for(let i=0;i<vehicles.length;i++){
    const car=vehicles[i],ca=a[i],cb=b[i]
    if(car.stripes)car.stripes.color.set(compoundColor[ca.compound])
    pitGhost(car,replay.header.physics,ca.lane,!!ca.ghost)
    const state=motion(ca,cb,seconds,fraction)
    const {s,left}=state,point=poseInto(track,s,left,_poseOut),p=point.p
    place(car,point,state)
    car.driverPose?.(state)
    const chosen=i===focus
    const isOut=ca.flag==='BLACK'||ca.flag==='RETIRED'
    car.visible=!isMap&&(ca.ghost||(!isOut&&(chosen||split&&i<2||!ca.finish)))
    const dot=dots[i];dot.visible=isMap&&(ca.ghost||(!isOut&&(chosen||!ca.finish)))
    dot.position.copy(p).y+=3
    dot.material.opacity=car.ghost?.active ? .45 : 1
    selectDot(dot,chosen,ctrl.getDistance(),car,cam)
    if(take&&chosen){
      views.push(filmView(take,now,pose,track,point,state,cam,a,b,seconds,fraction))
    }else if(isFollow&&(split?i<2:chosen)){
      const slot=split?i:0
      views.push(chaseViewInto(pose,track,point,s,isOrbit?camera.offset:null,_chaseEyes[slot],_chaseTgts[slot]))
    }
    if(chosen||(split&&i<2)||i<humans){
      const power=powerStatus(ca)
      const energy=power?power.percent+'%  '+power.text:Math.round(ca.boost??0)/10+' s 增压'
      const lerpV=ca.v+(cb.v-ca.v)*fraction
      const speed=Math.round(lerpV*3.6)
      const local=s-(ca.completed||0)*len
      const info=atEnd&&(live||replay.result)?resultLabel(ca,gp):ca.flag==='BLACK'?'DSQ · 黑旗退赛':ca.flag==='RETIRED'?'DNF · 已退赛':ca.finish?raceTime(ca).toFixed(3)+' s'+penaltyLabel(ca):(gp?'L'+ca.lap+' '+ca.compound[0]+' '+ca.lane+'　':'')+'S'+(section(track,local)+1)+'　'+Math.round(local)+' m'+(power&&!split?'':'　'+energy)
      const gate=checkpoints?.[ca.passed]
      const missed=ca.misses>priorCars[i].misses
      const label=gate?'T'+gate.turn+' '+({entry:'入弯',apex:'弯心',exit:'出弯'})[gate.phase]+'　'+Math.max(0,Math.ceil(gate.s-local))+' m':'全部通过'
      const cp=checkpoints?(missed&&gate?'漏门，向内回正再过门':label)+'　'+ca.passed+'/'+checkpoints.length:''
      if(i<humans){
        const ds=len/track.samples.length
        let advisory=96
        for(let d=0;d<250;d+=ds){
          const at=Math.floor((s+d+len)%len/ds)
          const curve=Math.abs(track.samples[at][8])
          const limit2=power?19.6/Math.max(curve-.0036,.0001):29/Math.max(curve,.001)
          advisory=Math.min(advisory,Math.sqrt(limit2+46*Math.max(0,d-18)))
        }
        const braking=lerpV>advisory+.3&&!ca.finish
        const el=split?dom.dash[i]:dom.hud
        el.style.borderColor=braking?'#ff674f':'var(--accent)'
        el.dataset.brake=braking?'1':'0'
      }
      const request=split&&gp&&ca.lane==='TRACK'&&!atEnd?ca.pit?.request:0
      const strategy=request?'　预约 '+['','软','中','硬'][request]+'胎':''
      if(split&&i<2)setUI('dash'+i,dom.dash[i],'P'+(i+1)+'　'+speed+' km/h　#'+rank(i)+'\n'+info+strategy+'\n'+cp)
      if(chosen){
        speedometer(Math.round(ca.v*3.6))
        showTelemetry(replay.frames[idx],i)
        const hideEnergy=!power
        if(dom.energy.hidden!==hideEnergy)dom.energy.hidden=hideEnergy
        if(power){
          setUI('energySpan',dom.energySpan,power.text)
          setUI('energyStrong',dom.energyStrong,'ERS '+power.percent+'%')
          setProp('energyFill',dom.energy,'--fill',power.percent+'%')
          setProp('energyColor',dom.energy,'--energy',power.color)
        }
        setUI('distance',dom.distance,info)
        setUI('checkpoint',dom.checkpoint,cp)
        if(uiCache.cpMissed!==missed){uiCache.cpMissed=missed;dom.checkpoint.classList.toggle('missed',missed)}
        if(gate)nextGate=poseInto(track,gate.s,0,_gateOut).p
      }
    }
  }
  if(views.length){
    if(!isClean&&!split)drawMinimap(ctx,mini,toMap,vehicles,dots,focus,nextGate)
    const width=web.domElement.width/web.getPixelRatio()/views.length,height=web.domElement.height/web.getPixelRatio()
    web.setScissorTest(split)
    for(let i=0;i<views.length;i++){
      const [eye,target,s]=views[i]
      cam.position.copy(eye);cam.lookAt(target)
      web.setViewport(width*i,0,width,height)
      web.setScissor(width*i,0,width,height)
      const ahead=film&&!live&&!take&&mode==='chase'&&playing?
        previewDistances(replay.frames,now,playbackRate,focus,replay.header.dt):[]
      lightView(s,ahead)
      drawScene(take||split?null:{mode,time:now,running:playing,car:vehicles[focus]})
    }
    web.setScissorTest(false);web.setViewport(0,0,width*views.length,height)
  }else {lightView();drawScene({mode,time:now,running:playing})}
  if(isMap){
    labelsHidden=false
    if(labelEls.length!==dom.labels.children.length)labelEls=[...dom.labels.children]
    const gates=[0,track.sectors[0],track.sectors[0]+track.sectors[1]]
    for(let i=0;i<labelEls.length;i++){
      const el=labelEls[i],p=poseInto(track,gates[i],0,_labelOut).p.project(cam)
      el.hidden=p.z>1||Math.abs(p.x)>1||Math.abs(p.y)>1
      el.style.left=(p.x+1)*innerWidth/2+'px'
      el.style.top=(1-p.y)*innerHeight/2-21+'px'
    }
  }else if(!labelsHidden){
    labelsHidden=true
    if(labelEls.length!==dom.labels.children.length)labelEls=[...dom.labels.children]
    for(let i=0;i<labelEls.length;i++)labelEls[i].hidden=true
  }
  setUI('time',dom.time,clock(now))
  const pct=(duration?now/duration*100:0)+'%'
  setProp('seekPct',dom.seek,'--progress',pct)
  dom.seek.value=now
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
  if(dirty&&(!playing||!budget||budget.due(t))){
    if(budget)fitPixels()
    render();dirty=false
  }
  requestAnimationFrame(loop)
}
ctrl.addEventListener('change',()=>dirty=true)
$('#seek').oninput=e=>{setPlay(false);now=Math.abs(+e.target.value-duration)<1e-7?duration:+e.target.value;dirty=true}
$('#driver').onchange=()=>{if(mode==='orbit'||mode==='free')dirty=true;else view('chase')}
$('#play').onclick=()=>{if(live&&finished)return;if(!live&&now>=duration)now=0;setPlay(!playing)}
document.querySelectorAll('button[data-track]').forEach(b=>b.onclick=()=>live?restart(b.dataset.track):choose(b.dataset.track))
document.querySelectorAll('button[data-mode]').forEach(b=>b.onclick=()=>view(b.dataset.mode))
web.domElement.ondblclick=()=>view(mode)
window.onresize=()=>{
  if(studio.busy)return
  if(mode!=='free'&&mode!=='orbit')return view(mode)
  fitPixels()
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
}else await choose('baku')
requestAnimationFrame(loop)
