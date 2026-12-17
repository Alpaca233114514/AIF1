import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
import * as T from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {MeshoptDecoder} from 'three/addons/libs/meshopt_decoder.module.js'
import {bindDetail,updateDetail,bindRearLights,updateRearLights} from './car-detail.js'
import {pitGhost,rig,place,releaseCar} from './motion.js'
import {unwrap} from '../paint.js'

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
for(const file of ['chassis-low.glb','08/s01.glb','09/s01.glb']){
  const bytes=await readFile('assets/'+file)
  const {scene}=await loader.parseAsync(bytes.buffer.slice(bytes.byteOffset,bytes.byteOffset+bytes.length),'')
  scene.updateMatrixWorld(true)
  if(file==='chassis-low.glb')scene.traverse(o=>{if(o.material?.name==='AIF1_Wrap')unwrap(o)})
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
  assert.ok(full>500000&&counts[1]<full*.65&&counts[2]<counts[1])
  assert.equal(cars[2].getObjectByName('BODY_1').geometry,cars[3].getObjectByName('BODY_1').geometry)
  console.log(file,counts,'22 cars',cars.reduce((n,c)=>n+count(c),0))
  const car=cars[0]
  bindRearLights(car)
  for(const [time,on] of [[0,true],[1.999,true],[2,false],[3.999,false],[4,true],[6,false],[1,true]]){
    updateRearLights([car],time,true,true)
    assert.equal(car.rearLights.visible,on)
  }
  updateRearLights([car],3,false,true)
  assert.ok(car.rearLights.visible)
  updateRearLights([car],0,false,false)
  assert.ok(!car.rearLights.visible)
  pitGhost(car,null,null,true)
  for(const z of [40,10,0]){
    cam.position.z=z
    updateDetail(cars,cam)
    for(const {mesh,depth} of car.ghost.parts)if(depth)assert.equal(depth.geometry,mesh.geometry)
  }
  pitGhost(car,null,null,false)
  assert.equal(count(car),full)
  releaseCar(car)
}
