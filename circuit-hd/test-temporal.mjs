import * as T from 'three'
import assert from 'node:assert/strict'
import {temporal} from './temporal.js'

const scene=new T.Scene(),cam=new T.PerspectiveCamera(56,16/9,.45,12000)
const car=new T.Group()
scene.add(car)
cam.position.set(0,2.8,8)
cam.lookAt(0,1,0)
const projection=cam.projectionMatrix.clone(),oldTarget={}
let target=oldTarget,split=false,fail=false,resolveCount=0
const web={
  domElement:{width:1280,height:720},capabilities:{maxSamples:4},
  getScissorTest:()=>split,getRenderTarget:()=>target,setRenderTarget:t=>{target=t},
  render(obj){
    if(fail)throw Error('interrupted')
    if(obj===scene||target===oldTarget)return
    resolveCount++
    const u=obj.material.uniforms
    assert.notEqual(u.history.value,target.texture)
    assert.equal(u.reuse.value,expected)
    if(checkMotion){
      const clip=new T.Vector4(0,.7,-2,1).applyMatrix4(car.matrixWorld)
        .applyMatrix4(cam.matrixWorldInverse).applyMatrix4(projection)
      const moving=clip.clone().applyMatrix4(u.carClip.value)
      const road=clip.clone().applyMatrix4(u.staticClip.value)
      assert.ok(moving.clone().sub(first).length()<1e-5)
      assert.ok(road.clone().sub(first).length()>.1)
    }
  }
}
const pass=temporal(web)
let expected,checkMotion=false
function draw(time,reuse,props={}){
  expected=reuse
  pass.draw(scene,cam,{mode:'chase',time,running:true,car,...props})
  assert.equal(target,oldTarget)
  assert.ok(cam.projectionMatrix.equals(projection))
}
draw(0,false)
const first=new T.Vector4(0,.7,-2,1).applyMatrix4(cam.matrixWorldInverse).applyMatrix4(projection)
car.position.z-=1;cam.position.z-=1
checkMotion=true
draw(.033,true)
checkMotion=false
draw(.033,false)
draw(.066,false,{running:false})
draw(.099,false)
draw(4,false)
draw(4.03,false,{mode:'orbit'})
draw(4.06,false,{mode:'orbit',car:new T.Group()})
draw(4.09,false)
web.domElement.width=1240
draw(4.12,false)
pass.reset()
draw(4.15,false)
split=true
const count=resolveCount
draw(4.18,false)
split=false
web.domElement.width=3840
draw(4.21,false)
assert.equal(resolveCount,count)
web.domElement.width=1280
draw(4.24,false)
fail=true
assert.throws(()=>draw(4.27,true),/interrupted/)
assert.ok(cam.projectionMatrix.equals(projection))
assert.equal(target,oldTarget)
pass.dispose()
console.log('Temporal reprojection, camera cuts, seeks, resize, bypass and state restoration passed')
