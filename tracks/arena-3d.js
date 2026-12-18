import * as T from 'three'
import {GLTFLoader} from 'loader'
import {MeshoptDecoder} from 'meshopt'
import {OrbitControls} from 'orbit'
import {RoomEnvironment} from 'room'
import {makeModel} from './model.mjs'
import {makeModel as circuitModel} from './circuit.mjs'
import {surface} from './surfaces.mjs'
import {detail,skyDome} from './detail.js'
import {fuhdLighting,playbackBudget} from './fuhd.js'
import {previewDistances} from './stream.js'
import {shadowAtlas} from './shadows.js'
import {pose,poseInto,chaseViewInto} from './camera.js'
import {motion,rig,place,pitGhost,releaseCar,showGuide} from './motion.js'
import {paintAtlas,unwrap} from './paint.js'

async function asset(file,signal) {
  const res=await fetch(new URL(file,import.meta.url),{signal})
  if(!res.ok)throw Error('无法加载 '+file)
  return res.arrayBuffer()
}

function scenery(batches,palette,appearance) {
  const group=new T.Group()
  const maps=new Map(),materials=new Map()
  function material(name) {
    if(materials.has(name))return materials.get(name)
    const m=new T.MeshStandardMaterial({name,color:palette[name],side:T.DoubleSide,roughness:.88})
    if(name==='Lamp')m.emissive.setRGB(1,.94,.72)
    if(appearance) {
      const {key,mat}=appearance(name)
      m.roughness=mat.pbrMetallicRoughness.roughnessFactor
      m.metalness=mat.pbrMetallicRoughness.metallicFactor
      m.transparent=mat.alphaMode==='BLEND'
      m.alphaTest=mat.alphaCutoff||0
      if(mat.emissiveFactor)m.emissive.fromArray(mat.emissiveFactor)
      if(key&&!maps.has(key)) {
        const {data,width,height}=surface(key)
        const map=new T.DataTexture(data,width,height)
        map.colorSpace=T.SRGBColorSpace
        map.wrapS=map.wrapT=T.RepeatWrapping
        map.generateMipmaps=true
        map.magFilter=T.LinearFilter
        map.minFilter=T.LinearMipMapLinearFilter
        map.needsUpdate=true
        maps.set(key,map)
      }
      m.map=maps.get(key)||null
    }
    materials.set(name,m)
    return m
  }
  for(const [cell,b] of batches) {
    const name=b.key||cell
    if(name==='Checkpoint')continue
    const geo=new T.BufferGeometry()
    geo.setAttribute('position',new T.Float32BufferAttribute(b.xyz,3))
    geo.setAttribute('normal',new T.Float32BufferAttribute(b.normals,3))
    if(b.uv?.length)geo.setAttribute('uv',new T.Float32BufferAttribute(b.uv,2))
    if(b.min)geo.boundingBox=new T.Box3(b.min,b.max)
    geo.setIndex(b.indices)
    const mesh=new T.Mesh(geo,material(name))
    mesh.receiveShadow=!mesh.material.transparent
    mesh.castShadow=mesh.receiveShadow&&!['Asphalt','Pit','Ground','Urban','Dry','Verge','Gravel','Water','Lane','Audience','Rubber'].includes(name)
    group.add(mesh)
  }
  return group
}

async function sidePanel(src,signal) {
  if(!src)return null
  try {
    const response=await fetch(src,{signal})
    if(response.ok)return await createImageBitmap(await response.blob())
  } catch { /* 缺图时沿用号码和色带。 Keep the racing stripes if art is missing. */ }
  return null
}

