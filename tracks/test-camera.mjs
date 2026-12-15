import {chaseView,pose as trackPose} from './camera.js'
import {showGuide} from './motion.js'
import {Color,Group,Vector3 as V} from 'three'
import assert from 'node:assert/strict'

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
    assert.ok(ray.normalize().distanceTo(pose(null,s-1.5).forward)<1e-8)
    const [other,center]=chaseView(pose,null,point,s,offset)
    assert.ok(Math.abs(other.distanceTo(center)-offset.length())<1e-8)
    assert.deepEqual(point.p,pose(null,s).p)
    assert.deepEqual(offset,new V(4,2,-8))
  }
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
