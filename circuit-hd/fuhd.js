import * as T from 'three'
import {corridor,localLight} from './stream.js'
import {temporal} from './temporal.js'

// 天空每站烘一次，车漆与背景使用同一个 HDR 立方体。 Bake a shared HDR sky for paint and backdrop.
function atmosphere(web,light,hdr,smooth,cloudBase){
  const target=new T.WebGLCubeRenderTarget(smooth?384:512,{type:hdr?T.HalfFloatType:T.UnsignedByteType})
  const lens=new T.CubeCamera(.1,10,target)
  const dome=new T.Mesh(new T.SphereGeometry(2,24,12),new T.ShaderMaterial({
    side:T.BackSide,uniforms:{sun:{value:light},base:{value:cloudBase}},
    vertexShader:`varying vec3 ray;
      void main(){ray=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
    fragmentShader:`varying vec3 ray;
      uniform vec3 sun;
      uniform float base;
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
        return smoothstep(base,base+.285,n);
      }
      void main(){
        vec3 d=normalize(ray);
        float y=max(0.,d.y),cosine=max(0.,dot(d,sun));
        vec3 warm=vec3(1.,.71,.41);
        vec3 air=mix(vec3(.94,1.04,1.19),vec3(.038,.184,.47),1.-exp(-5.4*y));
        air+=warm*(.53*pow(cosine,6.)+1.7*pow(cosine,48.));
        vec2 uv=d.xz*vec2(2.1,3.2)/(y+.055);
        vec2 warp=vec2(noise(uv*.7),noise(uv*.8+13.))-.5;
        uv+=warp*.54;
        float mass=cloud(uv),shade=cloud(uv+.13*sun.xz);
        float veil=cloud(uv*vec2(.48,2.4)+8.);
        air=mix(air,vec3(1.13,1.24,1.37),veil*.21*smoothstep(.06,.3,y));
        vec3 vapor=mix(vec3(.31,.39,.51),vec3(2.08,2.04,1.99),pow(1.-shade,1.65));
        vapor+=warm*(.75+pow(cosine,9.)*2.1)*max(0.,mass-shade);
        air=mix(air,vapor,smoothstep(.015,.14,y)*mass*.94);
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
  // 多尺度磨损共用颗粒图的透明通道。 Store seamless wear in the unused grain alpha.
  function field(x,y,period){
    const u=x%period/period,v=y%period/period
    const a=x-x%period,b=y-y%period
    const fx=u*u*(3-2*u),fy=v*v*(3-2*v)
    return (1-fy)*((1-fx)*get(a,b)+fx*get(a+period,b))+
      fy*((1-fx)*get(a,b+period)+fx*get(a+period,b+period))
  }
  for(let y=0;y<n;y++)for(let x=0;x<n;x++){
    const i=(x+n*y)*4
    data[i]=128+115*(get(x+1,y)-get(x-1,y))
    data[i+1]=128+115*(get(x,y+1)-get(x,y-1))
    data[i+2]=get(x,y)*255
    data[i+3]=255*(.48*field(x,y,64)+.29*field(x,y,16)+.16*field(x,y,4)+.07*get(x,y))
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
  const grass=['Ground','Verge','Dry'].includes(material.name)
  const paint=['White','Red','Lane','Aqua','Pink'].includes(material.name)
  material.customProgramCacheKey=()=>'aif1-surface-'+(road?material.name:grass?'grass':paint?'paint':'stone')
  material.onBeforeCompile=(shader,renderer)=>{
    patch(shader,renderer)
    shader.uniforms.aggregateMap={value:grain}
    // 按面法线选择投影平面，避免立面细节沿对角线拉伸。 Project along the dominant face axis.
    shader.vertexShader='varying vec2 planeUV;\n'+shader.vertexShader.replace('#include <begin_vertex>',`
      #include <begin_vertex>
      vec3 axis=abs(normal);
      planeUV=axis.y>.65?position.xz:(axis.x>axis.z?position.zy:position.xy);
    `)
    shader.fragmentShader='varying vec2 planeUV; uniform sampler2D aggregateMap;\n'+shader.fragmentShader.replace('#include <map_fragment>',`
      #include <map_fragment>
      vec2 footprint=fwidth(planeUV);
      float resolved=1.-smoothstep(.008,.048,max(footprint.x,footprint.y));
      vec3 chip=(texture2D(aggregateMap,planeUV*.37).rgb-.5)*resolved;
      vec4 broad=texture2D(aggregateMap,planeUV*.0137);
      vec4 fine=texture2D(aggregateMap,planeUV*.161);
      float patchiness=broad.a-.5,wear=fine.a-.5;
      diffuseColor.rgb*=1.+.37*patchiness+.26*wear+.43*chip.b;
      ${grass?`
        float straw=smoothstep(.48,.83,broad.a+.37*wear);
        diffuseColor.rgb*=mix(vec3(.74,.93,.88),vec3(1.42,1.09,.75),straw);
        diffuseColor.rgb*=1.+.25*(fine.b-.5);
      `:paint?`
        float fade=smoothstep(.63,.78,fine.a+.26*chip.b);
        diffuseColor.rgb=mix(diffuseColor.rgb,vec3(.085,.082,.079),fade*.55);
      `:''}
    `)
    if(road)shader.fragmentShader=shader.fragmentShader
      .replace('#include <alphamap_fragment>',`#include <alphamap_fragment>
        float sealed=smoothstep(.63,.73,broad.a+.19*wear);
        diffuseColor.rgb*=mix(vec3(.91,.94,.96),vec3(.68,.68,.69),sealed);
        ${material.name==='Asphalt'?`
          float edge=1.-smoothstep(.018,.15,min(vMapUv.x,1.-vMapUv.x));
          float dust=edge*smoothstep(.28,.76,fine.a+.16*chip.b);
          diffuseColor.rgb+=vec3(.024,.019,.012)*dust;
        `:''}
      `)
      .replace('#include <roughnessmap_fragment>',`
        #include <roughnessmap_fragment>
        roughnessFactor=clamp(roughnessFactor+.15*patchiness+.21*wear+.31*chip.b-.095*sealed,.39,.88);
      `)
      .replace('#include <normal_fragment_maps>',`
        #include <normal_fragment_maps>
        normal=normalize(normal+mat3(viewMatrix)*vec3(chip.x,0.,chip.y)*.38);
      `)
  }
}

// 网格小于屏幕采样间距时保持平均覆盖率。 Preserve mean coverage for subpixel fence wires.
function wireMesh(m){
  const patch=m.onBeforeCompile
  m.customProgramCacheKey=()=>'aif1-wire'
  m.onBeforeCompile=(shader,renderer)=>{
    patch(shader,renderer)
    shader.fragmentShader=shader.fragmentShader.replace('#include <map_fragment>',`
      vec4 cycle=vec4(vMapUv.x*2.,vMapUv.y*4.,(vMapUv.x+vMapUv.y)*8.,(vMapUv.x-vMapUv.y)*8.);
      vec4 rate=max(fwidth(cycle),vec4(.0001));
      vec4 gauge=vec4(.033,.0625,.055,.055);
      vec4 edge=abs(fract(cycle+.5)-.5);
      vec4 wires=clamp((.5*(rate+gauge)-edge)/rate,vec4(0.),min(gauge/rate,vec4(1.)));
      vec4 openWire=1.-mix(wires,gauge,smoothstep(.35,.8,rate));
      diffuseColor.rgb*=vec3(.036,.047,.052);
      diffuseColor.a*=.76*(1.-openWire.x*openWire.y*openWire.z*openWire.w);
    `)
  }
}

// 轮胎坐标随车轮转动，胎肩保留较粗糙的橡胶。 Anchor tyre wear in rotating wheel space.
function slick(m,grain){
  const patch=m.onBeforeCompile
  m.customProgramCacheKey=()=>'aif1-slick'
  m.onBeforeCompile=(shader,renderer)=>{
    patch(shader,renderer)
    shader.uniforms.fmRubber={value:grain}
    shader.vertexShader='varying vec3 wheelLocal;\n'+shader.vertexShader.replace(
      '#include <begin_vertex>','#include <begin_vertex>\nwheelLocal=position;')
    shader.fragmentShader='varying vec3 wheelLocal; uniform sampler2D fmRubber;\n'+shader.fragmentShader
      .replace('#include <map_fragment>',`
        #include <map_fragment>
        float belt=smoothstep(.335,.356,length(wheelLocal.yz));
        vec2 rubberUV=vec2(wheelLocal.x*2.3,atan(wheelLocal.y,wheelLocal.z)/6.2831853);
        vec4 rubber=texture2D(fmRubber,rubberUV);
        float abrasion=texture2D(fmRubber,rubberUV*vec2(1.7,.04)).a-.5;
        diffuseColor.rgb*=1.+belt*(.16+.89*abrasion+.35*(rubber.a-.5));
      `)
      .replace('#include <roughnessmap_fragment>',`
        #include <roughnessmap_fragment>
        roughnessFactor+=belt*(-.115+.28*abrasion+.16*(rubber.a-.5));
      `)
  }
}

// 只调整播放时的像素数，保留每次刷新和暂停画质。 Keep every refresh and full-resolution stills.
export function replayResolution(){
  let level=0,previous,elapsed=0,count=0,fast=0
  function reset(clear=false){
    if(clear)level=0
    previous=undefined
    elapsed=count=fast=0
  }
  function sample(t){
    const dt=t-previous
    previous=t
    if(!(dt>0)||dt>250)return false
    // 限制孤立长帧的影响，持续有余量才升档。 Ignore isolated hitches and recover slowly.
    elapsed+=Math.min(50,dt)
    count++
    if(elapsed<750)return false
    const mean=elapsed/count
    elapsed=count=0
    const before=level
    fast=mean<13?fast+1:0
    if(mean>18)level=Math.min(3,level+1)
    else if(fast>=8){level=Math.max(0,level-1);fast=0}
    return before!==level
  }
  function ratio(w,h,full){
    return Math.min(full,Math.max(full*.8**level,Math.sqrt(1280*720/(w*h))))
  }
  return {sample,ratio,reset}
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
  const effects=smooth?(hdr?temporal(web,sun):null):finish(web,hdr),grain=aggregate(),converted=new Map(),swaps=[]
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
  resolution(Math.min(smooth?3072:4096,web.capabilities.maxTextureSize))
  // 双面路肩的顶点法线可能朝下。 Avoid pushing reversed kerb normals under the road.
  Object.assign(shadow,{bias:smooth?-.000022:-.000017,normalBias:0,radius:1})
  sun.color.setHex(0xffe0b6)
  sun.intensity=4.25
  hemi.color.setHex(0xaccdff)
  hemi.intensity=1.04
  scene.environmentIntensity=.56
  let environment,last
  function illuminate(id){
    if(id==='abudhabi'){
      sky.visible=true
      scene.background=null
      scene.environment=original.environment
      return
    }
    if(id!==last){
      environment?.dispose()
      const cloudBase=({spa:.38,silverstone:.4,suzuka:.42,miami:.45,barcelona:.49,baku:.465})[id]??.44
      environment=atmosphere(web,sky.material.uniforms.light.value,hdr,smooth,cloudBase)
      scene.environment=environment.texture
      last=id
    }
    scene.environment=environment.texture
    sky.visible=false
    scene.background=environment.texture
    const haze=({spa:0xb9cbd3,barcelona:0xe2cfb9,miami:0xb3d4e1,baku:0xd6d2ca})[id]??0xc2d0dc
    scene.fog=new T.FogExp2(haze,id==='spa'?.00155:.00126)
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
      if(road||['Stone','Cloud','Sand','Ground','Dry','Verge','White','Red','Lane','Aqua','Pink','Concrete','Limestone','Turret','Gravel','Guardrail'].includes(name))weather(next,grain)
      if(road)light.apply(next,false)
      if(name==='Mesh')wireMesh(next)
      if(['Verge','Ground'].includes(name))next.color.setHex(0x79814e)
      if(name==='Glass'||name==='DarkGlass'){next.metalness=.64;next.roughness=.14}
      materials.set(m,next)
      o.material=next
    })
    return corridor(model,track,light,web,atlas)
  }
  function paint(car,atlas,stock){
    car.traverse(o=>{
      if(!o.isMesh)return
      const m=o.material
      if(!['AIF1_Wrap','EXT_TYRE','EXT_carbon'].includes(m.name))return
      if(!converted.has(m)){
        let next
        if(m.name==='AIF1_Wrap'){
          next=stock?m.clone():new T.MeshPhysicalMaterial({name:m.name,map:m.map,color:m.color,side:m.side,
            roughness:.28,metalness:.32,clearcoat:.85,clearcoatRoughness:.13})
        }else{
          next=m.clone()
          next.roughness=m.name==='EXT_TYRE'?.77:.42
          next.metalness=m.name==='EXT_TYRE'?0:.27
        }
        // Material.clone() drops the stock shell's combined shadow and sill hooks.
        if(stock&&m.name==='AIF1_Wrap'){
          next.onBeforeCompile=m.onBeforeCompile
          next.customProgramCacheKey=m.customProgramCacheKey
        }else atlas.receive(next)
        if(m.name==='AIF1_Wrap')light.apply(next,true)
        if(m.name==='EXT_TYRE')slick(next,grain)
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
