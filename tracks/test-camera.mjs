import {displayDrive} from './instruments.js'
import {chaseView,followRig,orbitNear,pose as trackPose} from './camera.js'
import {showGuide,sportingFlags} from './motion.js'
import {Color,Group,Vector3 as V} from 'three'
import assert from 'node:assert/strict'

assert.deepEqual(displayDrive(0),{gear:1,level:0})
assert.equal(displayDrive(351).gear,8)
assert.equal(displayDrive(9,{gear:-1,rpm:7200}).gear,'R')
assert.ok(displayDrive(105).level<displayDrive(104).level)
assert.equal(displayDrive(500).level,10)
const high={gear:1,rpm:12000},low={gear:2,rpm:7900}
assert.deepEqual(displayDrive(100,low),{gear:2,level:4.6})
assert.equal(displayDrive(0,{gear:1,rpm:3800}).level,0)
for(const [from,to] of [[high,low],[low,high]]){
  const mid=displayDrive(105,from,to,.5)
  assert.equal(mid.gear,from.gear)
  assert.ok(Math.abs(mid.level-6.9)<1e-8)
  assert.deepEqual(displayDrive(105,from,to,1),displayDrive(105,to))
}
assert.ok(displayDrive(105,{v:28},{v:30},.5).level<displayDrive(100).level)
assert.deepEqual(displayDrive(100,{gear:1}),displayDrive(100))
for(const distance of [4,5,12,60]){
  const near=orbitNear(new V(distance,0,0))
  assert.ok(near>0 && near<=2.5 && distance-near>=3.25)
}
const straight=(_,s)=>({p:new V(0,0,s),forward:new V(0,0,1),left:new V(1,0,0)})
const turn=(_,s)=>({p:new V(18*Math.sin(s/18),0,18*Math.cos(s/18)),forward:new V(Math.cos(s/18),0,-Math.sin(s/18))})
const offset=new V(4,2,-8)
const route={length:20,samples:[[0,0,0,0,0,0,1,8,0],[10,0,0,10,0,0,1,8,0]]}
assert.deepEqual(trackPose(route,25,2).p,new V(2,0,5))
assert.deepEqual(trackPose(route,-15,2),trackPose(route,5,2))
for(const pose of [straight,turn]){
  for(const s of [0,25,5100,13]){
    const point=pose(null,s)
    const [eye,target]=chaseView(pose,null,point,s)
    assert.ok(Math.abs(eye.distanceTo(point.p)-Math.hypot(8.8,2.85))<1e-8)
    const ray=target.clone().sub(eye).normalize()
    assert.ok(Math.abs(ray.y+.128)<.002)
    ray.y=0
    assert.ok(ray.normalize().distanceTo(point.forward)<1e-8)
    const [other,center]=chaseView(pose,null,point,s,offset)
    assert.ok(Math.abs(other.distanceTo(center)-offset.length())<1e-8)
    assert.deepEqual(point.p,pose(null,s).p)
    assert.deepEqual(offset,new V(4,2,-8))
  }
}
{
  // A sliding car's nose and its direction of travel disagree. The fixed
  // camera must follow velocity at the sampled instant, even after a seek.
  const view=(a,b,t,seconds=.1)=>{
    const s=a.s+(b.s-a.s)*t
    const point=trackPose(route,s,a.left+(b.left-a.left)*t)
    const [eye,target]=chaseView(trackPose,route,point,s,null,{a,b,seconds,t})
    const ray=target.clone().sub(eye)
    ray.y=0
    return {eye,target,ray:ray.normalize()}
  }
  const from={s:0,left:0,v:50,lateral_v:30,vertical_v:1,yaw:-.35,steer:-.22}
  const to={...from,s:4,left:3,yaw:.15}
  const first=view(from,to,0)
  assert.ok(first.ray.distanceTo(new V(.6,0,.8))<1e-9)
  assert.ok(Math.abs(first.eye.y-(2.85-8.8/50))<1e-9)
  const reverse={...to,lateral_v:-30}
  assert.ok(view(from,reverse,1).ray.distanceTo(new V(-.6,0,.8))<1e-9)
  assert.deepEqual(view(from,to,0),first)
  const stop={...from,v:0,lateral_v:0}
  assert.ok(view(stop,stop,1,0).ray.distanceTo(new V(0,0,1))<1e-9)
  const old={s:0,left:0,v:5}
  assert.ok(view(old,{...old,left:.3,s:.4},.5).ray.distanceTo(new V(.6,0,.8))<1e-9)
  // Sparse GP samples need the intervening displacement as well as the endpoints.
  const a={s:0,left:0,v:6,lateral_v:0}
  const b={...a,s:6,left:1}
  assert.ok(view(a,b,.5,1).ray.distanceTo(new V(1.5,0,6).normalize())<1e-9)
  assert.ok(view(a,{...b,left:40},.5,1).ray.distanceTo(new V(0,0,1))<1e-9)
}
// The view offset must survive a corner, a seek and a jump to a different car.
const cam={position:offset.clone()},goal=new V(),lead=new V()
for(const [s,snap] of [[0,true],[1,false],[20,false],[5100,true],[-8,true]]){
  const {p,forward}=turn(null,s)
  followRig(cam,goal,p,forward,120,lead,1/60,snap)
  assert.ok(cam.position.clone().sub(goal).distanceTo(offset)<1e-9)
  assert.ok(goal.distanceTo(p)<offset.length()*.2)
  if(snap)assert.ok(lead.clone().normalize().distanceTo(forward)<1e-8)
}
const circuit={root:new Group(),t:{length:100}}
const path=Array.from({length:20},()=>[0,2])
showGuide(circuit,straight,path,true)
const {geometry,material}=circuit.guide
geometry.computeBoundingBox()
assert.ok(geometry.boundingBox.getSize(new V()).x<1)
assert.ok(material.transparent&&!material.depthWrite&&material.opacity<=.5)
showGuide(circuit,straight,path,false)
assert.equal(circuit.guide.visible,false)
const live={root:new Group(),t:{length:100}}
const guide=path.map((_,i)=>[0,2,i===0?50:90])
for(const [speed,hex] of [[40,0x36ff9b],[49,0xffda36],[60,0xff4335],[40,0x36ff9b]]){
  showGuide(live,straight,guide,true,null,null,speed)
  const colors=live.guide.geometry.attributes.color
  const at=i=>new Color().fromBufferAttribute(colors,i).getHex()
  assert.equal(at(0),hex)
  assert.equal(at(11),hex)
  assert.equal(at(12),0x36ff9b)
  assert.equal(live.root.children.length,1)
}
console.log('Camera and racing line OK')

