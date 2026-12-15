import * as T from 'three'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'
import {RoomEnvironment} from 'three/addons/environments/RoomEnvironment.js'
import {GLTFExporter} from 'three/addons/exporters/GLTFExporter.js'
import {createCar} from './car.js'
import {assetURL} from './show-car.js'
import {autumn,drawWrap,credit,edition,panelRect} from './autumn.js'

const $=s=>document.querySelector(s)
function save(blob,name){
  const link=document.createElement('a')
  link.download=name
  link.href=URL.createObjectURL(blob)
  link.click()
  setTimeout(()=>URL.revokeObjectURL(link.href),30000)
}
async function show(){
  const stage=$('#studio'),art=$('#original'),dialog=$('dialog')
  dialog.addEventListener('click',e=>{if(e.target===dialog)dialog.close()})
  if(document.body.hasAttribute('data-race')){
    const path=location.protocol==='file:'?'./adachi-race.html':'./race'
    $('#race').href=path+'?driver=adachi&view=orbit&angle=side'
    $('#race').hidden=false
  }
  const [{car,paint}]=await Promise.all([createCar(autumn),document.fonts.ready])
  const chassisCredit=car.userData.credits+' adachi 00'
  let priorURL
  async function dress(src,byline=''){
    const image=src?new Image():null
    if(src){
      image.src=src
      await image.decode()
    }
    const map=new T.CanvasTexture(drawWrap(image))
    if(src){
      if(priorURL)URL.revokeObjectURL(priorURL)
      priorURL=src
      art.src=src
      $('#thumb').src=src
      $('#thumb').hidden=false
      $('#art span').textContent='查看原画'
      $('#change').hidden=false
      $('small').textContent=byline||'本地原画'
    }
    map.colorSpace=T.SRGBColorSpace
    map.flipY=false
    map.anisotropy=8
    paint.map?.dispose()
    paint.map=map
    car.userData.credits=byline?chassisCredit+' · '+byline:chassisCredit
  }
  if($('#asset-cover'))await dress(assetURL('cover'),credit)
  else if($('#asset-quartermaster-race'))await dress(assetURL('quartermaster-race'),'FM · 军需官')
  else await dress(null)
  paint.color.set(0xffffff)
  paint.roughness=.42
  paint.metalness=.12
  car.userData.livery=edition
  const renderer=new T.WebGLRenderer({alpha:true,antialias:true,preserveDrawingBuffer:true})
  renderer.setPixelRatio(Math.min(devicePixelRatio,2))
  renderer.toneMapping=T.ACESFilmicToneMapping
  renderer.shadowMap.enabled=true
  renderer.shadowMap.type=T.PCFSoftShadowMap
  const scene=new T.Scene(),env=new RoomEnvironment(),pmrem=new T.PMREMGenerator(renderer)
  scene.environment=pmrem.fromScene(env,.04).texture
  scene.environmentIntensity=.68
  pmrem.dispose();env.dispose()
  const key=new T.DirectionalLight(0xfff6eb,2.1)
  key.position.set(3,8,4)
  key.castShadow=true
  key.shadow.mapSize.set(2048,2048)
  key.shadow.normalBias=.006
  Object.assign(key.shadow.camera,{left:-4,right:4,top:4,bottom:-4,near:.1,far:19})
  const fill=new T.DirectionalLight(0xd9ebff,1.1)
  fill.position.set(-4,5,-3)
  const floor=new T.Mesh(new T.PlaneGeometry(50,50),new T.ShadowMaterial({opacity:.14}))
  floor.rotation.x=-Math.PI/2
  floor.position.y=-.004
  floor.receiveShadow=true
  scene.add(car,key,fill,floor,new T.HemisphereLight(0xfff8ee,0xe6c7bc,.56))
  const shadow=document.createElement('canvas')
  shadow.width=shadow.height=256
  const g=shadow.getContext('2d')
  const shade=g.createRadialGradient(128,128,0,128,128,128)
  shade.addColorStop(0,'#140f21cb');shade.addColorStop(.51,'#16111e78');shade.addColorStop(1,'#23151c00')
  g.fillStyle=shade;g.fillRect(0,0,256,256)
  const material=new T.MeshBasicMaterial({map:new T.CanvasTexture(shadow),transparent:true,depthWrite:false})
  function contact(x,z,w,d){
    const m=new T.Mesh(new T.PlaneGeometry(w,d),material)
    m.rotation.x=-Math.PI/2
    m.position.set(x,-.001,z)
    scene.add(m)
  }
  contact(0,0,2.9,6.7);contact(0,-.6,2.04,4.9);contact(0,2.34,2.6,1.28)
  for(const x of [-.75,.75]){
    contact(x,1.5,.73,.7);contact(x,-1.9,.86,.75)
  }
  const camera=new T.PerspectiveCamera(24,1,.06,120)
  const controls=new OrbitControls(camera,renderer.domElement)
  controls.enablePan=false
  controls.maxPolarAngle=Math.PI*.499
  const views={
    hero:[1,.23,.36],left:[1,.06,0],right:[-1,.06,0],
    top:[.0001,1,0],back:[0,.112,-1],detail:[1,.058,.04]
  }
  const render=()=>renderer.render(scene,camera)
  controls.addEventListener('change',render)
  const buttons=document.querySelectorAll('[data-view]')
  let mode='hero'
  function view(next){
    mode=next
    const w=stage.clientWidth,h=stage.clientHeight
    camera.aspect=w/h;camera.updateProjectionMatrix()
    renderer.setSize(w,h)
    const detail=mode==='detail',back=mode==='back',top=mode==='top'
    const wide=detail?2.05:back?3.56:mode==='hero'?6.08:6.22
    const high=detail?1.54:back?3.37:top?3.75:mode==='hero'?2.96:2.37
    const dist=Math.max(wide/camera.aspect,high)/(2*Math.tan(T.MathUtils.degToRad(camera.fov/2)))
    controls.target.set(detail?.36:0,detail?.53:.52,detail?-.685:.02)
    controls.minDistance=1.82;controls.maxDistance=dist*1.8
    camera.position.copy(controls.target).addScaledVector(new T.Vector3(...views[mode]).normalize(),dist)
    controls.update();render()
    for(const b of buttons)b.setAttribute('aria-pressed',b.dataset.view===mode)
    stage.dataset.view=mode
  }
  for(const b of buttons)b.onclick=()=>view(b.dataset.view)
  controls.addEventListener('start',()=>{for(const b of buttons)b.setAttribute('aria-pressed','false')})
  const output=$('#download')
  const busy=value=>{output.disabled=$('#change').disabled=$('#art').disabled=$('#panel').disabled=value}
  $('#art').onclick=()=>$('#thumb').hidden?$('#local').click():dialog.showModal()
  $('#change').onclick=()=>$('#local').click()
  $('#local').onchange=async e=>{
    const file=e.target.files[0]
    if(!file)return
    const url=URL.createObjectURL(file)
    busy(true)
    try{
      await dress(url)
      $('#status').hidden=true
      render()
    }catch{
      URL.revokeObjectURL(url)
      $('#status').textContent='无法解码原画，请重新选择 PNG 文件。'
      $('#status').hidden=false
    }finally{
      e.target.value=''
      busy(false)
    }
  }
  $('#panel').onclick=()=>{
    const panel=document.createElement('canvas')
    panel.width=panelRect[2];panel.height=panelRect[3]
    panel.getContext('2d').drawImage(paint.map.image,...panelRect,0,0,panel.width,panel.height)
    panel.toBlob(blob=>{
      if(blob?.type==='image/webp')save(blob,'adachi.webp')
      else{
        $('#status').textContent='当前浏览器无法导出 WebP，请使用 Chrome 或 Edge。'
        $('#status').hidden=false
      }
    },'image/webp',.97)
  }
  output.onclick=async()=>{
    busy(true)
    output.textContent='正在导出…'
    try{
      const data=await new GLTFExporter().parseAsync(car,{binary:true})
      save(new Blob([data],{type:'model/gltf-binary'}),'00-'+edition+'.glb')
    }catch(err){
      $('#status').textContent='导出失败，请重试。'
      $('#status').hidden=false
      console.error(err)
    }finally{
      output.textContent='下载 GLB ↓'
      busy(false)
    }
  }
  stage.append(renderer.domElement)
  const request=new URLSearchParams(location.search).get('view')
  view(Object.hasOwn(views,request)?request:'hero')
  $('#status').hidden=true
  busy(false)
  window.addEventListener('resize',()=>view(mode))
}
show().catch(err=>{$('#status').textContent='加载失败，请使用支持 WebGL 2 的新版浏览器。';console.error(err)})
