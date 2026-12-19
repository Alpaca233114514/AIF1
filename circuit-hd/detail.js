import {mergeGeometries} from '../utils/BufferGeometryUtils.js'

// 强光下保留金属高光，漫反射物体跳过环境反射。 Reserve environment lookups for reflective surfaces.
export function detail(T,web,scene,sun,sky){
  const V=T.Vector3,up=new V(0,1,0),axisX=new V(),axisY=new V()
  const hemi=scene.children.find(o=>o.isHemisphereLight)
  hemi.color.setHex(0xc3dfff)
  hemi.groundColor.setHex(0xa08a72)
  hemi.intensity=1.32
  sun.color.setHex(0xffeacc)
  sun.intensity=3.36
  const pixels=Math.min(3072,web.capabilities.maxTextureSize)
  sun.shadow.mapSize.set(pixels,pixels)
  sun.shadow.normalBias=.019
  sun.shadow.bias=-.000067
  web.toneMappingExposure=1.09
  scene.environmentIntensity=.41
  sky.renderOrder=100
  function sunlight(start,low=false){
    const light=sky.material.uniforms.light.value
    light.copy(start.left).multiplyScalar(low?-.49:-.91).addScaledVector(start.forward,low?.87:.36).addScaledVector(up,low?.39:.72).normalize()
    axisX.crossVectors(up,light).normalize()
    axisY.crossVectors(light,axisX)
  }
  let tracked
  const roadBias={value:0}
  const shadow={nearEnd:22,farStart:36,filter(shader){
    if(shader.defines?.AIF1_TARMAC){
      // 高速时抑制穿过车影的细石纹闪烁。 Filter subpixel road grain moving through the shadow.
      shader.uniforms.roadBias=roadBias
      const sample=T.ShaderChunk.map_fragment.replace('texture2D( map, vMapUv )','texture2D( map, vMapUv, roadBias )')
      shader.fragmentShader='uniform float roadBias;\n'+shader.fragmentShader.replace('#include <map_fragment>',sample)
    }
    // 二次样条权重让阴影跨像素平滑移动。 Quadratic B-spline weights smooth sub-texel motion.
    const chunk=T.ShaderChunk.shadowmap_pars_fragment.replace('shadowCoord.z += shadowBias;',
      'shadowCoord.z += shadowBias; vec2 slope = receiverSlope(shadowCoord.xyz, shadowMapSize);').replace(
      /#if defined\( SHADOWMAP_TYPE_PCF \)[\s\S]*?#elif defined\( SHADOWMAP_TYPE_PCF_SOFT \)/,
      `#if defined( SHADOWMAP_TYPE_PCF )
        vec2 px = shadowCoord.xy * shadowMapSize;
        vec2 f = fract(px) - .5;
        vec2 lo = .5 * (.5 - f) * (.5 - f);
        vec2 hi = .5 * (.5 + f) * (.5 + f);
        vec2 mid = 1. - lo - hi;
        vec3 wx = vec3(lo.x, mid.x, hi.x), wy = vec3(lo.y, mid.y, hi.y);
        shadow = 0.;
        for(int y=0; y<3; ++y){
          for(int x=0; x<3; ++x){
            vec2 offset = vec2(x,y) - 1. - f;
            vec2 uv = shadowCoord.xy + offset / shadowMapSize;
            shadow += wx[x] * wy[y] * texture2DCompare(shadowMap, uv, shadowCoord.z + dot(offset,slope));
          }
        }
      #elif defined( SHADOWMAP_TYPE_PCF_SOFT )`)
    shader.fragmentShader=shader.fragmentShader.replace('#include <shadowmap_pars_fragment>',chunk)
  }}
  function align(center,span,car,speed=0){
    tracked=car
    const anchor=car?.position
    roadBias.value=car?T.MathUtils.smoothstep(speed,8,50):0
    // 近景以跟拍车为网格原点，远景仍对齐世界。 Snap relative to the tracked car, otherwise to the world.
    const pitch=span*2/sun.shadow.mapSize.x
    for(const axis of [axisX,axisY]){
      const d=center.dot(axis)-(anchor?anchor.dot(axis):0)
      center.addScaledVector(axis,Math.round(d/pitch)*pitch-d)
    }
  }
  const smallParts=new WeakMap()
  function scenery(model,filterRoad=false,track=null){
    const night=filterRoad&&track?.id==='abudhabi'
    if(night)bakeFloodlights(T,model,track)
    const converted=new Map()
    const parts=[]
    smallParts.set(model,parts)
    model.traverse(o=>{
      if(!o.isMesh)return
      const m=o.material
      const distance=({Bolt:80,Tuft:105,RailPost:280,Reflector:230,RailWeb:290,Mesh:360,Shale:240})[m.name]
      if(distance)parts.push([o,o.geometry.boundingBox,distance])
      o.matrixAutoUpdate=false
      o.renderOrder=({Asphalt:1,Pit:1,Ground:5,NightGround:5,Urban:5,Dry:5,Canopy:4,Frond:4,Marble:3,Stucco:3,Roof:2,Glass:3})[m.name]??0
      if(converted.has(m)){o.material=converted.get(m);return}
      if(!night&&['Glass','DarkGlass','Water','Caspian','Guardrail','Alloy','Rib','Trim'].includes(m.name))return
      const options={name:m.name,map:m.map,color:m.color,side:m.side,transparent:m.transparent,alphaTest:m.alphaTest}
      const foliage=m.alphaTest>0
      let next
      if(m.name==='YasWindows'){
        next=new T.MeshBasicMaterial(options)
        // 远窗提前混合相邻楼层，抑制运动时的高频闪烁。 Prefilter distant windows in motion.
        next.onBeforeCompile=shader=>{
          const map=T.ShaderChunk.map_fragment.replace('texture2D( map, vMapUv )','texture2D( map, vMapUv, 1.15 )')
          shader.fragmentShader=shader.fragmentShader.replace('#include <map_fragment>',map)
        }
      }else if(night&&o.geometry.attributes.color){
        options.vertexColors=true
        next=m.name==='Asphalt'?new T.MeshLambertMaterial(options):new T.MeshBasicMaterial(options)
      }else if(foliage||m.transparent){
        next=new T.MeshBasicMaterial(options)
        if(foliage)next.alphaToCoverage=true
      }else if(m.name==='Asphalt'||m.name==='Pit'){
        next=new T.MeshPhongMaterial({...options,shininess:17,specular:0x202325})
        if(filterRoad&&m.name==='Asphalt')next.defines={...next.defines,AIF1_TARMAC:1}
      }else next=new T.MeshLambertMaterial({...options,emissive:m.emissive})
      converted.set(m,next)
      o.material=next
    })
    model.updateMatrixWorld(true)
    model.traverse(o=>o.matrixWorldAutoUpdate=false)
  }
  let wasChase=null
  function visibility(model,camera,chase){
    // 屏幕上不足一像素的远处分件由连续主护栏代替。 Keep the continuous rail past subpixel fittings.
    if(!chase&&wasChase===false)return
    const parts=smallParts.get(model)
    if(!parts)return
    wasChase=chase
    if(!chase){
      for(let i=0;i<parts.length;i++)parts[i][0].visible=true
      return
    }
    const scale=web.domElement.height/900,scaleSq=scale*scale
    const cx=camera.position.x,cy=camera.position.y,cz=camera.position.z
    for(let i=0;i<parts.length;i++){
      const entry=parts[i],mesh=entry[0],box=entry[1]
      if(!box){mesh.visible=true;continue}
      const x=cx<box.min.x?box.min.x-cx:cx>box.max.x?cx-box.max.x:0
      const y=cy<box.min.y?box.min.y-cy:cy>box.max.y?cy-box.max.y:0
      const z=cz<box.min.z?box.min.z-cz:cz>box.max.z?cz-box.max.z:0
      const lim=entry[2]
      mesh.visible=x*x+y*y+z*z<lim*lim*scaleSq
    }
  }
  function samples(m){
    return ['Asphalt','Pit','ShadowLine'].includes(m.name)?8:m.alphaTest?1:2
  }
  // 仅简化非焦点车的投影。 Keep full caster geometry on the tracked car.
  const ranges=new WeakMap()
  function shadowIndices(geometry){
    const xyz=geometry.attributes.position,index=geometry.index.array
    const buckets=new Map(),remap=new Uint32Array(xyz.count)
    for(let i=0;i<xyz.count;i++){
      const key=Math.round(xyz.getX(i)*100)+1024*(Math.round(xyz.getY(i)*100)+1024*Math.round(xyz.getZ(i)*100))
      if(!buckets.has(key))buckets.set(key,i)
      remap[i]=buckets.get(key)
    }
    const small=[]
    for(let i=0;i<index.length;i+=3){
      const a=remap[index[i]],b=remap[index[i+1]],c=remap[index[i+2]]
      if(a!==b&&b!==c&&a!==c)small.push(a,b,c)
    }
    if(!small.length||small.length>index.length*.8)return
    const combined=new index.constructor(index.length+small.length)
    combined.set(index);combined.set(small,index.length)
    geometry.setIndex(new T.BufferAttribute(combined,1))
    geometry.setDrawRange(0,index.length)
    ranges.set(geometry,[index.length,small.length])
  }
  function bindShadows(car){
    car.traverse(o=>{
      const geometry=o.geometry,range=ranges.get(geometry)
      if(!range)return
      o.onBeforeShadow=()=>{if(car!==tracked&&o.geometry===geometry)geometry.setDrawRange(...range)}
      o.onAfterShadow=()=>geometry.setDrawRange(0,range[0])
    })
  }
  function batchParts(root){
    // 只合并共用父节点且无独立动画的零件。 Batch rigid siblings without baking wheel or wing animation.
    for(const name of ['BODY','WHEEL_LF','WHEEL_RF','WHEEL_LR','WHEEL_RR']){
      const parent=root.getObjectByName(name),groups=new Map()
      for(const mesh of parent.children){
        if(!mesh.isMesh||mesh.children.length)continue
        if(name==='BODY'&&!/^(ARM_|BODY_)/.test(mesh.name))continue
        if(!groups.has(mesh.material))groups.set(mesh.material,[])
        groups.get(mesh.material).push(mesh)
      }
      for(const [material,meshes] of groups){
        if(meshes.length<2)continue
        const geometries=meshes.map(m=>m.geometry.clone().applyMatrix4(m.matrix))
        const merged=new T.Mesh(mergeGeometries(geometries),material)
        merged.name=meshes[0].name
        merged.receiveShadow=merged.castShadow=true
        parent.remove(...meshes)
        parent.add(merged)
      }
    }
  }
  function car(root){
    batchParts(root)
    root.traverse(o=>{
      if(!o.isMesh)return
      const m=o.material
      if(m.name==='AIF1_Wrap'){m.roughness=.235;m.metalness=.26;m.map.anisotropy=8}
      if(m.name==='EXT_carbon'){m.roughness=.38;m.metalness=.28}
      if(m.name==='EXT_TYRE'){m.roughness=.64;m.color.setHex(0x272829)}
      if(m.name==='EXT_clearled_security'){m.emissive.setHex(0xe00b02);m.emissiveIntensity=1.65}
      if(!m.name||m.name.startsWith('INT_')||o.name.startsWith('steering_')||o.geometry.index?.count<1000)o.castShadow=false
      if(o.castShadow&&o.geometry.index?.count>5000&&!ranges.has(o.geometry))shadowIndices(o.geometry)
      o.renderOrder=-1
    })
    root.add(contact(root))
  }
  function contact(root){
    // 将底板和四个接地斑烘到同一平面。 Bake floor and tyre occlusion into one decal.
    const tyres=['LF','RF','LR','RR'].map(k=>root.getObjectByName('WHEEL_'+k).position)
    const w=128,h=256,pixels=new Uint8Array(w*h*4)
    for(let j=0;j<h;j++)for(let i=0;i<w;i++){
      const x=(i/w-.5)*3.2,z=(.5-j/h)*6.4
      let a=.68*Math.exp(-((x/.82)**4+(z/2.22)**6))
      for(const tyre of tyres){
        const d=((x-tyre.x)/.27)**2+((z-tyre.z)/.41)**2
        a+=.79*Math.exp(-d)
      }
      pixels[4*(j*w+i)+3]=Math.min(240,255*a)
    }
    const map=new T.DataTexture(pixels,w,h)
    map.minFilter=map.magFilter=T.LinearFilter
    map.needsUpdate=true
    const shadow=new T.Mesh(new T.PlaneGeometry(3.2,6.4),new T.MeshBasicMaterial({map,transparent:true,depthWrite:false}))
    shadow.name='GroundShadow'
    shadow.rotation.x=-Math.PI/2
    shadow.position.y=.014
    shadow.renderOrder=1
    return shadow
  }
  return {align,car,contact,scenery,samples,sunlight,shadow,bindShadows,visibility}
}