{
  const car={race_flag:'GREEN',strikes:0,blue_for:null}
  const control={incidents:[],reviews:[],give_back:[{seat:1,other:0,ticks_left:32}]}
  const frame={cars:[car,car],control},penalty={}
  const draw=()=>sportingFlags(frame,frame,0,i=>['pace','attack'][i],{style:{}},penalty)
  draw()
  assert.match(penalty.textContent,/attack → pace.*3\.2 s/)
  control.give_back=[]
  control.reviews=[{seat:1,other:0,decision:'returned'}]
  draw()
  assert.match(penalty.textContent,/已还位给 pace/)
}

{
  const car={race_flag:'GREEN',strikes:0,penalty_s:0,blue_for:null}
  const control={incidents:[],reviews:[],blue_pairs:[[0,1,1]],blue_guards:[[0,2,1]]}
  const frame={cars:[{...car},{...car},{...car}],control},signal={style:{}},penalty={}
  const draw=focus=>sportingFlags(frame,frame,focus,i=>['slow','fast','third'][i],signal,penalty)
  draw(0)
  assert.match(signal.textContent,/套圈通行 · fast/)
  draw(1)
  assert.equal(signal.textContent,'套圈通行 · slow')
  draw(2)
  assert.equal(signal.hidden,true)
  frame.cars[0].race_flag='YELLOW'
  draw(1)
  assert.ok(signal.hidden)
  draw(0)
  assert.match(signal.textContent,/黄旗.*禁止超车/)
  frame.cars[0].race_flag='GREEN'
  control.vsc=true
  draw(1)
  assert.match(signal.textContent,/VSC.*禁止超车/)
  control.vsc=false
  delete control.blue_pairs
  delete control.blue_guards
  frame.cars[0].blue_for=1
  draw(0)
  assert.match(signal.textContent,/蓝旗.*尽快让行 · fast/)
  const prior={cars:frame.cars.slice(),control}
  frame.cars[1]={...car,reason:'unsafe_merge',penalty_s:10,strikes:1}
  sportingFlags(frame,prior,1,String,signal,penalty)
  assert.match(penalty.textContent,/并排切线碰撞 \+10 s/)
}

{
  const yas=JSON.parse(await (await import('node:fs/promises')).readFile('tracks/abudhabi.json','utf8'))
  for(const s of [310,330,350]){
    const main=trackPose(yas,s),pit=trackPose(yas,s+yas.length,0,true)
    assert.ok(Math.abs(main.p.y-pit.p.y-6.4)<.001)
    const [eye]=chaseView(trackPose,yas,pit,s,null)
    assert.ok(eye.y<main.p.y-1.8&&eye.y>pit.p.y)
  }
}
