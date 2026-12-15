import * as T from 'three'
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { createCar, teams } from './car.js'

import { GLTFExporter } from 'three/addons/exporters/GLTFExporter.js'
import { assetURL } from './show-car.js'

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
  const {car,setLivery}=await createCar()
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
  const keys=Object.keys(teams)
  const strip=document.querySelector('section')
  const bare=document.querySelector('#bare')
  const download=document.querySelector('#download')
  let current=null, wanted=null, exporting=false
  const thumbnails=new IntersectionObserver(entries=>{
    for(const {target,isIntersecting} of entries){
      if(!isIntersecting)continue
      target.src=assetURL(target.parentElement.dataset.team)
      thumbnails.unobserve(target)
    }
  },{root:strip,rootMargin:'0px 180px'})
  const cards=keys.map(key=>{
    const team=teams[key]
    const button=document.createElement('button')
    button.dataset.team=key
    const img=new Image()
    img.loading='lazy'
    img.alt=''
    thumbnails.observe(img)
    const no=document.createElement('span')
    no.textContent=team.no
    button.append(img,no,team.name)
    button.onclick=()=>select(key)
    strip.append(button)
    return button
  })
  async function select(key){
    if(exporting)return
    wanted=key
    download.disabled=true
    try{
      if(!await setLivery(key))return
      current=key
      const team=teams[key]
      const index=keys.indexOf(key)
      const accent=team ? (team.ink==='#ffffff' ? team.base : team.dark) : '#656a76'
      document.documentElement.style.setProperty('--accent',accent)
      document.querySelector('h1').textContent=team ? (key==='quartermaster-race'?'军需官':team.label) : 'Formula Meow'
      document.querySelector('#variant').textContent=key==='gpt'?'Astra · 白龙':key==='astra'?'绿白':team?'':'素车'
      document.querySelector('#number').textContent=team?.no||'—'
      document.querySelector('#count').textContent=(team?String(index+1).padStart(2,'0'):'—')+' / '+keys.length
      cards.forEach(b=>b.setAttribute('aria-pressed',b.dataset.team===key))
      bare.setAttribute('aria-pressed',!team)
      cards[index]?.scrollIntoView({block:'nearest',inline:'nearest'})
      render()
      studio.dataset.team=key||'bare'
      status.hidden=true
    }catch(error){
      if(wanted!==key)return
      wanted=current
      status.textContent='未能载入涂装，请重新选择。'
      status.hidden=false
      console.error(error)
    }finally{
      download.disabled=exporting || wanted!==current || !studio.dataset.team
    }
  }
  function step(by){
    const index=keys.indexOf(wanted)
    select(keys[index===-1?(by===1?0:keys.length-1):(index+by+keys.length)%keys.length])
  }
  bare.onclick=()=>select(null)
  document.querySelector('#prev').onclick=()=>step(-1)
  document.querySelector('#next').onclick=()=>step(1)
  document.addEventListener('keydown',event=>{
    if(event.altKey||event.metaKey||event.ctrlKey)return
    if(['ArrowLeft','ArrowRight'].includes(event.key)){
      event.preventDefault()
      step(event.key==='ArrowLeft'?-1:1)
    }
  })
  download.onclick=async()=>{
    if(download.disabled)return
    exporting=download.disabled=true
    download.textContent='导出中…'
    try{
      const data=await new GLTFExporter().parseAsync(car,{binary:true})
      const link=document.createElement('a')
      link.download=current?teams[current].no+'-'+current+'.glb':'AIF1-bare.glb'
      link.href=URL.createObjectURL(new Blob([data],{type:'model/gltf-binary'}))
      link.click()
      setTimeout(()=>URL.revokeObjectURL(link.href),30000)
    }catch(error){
      status.textContent='导出失败，请重试。'
      status.hidden=false
      console.error(error)
    }finally{
      exporting=download.disabled=false
      download.textContent='下载 GLB　↓'
    }
  }
  document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>view(b.dataset.view))
  controls.addEventListener('start',()=>document.querySelectorAll('[data-view]').forEach(b=>b.setAttribute('aria-pressed','false')))
  studio.append(renderer.domElement)
  view(selected)
  await select('gemini')
  window.addEventListener('resize',()=>view(selected))
}
init().catch(error=>{status.textContent='无法载入赛车，请检查 WebGL 2 与本地资源。'; console.error(error)})
