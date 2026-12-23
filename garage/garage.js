import * as T from 'three'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'
import {createCar} from '../car.js'
import {panels,contact,background} from './lighting.js'
import {$,all,pressed,unpack} from './ui.js'
import {artwork,bakedWrap,connectCollection} from './collection.js'
import {connectCamera} from './photo.js'
import {connectReflections} from './reflections.js'

const canvas=$('#stage')
// Eye, target and framing width in metres.
const poses={
   hero:[7.22,2.30,4.17,0,.406,.302,5.87],
   left:[13.4,1.24,.12,0,.462,0,6.16],
   right:[-13.4,1.24,.12,0,.462,0,6.16],
   crest:[3.955,.90,-.45,.47,.424,-.493,2.17],
   other:[-3.955,.90,-.45,-.47,.424,-.493,2.17],
   inlet:[2.526,1.074,1.184,.411,.54,.493,1.105],
   sign:[1.75,1.91,.87,0,.69,.254,1.6],
   nose:[.00001,4.2,2.94,0,.44,1.82,3.80],
   above:[.002,2.37,-1.18,0,.84,-2.444,1.68],
   aft:[5.94,2.375,-5.87,0,.392,-.293,5.9],
   top:[.01,7.12,.06,0,.5,.06,6.19]
 }

