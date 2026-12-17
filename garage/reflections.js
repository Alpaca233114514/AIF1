import * as T from 'three'
import {MeshBVH,MeshBVHUniformStruct,FloatVertexAttributeTexture,getBVHExtremes,
  shaderStructs,shaderIntersectFunction} from 'three-mesh-bvh'
import {$,pressed,rendererScript} from './ui.js'

// Keep the standard renderer usable while the worker indexes the static car.
export function connectReflections(view){
 const doc=document.body
 let lensRT=null,requestRT=true,peek=false,failed=false
 const toggleRT=$('#rt')
 function rtState(){
   const status=failed?'unavailable':!lensRT?'loading':!requestRT||peek?'off':'on'
   if(doc.dataset.rt===status)return
   compare.disabled=failed||!lensRT||!requestRT
   doc.dataset.rt=status
   pressed(toggleRT,status==='on')
   const label={unavailable:'仅原版',loading:'准备中',off:'原版',on:'光追'}[status]
   toggleRT.querySelector('em').textContent=label
   const hint={unavailable:'当前设备不支持光追反射',loading:'正在后台构建反射模型',off:'开启车漆单次反射 · T',on:'切换原版 · T　按住 V 对照'}[status]
   toggleRT.disabled=failed||!lensRT
   toggleRT.title=hint;toggleRT.setAttribute('aria-label',hint)
 }
 function refreshRT(){rtState();view.redraw()}
 toggleRT.onclick=()=>{requestRT=!requestRT;peek=false;refreshRT()}
 addEventListener('keydown',e=>{
   if(e.ctrlKey||e.altKey||e.metaKey||e.repeat||toggleRT.disabled)return
   if(e.code==='KeyT')toggleRT.click()
   if(e.code==='KeyV'&&requestRT){peek=true;refreshRT()}
 })
 function releaseRT(){if(peek){peek=false;refreshRT()}}
 addEventListener('keyup',e=>{if(e.code==='KeyV')releaseRT()})
 addEventListener('blur',releaseRT)
 const compare=$('#compare')
 function release(){compare.classList.remove('pressed');releaseRT()}
 compare.onpointerdown=e=>{
   if(!requestRT||!lensRT||failed)return
   compare.setPointerCapture(e.pointerId)
   compare.classList.add('pressed')
   peek=true;refreshRT()
 }
 compare.onpointerup=compare.onpointercancel=compare.onlostpointercapture=release
 compare.oncontextmenu=e=>e.preventDefault()
 compare.onkeydown=e=>{if(!e.repeat&&!compare.disabled&&['Space','Enter'].includes(e.code)&&requestRT){peek=true;refreshRT()}}
 compare.onkeyup=compare.onblur=release
 function disable(error){
   failed=true
   lensRT?.(false)
   lensRT=null
   rtState()
   console.warn('Reflections disabled',error)
 }
 function draw(w,h,final){
   if(!lensRT)return
   try{lensRT(doc.dataset.rt==='on',w,h,final)}
   catch(error){disable(error)}
 }
 rtState()
 requestAnimationFrame(()=>requestAnimationFrame(()=>{
   buildRT(view).then(pass=>{lensRT=pass;refreshRT()}).catch(disable)
 }))
 return {draw,release}
}

