import * as T from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'

export async function mount(container, current){
  const renderer = new T.WebGLRenderer({antialias:true,alpha:true})
  renderer.setPixelRatio(Math.min(devicePixelRatio,2))
  renderer.toneMapping=T.ACESFilmicToneMapping
  renderer.shadowMap.enabled=true
  renderer.shadowMap.type=T.PCFSoftShadowMap
  container.append(renderer.domElement)
  const scene=new T.Scene(), camera=new T.PerspectiveCamera(24,1,.05,80)
  const room=new RoomEnvironment(), pmrem=new T.PMREMGenerator(renderer)
  scene.environment=pmrem.fromScene(room,.05).texture
  scene.environmentIntensity=.85
  pmrem.dispose()
  room.dispose()
  const key=new T.DirectionalLight(0xfffaff,2.6)
  key.position.set(-3,8,4)
  key.castShadow=true
  Object.assign(key.shadow.camera,{left:-4,right:4,top:4,bottom:-4,near:.2,far:18})
  key.shadow.mapSize.set(2048,2048)
  key.shadow.normalBias=.004
  const floor=new T.Mesh(new T.PlaneGeometry(30,30),new T.ShadowMaterial({opacity:.17}))
  floor.rotation.x=-Math.PI/2
  floor.position.y=-.005
  floor.receiveShadow=true
  scene.add(key,floor)
  const canvas=document.createElement('canvas')
  canvas.width=canvas.height=128
  const ctx=canvas.getContext('2d'), g=ctx.createRadialGradient(64,64,0,64,64,64)
  g.addColorStop(0,'#101024cf')
  g.addColorStop(.55,'#10102475')
  g.addColorStop(1,'#10102400')
  ctx.fillStyle=g
  ctx.fillRect(0,0,128,128)
  const shade=new T.MeshBasicMaterial({map:new T.CanvasTexture(canvas),transparent:true,depthWrite:false})
  function shadow(x,z,w,l){
    const shape=new T.Mesh(new T.PlaneGeometry(w,l),shade)
    shape.position.set(x,-.002,z)
    shape.rotation.x=-Math.PI/2
    scene.add(shape)
  }
  shadow(0,0,2.8,6.3)
  shadow(0,2.3,2.4,1.4)
  for(const x of [-.74,.74])for(const z of [-1.9,1.5])shadow(x,z,.87,.88)
  const controls=new OrbitControls(camera,renderer.domElement)
  controls.enablePan=false
  controls.maxPolarAngle=Math.PI*.497
  const render=()=>renderer.render(scene,camera)
  controls.addEventListener('change',render)
  const views={hero:[-1,.4,.52],top:[-.001,1,0],rear:[-.12,.3,-1],side:[-1,.095,0]}
  let selected='hero'
  function view(name){
    selected=name
    const w=container.clientWidth,h=container.clientHeight
    renderer.setSize(w,h)
    camera.aspect=w/h
    camera.updateProjectionMatrix()
    const dist=Math.max((name==='rear'?3.1:6.4)/camera.aspect,name==='top'?2.9:2.65)*2.42
    controls.target.set(0,.5,0)
    camera.position.copy(controls.target).addScaledVector(new T.Vector3(...views[name]).normalize(),dist)
    controls.minDistance=2.4
    controls.maxDistance=dist*2
    controls.update()
    document.querySelectorAll('[data-view]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.view===name))
    render()
  }
  new ResizeObserver(()=>view(selected)).observe(container)
  document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>view(b.dataset.view))
  controls.addEventListener('start',()=>document.querySelectorAll('[data-view]').forEach(b=>b.setAttribute('aria-pressed','false')))
  const loader=new GLTFLoader(), cache=new Map()
  let active,requested
  function reshape(){
    const design=current()
    active.getObjectByName('BODY').position.y=design.suspension.ride_height-.04
    active.traverse(o=>{
      const front=o.name.startsWith('FRONTWINGMOVING')
      if(!front&&!o.name.startsWith('WING_REAR_'))return
      const wing=front?design.front_wing:design.rear_wing
      // 沿原铰链调攻角，避免重复缩放。 Always transform from the original hinge.
      const scale=wing.width/(front?1.8:1)
      o.position.x=o.userData.aeroClosed[12]*scale
      o.scale.set(scale,1,wing.chord/(front?.28:.36))
      o.rotation.x=T.MathUtils.degToRad(wing.angle-(front?18:24))
    })
    render()
  }
  async function load(name){
    requested=name
    if(!cache.has(name))cache.set(name,loader.loadAsync('/'+name+'.glb'))
    const {scene:car}=await cache.get(name)
    if(requested!==name)return
    if(active)scene.remove(active)
    active=car
    car.traverse(o=>{
      if(o.isMesh)o.castShadow=o.receiveShadow=true
      if(o.material?.map)o.material.map.anisotropy=8
    })
    scene.add(active)
    reshape()
    document.querySelectorAll('[data-car]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.car===name))
  }
  document.querySelectorAll('[data-car]').forEach(b=>b.onclick=()=>load(b.dataset.car))
  view('hero')
  await load('04-gemini')
  container.querySelector('#loading').hidden=true
  return reshape
}
