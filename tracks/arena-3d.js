import * as T from 'three'
import {GLTFLoader} from 'loader'
import {MeshoptDecoder} from 'meshopt'
import {OrbitControls} from 'orbit'
import {RoomEnvironment} from 'room'
import {makeModel} from './model.mjs'
import {makeModel as circuitModel} from './circuit.mjs'
import {surface} from './surfaces.mjs'
import {detail,skyDome,nightLighting} from './detail.js'
import {fuhdLighting,playbackBudget,replayResolution} from './fuhd.js'
import {previewDistances} from './stream.js'
import {shadowAtlas} from './shadows.js'
import {pose,chaseView,tyreView,followRig,freeOffset,markDriver,orbitNear} from './camera.js'
import {mountDial} from './instruments.js'
import {mountStrategy,drawTrackMap,mapDot,selectDot,drawMinimap,startingGrid,compoundColor} from './hud.js'
import {bindTyres,arenaTyres} from './tyre-wear.js'
import {motion,rig,place,powerStatus,pitGhost,prepareGhostCars,releaseCar,showGuide} from './motion.js'
import {bindDetail,updateDetail,bindRearLights,updateRearLights} from './car-detail.js'
import {paintAtlas,wrapTexture,alignRaceWrap,separateWrapUV,racePaint,finishSill,unwrapRaceCar} from './paint.js'
import {fantasque,drawFantasque} from './fantasque.js'
import {autumn,drawWrap} from './autumn.js'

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
  const tiles=new Map()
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
    if(b.tile==null)group.add(mesh)
    else {
      let tile=tiles.get(b.tile)
      if(!tile){
        tile=new T.Group()
        tile.bounds=new T.Box3()
        tiles.set(b.tile,tile)
        group.add(tile)
      }
      tile.bounds.union(geo.boundingBox)
      tile.add(mesh)
    }
  }
  if(tiles.size)group.tiles=tiles
  return group
}

// 雾按视深计算，使用最远视锥角点保留宽屏边缘。 Allow for the corners of the view frustum.
function limitDistantTiles(model,cam,fog) {
  if(!model.tiles)return
  const e=cam.projectionMatrix.elements
  const extent=fog?.isFogExp2?Math.sqrt(Math.log(512))/fog.density*Math.hypot(1,1/e[0],1/e[5]):Infinity
  for(const tile of model.tiles.values())tile.visible=tile.bounds.distanceToPoint(cam.position)<=extent
}

async function sidePanel(src,signal) {
  if(!src)return null
  try {
    const response=await fetch(src,{signal})
    if(response.ok)return await createImageBitmap(await response.blob())
  } catch { /* 缺图时沿用号码和色带。 Keep the racing stripes if art is missing. */ }
  return null
}

