import * as T from 'three'
import {corridor,localLight} from './stream.js'
import {temporal} from './temporal.js'

// 天空每站烘一次，车漆与背景使用同一个 HDR 立方体。 Bake a shared HDR sky for paint and backdrop.
function atmosphere(web,light,hdr,smooth){
  const target=new T.WebGLCubeRenderTarget(smooth?256:512,{type:hdr?T.HalfFloatType:T.UnsignedByteType})
  const lens=new T.CubeCamera(.1,10,target)
  const dome=new T.Mesh(new T.SphereGeometry(2,24,12),new T.ShaderMaterial({
    side:T.BackSide,uniforms:{sun:{value:light}},
    vertexShader:`varying vec3 ray;
      void main(){ray=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
    fragmentShader:`varying vec3 ray;
      uniform vec3 sun;
      float hash(vec2 p){
        vec3 v=fract(p.xyx*vec3(.1071,.1031,.0939));
        v+=dot(v,v.yzx+31.4);
        return fract((v.x+v.y)*v.z);
      }
      float noise(vec2 p){
        vec2 i=floor(p),f=fract(p); f=f*f*(3.-2.*f);
        return mix(mix(hash(i),hash(i+vec2(1,0)),f.x),mix(hash(i+vec2(0,1)),hash(i+1.),f.x),f.y);
      }
      float cloud(vec2 p){
        float n=0.,w=.52;
        for(int i=0;i<7;i++){
          n+=w*noise(p); p=mat2(1.63,1.22,-1.22,1.63)*p+11.7; w*=.49;
        }
        return smoothstep(.435,.72,n);
      }
      void main(){
        vec3 d=normalize(ray);
        float y=max(0.,d.y),cosine=max(0.,dot(d,sun));
        vec3 warm=vec3(1.,.71,.41);
        vec3 air=mix(vec3(.98,1.11,1.27),vec3(.062,.235,.52),1.-exp(-4.8*y));
        air+=warm*(.62*pow(cosine,6.)+1.85*pow(cosine,48.));
        vec2 uv=d.xz*vec2(2.1,3.2)/(y+.055);
        float mass=cloud(uv),shade=cloud(uv+.16*sun.xz);
        vec3 vapor=mix(vec3(.33,.42,.53),vec3(2.45,2.28,2.09),pow(1.-shade,1.65));
        vapor+=warm*(.3+pow(cosine,9.)*2.1)*max(0.,mass-shade);
        air=mix(air,vapor,smoothstep(.015,.18,y)*mass*.91);
        air+=warm*(3.*pow(cosine,560.)+26.*smoothstep(.99991,.99999,cosine))*(1.-.8*mass);
        vec3 earth=mix(vec3(.115,.107,.094),vec3(.041,.066,.052),smoothstep(-.4,0.,d.y));
        gl_FragColor=vec4(mix(earth,air,smoothstep(-.07,.012,d.y)),1.);
      }`
  }))
  const world=new T.Scene()
  world.add(dome)
  lens.update(web,world)
  dome.geometry.dispose()
  dome.material.dispose()
  return target
}

// 从深度重建近景，选择变化较小的邻点，避免轮廓两侧互相遮挡。 Use the closer depth slopes at discontinuities.
const composite=`
  varying vec2 uv0;
  uniform sampler2D frame,depthMap,glare;
  uniform vec2 pixel,plane,focal;
  float depth(vec2 uv){
    float z=texture2D(depthMap,uv).x;
    return plane.x/(1.-z*(1.-plane.x/plane.y));
  }
  vec3 point(vec2 uv){return vec3((uv-.5)/focal,-1.)*depth(uv);}
  vec3 slope(vec3 p,vec2 stepUV){
    vec3 a=point(uv0+stepUV)-p,b=p-point(uv0-stepUV);
    return abs(a.z)<abs(b.z)?a:b;
  }
  float contact(vec3 p){
    vec3 dx=slope(p,vec2(pixel.x,0.)),dy=slope(p,vec2(0.,pixel.y));
    vec3 n=normalize(cross(dx,dy));
    float radius=clamp(-p.z*.057,.22,1.85);
    vec2 stepUV=focal*radius/-p.z;
    float a=6.283*fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711,.005837))));
    vec2 dir=vec2(cos(a),sin(a));
    float sum=0.;
    for(int i=0;i<12;i++){
      dir=mat2(-.7374,.6755,-.6755,-.7374)*dir;
      float t=(float(i)+1.)/12.;
      vec3 delta=point(uv0+dir*stepUV*(.055+.945*t*t))-p;
      float len=length(delta);
      sum+=max(0.,dot(n,delta)/max(.001,len)-.105)*(1.-smoothstep(.08*radius,radius,len));
    }
    return 1.-min(.58,sum*.21)*(1.-smoothstep(38.,95.,-p.z));
  }
  void main(){
    vec3 p=point(uv0);
    vec3 c=texture2D(frame,uv0).rgb;
    if(-p.z<95.)c*=contact(p);
    vec2 spread=12.*pixel;
    vec3 bloom=texture2D(glare,uv0).rgb*.2;
    for(int i=0;i<8;i++){
      float a=float(i)*2.4;
      bloom+=texture2D(glare,uv0+vec2(cos(a),sin(a))*spread*(.4+float(i)*.36)).rgb*.1;
    }
    c+=bloom*.145;
    vec2 edge=uv0*2.-1.;
    c*=1.-.105*dot(edge,edge);
    gl_FragColor=vec4(c,1.);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
  }`

function finish(web,hdr){
  const target=new T.WebGLRenderTarget(1,1,{
    type:hdr?T.HalfFloatType:T.UnsignedByteType,
    depthTexture:new T.DepthTexture(1,1),
    samples:Math.min(4,web.capabilities.maxSamples)
  })
  const glow=new T.WebGLRenderTarget(1,1,{depthBuffer:false,type:target.texture.type})
  const plane=new T.Vector2(),pixel=plane.clone(),focal=plane.clone()
  const geometry=new T.PlaneGeometry(2,2)
  const uniforms={frame:{value:target.texture},depthMap:{value:target.depthTexture},
    glare:{value:glow.texture},plane:{value:plane},pixel:{value:pixel},focal:{value:focal}}
  const pass=fragmentShader=>new T.Mesh(geometry,new T.ShaderMaterial({
    depthTest:false,depthWrite:false,uniforms,fragmentShader,
    vertexShader:`varying vec2 uv0;
      void main(){uv0=uv; gl_Position=vec4(position.xy,0.,1.);}`
  }))
  const bright=pass(`varying vec2 uv0;
    uniform sampler2D frame;
    uniform vec2 pixel;
    void main(){
      vec3 c=vec3(0.);
      for(int i=0;i<4;i++){
        vec2 offset=vec2(i%2,i/2)*2.-1.;
        c+=max(texture2D(frame,uv0+offset*pixel).rgb-1.18,vec3(0.));
      }
      gl_FragColor=vec4(c*.25,1.);
    }`)
  const output=pass(composite),lens=new T.OrthographicCamera(-1,1,1,-1,0,1)
  const view=new T.Vector4()
  return {
    draw(scene,cam){
      web.getViewport(view)
      const w=Math.max(1,Math.round(view.z*web.getPixelRatio())),h=Math.max(1,Math.round(view.w*web.getPixelRatio()))
      target.setSize(w,h)
      glow.setSize(Math.max(1,w>>2),Math.max(1,h>>2))
      pixel.set(1/w,1/h)
      plane.set(cam.near,cam.far)
      focal.set(cam.projectionMatrix.elements[0]*.5,cam.projectionMatrix.elements[5]*.5)
      const previous=web.getRenderTarget()
      try{
        web.setRenderTarget(target)
        web.render(scene,cam)
        web.setRenderTarget(glow)
        web.render(bright,lens)
      }finally{web.setRenderTarget(previous)}
      web.render(output,lens)
    },
    dispose(){
      target.dispose();glow.dispose();geometry.dispose()
      bright.material.dispose();output.material.dispose()
    }
  }
}

// 共用一张可平铺的颗粒图，RG 存法线斜率，B 存粗糙度。 Pack normal slopes and roughness into a single tile.
function aggregate(){
  const n=512,data=new Uint8Array(n*n*4)
  let seed=5174
  const heights=Float32Array.from({length:n*n},()=>((seed=Math.imul(seed,1664525)+1013904223)>>>0)/4294967296)
  const get=(x,y)=>heights[(x&(n-1))+n*(y&(n-1))]
  for(let y=0;y<n;y++)for(let x=0;x<n;x++){
    const i=(x+n*y)*4
    data[i]=128+115*(get(x+1,y)-get(x-1,y))
    data[i+1]=128+115*(get(x,y+1)-get(x,y-1))
    data[i+2]=get(x,y)*255
    data[i+3]=255
  }
  const map=new T.DataTexture(data,n,n)
  map.wrapS=map.wrapT=T.RepeatWrapping
  map.generateMipmaps=true
  map.magFilter=T.LinearFilter
  map.minFilter=T.LinearMipmapLinearFilter
  map.anisotropy=4
  map.needsUpdate=true
  return map
}

function weather(material,grain){
  const patch=material.onBeforeCompile,road=['Asphalt','Pit'].includes(material.name)
  material.customProgramCacheKey=()=>road?'fm-paving':'fm-stone'
  material.onBeforeCompile=(shader,renderer)=>{
    patch(shader,renderer)
    shader.uniforms.aggregateMap={value:grain}
    shader.fragmentShader='uniform sampler2D aggregateMap;\n'+shader.fragmentShader.replace('#include <map_fragment>',`
      #include <map_fragment>
      vec2 planeUV=trackPosition.xz+trackPosition.y*vec2(.73,.91);
      vec2 footprint=fwidth(planeUV);
      float resolved=1.-smoothstep(.008,.048,max(footprint.x,footprint.y));
      vec3 chip=(texture2D(aggregateMap,planeUV*.37).rgb-.5)*resolved;
      float patchiness=texture2D(aggregateMap,planeUV*.0017).b-.5;
      float wear=texture2D(aggregateMap,planeUV*.014).b-.5;
      diffuseColor.rgb*=1.+.23*patchiness+.18*wear+.46*chip.b;
    `)
    if(road)shader.fragmentShader=shader.fragmentShader
      .replace('#include <roughnessmap_fragment>',`
        #include <roughnessmap_fragment>
        roughnessFactor=clamp(roughnessFactor+.18*patchiness+.24*wear+.32*chip.b,.32,.89);
      `)
      .replace('#include <normal_fragment_maps>',`
        #include <normal_fragment_maps>
        normal=normalize(normal+mat3(viewMatrix)*vec3(chip.x,0.,chip.y)*.38);
      `)
  }
}

// 只调绘制节奏，比赛时间仍由回放时钟决定。 Pace drawing independently of the race clock.
export function playbackBudget(fps=30){
  const limits=[960*540,1120*630,1280*720,1440*810]
  const step=1000/fps
  let level=limits.length-1,next=0,previous,elapsed=0,count=0,stable=0
  function reset(){
    next=elapsed=count=stable=0
    previous=undefined
  }
  function due(t){
    if(t+1<next)return false
    const dt=t-previous
    if(dt>250)reset()
    next=next&&t-next<step?next+step:t+step
    if(previous!==undefined){
      count++
      elapsed+=dt
      if(elapsed>=1200){
        const avg=elapsed/count
        if(avg>step*1.18){
          level=Math.max(0,level-1)
          stable=0
        }else if(avg<step*1.05){
          if(++stable>=5){level=Math.min(limits.length-1,level+1);stable=0}
        }else stable=0
        count=elapsed=0
      }
    }
    previous=t
    return true
  }
  return {due,reset,ratio:(w,h,dpr)=>Math.min(dpr,1.5,Math.sqrt(limits[level]/Math.max(1,w*h)))}
}

export function fuhdLighting(web,scene,sun,sky,smooth=false){
  const hemi=scene.children.find(o=>o.isHemisphereLight)
  const hdr=web.extensions.has('EXT_color_buffer_float')
  const effects=smooth?(hdr?temporal(web):null):finish(web,hdr),grain=aggregate(),converted=new Map(),swaps=[]
  const light=localLight()
  const original={environment:scene.environment,environmentIntensity:scene.environmentIntensity,
    background:scene.background,fog:scene.fog}
  const saved=[sun,hemi].map(l=>[l.color.clone(),l.intensity])
  const shadow=sun.shadow,size=shadow.mapSize.x
  const oldShadow={bias:shadow.bias,normalBias:shadow.normalBias,radius:shadow.radius}
  function resolution(px){
    if(shadow.mapSize.x===px)return
    shadow.map?.dispose()
    shadow.map=null
    shadow.mapSize.set(px,px)
  }
  resolution(Math.min(smooth?1536:3072,web.capabilities.maxTextureSize))
  // 双面路肩的顶点法线可能朝下。 Avoid pushing reversed kerb normals under the road.
  Object.assign(shadow,{bias:smooth?-.000046:-.000028,normalBias:0,radius:1})
  sun.color.setHex(0xffe0b6)
  sun.intensity=4.25
  hemi.color.setHex(0xaccdff)
  hemi.intensity=1.04
  scene.environmentIntensity=.56
  let environment,last
  function illuminate(id){
    if(id!==last){
      environment?.dispose()
      environment=atmosphere(web,sky.material.uniforms.light.value,hdr,smooth)
      scene.environment=environment.texture
      last=id
    }
    sky.visible=false
    scene.background=environment.texture
    scene.fog=new T.FogExp2(0xc2d0dc,id==='spa'?.00155:.00126)
  }
  function scenery(model,atlas,track){
    const materials=new Map()
    model.traverse(o=>{
      if(!o.isMesh)return
      const m=o.material,name=m.name
      if(smooth&&['Tuft','Bolt','Mesh','Shale'].includes(name))o.castShadow=false
      if(materials.has(m)){o.material=materials.get(m);return}
      const road=name==='Asphalt'||name==='Pit'
      const leaves=m.alphaTest>0
      let next=m
      if(road||leaves){
        const params={name,color:m.color,map:m.map,side:m.side}
        next=road?new T.MeshStandardMaterial({...params,roughness:.63}):
          new T.MeshLambertMaterial({...params,alphaTest:.33,alphaToCoverage:true,emissive:0x0b1306})
        next.map.anisotropy=Math.min(road?(smooth?8:16):(smooth?1:4),web.capabilities.getMaxAnisotropy())
        atlas.receive(next)
      }
      if(['Guardrail','RailWeb','RailPost'].includes(name)){
        next.color.multiplyScalar(.68)
        if(next.isMeshStandardMaterial){next.metalness=.62;next.roughness=.36}
      }
      if(road||['Stone','Cloud','Sand'].includes(name)||!smooth&&['Guardrail','Concrete','Limestone','Turret','White','Red','Verge','Ground','Gravel','Lane'].includes(name))weather(next,grain)
      if(road)light.apply(next,false)
      if(['Verge','Ground'].includes(name))next.color.setHex(0x79814e)
      if(name==='Glass'||name==='DarkGlass'){next.metalness=.64;next.roughness=.14}
      materials.set(m,next)
      o.material=next
    })
    return corridor(model,track,light,web,atlas)
  }
  function paint(car,atlas){
    car.traverse(o=>{
      if(!o.isMesh)return
      const m=o.material
      if(!['AIF1_Wrap','EXT_TYRE','EXT_carbon'].includes(m.name))return
      if(!converted.has(m)){
        let next
        if(m.name==='AIF1_Wrap'){
          next=new T.MeshPhysicalMaterial({name:m.name,map:m.map,color:m.color,side:m.side,
            roughness:.28,metalness:.32,clearcoat:.85,clearcoatRoughness:.13})
        }else{
          next=m.clone()
          next.roughness=m.name==='EXT_TYRE'?.77:.42
          next.metalness=m.name==='EXT_TYRE'?0:.27
        }
        atlas.receive(next)
        if(m.name==='AIF1_Wrap')light.apply(next,true)
        converted.set(m,next)
      }
      swaps.push([o,m])
      o.material=converted.get(m)
    })
  }
  function dispose(){
    light.dispose()
    effects?.dispose()
    environment?.dispose()
    Object.assign(scene,original)
    for(const [i,l] of [sun,hemi].entries()){
      l.color.copy(saved[i][0]);l.intensity=saved[i][1]
    }
    resolution(size)
    Object.assign(shadow,oldShadow)
    for(const [o,m] of swaps)o.material=m
    for(const m of converted.values())m.dispose()
    grain.dispose()
  }
  return {illuminate,draw:effects?.draw??((world,cam)=>web.render(world,cam)),reset:effects?.reset,scenery,paint,dispose}
}
