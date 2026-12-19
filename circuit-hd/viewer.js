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
import {applyNumber,startTime} from './showcase.js'
import {RoomEnvironment} from 'room'
import {detail,skyDome,nightLighting} from 'detail'
import {fuhdLighting,playbackBudget} from './fuhd.js'
import {previewDistances} from './stream.js'
import {seatDriver,bindDriver} from 'driver'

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
const keepNative=new URLSearchParams(location.search).get('native')==='1'
const _lightCenter=new T.Vector3(),_poseOut={p:new T.Vector3(),left:new T.Vector3(),forward:new T.Vector3(),curve:0}
const _gateOut={p:new T.Vector3(),left:new T.Vector3(),forward:new T.Vector3(),curve:0}
const _stateOut={stroke:null},_views=[],_viewEyes=[new T.Vector3(),new T.Vector3()],_viewTargets=[new T.Vector3(),new T.Vector3()]
const _ranking=[],_ranks=[],_scores=[],_headNose=new T.Vector3()
let _hudReplay=null,_hudIdx=-1,_hudFocus=-1,_hudAtEnd=null,_hudClock='',_lastLabelsHidden=null
let _lastProgress='',_lastSeekVal=-1,_lastMissed=null,_lastSpan=-1
const _stintNodes=[]
const speedometer=initViewerHUD(),updateStrategy=mountStrategy($('#strategy'))
dom.speed=$('#speed')
dom.focusTag=$('#focusTag')
const V=T.Vector3,up=new V(0,1,0)
const quality=document.body.dataset.quality||'hd'
const picker=$('#quality')
const levels={standard:['标准',1280*720,.75,512],hd:['HD',1920*1080,1,1024],uhd:['UHD',3840*2160,2,3072]}
let level=quality
if(quality==='fuhd'){
  picker.hidden=true
}else{
  for(const [id,[label]] of Object.entries(levels)){
    picker.add(new Option(label,id,false,id===level))
    if(id===quality)break
  }
}
const smooth=quality==='fuhd'&&new URLSearchParams(location.search).get('native')!=='1'
const budget=smooth?playbackBudget(document.body.dataset.live==='1'?60:30):null
// 多重采样在创建上下文时固定。 Select MSAA once, keeping the full UHD drawing buffer.
const ids=[...document.querySelectorAll('nav button')].map(b=>b.dataset.track)
const featured=window.liveryDriver||Object.keys(window.special).length
const requested=new URLSearchParams(location.search).get('track')
const opening=window.showcase22?ids[0]:featured&&ids.includes('abudhabi')?'abudhabi':ids.includes('baku')&&!featured?'baku':ids[0]
const initialTrack=ids.includes(requested)?requested:opening
const largeNight=quality==='uhd'&&initialTrack==='abudhabi'&&innerWidth*innerHeight*Math.min(2,Math.max(1.5,devicePixelRatio))**2>4000000
const antialias=!largeNight||new URLSearchParams(location.search).get('msaa')==='1'
const web=new T.WebGLRenderer({antialias,alpha:true})
let playing=false
function fitPixels(){
  let ratio=budget?budget.ratio(innerWidth,innerHeight,devicePixelRatio):Math.min(2,devicePixelRatio)
  if(levels[level]){
    const [,pixels,cap]=levels[level]
    // 播放时按屏幕像素比绘制，暂停或 ?native=1 时恢复最低 1.5 倍超采样。
    const minRatio=level==='uhd'&&!(playing&&!keepNative)?1.5:1
    ratio=Math.min(cap,level==='uhd'?Math.max(minRatio,devicePixelRatio):devicePixelRatio,
                   Math.sqrt(pixels/Math.max(1,innerWidth*innerHeight)))
  }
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
sun.shadow.mapSize.set(1024,1024)
Object.assign(sun.shadow.camera,{near:.5,far:500})
sun.shadow.bias=-.00018
sun.shadow.normalBias=.042
sun.shadow.radius=2
scene.add(sun,sun.target,new T.HemisphereLight(0xebf3ff,0x999586,1.02))
const sky=skyDome(T),night=nightLighting(T,scene,sun,sky)
scene.add(sky)
const uhd=['uhd','fuhd'].includes(quality)?detail(T,web,scene,sun,sky):null
const film=quality==='fuhd'?fuhdLighting(web,scene,sun,sky,smooth):null
function setShadowSize(size){
  const px=Math.min(size,web.capabilities.maxTextureSize,circuit.baked?1536:Infinity)
  if(sun.shadow.mapSize.x===px)return
  sun.shadow.map?.dispose()
  sun.shadow.map=null
  sun.shadow.mapSize.setScalar(px)
}
function drawScene(frame){
  if(film&&mode!=='map')film.draw(scene,cam,frame)
  else if(following(mode))atlas.draw(scene,cam,sun,vehicles)
  else web.render(scene,cam)
}
function lightView(s,ahead=[],car,speed){
  if(mode==='map')return
  updateDetail(vehicles,cam)
  const chase=following(mode)
  const close=atlas.closeView(!studio.busy&&chase&&car?cam.position.distanceTo(car.position):null)
  if(!film){
    sun.shadow.normalBias=close?.006:uhd?.019:.042
    sun.shadow.bias=close?-.000022:uhd?-.000067:-.00018
  }
  const center=chase?cam.getWorldDirection(_lightCenter).multiplyScalar(close?.lead??(film?7:18)).add(cam.position):_lightCenter.copy(ctrl.target)
  const span=close?.span??(chase?(uhd?40:105):Math.max(uhd?38:47,Math.min(135,ctrl.getDistance()*.83)))
  const light=sky.material.uniforms.light.value
  if(!circuit.baked)atlas.prepare(circuit,s,light,split,film&&!live?ahead:undefined)
  if(uhd&&!film)uhd.visibility(circuit.model,cam,chase)
  if(uhd)uhd.align(center,span,car,speed)
  sun.position.copy(center).addScaledVector(light,240)
  sun.target.position.copy(center)
  if(_lastSpan!==span){
    _lastSpan=span
    Object.assign(sun.shadow.camera,{left:-span,right:span,top:span,bottom:-span})
    sun.shadow.camera.updateProjectionMatrix()
  }
  night.update(cam.position,car?.passagePoint)
  sky.position.copy(cam.position)
  circuit.stream?.view(cam,sun,s,ahead)
}
const atlas=shadowAtlas(web,film?{nearEnd:23,farStart:32,filter:uhd.shadow.filter}:uhd?.shadow)
const loader=new GLTFLoader(),cache=new Map()
let showProfile
const makeCar=await loadFleet(loader,unpack,atlas,window.liveryDriver,window.special,window.stockArt,uhd,film,film?seatDriver:null)
let circuit,track,replay,mode='model',now=0,duration=0,request=0,last=0,dirty=true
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
  const [data,glb,demo]=await Promise.all([unpack(id+'.json'),unpack(id),
    unpack('race-'+id).then(bytes=>JSON.parse(new TextDecoder().decode(bytes)))])
  const t=JSON.parse(new TextDecoder().decode(data))
  const model=(await loader.parseAsync(glb,'')).scene
  if(uhd)uhd.scenery(model,!film,t)
  model.traverse(o=>{
    if(!o.isMesh)return
    const mat=o.material
    const baked=uhd&&!film&&t.id==='abudhabi'
    if(!mat.transparent&&!baked)atlas.receive(mat)
    if(mat.map)mat.map.anisotropy=Math.min(uhd?uhd.samples(mat):8,web.capabilities.getMaxAnisotropy())
    if(mat.transparent){mat.depthWrite=false;mat.forceSinglePass=true}
    o.receiveShadow=baked?mat.name==='Asphalt':!mat.transparent
    o.castShadow=!baked&&!mat.transparent&&!['Asphalt','Pit','Ground','Urban','Dry','Verge','Gravel','Water','Lane','Audience'].includes(mat.name)
  })
  const stream=film?.scenery(model,atlas,t)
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
  return {root,model,ribbon,t,box,downloads,demo,stream}
}
function updateMap(){
  toMap=drawTrackMap(mini,track,circuit.box)
}
function setPlay(on){
  budget?.reset()
  film?.reset?.()
  if(on)padWarning=''
  playing=on;last=performance.now()
  if(!budget&&levels[level]&&level==='uhd')fitPixels()
  write(dom.play,on?'Ⅱ 暂停':live?(finished?'已结束':now?'▶ 继续':'▶ 发车'):'▶ 播放')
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
  circuit.baked=!!uhd&&!film&&id==='abudhabi'
  if(uhd&&!film)setShadowSize(levels[level][3])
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
  if(replay.header.mode){
    replay.stints=replay.names.map(()=>[])
    replay.frames.forEach(f=>recordStints(f))
  }
  circuit.model.getObjectByName('Checkpoint').visible=!!replay.header.checkpoints
  now=0;duration=replay.frames.at(-1).turn*replay.header.dt;$('#seek').max=duration
  $('#duration').textContent='/ '+clock(duration)
  const which=ids.indexOf(id)
  showProfile=describeTrack(track,which+1,ids.length,film?'FUHD':levels[level][0])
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
    if(!custom&&replay.showcase&&!Object.values(window.special).includes(name))applyNumber(car,name,i,carColors[i],atlas)
    if(replay.header.mode){
      car.stripes=new T.MeshBasicMaterial()
      for(const pos of ['LF','RF','LR','RR']){
        const wheel=car.getObjectByName('WHEEL_'+pos)
        for(const mesh of wheel?.children||[])if(mesh.isMesh&&(!mesh.material.name||mesh.material.name.endsWith('sidewall stripe')))mesh.material=car.stripes
      }
    }
    rig(car,['grip-5','grip-6','grip-7','grip-8','grip-9','grip-10','grip-11','grip-12','grip-13','grip-14','grip-15','grip-16','grip-17','grip-18','grip-19'].includes(replay.header.physics)?replay.header.designs?.[i]:null)
    uhd?.bindShadows(car)
    if(film)car.driverPose=bindDriver(car)
    bindRearLights(car)
    vehicles.push(car)
    const dot=mapDot(carColors[i])
    dots.push(dot)
    group.add(dot,car)
  })
  const showcase=!custom&&replay.showcase&&!live
  const query=new URLSearchParams(location.search)
  $('#driver').selectedIndex=showcase&&!query.has('driver')?2:defaultDriver(replay)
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
  _lastProgress='';_lastSeekVal=-1;_lastMissed=null;_hudClock='';_lastSpan=-1
  shot=id==='baku'&&!custom?1:0
  if(shot&&mode==='model')seekShot(shot)
  $('#shots').replaceChildren(...['发车区',...shots[track.id].map(row=>row[0])].map((name,i)=>{
    const b=document.createElement('button')
    b.textContent=name;b.onclick=()=>{if(!live&&(['baku','monza','silverstone','suzuka','spa','abudhabi'].includes(id)))seekShot(i);selectShot(i)}
    return b
  }))
  updateMap();view(mode)
  $('#status').hidden=true
  document.body.dataset.track=id
  studio.ready()
  if(showcase){
    if(!loopStarted)now=startTime(query,duration)
    setPlay(!query.has('still'))
  }
  // 首站请求可能已被切站取代。 Only the first completed selection starts the render loop.
  if(!loopStarted){
    loopStarted=true
    requestAnimationFrame(loop)
  }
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
  abudhabi:[['出站隧道',235,-42,-20,10],['滨海酒店',4320,-52,12,19]],
  baku:[['T8 城堡弯',2739,-27,-14,11],['古城上坡',2772,-32,-11,17]]
}
function seekShot(i){
  const seat=$('#driver').selectedIndex
  const s=track.id==='baku'?(i===1?track.turns[7]-7:track.turns[8]+10):shots[track.id][i-1]?.[1]
  const tunnel=track.id==='abudhabi'&&i===1
  const frame=i&&replay.frames.find(f=>tunnel?f.cars[seat].lane==='OUT'&&f.cars[seat].s%track.length>=s&&f.cars[seat].s%track.length<track.pitUnderpass.portal:f.cars[seat].s>=s)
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
  if(i===1&&track.id==='abudhabi')ctrl.target.addScaledVector(start.left,-13).y-=4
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
  night.select(track,circuit.baked)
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
      selectShot(shot)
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
    replay.frames.slice(Math.max(0,idx-19),idx+1))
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
    dom.guide.getAttribute('aria-pressed')==='true' && (!a[focus].lane||a[focus].lane==='TRACK'),undefined,undefined,
    a[focus].v+fraction*(b[focus].v-a[focus].v))
  const atEnd=live?finished:idx===replay.frames.length-1
  const gp=!!replay.header.mode
  const checkpoints=replay.header.checkpoints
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
    car.passagePoint=point.passage?point:null
    if(!isMap||chosen)place(car,point,state)
    if(!isMap)car.driverPose?.(state)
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
      _views.push([...filmView(take,now,pose,track,point,state,cam,a,b,seconds,fraction),state.speed])
    }else if(isFollowing&&(split?i<2:chosen)){
      const slot=_views.length
      const vs=chaseViewInto(_viewEyes[slot],_viewTargets[slot],pose,track,point,s,isOrbit?camera.offset:null)
      _views.push([_viewEyes[slot],_viewTargets[slot],vs,state.speed])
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
      const [eye,target,s,speed]=_views[i]
      cam.position.copy(eye);cam.lookAt(target)
      web.setViewport(width*i,0,width,height)
      web.setScissor(width*i,0,width,height)
      const ahead=film&&!live&&!take&&mode==='chase'&&playing?
        previewDistances(replay.frames,now,playbackRate,focus,replay.header.dt):[]
      const car=vehicles[split?i:focus]
      lightView(s,ahead,!take&&cam.position.distanceTo(car.position)<20?car:null,speed)
      drawScene(take||split?null:{mode,time:now,running:playing,car:vehicles[focus]})
    }
    web.setScissorTest(false);web.setViewport(0,0,width*_views.length,height)
  }else {lightView();drawScene({mode,time:now,running:playing})}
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
  if(dirty&&(!playing||!budget||budget.due(t))){
    if(budget)fitPixels()
    render();dirty=false
  }
  requestAnimationFrame(loop)
}
// 只重建阴影贴图，保留镜头、导入的回放和播放进度。 Resize shadows in place without reloading the race.
picker.onchange=()=>{
  if(studio.busy||!track){picker.value=level;return}
  level=picker.value
  document.body.dataset.quality=level
  const [label,,,size]=levels[level]
  setShadowSize(size)
  fitPixels()
  showProfile=describeTrack(track,ids.indexOf(track.id)+1,ids.length,label)
  dirty=true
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
}else{
  const params=new URLSearchParams(location.search)
  const initial=params.get('view')??(window.showcase22?'chase':featured?'orbit':null)
  if([...document.querySelectorAll('button[data-mode]')].some(b=>b.dataset.mode===initial))mode=initial
  await choose(initialTrack)
}
