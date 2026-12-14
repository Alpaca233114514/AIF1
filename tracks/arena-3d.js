import * as T from 'three'
import {GLTFLoader} from 'loader'
import {MeshoptDecoder} from 'meshopt'
import {OrbitControls} from 'orbit'
import {RoomEnvironment} from 'room'
import {makeModel} from './model.mjs'
import {pose,chaseView} from './camera.js'
import {motion,rig,place,pitGhost,releaseCar} from './motion.js'

async function asset(file,signal) {
  const res=await fetch(new URL(file,import.meta.url),{signal})
  if(!res.ok)throw Error('无法加载 '+file)
  return res.arrayBuffer()
}

function scenery(batches,palette) {
  const group=new T.Group()
  for(const [name,b] of batches) {
    if(name==='Checkpoint')continue
    const geo=new T.BufferGeometry()
    geo.setAttribute('position',new T.Float32BufferAttribute(b.xyz,3))
    geo.setAttribute('normal',new T.Float32BufferAttribute(b.normals,3))
    geo.setIndex(b.indices)
    const mat=new T.MeshStandardMaterial({color:palette[name],side:T.DoubleSide,roughness:.88})
    if(name==='Lamp')mat.emissive.setRGB(1,.94,.72)
    const mesh=new T.Mesh(geo,mat)
    mesh.receiveShadow=true
    group.add(mesh)
  }
  return group
}

function makeCar(base,color,design) {
  const car=base.clone()
  const paint=new T.MeshStandardMaterial({color,metalness:.19,roughness:.32})
  car.traverse(o=>{
    if(!o.isMesh)return
    o.castShadow=o.receiveShadow=true
    if(o.material.name==='EXT_PAINT_PRIMARY'||o.material.name==='EXT_PAINT_ACCENT')o.material=paint
    else if(o.material.name==='EXT_PAINT_SECONDARY')o.material.color.set('#111d2b')
    else if(o.material.name==='EXT_TYRE')o.material.color.set('#25262b')
    else if(o.material.name==='EXT_carbon')o.material.color.set('#252732')
  })
  rig(car,design)
  const shade=new T.Mesh(new T.CircleGeometry(1,24),new T.MeshBasicMaterial({color:0,opacity:.36,transparent:true,depthWrite:false}))
  shade.name='GroundShadow'
  shade.scale.set(1.06,2.58,1)
  shade.rotation.x=-Math.PI/2
  shade.position.y=.02
  car.add(shade)
  return car
}

function disposeScene(scene) {
  const resources=new Set()
  scene.traverse(o=>{
    if(!o.isMesh)return
    resources.add(o.geometry)
    resources.add(o.material)
    for(const value of Object.values(o.material))if(value?.isTexture)resources.add(value)
  })
  for(const resource of resources) {
    resource.image?.close?.()
    resource.dispose()
  }
}

