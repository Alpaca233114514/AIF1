import * as T from 'three'
import {OrbitControls} from 'three/addons/controls/OrbitControls.js'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {panels,contact,background} from './lighting.js'
import {$,all,pressed,save,unpack} from './ui.js'
import {MeshoptDecoder} from 'three/addons/libs/meshopt_decoder.module.js'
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

 const glb=await unpack('model')
 const {scene:car}=await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).parseAsync(glb,'')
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
 const coat=car.getObjectByName('BODY_1').material
 if(coat.name!=='AIF1_Wrap')throw Error('Paint surface missing')
 const source=[],painted=[]
 car.traverse(o=>{
   if(!o.isMesh)return
   source.push(o)
   if(o.material===coat)painted.push(o)
 })
 const tris=source.reduce((n,o)=>n+o.geometry.index.count/3,0)
 let cam='hero',dark=true,spinning=false,silent=false,pending=0,timer,seq=0,frame=0
 const viewPose=()=>poses[cam]
 function paintUI(){
   pressed($('#spin'),spinning)
   $('#lamp use').setAttribute('href',dark?'#sun':'#moon')
   Object.assign(doc.dataset,{dark,cam,triangles:tris})
 }
 const reflections=connectReflections({
   web,car,source,painted,coat,camera,
   get dark(){return dark},
   redraw:()=>render(!spinning)
 })
 function lighting(){
   const [x]=poses[cam]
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
   reflections.draw(W,H,final)
   web.render(scene,camera)
   doc.dataset.frame=String(++seq)
 }
 function layout(){
   const [x,y,z,tx,ty,tz,width]=poses[cam]
   const ratio=innerWidth/innerHeight
   const isWide=cam==='hero'||cam==='aft'
   const isLarge=['hero','left','right','top','aft'].includes(cam)
   const minimum=({crest:1.03,other:1.03,sign:.436,nose:2.76,above:.88,
             left:1.45,right:1.45,hero:2.04,top:2.06,aft:2.30,inlet:.62})[cam]||1.05
   const spaceTop=ui.hidden?0:Math.max(0,$('header').getBoundingClientRect().bottom)
   const spaceBottom=ui.hidden?0:Math.max(0,innerHeight-$('footer').getBoundingClientRect().top)
   const extra=ui.hidden||!isLarge||innerHeight<592?0:Math.min(88,innerHeight*.113)
   const realheight=Math.max(innerHeight*.44,innerHeight-spaceTop-spaceBottom-extra-23)
   const span=Math.max(width/ratio,minimum*innerHeight/realheight)
   const dist=Math.hypot(x-tx,y-ty,z-tz)
   camera.aspect=ratio
   camera.fov=360/Math.PI*Math.atan(span*.5/dist)
   const shift=ui.hidden?0:.5*(spaceTop-spaceBottom+extra*(isWide?.68:.82))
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
 $('#download').onclick=()=>save(new Blob([glb],{type:'model/gltf-binary'}),'AIF1-chassis-low.glb')
 function hidden(action){
   ui.hidden=action
   layout();render()
 }
 addEventListener('keydown',e=>{
   if(e.ctrlKey||e.altKey||e.metaKey||e.repeat)return
   if(e.code==='KeyL')$('#lamp').click()
   if(e.code==='KeyR')$('#spin').click()
   if(e.code==='KeyH')hidden(!ui.hidden)
   if(e.code==='Escape'){stop();hidden(false)}
   if(e.code==='ArrowRight'||e.code==='ArrowLeft'){
     const ids=Object.keys(poses)
     reset(ids[(ids.indexOf(cam)+(e.code==='ArrowRight'?1:-1)+ids.length)%ids.length])
   }
 })
 addEventListener('resize',()=>{layout();render()})
 $('#status').hidden=true
 connectCamera({
   web,canvas,camera,scene,render,stop,cancelRedraw,glb,
   release:reflections.release,
   get cam(){return cam},get dark(){return dark}
 })
 function navigate(){
   const id=location.hash.slice(1)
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