function makeCar(base,color,design,atlas,map,contact,original) {
  const car=base.clone()
  const paint=original?null:racePaint(base.getObjectByName('BODY_1').material,map,color)
  if(map?.userData.fantasque){
    paint.clearcoat=.35
    paint.roughness=.38
    paint.metalness=.10
  }
  car.traverse(o=>{
    if(!o.isMesh)return
    o.castShadow=o.receiveShadow=true
    if(paint&&o.material.name==='AIF1_Wrap')o.material=paint
    atlas.receive(o.material)
  })
  if(paint)finishSill(paint)
  bindDetail(car)
  rig(car,design)
  bindRearLights(car)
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
  const scene=new T.Scene(),originals=new Map()
  let web,envMap,orbit,observer,sun,atlas,film,stream,disposed=false,cars=[]
  const dial=document.createElement('div')
  const speedometer=mountDial(dial)
  const strategy=document.createElement('aside')
  strategy.className='fm-strategy'
  const updateStrategy=mountStrategy(strategy)
  let grid
  const map=document.createElement('canvas'),mini=document.createElement('canvas')
  map.className='fm-mini'
  map.width=mini.width=440
  map.height=mini.height=300
  const ctx=map.getContext('2d'),bounds=new T.Box3()
  for(const r of track.samples)bounds.expandByPoint(new T.Vector3(r[1],r[2],r[3]))
  const toMap=drawTrackMap(mini,track,bounds)
  const dots=colors.map(color=>mapDot(color))
  const tag=document.createElement('span')
  tag.className='rk-follow-tag'
  tag.setAttribute('aria-hidden','true')
  tag.hidden=true
  let settle=0
  function dispose() {
    if(disposed)return
    disposed=true
    dial.remove()
    strategy.remove()
    map.remove()
    for(const dot of dots){dot.material.map.dispose();dot.material.dispose()}
    tag.remove()
    cancelAnimationFrame(settle)
    observer?.disconnect()
    orbit?.dispose()
    atlas?.dispose()
    for(const car of cars){
      pitGhost(car,null,null,false)
      for(const {mesh,near} of car.detailParts)mesh.geometry=near
      releaseCar(car)
    }
    stream?.dispose()
    film?.dispose()
    disposeScene(scene)
    for(const model of originals.values())disposeScene(model)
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
    scene.add(sun,sun.target,new T.HemisphereLight(0xf6faff,0x9890a2,.66))
    web.toneMapping=T.ACESFilmicToneMapping
    const sky=skyDome(T),night=nightLighting(T,scene,sun,sky)
    const lighting=detail(T,web,scene,sun,sky)
    lighting.sunlight(pose(track,0))
    // 过渡区须完全落在前移的近景投影内。 Keep the blend inside the forward-shifted shadow frustum.
    const span=96
    atlas=shadowAtlas(web,{filter:lighting.shadow.filter,nearEnd:68,farStart:82})
    Object.assign(sun.shadow.camera,{near:.5,far:500,left:-span,right:span,top:span,bottom:-span})
    sun.shadow.camera.updateProjectionMatrix()
    sky.material.uniforms.haze.value.copy(scene.fog.color)
    scene.add(sky)
    let quality,circuit={t:track,root:scene}
    const budget=playbackBudget()
    const resolution=replayResolution()
    function setQuality(level) {
      if(quality===level)return
      resolution.reset(true)
      const high=level==='fuhd',uhd=high||level==='uhd'
      const next=level==='standard'?makeModel(track,replay.pitLane,true,scenery):
        circuitModel(track,replay.pitLane,true,uhd,scenery,high)
      if(uhd)lighting.scenery(next,!high,track)
      next.traverse(o=>{
        const m=o.material
        if(o.isMesh&&track.id==='abudhabi'&&uhd&&!high){
          o.receiveShadow=m.name==='Asphalt'
          o.castShadow=false
        }else if(o.isMesh&&o.receiveShadow&&!m.isMeshBasicMaterial)atlas.receive(m)
        if(m?.map)m.map.anisotropy=Math.min(uhd?lighting.samples(m):2,web.capabilities.getMaxAnisotropy())
      })
      const previous=circuit.model
      if(high||film){
        // 幽灵车缓存了原材质，切换时须重新绑定。 Rebuild ghost materials after a paint change.
        for(const car of cars){
          pitGhost(car,null,null,false)
          if(car.ghost)for(const material of car.ghost.materials.values())material.dispose()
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
          for(const car of cars)film.paint(car,atlas,true)
        }
      }
      circuit={...circuit,model:next}
      atlas.reset(circuit)
      if(previous){scene.remove(previous);disposeScene(previous)}
      scene.add(next)
      quality=canvas.dataset.quality=level
      sky.visible=track.id==='abudhabi'||level!=='standard'&&!film
      night.select(track,uhd&&!high)
      prepareGhostCars(web,scene,cam,cars)
      canvas.dataset.batches=next.tiles?Array.from(next.tiles.values()).reduce((n,t)=>n+t.children.length,0):next.children.length
    }
    // 全车阵共享一次展开的底盘和同款车衣。 Unwrap once and reuse each paint atlas across seats.
    const maps=new Map(),numbered=new Set()
    let hasArt=false,numbersCar,autumnCar,fantasqueCar
    if(liveries.length) {
      const unique=new Map(liveries.map(t=>[t.key,t]))
      for(const [key,t] of unique){
        if(!t.model)continue
        const bytes=await read(key+'.glb',signal)
        signal.throwIfAborted()
        const model=(await loader.parseAsync(bytes,'')).scene
        if(signal.aborted){
          disposeScene(model)
          signal.throwIfAborted()
        }
        originals.set(key,model)
        unique.delete(key)
      }
      const images=await Promise.all([...unique.values()].map(t=>sidePanel(t.src,signal)))
      try {
        signal.throwIfAborted()
        base.updateMatrixWorld(true)
        if(liveries.some(t=>t.layout==='fantasque')){
          fantasqueCar=base.clone()
          unwrapRaceCar(fantasqueCar,fantasque)
        }
        if(liveries.some(t=>t.layout==='autumn')){
          // Only split seams on the optional car. Stock meshes stay shared.
          autumnCar=base.clone()
          unwrapRaceCar(autumnCar,autumn)
        }
        let i=0
        for(const t of unique.values()){
          const img=images[i++]
          if(t.layout!=='autumn'&&t.layout!=='fantasque'){
            if(img)hasArt=true
            else numbered.add(t.key)
            if(img&&t.baked){
              const canvas=document.createElement('canvas')
              canvas.width=1536
              canvas.height=1024
              canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height)
              maps.set(t.key,wrapTexture(canvas))
            }else maps.set(t.key,paintAtlas({...t,numbered:!img},img,.5))
            continue
          }
          const ship=t.layout==='fantasque'
          const map=new T.CanvasTexture(ship?drawFantasque(t,img,.5):drawWrap(img,{panel:true,scale:.5}))
          if(ship)map.userData.fantasque=true
          map.colorSpace=T.SRGBColorSpace
          map.flipY=false
          map.anisotropy=8
          maps.set(t.key,map)
        }
        // Use a second UV set only for a mixed grid. With no image, use the
        // same high-contrast numbers on both sides as the standalone replay.
        if(numbered.size){
          numbersCar=base
          if(hasArt){
            numbersCar=base.clone()
            separateWrapUV(numbersCar.getObjectByName('BODY_1'))
          }
          alignRaceWrap(numbersCar.getObjectByName('BODY_1'),true)
        }
        if(hasArt)alignRaceWrap(base.getObjectByName('BODY_1'),false)
      } finally {for(const image of images)image?.close()}
    }
    const contact=lighting.contact(base)
    cars=replay.names.map((name,i)=>{
      const t=liveries[i]
      const original=originals.get(t?.key)
      const chassis=original??(t?.layout==='fantasque'?fantasqueCar:t?.layout==='autumn'?autumnCar:numbered.has(t?.key)?numbersCar:base)
      const car=makeCar(chassis,colors[i],replay.designs?.[i],atlas,maps.get(t?.key)??null,contact,!!original)
      const compounds=replay.poseKeys?.includes('compound')
      if(compounds||replay.physics==='grip-20')bindTyres(car,i,compounds&&compoundColor,k=>stateAt(k,i,0))
      return car
    })
    canvas.dataset.liveries=liveries.map(t=>t.key).join(',')
    canvas.dataset.baked=liveries.filter(t=>t.baked&&!numbered.has(t.key)).map(t=>t.key).join(',')
    scene.add(...cars)
    originals.clear()
    const cam=new T.PerspectiveCamera(55,1,.08,8000)
    const pivot=cam.clone()
    pivot.position.set(0,3,-10)
    orbit=new OrbitControls(pivot,canvas)
    orbit.enablePan=false
    orbit.minDistance=1.45
    orbit.maxDistance=54
    orbit.maxPolarAngle=1.5
    orbit.rotateSpeed=.53
    orbit.zoomSpeed=.85
    orbit.enableDamping=true
    orbit.dampingFactor=.2
    const lead=new T.Vector3()
    let priorTime=-1,lastDraw=0,refocus=true,reframe=true
    orbit.enabled=false
    let frame,focus=0,mode='chase',visible=false
    const direction=sky.material.uniforms.light.value
    const center=new T.Vector3()
    // 里程和姿态共用父播放器的两个采样帧。 Share the parent player's interpolation interval.
    function stateAt(index,i,v) {
      const row=replay.frames[index]
      const data=replay.poses?.[index]?.[i]
      const state={s:row[i+1],v,left:0}
      if(data)for(const [j,key] of replay.poseKeys.entries())if(data[j]!=null)state[key]=data[j]
      arenaTyres(state,replay.telemetry?.[index]?.[i]?.[4])
      // 兼容未导出 ghost 列的旧回放。 Infer non-racing cars in older exports.
      state.ghost ||= state.finish!=null || ['CHEQUERED','RETIRED','BLACK'].includes(state.flag)
      return state
    }
    let interval
    function samplePair(lo,hi){
      const a=replay.frames[lo],b=replay.frames[hi]
      if(interval?.a===a&&interval.b===b)return interval
      const seconds=b[0]-a[0]
      const pairs=cars.map((_,i)=>{
        const v=(b[i+1]-a[i+1])/seconds
        return [stateAt(lo,i,v),stateAt(hi,i,v)]
      })
      return interval={a,b,pairs,seconds}
    }
    let w=0,h=0
    function resize() {
      // HUD 更新后读取布局会阻塞每帧。 Measure on first display, then use ResizeObserver.
      if(!w||!h){w=host.clientWidth;h=host.clientHeight}
      if(!w||!h)return false
      const near=mode==='orbit'?orbitNear(pivot.position):film&&mode==='chase'?.45:.08
      const [ratio,pixels]=quality==='uhd'?[2,3840*2160]:quality==='hd'?[1.5,1920*1080]:[1,1280*720]
      const full=Math.min(devicePixelRatio,ratio,Math.sqrt(pixels/(w*h)))
      const scale=film?budget.ratio(w,h,devicePixelRatio):frame.rate?resolution.ratio(w,h,full):full
      const width=Math.round(w*scale),height=Math.round(h*scale)
      if(canvas.width!==width||canvas.height!==height||cam.near!==near) {
        if(canvas.width!==width||canvas.height!==height)web.setSize(width,height,false)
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
      grid??=startingGrid(replay.frames[0].slice(1).map(s=>({s})))
      const {a,seconds,pairs}=samplePair(lo,hi)
      const raining=replay.surface?.rain?.[lo]??(replay.surface?.weather==='lasting')
      updateRearLights(cars,a[0]+seconds*f,raining,trackId==='abudhabi')
      let target,state
      for(const [i,car] of cars.entries()) {
        const [start,end]=pairs[i]
        const snap=f>=1?end:start
        const s=motion(start,end,seconds,f,track)
        const point=pose(track,s.s,s.left,snap.lane==="OUT")
        car.visible=i===focus||snap.ghost||(!['BLACK','RETIRED'].includes(snap.flag)&&!snap.finish)
        if(car.visible)car.tyres?.sample(start,end,f,lo,frame.rate)
        pitGhost(car,replay.physics,snap.lane,!!snap.ghost)
        place(car,point,s)
        const dot=dots[i]
        dot.position.copy(car.position)
        dot.visible=false
        selectDot(dot,i===focus,1,car,cam)
        if(i===focus){
          target=point
          state=s
          const power=Number.isFinite(snap.energy_kj)?powerStatus({attack_ticks:0,...snap}):null
          speedometer(Math.max(0,Math.round(s.speed*3.6)),power,start,end,f)
          snap.pit={phase:snap.pit_phase,wait:snap.pit_wait,serving:snap.pit_serving,
            request:snap.pit_request,denial:snap.pit_denial}
          updateStrategy(snap,grid[i],replay.laps,a[0]+seconds*f,replay.pitLane?.limit,
            replay.laps>1,hi===replay.frames.length-1&&f>=1,snap.race_flag==='VSC')
        }
      }
      const local=((state.s%track.length)+track.length)%track.length
      const gate=track.checkpoints?.find(g=>g.s>local)
      drawMinimap(ctx,mini,toMap,cars,dots,focus,gate&&pose(track,gate.s).p)
      const [start,end]=pairs[focus]
      const inspection=mode==='chase'&&frame.wheel>=0&&tyreView(cars[focus],frame.wheel,state.s,cam.aspect)
      const [eye,look]=inspection||chaseView(pose,track,target,state.s,mode==='orbit'?pivot.position:null,
        {a:start,b:end,seconds,t:f})
      if(mode==='free'){
        if(reframe){
          pivot.position.copy(freeOffset(target.forward))
          orbit.update()
          reframe=false
        }
        const now=performance.now(),time=a[0]+seconds*f
        cam.position.copy(pivot.position)
        look.set(0,0,0)
        followRig(cam,look,target.p,target.forward,state.speed,lead,(now-lastDraw)/1000,
          refocus||time<priorTime||time-priorTime>.5)
        eye.copy(cam.position)
        refocus=false
        priorTime=time
        lastDraw=now
      }
      if(mode==='air') {
        eye.copy(target.p).addScaledVector(target.forward,-40).addScaledVector(target.left,23)
        eye.y+=48
        look.copy(target.p).addScaledVector(target.forward,14)
      }
      cam.position.copy(eye)
      cam.lookAt(look)
      night.update(eye,target)
      sky.position.copy(eye)
      limitDistantTiles(circuit.model,cam,scene.fog)
      if(quality==='uhd')lighting.visibility(circuit.model,cam,mode!=='air')
      const ahead=film&&mode==='chase'&&frame.rate?
        previewDistances(replay.frames,a[0]+seconds*f,frame.rate,focus):[]
      if(track.id!=='abudhabi'||quality!=='uhd')atlas.prepare(circuit,state.s,direction,false,film?ahead:undefined)
      const close=atlas.closeView(mode==='air'?null:eye.distanceTo(target.p))
      if(!film){
        sun.shadow.normalBias=close?.006:.036
        sun.shadow.bias=close?-.000022:-.00012
      }
      const radius=close?.span??span
      if(sun.shadow.camera.right!==radius){
        Object.assign(sun.shadow.camera,{left:-radius,right:radius,top:radius,bottom:-radius})
        sun.shadow.camera.updateProjectionMatrix()
      }
      cam.getWorldDirection(center).multiplyScalar(close?.lead??12).add(eye)
      lighting.align(center,radius,eye.distanceTo(cars[focus].position)<20?cars[focus]:null,state.speed)
      sun.position.copy(center).addScaledVector(direction,240)
      sun.target.position.copy(center)
      updateDetail(cars,cam)
      stream?.view(cam,sun,state.s,ahead)
      if(film)film.draw(scene,cam,{mode,time:a[0]+seconds*f,running:!!frame.rate,car:cars[focus]})
      else if(mode==='chase'&&trackId!=='abudhabi')atlas.draw(cam,sun,cars,()=>web.render(scene,cam))
      else web.render(scene,cam)
      markDriver(tag,cam,cars[focus],mode==='free',colors[focus],replay.names[focus],
        Math.round(state.speed*3.6),w,h)
    }
    // Continue a drag while paused, without leaving an idle render loop.
    orbit.addEventListener('change',()=>{
      if(settle||!orbit.enabled)return
      settle=requestAnimationFrame(()=>{
        settle=0
        if(disposed||!visible||!orbit.enabled)return
        orbit.update()
        if(!frame?.rate)draw()
      })
    })
    const orbitOffset=new T.Vector3(0,3,-10),free=new T.Vector3()
    function resetAngle(){
      orbit.enableDamping=false
      orbit.update()
      orbit.enableDamping=true
      if(mode==='free')reframe=refocus=true
      else pivot.position.set(0,3,-10)
      draw()
    }
    canvas.ondblclick=()=>{if(orbit.enabled)resetAngle()}
    observer=new ResizeObserver(([{contentRect}])=>{
      const width=Math.round(contentRect.width),height=Math.round(contentRect.height)
      if(disposed||w===width&&h===height)return
      w=width;h=height
      resolution.reset(true)
      if(w&&h)draw()
    })
    observer.observe(host)
    host.append(canvas,tag,dial,map,strategy)
    return {
      due(t){
        if(film)return budget.due(t)
        resolution.sample(t)
        return true
      },
      resetClock(){resolution.reset();budget.reset();film?.reset?.()},
      render(next,seat,camera,level='uhd',line=true) {
        setQuality(level)
        const snap=samplePair(next.lo,next.hi).pairs[seat][next.f>=1?1:0]
        showGuide(circuit,pose,guide,line&&!(next.wheel>=0),replay.pitLane,snap.pit_phase,next.guideSpeed)
        frame=next
        if(mode!==camera){
          orbit.enabled=false
          orbit.enableDamping=false
          orbit.update()
          orbit.enableDamping=true
          if(mode==='free')free.copy(pivot.position)
          if(mode==='orbit')orbitOffset.copy(pivot.position)
          orbit.minDistance=camera==='free'?5:1.45
          orbit.maxDistance=camera==='free'?500:54
          if(camera==='orbit')pivot.position.copy(orbitOffset)
          if(camera==='free'&&!reframe)pivot.position.copy(free)
          refocus=true
        }
        if(focus!==seat||!visible)refocus=true
        focus=seat
        mode=camera
        visible=true
        orbit.enabled=camera==='orbit'||camera==='free'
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
