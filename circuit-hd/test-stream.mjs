import assert from 'node:assert/strict'
import * as T from 'three'
import {corridor,previewDistances} from './stream.js'

const frames=[[0,12,4],[.4,60,35],[.5,67,42],[1.2,120,97],[2.5,129,101]]
const full=frames.map(([t,...cars])=>({turn:Math.round(t*10),cars:cars.map(s=>({s}))}))
assert.deepEqual(previewDistances(frames,0,1,0),[67,120])
assert.deepEqual(previewDistances(full,0,2,1,.1),[97,101])
assert.deepEqual(previewDistances(full,2,16,0,.1),[129,129])
const model=new T.Group()
function quads(name,...rows){
  const geo=new T.BufferGeometry(),positions=[],indices=[]
  for(const [x,z] of rows){
    const i=positions.length/3
    positions.push(x-3,0,z,x-3,6,z,x+3,6,z,x+3,0,z)
    indices.push(i,i+1,i+2,i,i+2,i+3)
  }
  geo.setAttribute('position',new T.Float32BufferAttribute(positions,3))
  geo.setIndex(indices)
  const mesh=new T.Mesh(geo,new T.MeshBasicMaterial({name}))
  model.add(mesh)
  return mesh
}
const bolts=quads('Bolt',[0,-15],[0,15],[0,-290])
const wall=quads('Stone',[0,-18])
quads('Canopy',[3,-22])
const track={length:560,samples:Array.from({length:20},(_,i)=>[i*28,0,0,-i*28])}
const idle=new Map(),uploads=[]
let id=0,selected
globalThis.window={
  requestIdleCallback(fn){idle.set(++id,fn);return id},
  cancelIdleCallback(i){idle.delete(i)}
}
const light={bind(a,b,t){selected=[a,b,t]},clear(){selected=null}}
const stream=corridor(model,track,light,{initTexture(t){uploads.push(t)}})
const camera=new T.PerspectiveCamera(55,1,.12,1500),sun=new T.DirectionalLight()
sun.position.set(30,40,40)
const draw=(s,ahead=[])=>stream.view(camera,sun,s,ahead)
const next=()=>{
  const [i,fn]=idle.entries().next().value
  idle.delete(i);fn()
}
draw(0,[56,84])
assert.ok(wall.visible)
assert.equal(bolts.geometry.drawRange.count,6)
assert.equal(bolts.geometry.index.getX(0),0)
assert.ok(selected[0].texture.image.data.some(v=>v>0))
assert.equal(model.getObjectByName('NearCanopy').count,3)
next()
draw(56)
assert.equal(selected[0].texture,uploads[0])
camera.lookAt(0,0,100)
draw(undefined)
assert.equal(selected,null)
assert.equal(wall.visible,false)
assert.equal(bolts.geometry.index.getX(0),4)
assert.equal(model.getObjectByName('NearCanopy').count,0)
camera.position.set(0,0,-280)
camera.lookAt(0,0,-290)
draw(280,[400])
assert.equal(bolts.geometry.index.getX(0),8)
draw(-1,[180])
assert.ok(selected[2]>.9)
next()
assert.equal(uploads.length,2)
assert.ok(idle.size)
stream.dispose()
assert.equal(idle.size,0)
const city=new T.Group(),glass=new T.BufferGeometry()
glass.setAttribute('position',new T.Float32BufferAttribute([
  13.5,3,-20, 13.5,4.8,-20, -13.5,4.8,-20, -13.5,3,-20
],3))
city.add(new T.Mesh(glass,new T.MeshStandardMaterial({name:'Glass'})))
const street=corridor(city,{id:'baku',length:100,samples:[[0,0,0,0]]},light,null,{receive(){}})
camera.position.set(0,0,0)
camera.lookAt(0,0,-20)
street.view(camera,sun,undefined,[])
const panes=city.getObjectByName('WindowPane')
assert.equal(panes.count,6)
const transform=new T.Matrix4()
panes.getMatrixAt(0,transform)
assert.ok(transform.determinant()>0)
camera.position.z=130
street.view(camera,sun,undefined,[])
assert.equal(panes.visible,false)
street.dispose()
console.log('Recorded lookahead, frustum reversal, near foliage, seek, wrap, idle probes and disposal passed')