async function studio(){
 const web=new T.WebGLRenderer({canvas,antialias:true,alpha:false,powerPreference:'high-performance',preserveDrawingBuffer:false})
 web.toneMapping=T.ACESFilmicToneMapping
 web.shadowMap.enabled=true;web.shadowMap.type=T.PCFSoftShadowMap;web.shadowMap.autoUpdate=false
 const scene=new T.Scene(),camera=new T.PerspectiveCamera(22,1,.014,88)

 async function loadModel(key){
   const file=key+'.glb'
   const urls=document.getElementById('arena-models')
   if(!urls)return unpack(file)
   const response=await fetch(JSON.parse(urls.textContent)[key])
   if(!response.ok)throw Error('无法加载 S01')
   return response.arrayBuffer()
 }
 const vehicle=await createCar({loadModel,glb:await unpack('model'),artwork,bakedWrap})
 const {car,paint:coat}=vehicle
 car.traverse(o=>{
    if(!o.isMesh)return
    o.castShadow=o.receiveShadow=true
    if(o.material.map)o.material.map.anisotropy=Math.min(8,web.capabilities.getMaxAnisotropy())
 })
 scene.add(car)
 const ground=contact(web,scene)
 const sweep=background(scene)
 const env=panels(web)
 const key=new T.DirectionalLight(0xfff6ef,1.18)
 key.position.set(-2.74,6.88,3.72);key.castShadow=true
 Object.assign(key.shadow.camera,{left:-3.21,right:3.21,top:3.18,bottom:-3.18,near:.2,far:14})
 key.shadow.mapSize.set(2048,2048)
 key.shadow.normalBias=.0021;key.shadow.bias=-.000079
 const fill=new T.DirectionalLight(0xd2ddff,.58);fill.position.set(3,1.9,-3.8)
 scene.add(key,fill);web.shadowMap.needsUpdate=true
 const doc=document.body,ui=$('#ui')
 const {floor,occlusion}=ground
 const orbit=new OrbitControls(camera,canvas)
 orbit.enableDamping=false;orbit.zoomToCursor=true
 orbit.minDistance=.086;orbit.maxDistance=35;orbit.zoomSpeed=.86
 orbit.screenSpacePanning=true
 orbit.minPolarAngle=.00001;orbit.maxPolarAngle=Math.PI-.00001
 const source=[],painted=[]
 car.traverse(o=>{
   if(!o.isMesh)return
   source.push(o)
   if(o.material===coat)painted.push(o)
 })
 let shown=car,tris=source.reduce((n,o)=>n+o.geometry.index.count/3,0)
 function showModel(){
   if(shown===vehicle.active)return
   scene.remove(shown)
   shown=vehicle.active
   scene.add(shown)
   tris=0
   shown.traverse(o=>{
     if(o.isMesh)tris+=(o.geometry.index?.count??o.geometry.attributes.position.count)/3
   })
   web.shadowMap.needsUpdate=true
   paintUI()
 }
 let cam='hero',dark=true,spinning=false,silent=false,pending=0,timer,seq=0,frame=0
 // Portrait uses a steeper view down the length of the car.
 const portrait=matchMedia('(max-aspect-ratio: 4/5)')
 const tall={hero:[2.08,6.32,7.85,0,.36,.45,3.48],aft:[2.3,6.1,-8,0,.5,-.40,3.5],top:[.012,7.7,.05,0,.5,.02,2.48]}
 const viewPose=()=>portrait.matches&&tall[cam]||poses[cam]
 const labels={hero:'主视角',left:'左侧',right:'右侧',aft:'车尾',top:'俯视',crest:'左侧箱',other:'右侧箱',inlet:'进气口',sign:'驾驶舱',nose:'前翼',above:'尾翼'}
 const select=$('#poses'),buttons=all('[data-view]')
 for(const [id,label] of Object.entries(labels))select.add(new Option(label,id))
 select.onchange=()=>{reset(select.value);select.blur()}
 for(const button of buttons)button.onclick=()=>reset(button.dataset.view)
 const compact=matchMedia('(max-width:640px),(max-height:520px)')
 function paintViews(){
   for(const button of buttons)pressed(button,button.dataset.view===cam)
   const detail=!buttons.some(button=>button.dataset.view===cam)
   doc.toggleAttribute('data-detail',detail)
   $('#detail').setAttribute('aria-current',String(detail))
   $('#detail span').textContent=detail||compact.matches?labels[cam]:'特写'
   select.value=cam
 }
 compact.addEventListener('change',paintViews)
 function paintUI(){
   pressed($('#spin'),spinning)
   paintViews()
   $('#lamp use').setAttribute('href',dark?'#i-sun':'#i-moon')
   Object.assign(doc.dataset,{dark,cam,triangles:tris})
 }
 const reflections=connectReflections({
   web,car,source,painted,coat,camera,
   get dark(){return dark},
   redraw:()=>render(!spinning)
 })
 function lighting(){
   const [x]=viewPose()
   const axis=cam==='sign'||cam==='above'||Math.abs(x)<.02?0:Math.sign(x)
   scene.environment=env(dark)
   scene.environmentRotation.z=axis===-1?.29:axis===1?-.27:0
   scene.environmentRotation.y=axis===-1?-.73:axis===1?.72:0
   scene.environmentIntensity=dark?1.076:.881
   web.toneMappingExposure=dark?1.19:1.022
   scene.environmentRotation.x=0
   key.intensity=dark?.86:1.18;fill.intensity=dark?.485:.58
   occlusion.value=sweep.low.value=dark?1:.08
 }
 function render(final=true,shot=null){
   const w=innerWidth,h=innerHeight
   const r=Math.min(final?Math.max(2,devicePixelRatio):Math.min(1.33,devicePixelRatio),4096/Math.max(w,h),Math.sqrt((final?8200000:2170000)/(w*h)))
   const W=shot?.width??Math.round(w*r)
   const H=shot?.height??Math.round(h*r)
   if(canvas.width!==W||canvas.height!==H)web.setSize(W,H,false)
   sweep.ratio.value=shot?.aspect??w/h
   const d=camera.position.length()
   camera.near=Math.max(.006,d-3.37);camera.far=Math.max(65,d+16)
   if(shot){
     camera.projectionMatrix.fromArray(shot.projection)
     camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert()
   }else camera.updateProjectionMatrix()
   floor.visible=camera.position.y>0
   if(shown===car)reflections.draw(W,H,final)
   web.render(scene,camera)
   doc.dataset.frame=String(++seq)
 }
 function layout(){
   const [x,y,z,tx,ty,tz,width]=viewPose()
   const ratio=innerWidth/innerHeight
   const isWide=cam==='hero'||cam==='aft'
   const isLarge=['hero','left','right','top','aft'].includes(cam)
   const minimum=({crest:1.03,other:1.03,sign:.436,nose:2.76,above:.88,
             left:1.43,right:1.43,hero:1.80,top:2.11,aft:2.20,inlet:.62})[cam]||1.05
   const heading=$('#title').getBoundingClientRect().bottom+18
   const header=$('header').getBoundingClientRect().bottom
   const art=portrait.matches&&!$('#art-tools').hidden?$('#art-tools').getBoundingClientRect().bottom+16:0
   const spaceTop=ui.hidden?0:isLarge?Math.max(art,Math.min(heading,innerHeight*.26)):header
   const spaceBottom=ui.hidden?0:Math.max(0,innerHeight-$('footer').getBoundingClientRect().top)
   const realheight=Math.max(innerHeight*.36,innerHeight-spaceTop-spaceBottom-20)
   const height=portrait.matches&&tall[cam]?(cam==='top'?5.92:4.62):minimum
   const span=Math.max(width/ratio,height*innerHeight/realheight)
   const dist=Math.hypot(x-tx,y-ty,z-tz)
   camera.aspect=ratio
   camera.fov=360/Math.PI*Math.atan(span*.5/dist)
   const shift=ui.hidden?0:.5*(spaceTop-spaceBottom)-(isWide&&!art?innerHeight*.024:0)
   camera.setViewOffset(innerWidth,innerHeight,0,-shift,innerWidth,innerHeight)
   camera.updateProjectionMatrix()
 }
 function reset(id){
   cancelRedraw();silent=true;cam=id;stop()
   const [x,y,z,tx,ty,tz]=viewPose()
   camera.position.set(x,y,z)
   orbit.target.set(tx,ty,tz)
   orbit.update()
   silent=false
   lighting();paintUI();layout();render()
 }
 function cancelRedraw(){clearTimeout(timer);cancelAnimationFrame(pending);pending=0}
 function stop(){spinning=false;cancelAnimationFrame(frame);pressed($('#spin'),false)}
 $('#spin').onclick=()=>{
   if(spinning){stop();render();return}
   cancelRedraw();spinning=true;pressed($('#spin'),true)
   orbit.autoRotateSpeed=1.4
   let last=performance.now()
   const tick=now=>{
     if(!spinning)return
     const delta=Math.min(.10,(now-last)*.001);last=now
     silent=true;orbit.autoRotate=true;orbit.update(delta);orbit.autoRotate=false;silent=false
     render(false)
     frame=requestAnimationFrame(tick)
   }
   frame=requestAnimationFrame(tick)
 }
 orbit.addEventListener('start',stop)
 orbit.addEventListener('change',()=>{
   if(silent||spinning)return
   if(!pending)pending=requestAnimationFrame(()=>{
     pending=0
     render(false)
   })
   clearTimeout(timer);timer=setTimeout(()=>{if(!spinning)render()},170)
 })
 const resetView=()=>reset('hero')
 canvas.ondblclick=resetView
 $('#reset').onclick=resetView
 $('#lamp').onclick=()=>{dark=!dark;lighting();paintUI();render()}
 const collection=await connectCollection({vehicle,redraw(){
   showModel()
   if(!doc.dataset.ready)return
   layout()
   render()
 }})
 function hidden(action){
   ui.hidden=action
   $('#reveal').hidden=!action
   layout();render()
 }
 $('#hide').onclick=()=>hidden(true)
 $('#reveal').onclick=()=>hidden(false)
 addEventListener('keydown',e=>{
   if(e.ctrlKey||e.altKey||e.metaKey||e.repeat||$('dialog[open]')||e.target===select)return
   if(e.code==='KeyA'||e.code==='KeyD')collection.step(e.code==='KeyA'?-1:1)
   if(e.code==='KeyL')$('#lamp').click()
   if(e.code==='KeyR')$('#spin').click()
   if(e.code==='KeyH')hidden(!ui.hidden)
   if(e.code==='Escape'){stop();hidden(false)}
   if(e.code==='ArrowRight'||e.code==='ArrowLeft'){
     e.preventDefault()
     const ids=Object.keys(labels)
     reset(ids[(ids.indexOf(cam)+(e.code==='ArrowRight'?1:-1)+ids.length)%ids.length])
   }
 })
 portrait.addEventListener('change',()=>{if(tall[cam]&&!$('#photo').open)reset(cam)})
 addEventListener('resize',()=>{layout();render();collection.reveal()})
 $('#status').hidden=true
 connectCamera({
   web,canvas,camera,scene,render,stop,cancelRedraw,collection,snapshot:vehicle.snapshot,
   get cam(){return cam},get dark(){return dark}
 })
 function navigate(){
   const request=location.hash.slice(1)||new URLSearchParams(location.search).get('view')
   const id=request==='back'?'aft':request==='detail'?'crest':request
   reset(Object.hasOwn(poses,id)?id:'hero')
 }
 addEventListener('hashchange',navigate)
 navigate()
 doc.dataset.ready='true'
}
studio().catch(error=>{
 $('#status').hidden=false
 $('#status').textContent='无法载入赛车，请在支持 WebGL 2 的浏览器中打开。'
 console.error(error)
})