// 灯位按平面网格索引，整圈只在加载时计算一次。 Bake the full lap once with a spatial lamp grid.
function floodlights(T,track){
  const sites=[]
  for(let i=0;i<track.samples.length;i+=16){
    const [s,x,y,z,tx,,tz]=track.samples[i],d=(i%32?1:-1)*(s<550||s>5080?15:12)
    sites.push(new T.Vector3(x+d*tz,y+16,z-d*tx))
  }
  return sites
}

function bakeFloodlights(T,model,track){
  const cells=new Map()
  for(const p of floodlights(T,track)){
    for(let x=Math.floor((p.x-78)/64);x<=Math.floor((p.x+78)/64);x++)
      for(let z=Math.floor((p.z-78)/64);z<=Math.floor((p.z+78)/64);z++){
        const key=x*1024+z
        if(!cells.has(key))cells.set(key,[])
        cells.get(key).push(p)
      }
  }
  const passage=track.pitUnderpass
  const tubes=[]
  for(let i=0;i<track.samples.length;i+=4){
    const [s,x,y,z,tx,,tz]=track.samples[i]
    if(s<passage.portal||s>passage.open)continue
    const u=T.MathUtils.clamp((s-passage.crossStart)/(passage.crossEnd-passage.crossStart),0,1)
    const d=13*(2*u**3*(10-15*u+6*u*u)-1)
    tubes.push(new T.Vector3(x+d*tz,y-passage.drop+4.2,z-d*tx))
  }
  const empty=[]
  model.traverse(o=>{
    if(!o.isMesh)return
    const m=o.material
    if(m.transparent||m.emissive?.getHex()||m.name==='NightGround'||m.name==='YasWindows')return
    const {position,normal}=o.geometry.attributes
    const rgb=new Float32Array(position.count*3)
    const road=m.name==='Asphalt'
    for(let i=0;i<position.count;i++){
      const x=position.getX(i),y=position.getY(i),z=position.getZ(i)
      const nx=normal.getX(i),ny=normal.getY(i),nz=normal.getZ(i)
      let value=.14
      for(const p of cells.get(Math.floor(x/64)*1024+Math.floor(z/64))??empty){
        const dx=p.x-x,dy=p.y-y,dz=p.z-z,d2=dx*dx+dy*dy+dz*dz
        if(d2>=6084)continue
        const incidence=Math.abs(nx*dx+ny*dy+nz*dz)/Math.sqrt(d2)
        value+=425*incidence*(1-d2/6084)**2/Math.max(100,d2)
      }
      let gain=Math.min(1.65,value)*(road?1.52:1)
      // 地下只接收顶灯，洞口连续过渡。 Blend into ceiling illumination below the deck.
      if(y<0&&tubes.length){
        let nearest=Infinity
        for(const p of tubes)nearest=Math.min(nearest,(x-p.x)**2+(z-p.z)**2)
        if(nearest<144){
          const mix=(1-T.MathUtils.smoothstep(nearest,16,144))*T.MathUtils.smoothstep(-y,0,1.6)
          gain+=mix*(.22+(.18+.46*T.MathUtils.smoothstep(y,-6.4,-1.6))/(1+nearest*.09)-gain)
        }
      }
      rgb[3*i]=gain*(road?1.12:.91);rgb[3*i+1]=gain*(road?1.04:.96);rgb[3*i+2]=gain
    }
    o.geometry.setAttribute('color',new T.BufferAttribute(rgb,3))
  })
}

