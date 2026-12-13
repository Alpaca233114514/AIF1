import * as T from 'three'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { createCar, teams } from './car.js'

const studio=document.querySelector('#studio')
const status=document.querySelector('#status')
async function init(){
  const renderer=new T.WebGLRenderer({antialias:true,alpha:true,preserveDrawingBuffer:true})
  renderer.setPixelRatio(Math.min(devicePixelRatio,2))
  renderer.shadowMap.enabled=true
  renderer.shadowMap.type=T.PCFSoftShadowMap
  renderer.toneMapping=T.ACESFilmicToneMapping
  const scene=new T.Scene()
  const generator=new T.PMREMGenerator(renderer)
  const room=new RoomEnvironment()
  scene.environment=generator.fromScene(room,.04).texture
  room.dispose()
  generator.dispose()
  scene.environmentIntensity=.74
  const light=new T.DirectionalLight(0xfff9f4,2.05)
  light.position.set(3,7,3)
  light.castShadow=true
  Object.assign(light.shadow.camera,{left:-4,right:4,top:4,bottom:-4,near:.2,far:19})
  light.shadow.mapSize.set(2048,2048)
  light.shadow.normalBias=.004
  const floor=new T.Mesh(new T.PlaneGeometry(50,50),new T.ShadowMaterial({opacity:.095}))
  floor.receiveShadow=true
  floor.rotation.x=-Math.PI/2
  floor.position.y=-.003
  scene.add(floor,light)
  const canvas=document.createElement('canvas')
  canvas.width=canvas.height=256
  const ctx=canvas.getContext('2d')
  const shade=ctx.createRadialGradient(128,128,0,128,128,128)
  shade.addColorStop(0,'#000b')
  shade.addColorStop(.6,'#0006')
  shade.addColorStop(1,'#0000')
  ctx.fillStyle=shade
  ctx.fillRect(0,0,256,256)
  const shadow=new T.MeshBasicMaterial({transparent:true,map:new T.CanvasTexture(canvas),depthWrite:false})
  function contact(x,z,w,d){
    const mesh=new T.Mesh(new T.PlaneGeometry(w,d),shadow)
    mesh.rotation.x=-Math.PI/2
    mesh.position.set(x,-.001,z)
    scene.add(mesh)
  }
  contact(0,0,2.5,6.2)
  contact(0,2.3,2.25,1.3)
  for(const x of [-.75,.75]){
    contact(x,1.5,.68,.68)
    contact(x,-1.896,.76,.68)
  }
  const camera=new T.PerspectiveCamera(24,1,.05,100)
  const controls=new OrbitControls(camera,renderer.domElement)
  controls.enablePan=false
  controls.maxPolarAngle=Math.PI*.497
  const {car,setLivery,modelURL}=await createCar()
  scene.add(car)
  const render=()=>renderer.render(scene,camera)
  controls.addEventListener('change',render)
  const views={hero:[1,.24,.41],left:[1,.07,0],right:[-1,.07,0],top:[.001,1,0],back:[.15,.26,-1]}
  let selected='hero'
  function view(key){
    selected=key
    const w=studio.clientWidth,h=studio.clientHeight
    camera.aspect=w/h
    camera.updateProjectionMatrix()
    renderer.setSize(w,h)
    const target=new T.Vector3(0,.47,0)
    const forward=new T.Vector3(...views[key]).normalize()
    const dist=Math.max((key==='back'?3.4:6.55)/camera.aspect, key==='top'?3.45:2.65)*2.46
    controls.target.copy(target)
    controls.minDistance=2.2
    controls.maxDistance=dist*2.5
    camera.position.copy(target).addScaledVector(forward,dist)
    controls.update()
    render()
    document.querySelectorAll('[data-view]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.view===key))
  }
  async function select(key){
    if(!await setLivery(key))return
    const {no,label}=teams[key]
    document.documentElement.style.setProperty('--accent',{gemini:'#6042d5',claude:'#d44912',gpt:'#007875'}[key])
    document.querySelector('h1').textContent=label
    document.querySelector('#number').textContent=no
    const link=document.querySelector('#download')
    link.download=no+'-'+key+'.glb'
    link.href=modelURL ? modelURL(key) : './models/'+link.download
    document.querySelectorAll('[data-team]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.team===key))
    render()
    studio.dataset.team=key
  }
  document.querySelectorAll('[data-team]').forEach(b=>b.onclick=()=>select(b.dataset.team))
  document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>view(b.dataset.view))
  controls.addEventListener('start',()=>document.querySelectorAll('[data-view]').forEach(b=>b.setAttribute('aria-pressed','false')))
  studio.append(renderer.domElement)
  view(selected)
  await select('gemini')
  window.addEventListener('resize',()=>view(selected))
  status.hidden=true
}
init().catch(error=>{status.textContent='无法载入赛车，请检查 WebGL 2 与本地资源。'; console.error(error)})
