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
  sun.shadow.mapSize.set(1280,1280)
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
  const shadow={nearEnd:22,farStart:36,filter(shader){
    // 双线性深度比较，减少每个像素的重复采样。 Four comparisons reconstruct a continuous shadow edge.
    const chunk=T.ShaderChunk.shadowmap_pars_fragment.replace('shadowCoord.z += shadowBias;',
      'shadowCoord.z += shadowBias; vec2 slope = receiverSlope(shadowCoord.xyz, shadowMapSize);').replace(
      /#if defined\( SHADOWMAP_TYPE_PCF \)[\s\S]*?#elif defined\( SHADOWMAP_TYPE_PCF_SOFT \)/,
      `#if defined( SHADOWMAP_TYPE_PCF )
        vec2 px = shadowCoord.xy * shadowMapSize - .5;
        vec2 f = fract(px), unit = 1. / shadowMapSize;
        vec2 p = (floor(px) + .5) * unit;
        float z = shadowCoord.z - dot(f,slope);
        shadow = mix(
          mix(texture2DCompare(shadowMap, p, z), texture2DCompare(shadowMap, p + vec2(unit.x,0.), z+slope.x), f.x),
          mix(texture2DCompare(shadowMap, p + vec2(0.,unit.y), z+slope.y), texture2DCompare(shadowMap, p + unit, z+slope.x+slope.y), f.x), f.y);
      #elif defined( SHADOWMAP_TYPE_PCF_SOFT )`)
    shader.fragmentShader=shader.fragmentShader.replace('#include <shadowmap_pars_fragment>',chunk)
  }}
  function align(center,span){
    // 光源投影对齐像素，抑制行驶时的闪烁。 Lock shadow texels to world coordinates.
    const pitch=span*2/sun.shadow.mapSize.x
    for(const axis of [axisX,axisY]){
      const d=center.dot(axis)
      center.addScaledVector(axis,Math.round(d/pitch)*pitch-d)
    }
  }
  const smallParts=new WeakMap()
  function scenery(model){
    const converted=new Map()
    const parts=[]
    smallParts.set(model,parts)
    model.traverse(o=>{
      if(!o.isMesh)return
      const m=o.material
      const distance=({Bolt:80,Tuft:105,RailPost:280,Reflector:230,RailWeb:290,Mesh:360,Shale:240})[m.name]
      if(distance)parts.push([o,o.geometry.boundingBox,distance])
      o.matrixAutoUpdate=false
      o.renderOrder=({Asphalt:1,Pit:1,Ground:5,Urban:5,Dry:5,Canopy:4,Frond:4,Marble:3,Stucco:3,Roof:2,Glass:3})[m.name]??0
      if(converted.has(m)){o.material=converted.get(m);return}
      if(['Glass','DarkGlass','Water','Caspian','Guardrail','Alloy','Rib','Trim'].includes(m.name))return
      const options={name:m.name,map:m.map,color:m.color,side:m.side,transparent:m.transparent,alphaTest:m.alphaTest}
      const foliage=m.alphaTest>0
      let next
      if(foliage||m.transparent){
        next=new T.MeshBasicMaterial(options)
        if(foliage)next.alphaToCoverage=true
      }else if(m.name==='Asphalt'||m.name==='Pit'){
        next=new T.MeshPhongMaterial({...options,shininess:17,specular:0x202325})
      }else next=new T.MeshLambertMaterial({...options,emissive:m.emissive})
      converted.set(m,next)
      o.material=next
    })
    model.updateMatrixWorld(true)
    model.traverse(o=>o.matrixWorldAutoUpdate=false)
  }
  const wasChase=new WeakMap()
  function visibility(model,camera,chase){
    // 屏幕上不足一像素的远处分件由连续主护栏代替。 Keep the continuous rail past subpixel fittings.
    const list=smallParts.get(model)
    if(!chase){
      if(wasChase.get(model)===false)return
      wasChase.set(model,false)
      for(let i=0;i<list.length;i++)list[i][0].visible=true
      return
    }
    wasChase.set(model,true)
    const scale=web.domElement.height/900,pos=camera.position
    for(let i=0;i<list.length;i++){
      const [mesh,box,distance]=list[i]
      if(!box){mesh.visible=true;continue}
      const dx=pos.x<box.min.x?box.min.x-pos.x:pos.x>box.max.x?pos.x-box.max.x:0
      const dy=pos.y<box.min.y?box.min.y-pos.y:pos.y>box.max.y?pos.y-box.max.y:0
      const dz=pos.z<box.min.z?box.min.z-pos.z:pos.z>box.max.z?pos.z-box.max.z:0
      const limit=distance*scale
      mesh.visible=dx*dx+dy*dy+dz*dz<limit*limit
    }
  }
  function samples(m){
    return ['Asphalt','Pit','ShadowLine'].includes(m.name)?8:m.alphaTest?1:2
  }
  // 阴影投影精度为 6.25 cm，合并 3 cm 内的顶点。 Cluster only shadow indices below a texel.
  const ranges=new WeakMap()
  function shadowIndices(geometry){
    const xyz=geometry.attributes.position,index=geometry.index.array
    const buckets=new Map(),remap=new Uint32Array(xyz.count)
    for(let i=0;i<xyz.count;i++){
      const key=Math.round(xyz.getX(i)*34)+1024*(Math.round(xyz.getY(i)*34)+1024*Math.round(xyz.getZ(i)*34))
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
      const range=ranges.get(o.geometry)
      if(!range)return
      o.onBeforeShadow=()=>o.geometry.setDrawRange(...range)
      o.onAfterShadow=()=>o.geometry.setDrawRange(0,range[0])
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

export function skyDome(T){
  const V=T.Vector3
  const sky=new T.Mesh(new T.SphereGeometry(6500,40,20),new T.ShaderMaterial({
    side:T.BackSide,depthWrite:false,uniforms:{light:{value:new V()},haze:{value:new T.Color()}},
    vertexShader:`varying vec3 ray;
      void main(){ray=position;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}`,
    fragmentShader:`varying vec3 ray;
    uniform vec3 light,haze;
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
      gl_FragColor=vec4(col,1.);
      #include <colorspace_fragment>
    }`
  }))
  sky.renderOrder=-100
  return sky
}