function makeCar(base,color,design,atlas,map,contact) {
  const car=base.clone()
  const paint=new T.MeshStandardMaterial({name:'AIF1_Wrap',color:map?'white':color,map,metalness:.19,roughness:.32})
  car.traverse(o=>{
    if(!o.isMesh)return
    o.castShadow=o.receiveShadow=true
    if(o.material.name==='EXT_PAINT_PRIMARY'||o.material.name==='EXT_PAINT_ACCENT'||(map&&o.material.name==='EXT_PAINT_SECONDARY'))o.material=paint
    else if(o.material.name==='EXT_PAINT_SECONDARY')o.material.color.set('#111d2b')
    else if(o.material.name==='EXT_TYRE')o.material.color.set('#25262b')
    else if(o.material.name==='EXT_carbon')o.material.color.set('#252732')
    atlas.receive(o.material)
  })
  rig(car,design)
  car.add(contact.clone())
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

export async function createViewer({host,trackId,replay,colors,signal,onError,guide,liveries=[]},read=asset) {
  if(!/^[a-z0-9_-]+$/.test(trackId))throw Error('未知赛道')
  const [json,glb]=await Promise.all([read(trackId+'.json',signal),read('chassis.glb',signal)])
  signal.throwIfAborted()
  const track=JSON.parse(new TextDecoder().decode(json))
  if(track.id!==trackId)throw Error('赛道不匹配')
  const loader=new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
  const base=(await loader.parseAsync(glb,'')).scene
  const scene=new T.Scene()
  let web,envMap,orbit,observer,sun,atlas,film,stream,disposed=false,cars=[]
  function dispose() {
    if(disposed)return
    disposed=true
    observer?.disconnect()
    orbit?.dispose()
    atlas?.dispose()
    for(const car of cars){
      pitGhost(car,null,null,false)
      releaseCar(car)
    }
    stream?.dispose()
    film?.dispose()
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
    // 延迟生成 RoomEnvironment，直接进入 FUHD 时跳过无效烘焙。 Skip PMREM bake when opening directly in FUHD.
    function ensureEnv(){
      if(envMap)return
      const pmrem=new T.PMREMGenerator(web),room=new RoomEnvironment()
      envMap=pmrem.fromScene(room,.03)
      scene.environment=envMap.texture
      scene.environmentIntensity=.55
      room.dispose()
      pmrem.dispose()
    }
    sun=new T.DirectionalLight(0xfff5dc,2.15)
    sun.castShadow=true
    scene.add(sun,sun.target,new T.HemisphereLight(0xf6faff,0x9890a2,.66))
    web.toneMapping=T.ACESFilmicToneMapping
    const sky=skyDome(T)
    const lighting=detail(T,web,scene,sun,sky)
    lighting.sunlight(pose(track,0))
    // 过渡区须完全落在前移的近景投影内。 Keep the blend inside the forward-shifted shadow frustum.
    const span=96
    atlas=shadowAtlas(web,{filter:lighting.shadow.filter,nearEnd:68,farStart:82})
    sun.shadow.mapSize.set(2048,2048)
    sun.shadow.normalBias=.036
    sun.shadow.bias=-.00012
    Object.assign(sun.shadow.camera,{near:.5,far:500,left:-span,right:span,top:span,bottom:-span})
    sun.shadow.camera.updateProjectionMatrix()
    sky.material.uniforms.haze.value.copy(scene.fog.color)
    scene.add(sky)
    let quality,circuit={t:track,root:scene}
    const budget=playbackBudget()
    function setQuality(level) {
      if(quality===level)return
      const high=level==='fuhd',uhd=high||level==='uhd'
      const next=level==='standard'?makeModel(track,replay.pitLane,true,scenery):
        circuitModel(track,replay.pitLane,true,uhd,scenery,high)
      if(uhd)lighting.scenery(next)
      next.traverse(o=>{
        const m=o.material
        if(o.isMesh&&o.receiveShadow&&!m.isMeshBasicMaterial)atlas.receive(m)
        if(m?.map)m.map.anisotropy=Math.min(uhd?lighting.samples(m):2,web.capabilities.getMaxAnisotropy())
      })
      const previous=circuit.model
      if(high||film){
        // 幽灵车缓存了原材质，切换时须重新绑定。 Rebuild ghost materials after a paint change.
        for(const car of cars){
          pitGhost(car,null,null,false)
          releaseCar(car)
          car.ghost=null
        }
        stream?.dispose()
        stream=null
        film?.dispose()
        lighting.sunlight(pose(track,0),high)
        budget.reset()
        film=high?fuhdLighting(web,scene,sun,sky,true):null
        if(film){
          film.illuminate(track.id)
          stream=film.scenery(next,atlas,track)
          for(const car of cars)film.paint(car,atlas)
        }else ensureEnv()
      }else if(!high){
        ensureEnv()
      }
      circuit={...circuit,model:next}
      atlas.reset(circuit)
      if(previous){scene.remove(previous);disposeScene(previous)}
      scene.add(next)
      quality=canvas.dataset.quality=level
      sky.visible=level!=='standard'&&!film
      canvas.dataset.batches=next.children.length
    }
    // 全车阵共享一次展开的底盘和同款车衣。 Unwrap once and reuse each paint atlas across seats.
    const maps=new Map()
    if(liveries.length) {
      const unique=new Map(liveries.map(t=>[t.key,t]))
      const images=await Promise.all([...unique.values()].map(t=>sidePanel(t.src,signal)))
      try {
        signal.throwIfAborted()
        base.updateMatrixWorld(true)
        base.traverse(o=>{if(o.isMesh&&o.material.name.startsWith('EXT_PAINT'))unwrap(o)})
        let i=0
        for(const t of unique.values())maps.set(t.key,paintAtlas(t,images[i++],.5))
      } finally {for(const image of images)image?.close()}
    }
    const contact=lighting.contact(base)
    cars=replay.names.map((name,i)=>makeCar(base,colors[i],replay.designs?.[i],atlas,maps.get(liveries[i]?.key)??null,contact))
    canvas.dataset.liveries=liveries.map(t=>t.key).join(',')
    scene.add(...cars)
    const cam=new T.PerspectiveCamera(55,1,.08,8000)
    const pivot=cam.clone()
    pivot.position.set(0,3,-10)
    orbit=new OrbitControls(pivot,canvas)
    orbit.enablePan=false
    orbit.minDistance=1.45
    orbit.maxDistance=54
    orbit.maxPolarAngle=1.5
    orbit.rotateSpeed=.6
    orbit.enabled=false
    let frame,focus=0,mode='chase',visible=false
    const direction=sky.material.uniforms.light.value
    const center=new T.Vector3(),eyeOut=new T.Vector3(),lookOut=new T.Vector3()
    const focusPoint={p:new T.Vector3(),left:new T.Vector3(),forward:new T.Vector3(),curve:0}
    const carPoint={p:new T.Vector3(),left:new T.Vector3(),forward:new T.Vector3(),curve:0}
    const poseKeys=replay.poseKeys||[]
    const pitPhaseKey=poseKeys.indexOf('pit_phase')
    const keyCount=poseKeys.length
    const posePoses=replay.poses
    const nCars=cars.length
    // 按车缓存解包后的 lo/hi 姿态对象，避免每帧重复分配。 Cache unpacked lo/hi car states across interpolated frames.
    const cacheLo=Array.from({length:nCars},()=>({idx:-1,s:0,v:0,left:0,ghost:false}))
    const cacheHi=Array.from({length:nCars},()=>({idx:-1,s:0,v:0,left:0,ghost:false}))
    function fillState(slot,index,i,v){
      const row=replay.frames[index]
      if(slot.idx!==index){
        slot.idx=index
        // 仅在帧索引变化时重置可选字段。 Clear previous optional fields only on index change.
        slot.left=0;slot.ghost=false
        for(let j=0;j<keyCount;j++)slot[poseKeys[j]]=undefined
        const data=posePoses?.[index]?.[i]
        if(data){
          for(let j=0;j<keyCount;j++){
            const val=data[j]
            if(val!=null)slot[poseKeys[j]]=val
          }
        }
        if(slot.left===undefined)slot.left=0
        const flag=slot.flag
        // 兼容未导出 ghost 列的旧回放。 Infer non-racing cars in older exports.
        slot.ghost=!!(slot.ghost||slot.finish!=null||flag==='CHEQUERED'||flag==='RETIRED'||flag==='BLACK')
      }
      slot.s=row[i+1]
      slot.v=v
      return slot
    }
    function pitPhaseAt(index,seat){
      return pitPhaseKey>=0?posePoses?.[index]?.[seat]?.[pitPhaseKey]:undefined
    }
    // 缓存容器尺寸，避免每帧写入 DOM 后读 clientWidth 触发同步重排。 Avoid forced reflow every rAF.
    let hostW=0,hostH=0
    function resize() {
      if(!hostW||!hostH){hostW=host.clientWidth;hostH=host.clientHeight}
      const w=hostW,h=hostH
      if(!w||!h)return false
      const near=film&&mode==='chase'?.45:.08
      const [ratio,pixels]=quality==='uhd'?[2,3840*2160]:quality==='hd'?[1.5,1920*1080]:[1,1280*720]
      const scale=film?budget.ratio(w,h,devicePixelRatio):Math.min(devicePixelRatio,ratio,Math.sqrt(pixels/(w*h)))
      const width=Math.round(w*scale),height=Math.round(h*scale)
      if(canvas.width!==width||canvas.height!==height||cam.near!==near) {
        web.setSize(width,height,false)
        cam.near=near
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
      for(let i=0;i<nCars;i++) {
        const car=cars[i]
        const v=(b[i+1]-a[i+1])/seconds
        const start=fillState(cacheLo[i],lo,i,v),end=fillState(cacheHi[i],hi,i,v)
        const snap=f>=1?end:start
        const s=motion(start,end,seconds,f)
        const isFocus=i===focus
        const point=poseInto(track,s.s,s.left,isFocus?focusPoint:carPoint)
        const flag=snap.flag
        car.visible=isFocus||snap.ghost||(!(flag==='BLACK'||flag==='RETIRED')&&!snap.finish)
        pitGhost(car,replay.physics,snap.lane,!!snap.ghost)
        place(car,point,s)
        if(isFocus){target=point;state=s}
      }
      const [eye,look]=chaseViewInto(pose,track,target,state.s,mode==='orbit'?pivot.position:null,eyeOut,lookOut)
      if(mode==='air') {
        eye.copy(target.p).addScaledVector(target.forward,-40).addScaledVector(target.left,23)
        eye.y+=48
        look.copy(target.p).addScaledVector(target.forward,14)
      }
      cam.position.copy(eye)
      cam.lookAt(look)
      sky.position.copy(eye)
      if(quality==='uhd')lighting.visibility(circuit.model,cam,mode!=='air')
      const ahead=film&&mode==='chase'&&frame.rate?
        previewDistances(replay.frames,a[0]+seconds*f,frame.rate,focus):[]
      atlas.prepare(circuit,state.s,direction,false,film?ahead:undefined)
      const close=film&&mode==='chase'?film.chaseShadows(atlas):null
      if(!close)atlas.range.set(68,82)
      const radius=close?.span??span
      if(sun.shadow.camera.right!==radius){
        Object.assign(sun.shadow.camera,{left:-radius,right:radius,top:radius,bottom:-radius})
        sun.shadow.camera.updateProjectionMatrix()
      }
      cam.getWorldDirection(center).multiplyScalar(close?.lead??12).add(eye)
      lighting.align(center,radius)
      sun.position.copy(center).addScaledVector(direction,240)
      sun.target.position.copy(center)
      stream?.view(cam,sun,state.s,ahead)
      if(film)film.draw(scene,cam,{mode,time:a[0]+seconds*f,running:!!frame.rate,car:cars[focus]})
      else web.render(scene,cam)
    }
    orbit.addEventListener('change',draw)
    canvas.ondblclick=()=>{if(mode==='orbit'){pivot.position.set(0,3,-10);orbit.update()}}
    observer=new ResizeObserver(entries=>{
      if(disposed)return
      const rect=entries[0]?.contentRect
      if(rect){hostW=Math.round(rect.width);hostH=Math.round(rect.height)}
      draw()
    })
    observer.observe(host)
    host.append(canvas)
    hostW=host.clientWidth;hostH=host.clientHeight
    return {
      due(t){return !film||budget.due(t)},
      resetClock(){budget.reset();film?.reset?.()},
      render(next,seat,camera,level='uhd',line=true) {
        setQuality(level)
        showGuide(circuit,pose,guide,line,replay.pitLane,pitPhaseAt(next.f>=1?next.hi:next.lo,seat))
        frame=next
        focus=seat
        mode=camera
        visible=true
        orbit.enabled=camera==='orbit'
        draw()
      },
      hide(){visible=false;orbit.enabled=false;film?.reset?.()},
      dispose
    }
  } catch(error) {
    dispose()
    throw error
  }
}
