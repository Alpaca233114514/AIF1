import {MeshoptDecoder} from 'three/addons/libs/meshopt_decoder.module.js'
import * as T from 'three'
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js'
import {FullScreenQuad} from 'three/addons/postprocessing/Pass.js'
import {WebGLPathTracer} from 'three-gpu-pathtracer'
import {MeshBVH,SAH} from 'three-mesh-bvh'
import {studioMap} from './lighting.js'

// Use a disposable worker for each task, so cancelling a photograph can
// interrupt even the geometry build without disturbing the live renderer.
self.onmessage=({data})=>{
 if(data.xyz)indexGeometry(data)
 else renderPhoto(data).catch(e=>postMessage({error:String(e.message||e)}))
}

function indexGeometry(data){
  try{
   const geom=new T.BufferGeometry()
   geom.setAttribute('position',new T.BufferAttribute(data.xyz,3))
   geom.setIndex(new T.BufferAttribute(data.idx,1))
   const tree=new MeshBVH(geom,{strategy:SAH,maxLeafTris:5,verbose:false})
   const packed=MeshBVH.serialize(tree,{cloneBuffers:false})
   self.postMessage({packed},[packed.index.buffer,...packed.roots])
  }catch(e){self.postMessage({error:e.message})}
}

const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms))
async function drain(gl){
 const fence=gl.fenceSync(gl.SYNC_GPU_COMMANDS_COMPLETE,0)
 gl.flush()
 const start=performance.now()
 try{
   for(;;){
     const state=gl.clientWaitSync(fence,0,0)
     if(state===gl.WAIT_FAILED||gl.isContextLost()||performance.now()-start>45000)throw Error('GPU wait failed')
     if(state!==gl.TIMEOUT_EXPIRED)break
     await sleep(4)
   }
 }finally{gl.deleteSync(fence)}
}

