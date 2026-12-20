import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import * as T from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {MeshoptDecoder} from 'three/addons/libs/meshopt_decoder.module.js'
import {bindDetail,updateDetail,bindRearLights,updateRearLights} from './car-detail.js'
import {pitGhost,rig,place,releaseCar} from './motion.js'
import {alignRaceWrap,unwrapRaceCar} from '../paint.js'
import {autumn,panelRect} from '../itasha/autumn.js'

// 几何回归不依赖浏览器图片解码。 Skip image decoding for headless geometry checks.
globalThis.self=globalThis
const loader=new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
loader.register(parser=>({name:'geometryOnly',beforeRoot(){
  parser.json.materials=parser.json.materials.map(({name})=>({name}))
}}))
function count(car){
  let n=0
  car.traverseVisible(o=>{if(o.isMesh)n+=o.geometry.index.count/3})
  return n
}

function checkWrap(mesh){
  const art=mesh.clone()
  art.geometry=mesh.geometry.clone()
  alignRaceWrap(art,false)
  alignRaceWrap(mesh,true)
  const {position:p,uv}=mesh.geometry.attributes
  const artwork=art.geometry.attributes.uv
  const seen=new Set()
  for(let i=0;i<p.count;i++){
    const x=p.getX(i),y=p.getY(i),z=p.getZ(i)
    if(Math.abs(x)<.22||Math.abs(x)>.55||y<.37||y>.51)continue
    const number=z> -1.03&&z<-.81,label=z>.75&&z<.88
    if(!number&&!label)continue
    const u=uv.getX(i)*3072
    const left=number?1060:245
    assert.ok(Math.abs(u-(x>0?left:3072-left))<65)
    assert.ok(Math.abs(artwork.getX(i)*3072-(number?2130:475))<175)
    seen.add((number?'number':'name')+Math.sign(x))
  }
  assert.equal(seen.size,4)
  // A triangle must not interpolate across the base swatch into a printed island.
  for(const g of [mesh.geometry,art.geometry]){
    const {uv}=g.attributes,idx=g.index.array
    // The nose number is rotated on the atlas. Check both axes from the front.
    const quadrants=new Set()
    for(let i=0;i<p.count;i++){
      const x=p.getX(i),z=p.getZ(i)-2.08
      if(p.getY(i)<.45||Math.abs(x)<.01||Math.abs(x)>.065||Math.abs(z)<.025||Math.abs(z)>.125)continue
      assert.ok((uv.getX(i)*3072-562)*z>0&&(uv.getY(i)*2048-1650)*x<0)
      quadrants.add(Math.sign(x)+2*Math.sign(z))
    }
    assert.equal(quadrants.size,4)
    for(let i=0;i<idx.length;i+=3)for(let j=0;j<3;j++){
      const a=idx[i+j],b=idx[i+(j+1)%3]
      assert.ok(Math.abs(uv.getX(a)-uv.getX(b))<.12&&Math.abs(uv.getY(a)-uv.getY(b))<.12)
    }
  }
  art.geometry.dispose()
}

function checkAutumn(source){
  const car=source.clone(),stock=source.getObjectByName('BODY_1').geometry
  const original=stock.attributes.uv.array.slice()
  unwrapRaceCar(car,autumn)
  // Projecting an optional private skin must not change the shared race car.
  const shell=car.getObjectByName('BODY_1')
  assert.notEqual(shell.geometry,stock)
  assert.deepEqual(stock.attributes.uv.array,original)
  assert.equal(count(source),count(car))
  const {position:p,uv}=shell.geometry.attributes
  const hit=new Set()
  for(let i=0;i<p.count;i++){
    const x=p.getX(i),y=p.getY(i),z=p.getZ(i),s=Math.sign(x)
    const a=uv.getX(i)*autumn.width,b=uv.getY(i)*autumn.height
    assert.ok(Number.isFinite(a)&&Number.isFinite(b)&&a>0&&a<autumn.width&&b>0&&b<autumn.height)
    if(Math.abs(x)>.28&&y>.37&&y<.53&&z<-.47&&z>-1.12){
      assert.ok(a>=panelRect[0]&&a<=panelRect[0]+panelRect[2])
      assert.ok(b>=panelRect[1]&&b<=panelRect[1]+panelRect[3])
      hit.add('portrait'+s)
    }
    if(z>.68&&z<.87&&Math.abs(x)>.22&&Math.abs(x)<.56&&y>.43&&y<.5){
      assert.ok(Math.abs(a-(3570+(.78-z)*s*1080))<1,JSON.stringify({x,y,z,a,b}))
      assert.ok(Math.abs(b-(1132-y*1000))<1)
      hit.add('word'+s)
    }
    if(z>1.99&&z<2.16&&y>.46&&Math.abs(x)<.06){
      assert.ok(Math.abs(a-575)<95&&Math.abs(b-1650)<60)
      hit.add('nose')
    }
  }
  assert.equal(hit.size,5)
  const flap=car.getObjectByName('WING_REAR_2').geometry.attributes.uv
  for(let i=0;i<flap.count;i++){
    assert.ok(flap.getY(i)*autumn.height>2080&&flap.getY(i)*autumn.height<2426)
  }
  // At full constructor width the movable rear wing used to cut through
  // the side number. Keep the span inside the plates at either DRS angle.
  const rear={width:1.2,angle:14,chord:.48}
  rig(car,{suspension:{ride_height:.044},rear_wing:rear,front_wing:{width:1.99,chord:.36,angle:11}})
  for(const part of car.parts.wings.slice(0,2)){
    for(const angle of [part.userData.trim,part.userData.trim-.27]){
      part.rotation.x=angle
      const span=new T.Box3().setFromObject(part,true)
      assert.ok(Math.max(-span.min.x,span.max.x)<.507)
    }
  }
  assert.equal(rear.width,1.2)
  bindDetail(car)
  const detail=car.detailParts.find(part=>part.mesh===shell)
  for(const level of [detail.mid,detail.far])assert.equal(level.attributes.uv,uv)
}