export function nightLighting(T,scene,sun,sky){
  const hemi=scene.children.find(o=>o.isHemisphereLight)
  let saved,halos,sites=[],baked
  const lights=[]
  function select(track,staticLight=false){
    const active=track.id==='abudhabi'
    baked=active&&staticLight
    if(baked&&lights.length)scene.remove(...lights)
    if(active&&!baked){
      if(!lights.length)for(let i=0;i<7;i++)lights.push(new T.PointLight(0xeaf6ff,0,62,2))
      if(!lights[0].parent)scene.add(...lights)
    }
    sky.material.uniforms.night.value=active
    if(!active){
      if(saved){
        sun.color.copy(saved.key);sun.intensity=saved.sun
        hemi.color.copy(saved.fill);hemi.groundColor.copy(saved.ground);hemi.intensity=saved.hemi
        scene.environmentIntensity=saved.env
        scene.remove(...lights,halos)
        halos.material.dispose()
        halos.geometry.dispose()
        saved=null
      }
      return
    }
    if(!saved){
      saved={key:sun.color.clone(),sun:sun.intensity,fill:hemi.color.clone(),ground:hemi.groundColor.clone(),
        hemi:hemi.intensity,env:scene.environmentIntensity}
      sites=floodlights(T,track)
      // 灯晕在深度测试后叠加，隔墙不可见。 Depth-tested glare stays behind opaque scenery.
      halos=new T.Points(new T.BufferGeometry().setFromPoints(sites),new T.ShaderMaterial({
        transparent:true,depthWrite:false,blending:T.AdditiveBlending,
        vertexShader:`
          varying float power;
          void main(){
            vec4 p=modelViewMatrix*vec4(position,1.);
            float d=length(p.xyz);
            p.xyz-=normalize(p.xyz)*2.6;
            gl_Position=projectionMatrix*p;
            gl_PointSize=clamp(8500./max(d,1.),5.,210.);
            power=(1.-smoothstep(120.,740.,d))*.78;
          }`,
        fragmentShader:`
          varying float power;
          void main(){
            vec2 uv=gl_PointCoord-.5;
            float r=length(uv);
            float flare=exp(-9.*r)+.65*exp(-75.*abs(uv.y)-8.*abs(uv.x))+1.2*exp(-125.*r*r);
            gl_FragColor=vec4(vec3(.71,.85,1.)*flare,power*(1.-smoothstep(.35,.5,r)));
          }`
      }))
      scene.add(halos)
    }
    sun.color.setHex(baked?0xe6eeff:0xccdcff);sun.intensity=baked?3.15:.43
    hemi.color.setHex(0x9bb7e5);hemi.groundColor.setHex(0x574d68);hemi.intensity=baked?1.12:.32
    scene.environmentIntensity=baked?.34:.14
    sky.material.uniforms.haze.value.setHex(0x070b14)
    if(scene.fog)scene.fog.color.setHex(0x0a0e16)
  }
  function update(eye,point){
    if(!saved||baked)return
    if(point?.passage){
      for(const l of lights)l.intensity=0
      const l=lights[0]
      l.position.copy(point.p).addScaledVector(point.passage,3)
      l.position.y+=3.9
      l.intensity=36;l.distance=12
      return
    }
    const near=sites.filter(p=>p.distanceToSquared(eye)<115**2)
    near.sort((a,b)=>a.distanceToSquared(eye)-b.distanceToSquared(eye))
    lights.forEach((l,i)=>{
      const p=near[i]
      l.distance=78
      l.intensity=p?1330*Math.min(1,(115-p.distanceTo(eye))/38):0
      if(p)l.position.copy(p)
    })
  }
  return {select,update}
}