async function renderPhoto({model,position,projection,orientation,light,width,height,goal}){
 const state=label=>postMessage({label})
 state('载入摄影棚')
 // Trace four subpixels per output pixel. Limit temporary HDR and guide
 // buffers to one guarded tile, even for a 3840px portrait.
 const pad=18 // 36 film pixels cover all five denoise strides and the resolve
 const coreW=Math.ceil(width/Math.ceil(width/680))
 const coreH=Math.ceil(height/Math.ceil(height/544))
 const tileW=Math.min(width,coreW+2*pad),tileH=Math.min(height,coreH+2*pad)
 const filmW=2*tileW,filmH=2*tileH
 const canvas=new OffscreenCanvas(tileW,tileH)
 const output=new OffscreenCanvas(width,height)
 const sheet=output.getContext('2d',{alpha:false})
 const web=new T.WebGLRenderer({canvas,antialias:false,alpha:false,powerPreference:'high-performance',preserveDrawingBuffer:true})
 const gl=web.getContext()
 if(!gl.getExtension('EXT_color_buffer_float'))throw Error('EXT_color_buffer_float')
 web.setSize(tileW,tileH,false)
 web.toneMapping=T.ACESFilmicToneMapping
 web.toneMappingExposure=light.dark?1.08:.95
 let shaderError=false
 web.debug.onShaderError=()=>{shaderError=true}
 const scene=new T.Scene(),camera=new T.PerspectiveCamera(30,width/height,.005,80)
 camera.position.fromArray(position)
 camera.quaternion.fromArray(orientation)
 // Keep the studio framing and lens shift. Photo rays start at the near
 // plane, so use the photo camera's own depth range to include the floor.
 for(const i of [0,5,8,9])camera.projectionMatrix.elements[i]=projection[i]
 camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert()
 camera.updateMatrixWorld(true)
 const loader=new GLTFLoader().setMeshoptDecoder(MeshoptDecoder)
 const {scene:car}=await loader.parseAsync(model,'')
 // The path tracer concatenates raw attribute arrays. Decode the chassis
 // normals before combining them with the studio's floating-point normals.
 car.traverse(o=>{
   if(!o.isMesh)return
   const normal=o.geometry.getAttribute('normal')
   if(normal?.normalized){
     const values=new T.BufferAttribute(new Float32Array(normal.count*3),3)
     for(let i=0;i<normal.count;i++)values.setXYZ(i,normal.getX(i),normal.getY(i),normal.getZ(i))
     o.geometry.setAttribute('normal',values)
   }
   const a=o.geometry.getAttribute('color')
   if(a&&(a.itemSize===3||a.normalized)){
     const c=new T.BufferAttribute(new Float32Array(a.count*4),4)
     for(let i=0;i<a.count;i++)c.setXYZW(i,a.getX(i),a.getY(i),a.getZ(i),a.itemSize===4?a.getW(i):1)
     o.geometry.setAttribute('color',c)
   }
 })
 scene.add(car)
 if(camera.position.y>0){
   const geo=new T.PlaneGeometry(33,33,160,160)
   const pos=geo.attributes.position,c=new T.Float32BufferAttribute(new Float32Array(4*pos.count),4)
   for(let i=0;i<pos.count;i++){
     const x=pos.getX(i),z=-pos.getY(i)
     const dx=x*Math.sqrt(1-.5*(z/16.5)**2),dz=z*Math.sqrt(1-.5*(x/16.5)**2)
     const r=Math.hypot(dx,dz),d=Math.max(0,r-10.8),a=d/5
     const k=d>0?(10.8+5*Math.sin(a))/r:1
     pos.setXYZ(i,dx*k,-dz*k,5*(1-Math.cos(a)))
     const u=Math.hypot((x+.18)*1.34,z*.88)
     const e=.28+.68*Math.exp(-u*u*.065)+.21*Math.exp(-Math.pow(u-3.4,2)*.57)
     c.setXYZW(i,e*1.037,e,e*1.06,1.)
   }
   geo.setAttribute('color',c);geo.computeVertexNormals()
   const floor=new T.Mesh(geo,new T.MeshStandardMaterial({color:light.dark?0x31394f:0xbecbe1,roughness:.42,metalness:.06,vertexColors:true}))
   floor.material.userData.cyclorama=true
   floor.rotation.x=-Math.PI/2;floor.position.y=-.0005;scene.add(floor)
 }
 scene.environment=studioMap(web,+light.dark)
 scene.background=new T.Color(light.dark?0x1c2033:0xd3ddf0)
 scene.environmentIntensity=light.power*.83
 scene.environmentRotation.fromArray(light.rotation)
 const pt=new WebGLPathTracer(web)
 const material=pt._pathTracer.material
 Object.assign(material.defines,{FEATURE_DOF:0,FEATURE_FOG:0,FEATURE_BACKGROUND_MAP:1,RANDOM_TYPE:0})
 // Seed from full-film coordinates so a tile cut cannot move a ray,
 // and continue each pixel's sequence in subsequent exposures.
 const filmOffset=new T.Vector2()
 material.uniforms.filmOffset={value:filmOffset}
 material.fragmentShader='uniform vec2 filmOffset;\n'+material.fragmentShader
   .replace('rng_initialize( gl_FragCoord.xy, seed );','vec2 filmPixel=gl_FragCoord.xy+filmOffset; rng_initialize( filmPixel, seed );')
   .replace('uint( gl_FragCoord.x ) << 16','uint( filmPixel.x ) << 16')
   .replace('uint( gl_FragCoord.y );','uint( filmPixel.y );')
 pt.bounces=4;pt.transmissiveBounces=12;pt.filterGlossyFactor=.31
 pt._generator.bvhOptions={maxLeafTris:5,verbose:false}
 pt.textureSize.setScalar(2048)
 pt.renderDelay=0;pt.fadeDuration=0;pt.minSamples=1;pt.rasterizeScene=false;pt.renderToCanvas=false
 pt.tiles.set(Math.ceil(filmW/320),Math.ceil(filmH/288))
 material.fragmentShader=material.fragmentShader.replace('gl_FragColor.a *= opacity;', `
    // Reject a non-finite path before blending. A single invalid sample
    // would otherwise pollute the entire denoising footprint.
    if(any(isnan(gl_FragColor.rgb))||any(isinf(gl_FragColor.rgb))){
      gl_FragColor=vec4(0.);
      return;
    }
    gl_FragColor.rgb=max(gl_FragColor.rgb,vec3(0.));
    float peak=max(max(gl_FragColor.r,gl_FragColor.b),gl_FragColor.g);
    gl_FragColor.rgb*=min(1.,6.5/max(peak,1e-8));
    gl_FragColor.a *= opacity;`)
 const filtered=photoFilter(web,scene,camera,filmW,filmH,2*height)
 const crop=camera.clone()
 state('布置场景')
 pt.setScene(scene,crop)
 pt.synchronizeRenderSize=false
 const path=pt._pathTracer
 path._primaryTarget.depthBuffer=false
 for(const spare of path._blendTargets)spare.depthBuffer=false
 if(gl.getExtension('EXT_float_blend')&&path.material.backgroundAlpha===1){
   path._primaryTarget.setSize(filmW,filmH)
 }else{
   path.setSize(filmW,filmH)
 }
 state('准备光照')
 let last=0,done=0
 let compilingSince=0
 // Each exposure adds new paths. Keep a complete savable image until the
 // next sweep has covered all tiles. The output canvas retains prior sweeps.
 const stops=[8,32,64,128,192,256].filter(s=>s<=goal)
 for(const stop of stops){
   const spp=(stop-done)/4
   let area=0
   for(let y=0;y<height;y+=coreH)for(let x=0;x<width;x+=coreW){
     const dx=Math.min(coreW,width-x),dy=Math.min(coreH,height-y)
     const left=Math.max(0,Math.min(x-pad,width-tileW))
     const bottom=Math.max(0,Math.min(y-pad,height-tileH))
     crop.projectionMatrix.set(
       width/tileW,0,0,(width-tileW-2*left)/tileW,
       0,height/tileH,0,(height-tileH-2*bottom)/tileH,
       0,0,1,0, 0,0,0,1
     ).multiply(camera.projectionMatrix)
     crop.projectionMatrixInverse.copy(crop.projectionMatrix).invert()
     filmOffset.set(2*left,2*bottom)
     material.seed=done/4
     pt.updateCamera()
     while(pt.samples<spp-.0001){
       if(pt.isCompiling){
         if(!compilingSince)compilingSince=performance.now()
         if(performance.now()-compilingSince>120000)throw Error('Shader timeout')
         await sleep(20);continue
       }
       compilingSince=0
       pt.renderSample()
       if(pt.isCompiling)continue
       await drain(gl)
       if(shaderError||gl.getError()!==gl.NO_ERROR)throw Error('Shader or framebuffer failure')
       const now=performance.now()
       if(now-last>240){
         const progress=done+4*(area*spp+dx*dy*pt.samples)/(width*height)
         postMessage({progress})
         last=now
       }
     }
     filtered(pt.target.texture,spp,crop)
     await drain(gl)
     if(shaderError||gl.getError()!==gl.NO_ERROR)throw Error('Photo filter failed')
     sheet.globalAlpha=(stop-done)/stop
     const destY=height-y-dy
     sheet.drawImage(canvas,x-left,tileH-y+bottom-dy,dx,dy,x,destY,dx,dy)
     area+=dx*dy
     // Reveal the first pass as it arrives. Only a complete pass is exportable.
     if(done===0&&area<width*height){
       const bitmap=await createImageBitmap(output,x,destY,dx,dy)
       postMessage({tile:{x,y:destY},bitmap},[bitmap])
     }
   }
   done=stop
   const bitmap=done===goal?output.transferToImageBitmap():await createImageBitmap(output)
   postMessage({sample:done,bitmap},[bitmap])
 }
 pt.dispose()
 web.dispose()
}


