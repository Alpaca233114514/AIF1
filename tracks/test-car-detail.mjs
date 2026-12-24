import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import * as T from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {MeshoptDecoder} from 'three/addons/libs/meshopt_decoder.module.js'
import {bindDetail,updateDetail,bindRearLights,updateRearLights} from './car-detail.js'
import {pitGhost,rig,place,releaseCar} from './motion.js'
import {arenaTyres,bindTyres} from './tyre-wear.js'
import {tyreView} from './camera.js'
import {alignRaceWrap,separateWrapUV,racePaint,finishSill,unwrap,unwrapRaceCar} from '../paint.js'
import {autumn,panelRect} from '../itasha/autumn.js'

// 几何回归不依赖浏览器图片解码。 Skip image decoding for headless geometry checks.
globalThis.self=globalThis
const loader=new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
loader.register(parser=>({name:'geometryOnly',beforeRoot(){
  parser.json.materials=parser.json.materials.map(m=>
    m.name==='AIF1_Wrap'&&!m.pbrMetallicRoughness?.baseColorTexture?m:{name:m.name})
}}))
function count(car){
  let n=0
  car.traverseVisible(o=>{if(o.isMesh)n+=o.geometry.index.count/3})
  return n
}

function checkPaint(mesh){
  const source=mesh.material,map=new T.Texture()
  const tint=source.color.clone(),wrap=racePaint(source,map),solid=racePaint(source,null,0x3589ca)
  assert.equal(wrap.map,map)
  assert.equal(wrap.color.getHex(),0xffffff)
  assert.equal(solid.color.getHex(),0x3589ca)
  assert.equal(solid.map,null)
  assert.equal(source.map,null)
  assert.ok(source.color.equals(tint))
  for(const m of [wrap,solid]){
    assert.ok(m.isMeshPhysicalMaterial&&m.vertexColors)
    assert.equal(m.specularIntensity,source.specularIntensity)
    assert.ok(m.clearcoat>=source.clearcoat&&m.clearcoat<=1)
    assert.ok(m.clearcoatRoughness>0&&m.clearcoatRoughness<m.roughness&&m.roughness<source.roughness)
  }
  const original=wrap.onBeforeCompile
  finishSill(wrap)
  assert.equal(wrap.onBeforeCompile,original)
  map.userData.racePanels=true
  wrap.onBeforeCompile=shader=>{shader.shadow=true}
  finishSill(wrap)
  const shader={...T.ShaderLib.physical}
  wrap.onBeforeCompile(shader)
  assert.ok(shader.shadow)
  assert.match(shader.fragmentShader,/material\.clearcoat\*=1\.-sill/)
  const custom=mesh.clone()
  unwrap(custom)
  const a=mesh.geometry,b=custom.geometry
  assert.equal(b.attributes.color.count,b.attributes.position.count)
  for(let i=0;i<a.index.count;i+=103){
    const old=a.attributes.color.getX(a.index.getX(i))
    assert.ok(Math.abs(old-b.attributes.color.getX(b.index.getX(i)))<1e-6)
  }
  b.dispose()
}

// Check the actual open edges, not just UV deltas within each triangle. The
// outer rail used to cross the sawtooth seam while all edge deltas still passed.
function checkNose(g){
  const {position:p,uv}=g.attributes,idx=g.index.array
  const edges=new Set()
  for(let i=0;i<idx.length;i+=3){
    if(uv.getX(idx[i])*3072>=1880||uv.getY(idx[i])*2048<=1280)continue
    for(let j=0;j<3;j++){
      const a=idx[i+j],b=idx[i+(j+1)%3]
      const edge=Math.min(a,b)*p.count+Math.max(a,b)
      if(!edges.delete(edge))edges.add(edge)
    }
  }
  const sides=new Set()
  for(const edge of edges)for(const i of [Math.floor(edge/p.count),edge%p.count]){
    const x=p.getX(i),z=p.getZ(i)
    if(Math.abs(x)<.09||z<.96||z>2.55)continue // skip centre and service hatch
    const offset=(1650-uv.getY(i)*2048)*Math.sign(x)
    assert.ok(offset>228+12&&offset<360,'Nose stripe clipped at '+[x,z])
    sides.add(Math.sign(x))
  }
  assert.equal(sides.size,2)
}