export async function createViewer({host,trackId,replay,colors,signal,onError},read=asset) {
  if(!/^[a-z0-9_-]+$/.test(trackId))throw Error('未知赛道')
  const [json,glb]=await Promise.all([read(trackId+'.json',signal),read('chassis.glb',signal)])
  signal.throwIfAborted()
  const track=JSON.parse(new TextDecoder().decode(json))
  if(track.id!==trackId)throw Error('赛道不匹配')
  const loader=new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
  const base=(await loader.parseAsync(glb,'')).scene
  const scene=new T.Scene()
  let web,envMap,orbit,observer,sun,disposed=false,cars=[]
  function dispose() {
    if(disposed)return
    disposed=true
    observer?.disconnect()
    orbit?.dispose()
    for(const car of cars)releaseCar(car)
    disposeScene(scene)
    disposeScene(base)
    sun?.shadow.dispose()
    envMap?.dispose()
    if(web) {
      web.domElement.remove()
      web.dispose()
      web.forceContextLoss()
    }
  }
  try {
    signal.throwIfAborted()
    signal.addEventListener('abort',dispose,{once:true})
    const canvas=document.createElement('canvas')
    canvas.setAttribute('aria-label','AIF1 三维赛道')
    const context=canvas.getContext('webgl2',{antialias:true,alpha:false})
    if(!context)throw Error('WebGL 2 不可用')
    web=new T.WebGLRenderer({canvas,context,antialias:true})
    canvas.addEventListener('webglcontextlost',()=>{if(!disposed)onError()},{signal})
    web.shadowMap.enabled=true
    web.shadowMap.type=T.PCFShadowMap
    scene.background=new T.Color('#b4d5ee')
    scene.fog=new T.FogExp2('#c2d7e6',.0029)
    const pmrem=new T.PMREMGenerator(web),room=new RoomEnvironment()
    envMap=pmrem.fromScene(room,.03)
    scene.environment=envMap.texture
    scene.environmentIntensity=.55
    room.dispose()
    pmrem.dispose()
    sun=new T.DirectionalLight(0xfff5dc,2.15)
    sun.castShadow=true
    sun.shadow.mapSize.set(1024,1024)
    sun.shadow.normalBias=.025
    sun.shadow.bias=-.00035
    Object.assign(sun.shadow.camera,{near:1,far:350,left:-32,right:32,top:32,bottom:-32})
    sun.shadow.camera.updateProjectionMatrix()
    scene.add(sun,sun.target,new T.HemisphereLight(0xf6faff,0x9890a2,.66))
    scene.add(makeModel(track,replay.pitLane,true,scenery))
    cars=replay.names.map((name,i)=>makeCar(base,colors[i],replay.designs?.[i]))
    scene.add(...cars)
    const cam=new T.PerspectiveCamera(55,1,.08,2600)
    const pivot=cam.clone()
    pivot.position.set(0,3,-10)
    orbit=new OrbitControls(pivot,canvas)
    orbit.enablePan=false
    orbit.minDistance=4
    orbit.maxDistance=54
    orbit.maxPolarAngle=1.5
    orbit.rotateSpeed=.6
    orbit.enabled=false
    let frame,focus=0,mode='chase',visible=false
    const direction=new T.Vector3(180,380,260).normalize()
    // 里程和姿态共用父播放器的两个采样帧。 Share the parent player's interpolation interval.
    function stateAt(index,i,v) {
      const row=replay.frames[index]
      const data=replay.poses?.[index]?.[i]
      const state={s:row[i+1],v,left:0}
      if(data)for(const [j,key] of replay.poseKeys.entries())if(data[j]!=null)state[key]=data[j]
      return state
    }
    function resize() {
      const w=host.clientWidth,h=host.clientHeight
      if(!w||!h)return false
      const scale=Math.min(devicePixelRatio,1.5,Math.sqrt(1800000/(w*h)))
      const width=Math.round(w*scale),height=Math.round(h*scale)
      if(canvas.width!==width||canvas.height!==height) {
        web.setSize(width,height,false)
        cam.aspect=w/h
        cam.fov=cam.aspect<1.2?69:55
        cam.updateProjectionMatrix()
      }
      return true
    }
    function draw() {
      if(disposed||!visible||!frame||!resize())return
      const {lo,hi,f}=frame
      const a=replay.frames[lo],b=replay.frames[hi],seconds=b[0]-a[0]
      let target,state
      for(const [i,car] of cars.entries()) {
        const v=(b[i+1]-a[i+1])/seconds
        const start=stateAt(lo,i,v),end=stateAt(hi,i,v)
        const snap=f>=1?end:start
        const s=motion(start,end,seconds,f)
        const point=pose(track,s.s,s.left)
        car.visible=i===focus||snap.ghost||(!['BLACK','RETIRED'].includes(snap.flag)&&!snap.finish)
        pitGhost(car,replay.physics,snap.lane,!!snap.ghost)
        place(car,point,s)
        if(i===focus){target=point;state=s}
      }
      const [eye,look]=chaseView(pose,track,target,state.s,mode==='orbit'?pivot.position:null)
      if(mode==='air') {
        eye.copy(target.p).addScaledVector(target.forward,-40).addScaledVector(target.left,23)
        eye.y+=48
        look.copy(target.p).addScaledVector(target.forward,14)
      }
      cam.position.copy(eye)
      cam.lookAt(look)
      sun.position.copy(target.p).addScaledVector(direction,150)
      sun.target.position.copy(target.p)
      web.render(scene,cam)
    }
    orbit.addEventListener('change',draw)
    canvas.ondblclick=()=>{if(mode==='orbit'){pivot.position.set(0,3,-10);orbit.update()}}
    observer=new ResizeObserver(()=>{if(!disposed)draw()})
    observer.observe(host)
    host.append(canvas)
    return {
      render(next,seat,camera) {
        frame=next
        focus=seat
        mode=camera
        visible=true
        orbit.enabled=camera==='orbit'
        draw()
      },
      hide(){visible=false;orbit.enabled=false},
      dispose
    }
  } catch(error) {
    dispose()
    throw error
  }
}
