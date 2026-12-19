import assert from 'node:assert/strict'
import * as T from 'three'
import {shadowAtlas} from './shadows.js'

const renderer={
  shadowMap:{enabled:true},
  capabilities:{maxTextureSize:2048},
  getRenderTarget:()=>null,
  setRenderTarget(){},
  render(){}
}
const atlas=shadowAtlas(renderer,{nearEnd:22,farStart:36})
const cam=new T.PerspectiveCamera(56,16/9,.12,1000)
cam.position.set(0,3,-9)
cam.lookAt(0,1,6)
cam.updateMatrixWorld()
cam.updateProjectionMatrix()

const sun=new T.DirectionalLight(0xffffff,2)
sun.castShadow=true
sun.position.set(100,120,20)
sun.target.position.set(0,0,10)
sun.shadow.mapSize.set(1024,1024)
Object.assign(sun.shadow.camera,{left:-40,right:40,top:40,bottom:-40,near:.5,far:500})
sun.shadow.camera.updateProjectionMatrix()
const map={scissor:new T.Vector4(),scissorTest:false}
sun.shadow.map=map

function carAt(x,y,z){
  const g=new T.Group()
  g.position.set(x,y,z)
  g.visible=true
  return g
}
const inView=carAt(0,0,0)
const behindFar=carAt(0,0,-80)
const hiddenUser=carAt(0,0,0)
hiddenUser.visible=false
const cars=[inView,behindFar,hiddenUser]

let seenDuringRender=[]
const res=atlas.draw(new T.Scene(),cam,sun,cars,()=>{
  seenDuringRender=cars.map(c=>c.visible)
})
assert.equal(res.culled,1)
assert.deepEqual(seenDuringRender,[true,false,false])
assert.equal(inView.visible,true)
assert.equal(behindFar.visible,true)
assert.equal(hiddenUser.visible,false)
assert.equal(map.scissorTest,false)

// Also test a car offscreen on the sun side whose shadow falls directly onto (0,0,5)
const sunSide=new T.Vector3().subVectors(sun.position,sun.target.position).normalize()
const shadowCaster=carAt(sunSide.x*15,sunSide.y*15,5+sunSide.z*15)
let casterSeen=false
atlas.draw(new T.Scene(),cam,sun,[shadowCaster],()=>{
  casterSeen=shadowCaster.visible
})
assert.equal(casterSeen,true,'Offscreen caster projecting into frustum must stay visible')
assert.equal(shadowCaster.visible,true)
assert.equal(map.scissorTest,false)
console.log('shadow-view ok:',res)