function checkWrap(mesh){
  checkPaint(mesh)
  const art=mesh.clone()
  separateWrapUV(art)
  assert.equal(art.geometry.index,mesh.geometry.index)
  for(const name of ['position','normal','color'])assert.equal(art.geometry.attributes[name],mesh.geometry.attributes[name])
  assert.notEqual(art.geometry.attributes.uv.array,mesh.geometry.attributes.uv.array)
  alignRaceWrap(art,false)
  alignRaceWrap(mesh,true)
  const {position:p,uv}=mesh.geometry.attributes
  const artwork=art.geometry.attributes.uv
  const seen=new Set()
  for(let i=0;i<p.count;i++){
    const x=p.getX(i),y=p.getY(i),z=p.getZ(i)
    if(Math.abs(x)>.667&&z>2.1&&z<2.30&&uv.getY(i)*2048>2000){
      for(const t of [uv,artwork])assert.ok(t.getX(i)*3072>2560,'Dark front tab outside the endplate')
      seen.add('tab'+Math.sign(x))
    }
    if(Math.abs(x)<.33&&z>.43&&z<.95&&y<.10){
      for(const t of [uv,artwork])assert.ok(Math.abs(t.getY(i)*2048-1230)<=7,'Paint on the floor seam')
      if(x!==0)seen.add('floor'+Math.sign(x))
    }
    if(z< -1.58&&z> -1.82&&Math.abs(x)>.15&&y>.29&&y<.51){
      const u=uv.getX(i)*3072
      assert.ok(Math.abs((x>0?u:3072-u)-(1200-1000*z)/2)<.01)
      seen.add('tail'+Math.sign(x))
    }
    if(Math.abs(x)<.22||Math.abs(x)>.55||y<.37||y>.51)continue
    const number=z> -1.03&&z<-.81,label=z>.75&&z<.88
    if(!number&&!label)continue
    const u=uv.getX(i)*3072
    const left=number?1060:245
    assert.ok(Math.abs(u-(x>0?left:3072-left))<65)
    assert.ok(Math.abs(artwork.getX(i)*3072-(number?2130:475))<175)
    seen.add((number?'number':'name')+Math.sign(x))
  }
  assert.equal(seen.size,10)
  // A triangle must not interpolate across the base swatch into a printed island.
  for(const g of [mesh.geometry,art.geometry]){
    checkNose(g)
    const {uv}=g.attributes,idx=g.index.array
    // The nose number is rotated on the atlas. Check both axes from the front.
    const quadrants=new Set()
    for(let i=0;i<p.count;i++){
      const x=p.getX(i),z=p.getZ(i)-2.08
      if(p.getY(i)<.45||Math.abs(x)<.01||Math.abs(x)>.065||Math.abs(z)<.025||Math.abs(z)>.125)continue
      assert.ok((uv.getX(i)*3072-1300)*z>0&&(uv.getY(i)*2048-1650)*x<0)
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
      // The two flanks use equal local coordinates and separate prints.
      const column=a-(s<0?autumn.width/2:0)
      assert.ok(column>=panelRect[0]&&column<=panelRect[0]+panelRect[2])
      assert.ok(Math.abs(column-(panelRect[0]-220-1000*z))<.01)
      assert.ok(b>=panelRect[1]&&b<=panelRect[1]+panelRect[3])
      hit.add('portrait'+s)
    }
    if(z>.68&&z<.87&&Math.abs(x)>.22&&Math.abs(x)<.56&&y>.43&&y<.5){
      assert.ok(Math.abs(a-(3570+(.78-z)*s*1080))<1,JSON.stringify({x,y,z,a,b}))
      assert.ok(Math.abs(b-(692-y*1000))<1)
      hit.add('word'+s)
    }
    if(z>1.99&&z<2.16&&y>.46&&Math.abs(x)<.06){
      assert.ok(Math.abs(a-575)<95&&Math.abs(b-1650)<60)
      hit.add('nose')
    }
    // An upturned flick cannot share the plate's vertical projection. Test
    // both its top and its rolled lip, away from the junction with the wall.
    if(Math.abs(x)>.73&&y>.27&&y<.36&&z>2.09&&z<2.35){
      assert.ok(a>2530&&a<3080&&b>1240&&b<1790)
      assert.ok(Math.abs(a-(2562+(2.342-z)*1980))<.01)
      assert.ok(Math.abs(b-(1272+(Math.abs(x)-.66)*1980))<.01)
      hit.add('winglet'+s)
    }
    // Sample the vertical wall above the inboard flap and below the flick.
    if(Math.abs(x)>.64&&Math.abs(x)<.69&&z>2.19&&z<2.36&&y>.217&&y<.27){
      const facing=s*shell.geometry.attributes.normal.getX(i)
      assert.ok(b<495,JSON.stringify({x,y,z,a,b}))
      if(facing>.95){
        assert.ok(s>0?a>2088&&a<3030:a>208&&a<1148)
        hit.add('outside'+s)
      }else if(facing<-.95){
        assert.ok(a>1148&&a<2088)
        hit.add('inside'+s)
      }
    }
  }
  assert.equal(hit.size,11)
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

function checkWingFit(scene){
  for(const [front,rear] of [[1.5,.8],[1.8,1],[2,1.2]]){
    const car=scene.clone()
    bindDetail(car)
    rig(car,{suspension:{ride_height:.04},
      front_wing:{width:front,chord:.36,angle:14},rear_wing:{width:rear,chord:.46,angle:16}})
    for(const wing of [0,1]){
      place(car,{p:new T.Vector3(),forward:new T.Vector3(0,0,1),left:new T.Vector3(1,0,0),curve:0},
        {speed:30,side:0,travel:0,ax:0,ay:0,wing})
      car.updateMatrixWorld(true)
      for(const [j,part] of car.parts.wings.entries()){
        const box=new T.Box3().setFromObject(part,true)
        const tip=Math.max(Math.abs(box.min.x),Math.abs(box.max.x))
        assert.ok(j<2?tip>.48&&tip<.507:tip>.615&&tip<.645,'Wing outside fixed mounts')
        assert.ok(Math.abs(part.rotation.x-(T.MathUtils.degToRad(j<2?-8:-4)-wing*(j<2?.27:.14)))<1e-7)
      }
    }
  }
}

function checkTyres(scene){
  const old={graining_u8:0,flat_spot_u8:0xff804000,life_u8:0xffffffff}
  arenaTyres(old,[10,20,30,40])
  assert.deepEqual(old.tyres.life,[.1,.2,.3,.4])
  assert.deepEqual(old.graining,[0,0,0,0])
  assert.deepEqual(old.flat_spot,[0,64/255,128/255,1])
  const packed={life_u8:0x0000ffff}
  arenaTyres(packed)
  assert.deepEqual(packed.tyres.life,[1,1,0,0])

  const fresh={compound:'HARD',stops:0,tyres:{life:[1,1,1,1]},wheel_speed:[0,130,0,0]}
  const mark={...fresh,wheel_angle:[0,0,Math.PI/2,0],flat_spot:[0,0,.00016,0]}
  const worn={...mark,tyres:{life:[.75,.5,.25,0]},graining:[0,.6,.8,1],blistering:[.2,0,0,0],
    flat_spot:[0,0,.5,0],wheel_angle:[0,0,3,0],wheel_water:[.1,.3,.5,1]}
  const stop={...fresh,stops:1},next={...worn,stops:1,wheel_angle:[0,0,0,0]}
  const frames=[fresh,mark,worn,stop,next]
  const car=scene.clone(),peer=scene.clone(),full=count(car)
  for(const c of [car,peer]){
    rig(c);bindDetail(c)
    bindTyres(c,Number(c===peer),{HARD:'#eeeeee',WET:'#4488ff'},i=>frames[i])
  }
  const tyres=car.parts.wheels.map(w=>w.getObjectByName(w.name+'_TYRE'))
  const shader=mesh=>{
    const s={...T.ShaderLib.standard,uniforms:{}}
    mesh.material.onBeforeCompile(s)
    assert.match(s.fragmentShader,/textureGrad\(treadMap/)
    return s.uniforms
  }
  const u=tyres.map(shader),map=u[0].treadMap.value
  assert.ok(u.every(x=>x.treadMap.value===map))
  assert.equal(new Set(tyres.map(m=>m.material.customProgramCacheKey())).size,1)
  const other=shader(peer.getObjectByName(tyres[0].name))
  assert.equal(other.treadMap.value,map)
  assert.equal(count(car),full)
  const sample=(i,t=0,rate=0)=>car.tyres.sample(frames[i],frames[i+1]??frames[i],t,i,rate)
  sample(1,.5,1)
  assert.deepEqual(u.map(x=>x.treadWear.value.x),[.125,.25,.375,.5])
  assert.equal(u[1].treadAxis.value.z,1)
  assert.equal(u[0].treadAxis.value.z,0)
  sample(2,.99)
  assert.deepEqual(u[2].treadWear.value.toArray(),[.75,.8,0,.5])
  assert.equal(u[0].treadWear.value.z,.2)
  assert.equal(u[2].treadShape.value.w,.5)
  assert.equal(u[2].treadAxis.value.y,1)
  assert.deepEqual(other.treadWear.value.toArray(),[0,0,0,0])
  sample(2,1)
  assert.deepEqual(u[2].treadWear.value.toArray(),[0,0,0,0])
  sample(4)
  assert.equal(u[2].treadAxis.value.x,-1)
  sample(2)
  assert.equal(u[2].treadAxis.value.y,1)
  for(const [compound,type] of [['INTER',1],['WET',2]]){
    const wet={...fresh,compound}
    car.tyres.sample(wet,wet,0,0)
    assert.equal(u[1].treadShape.value.z,type)
  }
  car.tyres.sample({wear:.8},{},0,0)
  assert.equal(u[0].treadAxis.value.z,-1) // No per-wheel measurements.
  const cam=new T.PerspectiveCamera(55,1,.1,500),near=tyres[0].material
  cam.position.z=100;updateDetail([car],cam)
  assert.equal(tyres[0].material,scene.getObjectByName(tyres[0].name).material)
  pitGhost(car,'grip-20','IN')
  assert.ok(tyres[0].material.transparent)
  assert.equal(shader(tyres[0]).treadWear.value,u[0].treadWear.value)
  cam.position.z=1;updateDetail([car],cam)
  pitGhost(car,'grip-20','TRACK')
  assert.equal(tyres[0].material,near)
  assert.ok(tyreView(car,2,10,1)[0].x>0)
  car.parts.wheels[2].visible=false
  assert.equal(tyreView(car,2,10,1),undefined)
  let freed=0
  map.addEventListener('dispose',()=>freed++)
  releaseCar(peer);assert.equal(freed,0)
  releaseCar(car);assert.equal(freed,1)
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
  checkWingFit(scene)
  checkTyres(scene)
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
  for(const g of [shell[1],shell[2],shell[10]]){
    if(file==='chassis-low.glb')checkNose(g)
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