function checkLamps(car){
  const mesh=car.getObjectByName('BODY_6')
  assert.ok(mesh.visible)
  assert.equal(car.getObjectByName('RearLights'),undefined)
  const {position:p,rainLight:glow}=mesh.geometry.attributes
  const bulbs=[0,0,0]
  for(const i of new Set(mesh.geometry.index.array)){
    if(!glow.getX(i))continue
    const x=p.getX(i),y=p.getY(i)
    assert.ok(p.getZ(i)<-2.64)
    if(Math.abs(x)<.1){
      assert.ok(Math.hypot(x/.026,(y-.311)/.052)>1)
      bulbs[1]++
    }else{
      assert.ok(Math.abs(Math.abs(x)-.567)<.01&&y>.71&&y<.9)
      if(glow.getY(i)>.04)bulbs[x<0?0:2]++
    }
  }
  assert.ok(bulbs[1]>24)
  assert.equal(bulbs[0],13)
  assert.equal(bulbs[2],13)
}

for(const file of ['chassis-low.glb','08/s01.glb','09/s01.glb']){
  const bytes=await readFile('assets/'+file)
  const {scene}=await loader.parseAsync(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.length),'')
  scene.updateMatrixWorld(true)
  if(file==='chassis-low.glb'){
    checkAutumn(scene)
    checkWrap(scene.getObjectByName('BODY_1'))
  }
  const cars=Array.from({length:22},(_,i)=>{
    const car=scene.clone()
    bindDetail(car)
    rig(car)
    place(car,{p:new T.Vector3(0,0,i*10),forward:new T.Vector3(0,0,1),left:new T.Vector3(1,0,0),curve:.01},
      {speed:10,side:0,travel:14,ax:0,ay:0,wing:1})
    assert.ok(car.parts.wheels.every(w=>Number.isFinite(w.rotation.x)))
    return car
  })
  const cam=new T.PerspectiveCamera(55,1,.1,500)
  const full=count(cars[0])
  updateDetail(cars,cam)
  const counts=cars.slice(0,3).map(count)
  assert.equal(full,counts[0])
  assert.ok(full>500000&&counts[1]<full*.42&&counts[2]<full*.1)
  const shell=cars.map(c=>c.getObjectByName('BODY_1').geometry)
  for(const g of shell.slice(1,3)){
    assert.equal(g.attributes.normal,shell[0].attributes.normal)
    assert.equal(g.attributes.uv,shell[0].attributes.uv)
    assert.notEqual(g.index,shell[0].index)
  }
  assert.equal(cars[2].getObjectByName('BODY_1').geometry,cars[3].getObjectByName('BODY_1').geometry)
  assert.ok(count(cars[10])<counts[2]*.75)
  assert.equal(shell[10],shell[11])
  assert.equal(shell[10].attributes.position,shell[0].attributes.position)
  console.log(file,counts,'22 cars',cars.reduce((n,c)=>n+count(c),0))
  const car=cars[0]
  const optics=car.getObjectByName('BODY_6'),original=optics.material
  bindRearLights(car)
  assert.equal(count(car),full)
  assert.notEqual(optics.material,original)
  assert.equal(cars[1].getObjectByName('BODY_6').material,original)
  const shader={...T.ShaderLib.standard,uniforms:{}}
  optics.material.onBeforeCompile(shader)
  assert.match(shader.fragmentShader,/totalEmissiveRadiance\+=vRainLight/)
  assert.equal(shader.uniforms.rainPower,car.rearLights.power)
  for(const [time,on] of [[0,true],[1.999,true],[2,false],[3.999,false],[4,true],[6,false],[1,true]]){
    updateRearLights([car],time,true,true)
    assert.equal(car.rearLights.visible,on)
    assert.equal(shader.uniforms.rainPower.value>0,on)
    assert.equal(count(car),full)
  }
  const rain=shader.uniforms.rainPower.value
  updateRearLights([car],3,false,true)
  assert.ok(car.rearLights.visible&&car.rearLights.power.value>0&&car.rearLights.power.value<rain)
  updateRearLights([car],0,false,false)
  assert.ok(!car.rearLights.visible)
  pitGhost(car,null,null,true)
  for(const z of [100,40,10,0]){
    cam.position.z=z
    updateDetail(cars,cam)
    checkLamps(car)
    for(const {mesh,depth} of car.ghost.parts)if(depth)assert.equal(depth.geometry,mesh.geometry)
  }
  pitGhost(car,null,null,false)
  assert.equal(count(car),full)
  releaseCar(car)
  assert.equal(optics.material,original)
}
