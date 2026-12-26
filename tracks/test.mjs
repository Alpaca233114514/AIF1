import {additions,checkLayout} from './check-layout.mjs'
import assert from 'node:assert/strict'
import {readFile,readdir} from 'node:fs/promises'
import {gunzipSync} from 'node:zlib'
import {Box3,Ray,Triangle,Vector3 as V,Group,Mesh,ShaderLib,MeshStandardMaterial} from 'three'
import {showGuide,pitGuide,pitGhost,prepareGhostCars,releaseCar,motion,rig,place,powerStatus,interventions,sportingFlags,defaultDriver} from './motion.js'
import {gridColors,liveResults,pitStatus,startingGrid,mapState,raceOrder} from './hud.js'
import {shadowAtlas} from './shadows.js'
import {seatDriver,bindDriver} from './arena-driver.mjs'
import {makeModel} from './model.mjs'
import {existsSync} from 'node:fs'
import './test-camera.mjs'

{
  assert.match(pitStatus({pit:{phase:'HOLD'}}),/等待放行/)
  assert.deepEqual(startingGrid([{s:-24},{s:-8},{s:-16}]),[3,1,2])
  assert.deepEqual(mapState({lane:'TRACK'},true,false,true),['VSC','warn'])
  assert.deepEqual(mapState({lane:'SERVICE',pit:{serving:8}},true),['停罚','warn'])
  assert.deepEqual(mapState({flag:'RETIRED'},true,true),['退赛','out'])
  assert.deepEqual(mapState({flag:'RETIRED',reason:'race_time_limit'},true,true),['时间到','out'])
  assert.deepEqual(mapState({flag:'BLACK_WHITE',reason:'slow_driving'},true),['慢驶警告','warn'])
  assert.deepEqual(mapState({finish:90,classified:true},true,true),['完赛','done'])
  const field=[
    {flag:'RETIRED',completed:11,s:11990,lap_start:1100,classified:false},
    {flag:'CHEQUERED',completed:11,s:11000,finish:1210,lap_start:1210,classified:true},
    {flag:'BLACK',completed:12,s:12000},
    {flag:'CHEQUERED',completed:12,s:12000,finish:1200,lap_start:1200,classified:true}
  ]
  for(const atEnd of [false,true]){
    const {ranking,ranks}=raceOrder(field,true,atEnd,1000)
    assert.deepEqual(ranking,[3,1,0,2])
    assert.deepEqual(ranks,[null,2,null,1])
  }
  assert.deepEqual(raceOrder([field[0],field[2]],true,true,1000).ranks,[null,null])
  assert.deepEqual(raceOrder([field[1],field[1],field[0]],true,true,1000).ranks,[1,1,null])
  assert.match(pitStatus({lane:'SERVICE',pit:{wait:99},pending_penalties:[{id:3,type:'STOP_AND_GO',status:'SERVING'}]}),/SG #3.*9.9s/)
  assert.match(pitStatus({pit:{},pending_penalties:[{id:1,type:'DRIVE_THROUGH',status:'PENDING',crossings_remaining:0}]}),/下次有效过线/)
  const path=Array.from({length:100},()=>[0,0])
  const geometry={notice:-10,ribbon:Array.from({length:30},()=>[-6,1,1])}
  const route=pitGuide(path,100,geometry)
  assert.deepEqual([route[95],route[5],route[30]],[[-6,1],[-6,1],[0,0]])
  const circuit={t:{length:100},root:new Group()}
  const pose=(_,s,x)=>({p:new V(x,0,s),left:new V(1,0,0),forward:new V(0,0,1)})
  for(const phase of ['RACING','REQUESTED','APPROACH','CLEARED','COMMITTED','INBOUND','BOX','OUTBOUND','EXIT_LANE','MERGING','RACING','HOLD']){
    showGuide(circuit,pose,path,true,{geometry},phase)
    assert.equal(circuit.guide.geometry.attributes.position.getX(0),['RACING','REQUESTED','APPROACH'].includes(phase)?0:-6)
    assert.equal(circuit.root.children.filter(o=>o.visible).length,1)
  }
  assert.equal(circuit.root.children.length,2)
  showGuide(circuit,pose,path,false,{geometry},'CLEARED')
  assert.ok(circuit.root.children.every(o=>!o.visible))
  const names=['P1','Vector','Nova']
  const query='?driver=Nova'
  assert.equal(defaultDriver({names},query),2)
  assert.equal(defaultDriver({names},'?driver=missing'),1)
  assert.equal(defaultDriver({names,humans:1},query),0)
  assert.equal(defaultDriver({names,human_seats:2},query),0)
  assert.deepEqual(gridColors([...names].reverse()),gridColors(names).reverse())
  const cars=[{finish:12,penalty_s:5},{finish:15},{flag:'RETIRED'}]
  assert.equal(liveResults({names,frames:[{cars}],header:{}},[2,3,1]),
    '完赛顺序　Vector 15.000 s　P1 17.000 s (罚+5s)　Nova DNF')
}
for(const [energy_kj,pct] of [[800,100],[799.9,99],[400,50],[48,6],[0,0]]){
  assert.equal(powerStatus({attack_ticks:0,energy_kj}).percent,pct)
}
assert.deepEqual(interventions({scrub:.15,reasons:[]}),[])
assert.deepEqual(interventions({scrub:.15,reasons:['traction_recovery']}),['牵引恢复'])
assert.deepEqual(interventions({scrub:.15,reasons:['slip']}),['轮胎侧滑'])
{
  const signal={style:{}},penalty={}
  const car={race_flag:'GREEN',strikes:0}
  const frame={cars:[car,car],control:{incidents:[],reviews:[
    {seat:1,other:0,decision:'racing_incident'}]}}
  sportingFlags(frame,frame,0,String,signal,penalty)
  assert.equal(signal.hidden,true)
  assert.match(penalty.textContent,/比赛接触 · 不处罚/)
  frame.control.reviews=[]
  frame.control.incidents=[{s:350,seat:1,reason:'stopped'}]
  sportingFlags(frame,frame,0,String,signal,penalty)
  assert.equal(signal.hidden,true)
  assert.equal(penalty.hidden,true)
  for(const [flag,reason,text] of [['BLACK_WHITE','slow_driving','黑白旗 · 持续慢驶'],
    ['BLACK','slow_driving','黑旗 · 持续慢驶'],['RETIRED','race_time_limit','比赛时间到 · 未完赛']]){
    sportingFlags({...frame,cars:[{...car,flag,reason},car]},frame,0,String,signal,penalty)
    assert.equal(penalty.textContent,'0　'+text)
  }
}
{
  const old={lane:'TRACK',s:32469.376,v:95.005/3.6,strikes:0,penalty_s:0,race_flag:'GREEN'}
  const car={...old,lane:'IN',s:32472.046,v:97.188/3.6,pit:{line:32706},strikes:1,reason:'pit_speed',penalty_s:5}
  const prior={turn:6747,cars:[old]},entry={turn:6748,cars:[car],control:{incidents:[]}}
  const lane={entry:-235,limit:80/3.6},banner={}
  sportingFlags(entry,prior,0,String,{style:{}},banner,[entry],lane)
  assert.match(banner.textContent,/入口超速 96\.3 km\/h · 限速 80 km\/h \+5 s/)
  sportingFlags(entry,{...prior,turn:6738},0,String,{style:{}},banner,[entry],lane)
  assert.doesNotMatch(banner.textContent,/96\.3/)
  assert.equal(pitStatus(car),'进站 · 待罚 5s')
  const stop={...car,lane:'SERVICE',pit:{serving:26,wait:25}}
  assert.equal(pitStatus(stop,true),'停罚 2.6s')
  assert.equal(pitStatus(stop),'维修区超速 · 停罚剩 2.6s，随后换胎')
  assert.equal(pitStatus({...stop,penalty_s:0,pit:{serving:0,wait:25}}),'换胎 2.5s')
}
const lengths={...additions,shanghai:5451,monaco:3337,barcelona:4657,miami:5412}
const xyz=(a,i=0)=>new V().fromArray(a,i)
{
  const car={race_flag:'GREEN',strikes:0,penalty_s:0}
  const prior={cars:[car],control:{vsc:false,incidents:[]}}
  const signal={style:{}},penalty={}
  for(const [reason,seconds,label] of [['squeeze',5,'持续挤压'],['rear_end',10,'追尾']]){
    const frame={...prior,cars:[{...car,reason,strikes:1,penalty_s:seconds}]}
    sportingFlags(frame,prior,0,()=>'A',signal,penalty)
    assert.ok(signal.hidden && !penalty.hidden)
    assert.equal(penalty.textContent,'A　'+label+' +'+seconds+' s')
  }
}
{
  const car=new Group()
  for(const name of ['BODY','STEER_BASE','WHEEL_LF','WHEEL_RF','WHEEL_LR','WHEEL_RR',
    'WING_REAR_1','WING_REAR_2','FRONTWINGMOVING_FL_1','FRONTWINGMOVING_FL_2',
    'FRONTWINGMOVING_FR_1','FRONTWINGMOVING_FR_2']){
    const node=new Group()
    node.name=name
    node.position.y=.3
    car.add(node)
  }
  const design=JSON.parse(await readFile('tracks/designs/astra.json','utf8'))
  design.front_wing.angle=28
  rig(car,design)
  const a={s:0,v:50,left:0,lateral_v:0,steer:.03,yaw:.1}
  const state=motion(a,{...a,s:5,yaw:.2},.1,.5)
  place(car,{p:new V(),forward:new V(0,0,1),left:new V(1,0,0)},state)
  assert.ok(Math.abs(car.rotation.y-.15)<1e-8)
  assert.ok(Math.abs(car.parts.wings[2].rotation.x-Math.PI/18)<1e-8)
  for(const sign of [-1,1]){
    const from={...a,yaw:sign*6.1292,yaw_rate:sign*7.04}
    const reset=motion(from,{...a,yaw:0,yaw_rate:0},.4,.5)
    assert.ok(Math.abs(reset.yaw-from.yaw)<.08)
    const crossing=motion({...a,yaw:sign*3.1},{...a,yaw:-sign*3.1},.1,.5)
    assert.ok(Math.abs(crossing.yaw-sign*Math.PI)<1e-8)
    const spin=motion({...a,yaw:0,yaw_rate:sign*4},{...a,yaw:sign*4,yaw_rate:sign*4},1,.5)
    assert.equal(spin.yaw,sign*2)
  }
  // 阿布扎比 T9 反打，保留采样点及横向轨迹。 Abu Dhabi T9 countersteer, no overshoot or path edits.
  const bend={length:100,samples:[[0,0,0,0,0,0,0,0,.0146],[50,0,0,0,0,0,0,0,.0146]]}
  const start={s:97,left:2.398,v:29.165,lateral_v:.585,yaw:.223,yaw_rate:.634}
  const end={s:103,left:2.404,v:28.731,lateral_v:-.796,yaw:-.005,yaw_rate:-1.405}
  for(let j=0;j<=12;j++){
    const t=j/12,frame=motion(start,end,.2,t,bend)
    const linear=motion(start,end,.2,t)
    assert.equal(frame.left,linear.left)
    assert.equal(frame.s,linear.s)
    assert.ok(frame.yaw>=end.yaw-1e-9&&frame.yaw<=start.yaw+1e-9)
    if(j===1)assert.ok(start.yaw-frame.yaw<.004)
    if(!j||j===12)assert.ok(Math.abs(frame.yaw-(j?end:start).yaw)<1e-9)
  }
  const compressed={...a,stroke_mm:[14,22,-2,6]}
  const pitch=motion({...a,stroke_mm:[0,0,0,0]},compressed,.1,.5)
  place(car,{p:new V(),forward:new V(0,0,1),left:new V(1,0,0)},pitch)
  assert.ok(car.parts.body.rotation.x>0&&car.parts.body.rotation.z>0)
  assert.ok(Math.abs(car.parts.body.position.y+.005)<1e-8)
  const pose=motion({...compressed,heave:0,pitch:0,roll:0},{...compressed,heave:.02,pitch:.01,roll:-.02},.1,.5)
  place(car,{p:new V(),forward:new V(0,0,1),left:new V(1,0,0)},pose)
  assert.equal(car.parts.body.rotation.z,-.01)
  assert.equal(car.parts.body.rotation.x,.005)
  const lifted={...a,steer:0,wheel_angle:[0,0,0,0],wheel_z:[0,0,0,0],wheel_speed:[0,20,30,40]}
  const liftedEnd={...lifted,s:5,wheel_angle:[0,2,3,4],wheel_z:[.06,0,0,0]}
  const point={p:new V(),forward:new V(0,0,1),left:new V(1,0,0)}
  for(let i=0;i<2;i++){
    place(car,point,motion(lifted,liftedEnd,.1,.5))
    car.parts.wheels.forEach((w,j)=>{
      const angle=liftedEnd.wheel_angle[j]/2
      const direction=new V(0,1,0).applyQuaternion(w.quaternion)
      assert.ok(direction.distanceTo(new V(0,Math.cos(angle),Math.sin(angle)))<1e-8)
    })
    assert.ok(Math.abs(car.parts.wheels[0].position.y-.33)<1e-8)
  }
  const side={...liftedEnd,roll:Math.PI/2,pitch:0,heave:-.7,steer:0,wheel_z:[1.8,.18,1.8,.18]}
  place(car,point,motion(side,side,.1,.5))
  assert.ok(Math.abs(car.parts.body.position.y-.99)<1e-8)
  assert.ok(Math.abs(car.parts.wheels[0].position.y-1.8)<1e-8)
  assert.ok(Math.abs(car.parts.wheels[0].rotation.z-Math.PI/2)<1e-8)
  place(car,point,pose)
  assert.equal(car.parts.body.position.x,0)
  assert.equal(car.parts.wheels[0].position.x,0)
  assert.equal(car.parts.wheels[0].position.y,.3)
  assert.equal(motion({s:0,left:0},{s:5,left:0},.1,.5).yaw,null)
  const fresh={...liftedEnd,part_damage:[0,0,0,0,0,0],wheel_steer:[.2,.17,.001,-.001],
    camber:[-.03,-.03,-.02,-.02],wheel_dx:[.003,.004,0,0],wheel_dy:[.01,-.01,0,0]}
  const hit={...fresh,part_damage:[1,0,0,0,1,0],
    fragments:['front_wing','RL'].map(part=>({part,p:[1,2,.5],v:[25,.5,0],age:.04,ground:0}))}
  place(car,point,motion(fresh,hit,.1,.3))
  assert.ok(car.parts.wheels[2].visible&&car.parts.wings[2].visible)
  place(car,point,motion(fresh,hit,.1,.9))
  assert.ok(!car.parts.wheels[2].visible&&!car.parts.wings[2].visible)
  assert.ok(car.parts.wings[0].visible&&car.parts.wheels[3].visible)
  assert.equal(car.parts.debris.size,2)
  const debris=car.parts.debris.get('RL')
  assert.ok(debris.visible&&Number.isFinite(debris.position.y))
  place(car,point,motion(fresh,hit,.1,.2))
  assert.ok(car.parts.wheels[2].visible&&car.parts.wings[2].visible&&!debris.visible)
  releaseCar(car)
  assert.equal(debris.parent,null)
  place(car,point,pose)
  car.parts.body.add(car.parts.steering)
  car.parts.steering.position.set(0,.596,.474)
  car.parts.steering.rotation.z=0
  seatDriver(car)
  const other=car.clone(), helmet=car.getObjectByName('Helmet')
  const animate=bindDriver(car)
  assert.equal(helmet.parent,car.parts.body)
  assert.equal(car.getObjectByName('Gloves').parent,car.parts.steering)
  assert.equal(other.getObjectByName('Helmet').geometry,helmet.geometry)
  animate({ax:0,ay:0})
  const forearm=car.getObjectByName('Fore1'),rest=forearm.position.clone()
  car.parts.steering.rotation.z=.8
  animate({ax:-15,ay:20})
  assert.ok(helmet.rotation.x>0&&helmet.rotation.y>0)
  assert.equal(other.getObjectByName('Helmet').rotation.y,0)
  assert.ok(forearm.position.distanceTo(rest)>.03)
  car.parts.steering.rotation.z=0
  animate({ax:0,ay:0})
  assert.deepEqual(forearm.position,rest)
}
{
  const car=new Group(),body=new Mesh(),stripe=new Mesh(),shadow=new Mesh()
  shadow.name='GroundShadow'
  body.castShadow=true
  body.renderOrder=-1
  car.stripes=stripe.material
  car.add(body,stripe,shadow)
  const other=car.clone(),original=body.material
  const compiled=[]
  const renderer={compile(root){compiled.push([root.ghost.active,body.material,body.children.length])}}
  prepareGhostCars(renderer,null,null,[car])
  const tint=car.ghost.materials.get(original)
  assert.deepEqual(compiled,[[true,tint,1],[false,original,0]])
  assert.equal(body.material,original)
  pitGhost(car,'grip-9',undefined,true)
  assert.equal(body.material,tint)
  prepareGhostCars(renderer,null,null,[car])
  assert.equal(body.material,tint)
  assert.equal(body.children.length,1)
  assert.throws(()=>prepareGhostCars({compile(){throw Error('compile failed')}},null,null,[car]),/compile failed/)
  assert.equal(car.ghost.active,true)
  assert.equal(body.material.opacity,.45)
  pitGhost(car,'grip-9','TRACK',false)
  assert.equal(body.material,original)
  for(const physics of [undefined,'grip-1','grip-2']){
    pitGhost(car,physics,'SERVICE')
    assert.equal(body.material,original)
  }
  for(const physics of ['grip-3','grip-4','grip-5','grip-6','grip-7','grip-8','grip-9','grip-10','grip-11','grip-12','grip-13','grip-14','grip-15','grip-16','grip-17','grip-18','grip-19','grip-20']){
    for(const lane of ['IN','SERVICE','OUT','SERVICE']){
      pitGhost(car,physics,lane)
      assert.equal(other.children[0].material,original)
      assert.equal(original.opacity,1)
      assert.equal(body.material.opacity,.45)
      assert.ok(body.material.transparent&&!body.material.depthWrite&&!body.castShadow)
      assert.equal(body.children.length,1)
      assert.ok(!body.children[0].material.colorWrite&&body.children[0].material.depthWrite)
      assert.equal(shadow.visible,false)
      car.stripes.color.setHex(0xff5959)
      assert.equal(stripe.material.color.getHex(),0xff5959)
    }
    pitGhost(car,physics,'TRACK')
    assert.equal(body.material,original)
    assert.equal(body.children.length,0)
    assert.equal(body.renderOrder,-1)
    assert.ok(body.castShadow&&shadow.visible&&!stripe.castShadow)
    assert.equal(stripe.material,car.stripes)
  }
  let released=0
  for(const m of car.ghost.materials.values())m.addEventListener('dispose',()=>released++)
  releaseCar(car)
  assert.equal(released,2)
  console.log('Pit ghost transitions, shared materials and legacy replays OK')
}
{
  const idle=[],buffers=new Set()
  globalThis.window={requestIdleCallback:callback=>idle.push(callback)}
  let draws=0,current=null
  const shadows=shadowAtlas({
    capabilities:{maxTextureSize:2048},
    getRenderTarget:()=>current,
    setRenderTarget:target=>{current=target},
    render(){
      draws++
      buffers.add(current)
    }
  })
  const material=new MeshStandardMaterial(),shader={...ShaderLib.standard,uniforms:{}}
  for(const distance of [9,18,27.4,54]){
    const {span,lead}=shadows.closeView(distance)
    assert.ok(distance<shadows.range.x && shadows.range.x<shadows.range.y)
    assert.ok(shadows.range.y+lead<span)
  }
  assert.equal(shadows.closeView(null),null)
  assert.deepEqual(shadows.range.toArray(),[52,82])
  shadows.receive(material)
  material.onBeforeCompile(shader)
  assert.match(shader.fragmentShader,/aifShadow\( getShadow\( directionalShadowMap/)
  const circuit={model:new Group(),t:{length:1100,samples:Array.from({length:55},(_,j)=>[j*20,j*20,0,0])}}
  const preview=s=>shadows.prepare(circuit,s,new V(1,2,1).normalize(),false)
  preview(0)
  idle.shift()({timeRemaining:()=>0})
  assert.equal(draws,1)
  preview(30)
  idle.shift()({timeRemaining:()=>8})
  assert.equal(draws,2)
  preview(221)
  assert.equal(draws,2)
  preview(880)
  assert.equal(draws,3)
  assert.equal(buffers.size,2)
  assert.equal(current,null)
  let disposed=0
  for(const target of buffers)target.addEventListener('dispose',()=>disposed++)
  shadows.reset({...circuit})
  for(const job of idle)job({timeRemaining:()=>9})
  assert.equal(disposed,2)
  assert.equal(draws,3)
  delete globalThis.window
  console.log('Shadow preload, idle skip, reuse and disposal OK')
}
{
  const t=JSON.parse(await readFile('tracks/abudhabi.json','utf8'))
  const {portal,open}=t.pitUnderpass
  const pit={entry:-160,exit:530,side:-1,boxes:[-82],geometry:{bend:80}}
  const {makeModel:hd}=await import('../circuit-hd/model.mjs')
  function checkPassage(batches){
    checkRoadClearance(t,batches)
    if(batches.has('NightGround')){
      const windows=batches.get('YasWindows')
      assert.ok(windows?.uv.length&&windows.uv.length*3===windows.xyz.length*2)
      const [,x,y,z]=t.samples[Math.round(4370*t.samples.length/t.length)]
      const ray=new Ray(new V(x,y,z),new V(0,1,0))
      const layers=new Map()
      for(const {key,xyz,indices} of batches.values()){
        if(!['Violet','DarkGlass'].includes(key))continue
        const point=i=>new V().fromArray(xyz,indices[i]*3)
        for(let i=0;i<indices.length;i+=3){
          const hit=ray.intersectTriangle(point(i),point(i+1),point(i+2),false,new V())
          if(hit)layers.set(key,Math.min(layers.get(key)??Infinity,hit.y-y))
        }
      }
      assert.ok(layers.get('DarkGlass')-layers.get('Violet')>.2,'Hotel soffit overlaps the LED strip')
    }
    // 地面封板不可穿过隧道任一侧。 Check both covered shoulders for vertical terrain skirts.
    const land=batches.get('NightGround')??batches.get('Urban')
    const xyz=land.xyz
    const walls=new Set()
    const key=(x,z)=>Math.round(x*100)+','+Math.round(z*100)
    for(let i=0;i<xyz.length;i+=12){
      if(xyz[i+1]-xyz[i+10]>4)walls.add(key(xyz[i],xyz[i+2]))
    }
    assert.ok(walls.size>100)
    for(const [s,x,,z,tx,,tz,w] of t.samples){
      if(s<portal||s>=open)continue
      for(const side of [-1,1]){
        const offset=side*(w+7.74)/Math.hypot(tx,tz)
        assert.ok(!walls.has(key(x+tz*offset,z-tx*offset)), 'Yas tunnel intrusion at '+s)
      }
    }
  }
  makeModel(t,pit,true,checkPassage)
  hd(t,pit,true,true,checkPassage)
}
// 每个断面的车道净空与景物三角面相交测试。 Test scenery against a local clearance box at each sample.
function checkRoadClearance(track,batches){
  const cells=new Map(),tile=x=>Math.floor(x/24)
  for(const row of track.samples){
    const key=tile(row[1])*1024+tile(row[3])
    if(!cells.has(key))cells.set(key,[])
    cells.get(key).push(row)
  }
  const tri=new Triangle(),box=new Box3(new V(0,.15,-1.05),new V(0,4,1.05))
  const margin=Math.max(...track.samples.map(r=>r[7]))+2
  const empty=[]
  for(const [name,{xyz:p}] of batches){
    for(let i=0;i<p.length;i+=12){
      let x0=Infinity,x1=-Infinity,z0=Infinity,z1=-Infinity
      for(let j=i;j<i+12;j+=3){
        x0=Math.min(x0,p[j]);x1=Math.max(x1,p[j])
        z0=Math.min(z0,p[j+2]);z1=Math.max(z1,p[j+2])
      }
      for(let a=tile(x0-margin);a<=tile(x1+margin);a++)for(let b=tile(z0-margin);b<=tile(z1+margin);b++){
        for(const [s,x,y,z,tx,,tz,w] of cells.get(a*1024+b)??empty){
          if(x<x0-margin||x>x1+margin||z<z0-margin||z>z1+margin)continue
          const local=(q,j)=>q.set((p[j]-x)*tz-(p[j+2]-z)*tx,p[j+1]-y,(p[j]-x)*tx+(p[j+2]-z)*tz)
          box.min.x=-w;box.max.x=w
          local(tri.a,i);local(tri.b,i+3);local(tri.c,i+6)
          if(box.intersectsTriangle(tri))assert.fail(name+' intrudes onto road at '+s)
          local(tri.b,i+9)
          if(box.intersectsTriangle(tri))assert.fail(name+' intrudes onto road at '+s)
        }
      }
    }
  }
}

for(const [id,len] of Object.entries(lengths)){
  const t=JSON.parse(await readFile('tracks/'+id+'.json')), rows=t.samples
  const glb=makeModel(t)
  const path='tracks/'+id+'.glb'
  if(existsSync(path)){
    const stored=await readFile(path)
    assert.ok(glb.equals(stored)||makeModel(t,null,false).equals(stored),id+' GLB differs from generated model')
  }
  assert.equal(glb.readUInt32LE(8),glb.length)
  const bin=28+glb.readUInt32LE(12)
  const doc=JSON.parse(glb.toString('utf8',20,bin-8))
  assert.equal(doc.extras.length,len)
  assert.deepEqual(doc.extras.checkpoints,t.checkpoints)
  assert.ok(doc.meshes.some(m=>m.name==='Checkpoint'))
  const rails=doc.meshes.find(m=>m.name==='Guardrail')
  assert.equal(doc.accessors[rails.primitives[0].attributes.POSITION].count,rows.length*2*3*2*4)
  assert.equal(t.checkpoints.length,t.turns.length*3)
  assert.equal(t.sectors.reduce((a,b)=>a+b),len)
  assert.equal(t.length,len)
  assert.equal(t.grid.length,22)
  const {meters,edges}=checkLayout(t)
  for(const mesh of doc.meshes){
    const attr=mesh.primitives[0].attributes
    const view=doc.bufferViews[doc.accessors[attr.POSITION].bufferView]
    const p=new Float32Array(glb.buffer,glb.byteOffset+bin+view.byteOffset,view.byteLength/4)
    assert.ok(p.every(Number.isFinite))
    if(mesh.name==='Asphalt'){
      assert.equal(p.length,rows.length*12)
      for(let j=0;j<rows.length;j++){
        const [a,b]=edges[j]
        assert.ok(xyz(p,j*12).distanceTo(a)<.001&&xyz(p,j*12+9).distanceTo(b)<.001)
        assert.ok(xyz(p,j*12+3).distanceTo(edges[(j+1)%rows.length][0])<.001)
        assert.ok(xyz(p,j*12+6).distanceTo(edges[(j+1)%rows.length][1])<.001)
      }
    }
  }
  console.log(id,meters.toFixed(3),'m / GLB edges match JSON')
}
if(process.argv[2]){
  const dir=process.argv[2]+'/回放/'
  const seats={}
  for(const file of await readdir(dir)){
    if(!file.endsWith('.json.gz'))continue
    const {header,names,result,frames}=JSON.parse(gunzipSync(await readFile(dir+file)))
    const id=header.track
    assert.ok(['sprint-4','sprint-5','sprint-6','sprint-7','sprint-8'].includes(header.rules))
    for(const [i,bot] of result.bots.entries()){
      assert.ok(!bot.dead&&!bot.faults.length)
      const k=id+'-'+names[i]
      ;(seats[k]??=new Set()).add(i)
      const car=frames.at(-1).cars[i]
      if(['grip-9','grip-10','grip-11','grip-12','grip-13','grip-14','grip-15','grip-16','grip-17','grip-18','grip-19','grip-20'].includes(header.physics)){
        // 成绩止于计时线，画面继续到靠边停车。 Score the crossing and verify the physical runout separately.
        const official=result.stats.cars[i]
        assert.equal(official.s,lengths[id])
        assert.equal(official.finish,car.finish)
        assert.deepEqual(official.splits,car.splits)
        const crossing=frames.findIndex(f=>f.cars[i].finish!=null)
        assert.ok(crossing>0&&crossing<frames.length-1)
        assert.ok(frames[crossing-1].cars[i].s<lengths[id]&&frames[crossing].cars[i].s>=lengths[id])
        assert.ok(frames.slice(crossing).every(f=>f.cars[i].ghost&&f.cars[i].finish===official.finish))
        assert.ok(car.s>lengths[id]&&car.v===0&&Math.abs(car.left)>2)
      }else assert.equal(car.s,lengths[id])
      assert.equal(car.passed,header.checkpoints.length)
      assert.equal(car.misses,0)
      assert.equal(car.splits.length,3)
      assert.equal(car.finish,car.splits[2])
      assert.ok(car.splits[0]<car.splits[1]&&car.splits[1]<car.finish)
      for(let j=1;j<frames.length;j++){
        const d=frames[j].cars[i].s-frames[j-1].cars[i].s
        assert.ok(d>=0&&d<=12.000001)
        const current=frames[j].cars[i]
        assert.equal(current.passed,header.checkpoints.filter(cp=>cp.s<=current.s).length)
      }
    }
  }
  assert.equal(Object.keys(seats).length,12)
  assert.ok(Object.values(seats).every(s=>s.size===3))
  console.log('4 tracks × 3 seats × 3 drivers: all finished, no bot faults')
}