// Render the normal, depth and paint guides at the film sampling density.
// Only the denoised tile is reduced to output resolution.
function photoFilter(web,scene,camera,w,h,filmHeight){
 const make=opts=>new T.WebGLRenderTarget(w,h,{type:T.HalfFloatType,depthBuffer:false,minFilter:T.NearestFilter,magFilter:T.NearestFilter,...opts})
 const guides=make({depthBuffer:true,count:2})
 const materials=new Map(),pass=new T.Scene()
 scene.updateMatrixWorld(true)
 function guide(m){
   if(materials.has(m))return materials.get(m)
   const mat=new T.ShaderMaterial({
     side:m.side,defines:{...(m.map?{ALBEDO_MAP:1}:{}),BACKDROP:m.userData.cyclorama?1:0},
     uniforms:{albedo:{value:m.map||null},tint:{value:m.color||new T.Color(.1,.1,.1)}},
     vertexShader:`
       varying vec2 tc; varying vec3 nv; varying float z;
       void main(){
         tc=uv;
         nv=normalMatrix*normal;
         vec4 pos=modelViewMatrix*vec4(position,1.);
         z=-pos.z;
         gl_Position=projectionMatrix*pos;
       }`,
     fragmentShader:`
       layout(location=1) out vec4 diffuse;
       varying vec2 tc; varying vec3 nv; varying float z;
       uniform sampler2D albedo;uniform vec3 tint;
       void main(){
          vec3 c=tint;
          #ifdef ALBEDO_MAP
           c*=texture2D(albedo,tc).rgb;
          #endif
          diffuse=vec4(sqrt(max(c,vec3(0.))),float(BACKDROP));
          gl_FragColor=vec4(normalize(nv)*(gl_FrontFacing?1.:-1.),z);
       }`
   })
   materials.set(m,mat);return mat
 }
 scene.traverseVisible(o=>{
   if(!o.isMesh)return
   const s=new T.Mesh(o.geometry,Array.isArray(o.material)?o.material.map(guide):guide(o.material))
   s.matrix.copy(o.matrixWorld);s.matrixAutoUpdate=false;pass.add(s)
 })

 const ping=make(),pong=make()
 const blur=new T.ShaderMaterial({
   depthWrite:false,depthTest:false,
   uniforms:{surface:{value:guides.texture},baseColor:{value:guides.textures[1]},radiance:{value:null},stride:{value:1},scale:{value:1},pixel:{value:2/(filmHeight*camera.projectionMatrix.elements[5])}},
   vertexShader:`void main(){gl_Position=vec4(position.xy,0.,1.);}`,
   fragmentShader:`
    uniform sampler2D surface,baseColor,radiance;
    uniform int stride;
    uniform float scale,pixel;
    void main(){
      ivec2 p=ivec2(gl_FragCoord.xy),lim=textureSize(surface,0)-1;
      vec4 ref=texelFetch(surface,p,0);
      vec4 base=texelFetch(baseColor,p,0);
      bool floorPixel=base.a>.5;
      vec3 ink=base.rgb;
      if(stride==16&&!floorPixel){
        gl_FragColor=texelFetch(radiance,p,0);return;
      }
      vec3 center=texelFetch(radiance,p,0).rgb;
      float y=dot(center,vec3(.23,.66,.11));
      // A one-pixel normal or depth discontinuity must stop a wide kernel.
      float dx=max(.001,ref.w*pixel*float(stride))*(1.8+min(12.,1./max(.05,abs(ref.z))));
      vec3 sum=center;
      float count=1.,edge=0.,strongest=0.,runner=0.,peers=0.;
      for(int j=-1;j<=1;j++)for(int i=-1;i<=1;i++){
        if(i==0&&j==0)continue;
        ivec2 q=clamp(p+ivec2(i,j)*stride,ivec2(0),lim);
        vec4 s=texelFetch(surface,q,0);
        vec3 color=texelFetch(radiance,q,0).rgb;
        vec4 other=texelFetch(baseColor,q,0);
        if(other.a!=base.a)continue;
        vec3 d=ink-other.rgb;
        vec3 n=s.xyz-ref.xyz;
        float z=(s.w-ref.w)/dx;
        float l=dot(color,vec3(.23,.66,.11));
        float contrast=(y-l)/(.055+y+l);
        if(stride==1){
          float discontinuity=dot(n,n)+z*z+dot(d,d)*2.;
          edge=max(edge,smoothstep(.10,.44,discontinuity));
          if(discontinuity<.07)peers+=1.;
          runner=max(runner,min(strongest,l));
          strongest=max(strongest,l);
        }
        float w=exp2(-dot(n,n)*32.-dot(d,d)*46.-z*z-contrast*contrast*(floorPixel?min(12.,.2*scale):scale));
        w*=i*j==0?.73:.51;
        sum+=w*color;count+=w;
      }
      vec3 result=mix(sum/count,center,.34*edge);
      // Bound isolated sparks only where the adjacent surface is continuous.
      if(!floorPixel&&stride==1&&peers>6.5){
        float limit=.09+1.25*strongest+runner;
        result*=min(1.,limit/max(dot(result,vec3(.23,.66,.11)),.0001));
      }
      gl_FragColor=vec4(result,1.);
    }`
 })
 const quad=new FullScreenQuad(blur)
 const display=new FullScreenQuad(new T.ShaderMaterial({
   uniforms:{image:{value:null}},
   vertexShader:`void main(){gl_Position=vec4(position.xy,0.,1.);}`,
   fragmentShader:`
     uniform sampler2D image;
     vec3 film(ivec2 p){
       vec3 light=texelFetch(image,clamp(p,ivec2(0),textureSize(image,0)-1),0).rgb;
       #ifdef TONE_MAPPING
         light=toneMapping(light);
       #endif
       return linearToOutputTexel(vec4(light,1.)).rgb;
     }
     void main(){
       ivec2 p=2*ivec2(gl_FragCoord.xy);
       vec3 a=film(p),b=film(p+ivec2(1,0)),c=film(p+ivec2(0,1)),d=film(p+ivec2(1,1));
       // Resolve bright subpixels after the film curve to avoid clipping a whole pixel.
       vec3 value=.25*(a+b+c+d);
       const vec3 Y=vec3(.23,.66,.11);
       float gx=abs(dot((a+c)-(b+d),Y));
       float gy=abs(dot((a+b)-(c+d),Y));
       float contrast=max(max(gx,gy),abs(dot(a+d-b-c,Y)));
       // Reconstruct along the tangent of high-contrast lines, leaving flat paint alone.
       if(contrast>.05){
         vec3 across=.25*(film(p+ivec2(-1,0))+film(p+ivec2(-1,1))+film(p+ivec2(2,0))+film(p+ivec2(2,1)));
         vec3 along=.25*(film(p+ivec2(0,-1))+film(p+ivec2(1,-1))+film(p+ivec2(0,2))+film(p+ivec2(1,2)));
         float h=(gy+.06)/(gy+gx+.12);
         float k=smoothstep(.05,.42,contrast);
         value=mix(value,mix(along,across,h),.39*k);
       }
       gl_FragColor=vec4(value,1.);
     }`
 }))
 return (map,sample,crop)=>{
   web.setRenderTarget(guides);web.render(pass,crop);web.setRenderTarget(null)
   const u=blur.uniforms
   let src=map
   const steps=sample<16?[1,2,4,8,16]:[1,2,4,8]
   for(const stride of steps){
     const target=src===ping.texture?pong:ping
     u.radiance.value=src;u.stride.value=stride
     u.scale.value=Math.min(58,Math.sqrt(sample)*.55*stride*stride)
     web.setRenderTarget(target);quad.render(web);src=target.texture
   }
   display.material.uniforms.image.value=src
   web.setRenderTarget(null);display.render(web)
 }
}