export function skyDome(T){
  const V=T.Vector3
  const sky=new T.Mesh(new T.SphereGeometry(6500,40,20),new T.ShaderMaterial({
    side:T.BackSide,depthWrite:false,uniforms:{night:{value:false},light:{value:new V()},haze:{value:new T.Color()}},
    vertexShader:`varying vec3 ray;
      void main(){ray=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
    fragmentShader:`varying vec3 ray;
    uniform vec3 light,haze;
    uniform bool night;
    float hash(vec2 p){
      vec3 q=fract(p.xyx*vec3(.1031,.103,.0973));
      q+=dot(q,q.yzx+33.33);
      return fract((q.x+q.y)*q.z);
    }
    float noise(vec2 p){
      vec2 i=floor(p),f=fract(p); f=f*f*(3.-2.*f);
      return mix(mix(hash(i),hash(i+vec2(1.,0.)),f.x),mix(hash(i+vec2(0.,1.)),hash(i+1.),f.x),f.y);
    }
    void main(){
      vec3 r=normalize(ray);
      float y=max(r.y,0.);
      vec3 col=mix(haze,vec3(.055,.29,.67),1.-exp(-y*4.8));
      vec2 p=3.1*r.xz/(y+.09);
      float cloud=.5*noise(p)+.28*noise(p*2.05)+.15*noise(p*4.1)+.07*noise(p*8.3);
      col=mix(col,vec3(.99,.97,.95),smoothstep(.48,.76,cloud)*smoothstep(.008,.16,y)*.84);
      float glow=max(dot(r,light),0.);
      col+=vec3(1.,.8,.47)*(.52*pow(glow,12.)+1.4*pow(glow,480.));
      if(night){
        col=mix(haze,vec3(.00016,.00026,.00065),1.-exp(-y*6.));
        col+=vec3(.0014,.0016,.002)*exp(-y*18.)*(.5+cloud);
      }
      gl_FragColor=vec4(col,1.);
      #include <colorspace_fragment>
    }`
  }))
  sky.renderOrder=-100
  return sky
}
