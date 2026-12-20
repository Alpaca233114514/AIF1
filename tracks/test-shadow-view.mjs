import assert from 'node:assert/strict'
import * as T from 'three'
import {shadowAtlas} from './shadows.js'

globalThis.window={}
const atlas=shadowAtlas({capabilities:{maxTextureSize:4096},getRenderTarget(){},setRenderTarget(){},render(){}})
const camera=new T.PerspectiveCamera(56,16/9,.12,12000)
const sun=new T.DirectionalLight()
sun.position.set(240,0,0)
const lens=sun.shadow.camera
Object.assign(lens,{left:-32,right:32,top:32,bottom:-32,far:500})
lens.updateProjectionMatrix()
const map=sun.shadow.map=new T.WebGLRenderTarget(3072,3072)
const circuit={t:{length:1000,samples:[[0,0,0,0]]},model:new T.Group()}
atlas.prepare(circuit,0,new T.Vector3(1,0,0),false)
atlas.closeView(9)
const cars=[0,30,-30,0].map(x=>{const car=new T.Group();car.position.set(x,0,-10);return car})
cars[3].visible=false
assert.throws(()=>atlas.draw(camera,sun,cars,()=>{
  assert.deepEqual(cars.map(c=>c.visible),[true,true,false,false])
  assert.ok(map.scissorTest&&map.scissor.z*map.scissor.w<3072**2)
  throw Error('interrupted')
}),/interrupted/)
assert.deepEqual(cars.map(c=>c.visible),[true,true,true,false])
assert.equal(map.scissorTest,false)

// 不同镜头下采样可见接收点，阴影滤波核不能越过裁剪边。 Check the filter footprint across aspect ratios.
const p=new T.Vector3(),eye=new T.Vector3(120,5,-130)
for(const aspect of [.45,1,16/9,3]){
  camera.aspect=aspect
  camera.updateProjectionMatrix()
  camera.position.copy(eye)
  camera.lookAt(135,3,-110)
  sun.target.position.copy(eye)
  for(const x of [-1,0,1]){
    sun.position.copy(eye).addScaledVector(new T.Vector3(x,1,.32).normalize(),240)
    atlas.draw(camera,sun,[],()=>{
      const box=map.scissor
      for(let u=-10;u<=10;u++)for(let v=-10;v<=10;v++)for(const r of [1,12,26.99]){
        p.set(u/10,v/10,.5).unproject(camera).sub(eye).setLength(r).add(eye).project(lens)
        const a=(p.x+1)*1536,b=(p.y+1)*1536
        assert.ok(a>=box.x+2&&a<=box.x+box.z-2&&b>=box.y+2&&b<=box.y+box.w-2)
      }
    })
  }
}
atlas.prepare(circuit,undefined,new T.Vector3(1,0,0),false)
atlas.draw(camera,sun,[],()=>assert.equal(map.scissorTest,false))
atlas.dispose()
map.dispose()
console.log('Shadow coverage, offscreen casters and state recovery passed')