async function buildRT(view){
 const {web,car,source,painted,coat,camera}=view
 car.updateMatrixWorld(true)
 const geos=source.map(o=>o.geometry), vCount=geos.reduce((a,g)=>a+g.attributes.position.count,0), idxCount=geos.reduce((a,g)=>a+g.index.count,0)
 const xyz=new Float32Array(3*vCount),idx=new Uint32Array(idxCount), albedo=new Float32Array(4*vCount),v=new T.Vector3()
 let vo=0,io=0
 for(let i=0;i<geos.length;i++){
  const g=geos[i],o=source[i],{position}=g.attributes,inked=painted.includes(o),pbr=o.material
  for(let j=0;j<position.count;j++){
   const k=vo+j
   v.fromBufferAttribute(position,j).applyMatrix4(o.matrixWorld).toArray(xyz,3*k)
   if(inked){
     const rgb=g.attributes.color
     const ao=rgb?rgb.getX(j):1
     albedo[4*k]=pbr.color.r*ao;albedo[4*k+1]=pbr.color.g*ao;albedo[4*k+2]=pbr.color.b*ao
     albedo[4*k+3]=1
   }else{
     const gray=/TYRE/.test(o.name)?.016:/SUSP|Carbon/.test(o.name)?.035:Math.max(.025,Math.min(.095,pbr.color?.r??.06))
     albedo[4*k]=albedo[4*k+1]=albedo[4*k+2]=gray
     albedo[4*k+3]=1
   }
  }
  for(let j=0;j<g.index.count;j++){idx[io++]=g.index.getX(j)+vo}
  vo+=position.count
 }
 const merged=new T.BufferGeometry()
 merged.setAttribute('position',new T.BufferAttribute(xyz,3));merged.setIndex(new T.BufferAttribute(idx,1))
 const script=await rendererScript()
 const packed=await new Promise((resolve,reject)=>{
   const url=URL.createObjectURL(script)
   let worker
   try{worker=new Worker(url)}catch(e){URL.revokeObjectURL(url);reject(e);return}
   let closed=false
   const stop=()=>{worker.terminate();URL.revokeObjectURL(url);closed=true}
   worker.onmessage=e=>{if(closed)return;stop();if(e.data.error)reject(new Error(e.data.error));else resolve(e.data.packed)}
   worker.onerror=e=>{if(closed)return;stop();reject(new Error(e.message||'Worker unavailable'))}
   worker.onmessageerror=()=>{stop();reject(new Error('Invalid BVH response'))}
   worker.postMessage({xyz,idx})
 })
 const tree=MeshBVH.deserialize(packed,merged)
 const tex=new MeshBVHUniformStruct();tex.updateFrom(tree)
 const attrs=new FloatVertexAttributeTexture();attrs.updateFrom(new T.BufferAttribute(albedo,4))
 const info=getBVHExtremes(tree)[0],stack=info.depth.max+3

 const pass=new T.Scene(),rt=new T.WebGLRenderTarget(480,270,{depthBuffer:true,count:2})
 const tracer=new T.ShaderMaterial({
  side:T.DoubleSide,uniforms:{bvh:{value:tex},attrs:{value:attrs},lampScale:{value:1}},
  vertexShader:`
    varying vec3 wP,wN;
    void main(){
      wP=(modelMatrix*vec4(position,1.)).xyz;
      wN=mat3(modelMatrix)*normal;
      gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
    }`,
  fragmentShader:`
     layout(location=1) out vec4 rtNormal; precision highp usampler2D;
     precision highp isampler2D;
     #define BVH_STACK_DEPTH ${stack}
     ${shaderStructs}
     ${shaderIntersectFunction}
     uniform BVH bvh;
     uniform sampler2D attrs; uniform float lampScale;
     varying vec3 wP,wN;
     void main(){
       vec3 I=normalize(wP-cameraPosition);
       vec3 n=normalize(wN);
       if(dot(I,n)>0.)n=-n;
       rtNormal=vec4(n*.5+.5,clamp(.5+(length(wP-cameraPosition)-length(cameraPosition))*.143,.01,1.));vec3 dir=reflect(I,n);
       uvec4 faces=uvec4(0);vec3 fn=vec3(0.),bary=vec3(0.);float side=1.,distanceHit=1e9;
       bool hit=bvhIntersectFirstHit(bvh,wP+n*.0016,dir,faces,fn,bary,side,distanceHit);
       if(hit){
         vec4 attr=textureSampleBarycoord(attrs,bary,faces.xyz);
         vec3 albedo=attr.xyz;
         float keyLight=max(0.,dot(fn,normalize(vec3(-2.74,6.88,3.72))));
         float fillLight=max(0.,dot(fn,normalize(vec3(3.,1.9,-3.8))));
         float light=.10+.35*max(0.,fn.y)+.28*keyLight+.16*fillLight;
         vec3 lit=lampScale*light*albedo+vec3(.015+.024*fillLight);
         float weight=smoothstep(.0018,.006,distanceHit);
         gl_FragColor=vec4(lit*weight,weight);
       }else gl_FragColor=vec4(0.);
     }`
 })
 const depth=new T.ShaderMaterial({side:T.DoubleSide,
    vertexShader:'void main(){gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}',
    fragmentShader:'layout(location=1) out vec4 rtNormal;void main(){gl_FragColor=vec4(0.);rtNormal=vec4(0.);}'})
 for(let i=0;i<geos.length;i++){
  const coatMesh=painted.includes(source[i])
  const o=new T.Mesh(geos[i],coatMesh?tracer:depth)
  o.matrixAutoUpdate=false;o.matrix.copy(source[i].matrixWorld);o.renderOrder=coatMesh?2:0
  pass.add(o)
 }
 const ping=new T.WebGLRenderTarget(rt.width,rt.height,{depthBuffer:false})
 const smooth=new T.WebGLRenderTarget(rt.width,rt.height,{depthBuffer:false})
 const fsCam=new T.OrthographicCamera(-1,1,1,-1,0,1),filterScene=new T.Scene()
 const kernel=new T.ShaderMaterial({
  depthWrite:false,depthTest:false,
  uniforms:{tone:{value:rt.texture},guide:{value:rt.textures[1]},axis:{value:new T.Vector2()},radius:{value:1}},
  vertexShader:`
   varying vec2 coord;
   void main(){coord=uv;gl_Position=vec4(position.xy,0.,1.);}
  `,
  fragmentShader:`
   varying vec2 coord;
   uniform sampler2D guide,tone;
   uniform float radius;
   uniform vec2 axis;
   void main(){
     vec4 center=texture2D(guide,coord);
     if(dot(center.rgb,center.rgb)<.03){gl_FragColor=vec4(0.);return;}
     vec4 sum=texture2D(tone,coord);
     float total=1.;
     for(int i=-4;i<=4;i++){
      if(i==0)continue;
      float x=float(i);
      vec2 point=coord+axis*x*radius;
      vec4 other=texture2D(guide,point);
      vec4 d=center-other;
      float w=exp2(-.28*x*x-dot(d.rgb,d.rgb)*38.-d.a*d.a*780.);
      sum+=texture2D(tone,point)*w;
      total+=w;
     }
     gl_FragColor=sum/total;
   }
  `
 })
 const quad=new T.Mesh(new T.PlaneGeometry(2,2),kernel);quad.frustumCulled=false
 filterScene.add(quad)
 function filter(inputRT){
  ping.setSize(rt.width,rt.height);smooth.setSize(rt.width,rt.height)
  kernel.uniforms.radius.value=T.MathUtils.clamp(rt.width/356,1,3.65)
  kernel.uniforms.tone.value=inputRT;kernel.uniforms.axis.value.set(1/rt.width,0)
  web.setRenderTarget(ping);web.render(filterScene,fsCam)
  kernel.uniforms.tone.value=ping.texture;kernel.uniforms.axis.value.set(0,1/rt.height)
  web.setRenderTarget(smooth);web.render(filterScene,fsCam)
 }
 const envR= {value:smooth.texture},sizeR={value:new T.Vector2(innerWidth,innerHeight)},useR={value:.78}
 const patch=shader=>{
  const chunk=T.ShaderChunk.envmap_physical_pars_fragment
  if(!chunk.includes('return envMapColor.rgb * envMapIntensity;'))throw Error('unexpected shader')
  const replace=`
    vec4 hit=texture2D(rtRead,gl_FragCoord.xy/rtFull);
    float weight=rtMix*(1.-smoothstep(.32,.75,roughness));
    return envMapColor.rgb*envMapIntensity*(1.-hit.a*weight)+hit.rgb*weight;
  `
  shader.uniforms.rtRead=envR;shader.uniforms.rtFull=sizeR;shader.uniforms.rtMix=useR
  shader.fragmentShader=shader.fragmentShader.replace('#include <envmap_physical_pars_fragment>',
  'uniform sampler2D rtRead;uniform float rtMix;uniform vec2 rtFull;\n'+chunk.replace('return envMapColor.rgb * envMapIntensity;',replace))
 }
 const original=coat.onBeforeCompile
 const enable=val=>{const target=val?patch:original;if(coat.onBeforeCompile!==target){coat.onBeforeCompile=target;coat.needsUpdate=true}}
 const oldColor=new T.Color()
 return (active,w,h,final)=>{
    enable(active)
    if(!active)return
    const cap=final?1152:320
    const area=final?746496:57600
    const scale=Math.min(1,cap/Math.max(w,h),Math.sqrt(area/(w*h)))
    const width=Math.max(1,Math.round(scale*w)),height=Math.max(1,Math.round(scale*h))
    if(rt.width!==width||rt.height!==height)rt.setSize(width,height)
    sizeR.value.set(w,h)
    tracer.uniforms.lampScale.value=view.dark?1.:1.24
    const previous=web.getRenderTarget(),alpha=web.getClearAlpha()
    web.getClearColor(oldColor)
    try{
      web.setClearColor(0,0)
      web.setRenderTarget(rt);web.render(pass,camera)
      filter(rt.texture)
    }finally{
      web.setRenderTarget(previous)
      web.setClearColor(oldColor,alpha)
    }
  }
}
