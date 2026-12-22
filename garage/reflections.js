import * as T from 'three'
import {MeshBVH,MeshBVHUniformStruct,FloatVertexAttributeTexture,getBVHExtremes,
  shaderStructs,shaderIntersectFunction} from 'three-mesh-bvh'
import {rendererScript} from './ui.js'

// Keep the standard renderer usable while the worker indexes the static car.
export function connectReflections(view){
 const doc=document.body
 let lensRT=null
 doc.dataset.rt='loading'
 function disable(error){
   lensRT?.(false)
   lensRT=null
   doc.dataset.rt='unavailable'
   console.warn('Reflections disabled',error)
 }
 function draw(w,h,final){
   if(!lensRT)return
   try{lensRT(true,w,h,final)}
   catch(error){disable(error)}
 }
 requestAnimationFrame(()=>requestAnimationFrame(()=>{
   buildRT(view).then(pass=>{
     lensRT=pass
     doc.dataset.rt='on'
     view.redraw()
   }).catch(disable)
 }))
 return {draw}
}

async function buildRT(view){
 const {web,car,source,painted,coat,camera}=view
 car.updateMatrixWorld(true)
 // A wrap changes UV seams but never triangle positions or triangle order.
 // Index the painted triangles by corner so all layouts share a single BVH.
 const geos=source.map(o=>o.geometry)
 const count=(g,i)=>painted.includes(source[i])?g.index.count:g.attributes.position.count
 const n=geos.reduce((a,g,i)=>a+count(g,i),0)
 const xyz=new Float32Array(3*n),idx=new Uint32Array(geos.reduce((a,g)=>a+g.index.count,0))
 const attr=new T.BufferAttribute(new Float32Array(4*n),4),v=new T.Vector3(),panels=[]
 let vo=0,io=0
 for(let i=0;i<geos.length;i++){
   const g=geos[i],o=source[i],inked=painted.includes(o)
   const gray=/TYRE/.test(o.name)?.016:/SUSP|Carbon/.test(o.name)?.035:Math.max(.025,Math.min(.095,o.material.color?.r??.06))
   if(inked)panels.push({o,offset:vo})
   const length=count(g,i)
   for(let j=0;j<length;j++){
     const vertex=inked?g.index.getX(j):j
     v.fromBufferAttribute(g.attributes.position,vertex).applyMatrix4(o.matrixWorld).toArray(xyz,3*(vo+j))
     if(!inked)attr.setXYZW(vo+j,gray,gray,gray,0)
   }
   for(let j=0;j<g.index.count;j++)idx[io++]=vo+(inked?j:g.index.getX(j))
   vo+=length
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
 const attrs=new FloatVertexAttributeTexture()
 let lastGeometry
 function syncPaint(){
   const u=tracer.uniforms
   u.wrap.value=coat.map
   u.hasArt.value=!!coat.map
   u.tint.value=coat.color
   u.vertexTint.value=coat.vertexColors
   const shell=car.getObjectByName('BODY_1').geometry
   if(lastGeometry===shell)return
   lastGeometry=shell
   for(const {o,offset} of panels){
     const {index,attributes:{uv,color}}=o.geometry
     for(let j=0;j<index.count;j++){
       const v=index.getX(j)
       attr.setXYZW(offset+j,uv.getX(v),uv.getY(v),color?color.getX(v):1,1)
     }
   }
   attrs.updateFrom(attr)
 }
 const info=getBVHExtremes(tree)[0],stack=info.depth.max+3

 const pass=new T.Scene(),rt=new T.WebGLRenderTarget(480,270,{depthBuffer:true,count:2})
 const tracer=new T.ShaderMaterial({
  side:T.DoubleSide,uniforms:{bvh:{value:tex},attrs:{value:attrs},lampScale:{value:1},
     wrap:{value:null},hasArt:{value:false},tint:{value:coat.color},vertexTint:{value:true}},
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
     uniform sampler2D wrap; uniform vec3 tint; uniform bool hasArt,vertexTint;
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
         if(attr.w>.5){
           albedo=tint*(vertexTint?attr.z:1.);
           if(hasArt)albedo*=textureLod(wrap,attr.xy,2.).rgb;
         }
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
    syncPaint()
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
