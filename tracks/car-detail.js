import * as T from 'three'
import {MeshoptSimplifier} from 'meshoptimizer'

await MeshoptSimplifier.ready

// Collapse connected edges instead of welding nearby panels through air.
// Normals and UVs participate in the error metric. All cars share the indices.
const levels=new WeakMap()
function simplify(g){
  if(levels.has(g))return levels.get(g)
  const {position:p,normal:n,uv,rainLight}=g.attributes
  const xyz=p.isInterleavedBufferAttribute||!(p.array instanceof Float32Array)
    ?new Float32Array(p.count*3):p.array
  const weights=[.022,.022,.022]
  if(uv)weights.push(.85,.85)
  if(rainLight)weights.push(.018)
  const attrs=new Float32Array(p.count*weights.length)
  for(let i=0,j=0;i<p.count;i++){
    if(xyz!==p.array){
      xyz[3*i]=p.getX(i);xyz[3*i+1]=p.getY(i);xyz[3*i+2]=p.getZ(i)
    }
    attrs[j++]=n.getX(i);attrs[j++]=n.getY(i);attrs[j++]=n.getZ(i)
    if(uv){attrs[j++]=uv.getX(i);attrs[j++]=uv.getY(i)}
    if(rainLight)attrs[j++]=rainLight.getX(i)
  }

  // UHD appends a shadow-only range to the same index buffer.
  const {start,count}=g.drawRange
  const source=g.index.array.subarray(start,start+count)
  function reduce(indices,ratio,error){
    const target=3*Math.floor(source.length/3*ratio)
    const [next]=MeshoptSimplifier.simplifyWithAttributes(indices,xyz,3,attrs,weights.length,
      weights,null,target,error,['ErrorAbsolute'])
    const lod=new T.BufferGeometry()
    for(const [name,attr] of Object.entries(g.attributes))lod.setAttribute(name,attr)
    lod.setIndex(new T.BufferAttribute(next,1))
    return lod
  }
  const mid=reduce(source,.36,.0025)
  const far=reduce(mid.index.array,.082,.008)
  const distant=reduce(far.index.array,.026,.02)
  g.addEventListener('dispose',()=>{mid.dispose();far.dispose();distant.dispose();levels.delete(g)})
  levels.set(g,{mid,far,distant})
  return levels.get(g)
}

export function bindDetail(car){
  const parts=[]
  car.traverse(mesh=>{
    if(!mesh.isMesh||mesh.name==='GroundShadow')return
    const near=mesh.geometry
    if(mesh.parent.name==='STEER_BASE'){
      parts.push({mesh,near,mid:null,far:null,distant:null})
      return
    }
    if(!near.index||near.index.count<3000||!near.attributes.normal)return
    if(mesh.material.name==='Optics · lenses')lensEmission(near)
    parts.push({mesh,near,...simplify(near)})
  })
  car.detailParts=parts
  car.detailLevel=0
}

export function updateDetail(cars,camera){
  const focal=camera.projectionMatrix.elements[5]
  const invF2=1/(focal*focal)
  const camPos=camera.position
  for(let c=0;c<cars.length;c++){
    const car=cars[c]
    if(!car.visible||!car.detailParts)continue
    const distance=car.position.distanceToSquared(camPos)*invF2
    const cur=car.detailLevel
    const level=distance>(cur===3?30:36)**2?3:distance>(cur>=2?8:10)**2?2:distance>(cur?3.2:4)**2?1:0
    if(cur===level)continue
    car.detailLevel=level
    const parts=car.detailParts
    for(let i=0;i<parts.length;i++){
      const {mesh,near,mid,far,distant}=parts[i]
      if(!far)mesh.visible=level===0
      else mesh.geometry=level===3?distant:level===2?far:level===1?mid:near
    }
    // 同步幽灵车的深度预绘。 Keep the ghost depth pass aligned with its shell.
    if(car.ghost){
      const gparts=car.ghost.parts
      for(let i=0;i<gparts.length;i++){
        const part=gparts[i]
        if(part.depth)part.depth.geometry=part.mesh.geometry
      }
    }
  }
}

// Only the red glass on the rear of the optics assembly emits. Keep the camera,
// mounting screws, mirror indicators and bezels on the same shaded draw.
function lensEmission(g){
  if(g.attributes.rainLight)return
  const {position:p,color:c}=g.attributes
  const glow=new T.Uint8BufferAttribute(new Uint8Array(3*p.count),3,true)
  for(let i=0;i<p.count;i++){
    const z=p.getZ(i),x=p.getX(i),y=p.getY(i)
    if(z>-2.6||c.getX(i)<.025||c.getX(i)<4*Math.max(c.getY(i),c.getZ(i)))continue
    let strength,core
    if(Math.abs(x)<.1){
      // The elliptic lens has 96 angular stations. Leave the central camera dark.
      const a=Math.atan2((y-.311)/.067,x/.038)
      core=T.MathUtils.smoothstep(-z,2.6476,2.6487)*(.5+.5*Math.cos(16*a))**2
      strength=.09+.54*T.MathUtils.smoothstep(-z,2.646,2.6487)+.35*core
    }else{
      // The two tilted strips already have individual domed LEDs.
      core=T.MathUtils.smoothstep(-z,2.6486,2.6500)
      strength=.055+.92*T.MathUtils.smoothstep(-z,2.6485,2.6493)
    }
    glow.setXYZ(i,strength,.004*strength+.055*core,.002*strength+.016*core)
  }
  g.setAttribute('rainLight',glow)
}

export function bindRearLights(car){
  const optics=car.parts.body.getObjectByName('BODY_6')
  if(optics?.geometry.attributes.color&&optics.material.name==='Optics · lenses'){
    lensEmission(optics.geometry)
    const original=optics.material,material=original.clone(),power={value:0}
    material.customProgramCacheKey=()=>original.customProgramCacheKey()+'-rain-light'
    material.onBeforeCompile=(shader,renderer)=>{
      original.onBeforeCompile(shader,renderer)
      shader.uniforms.rainPower=power
      shader.vertexShader='attribute vec3 rainLight; varying vec3 vRainLight;\n'+shader.vertexShader.replace(
        '#include <begin_vertex>','#include <begin_vertex>\nvRainLight=rainLight;')
      shader.fragmentShader='uniform float rainPower; varying vec3 vRainLight;\n'+shader.fragmentShader.replace(
        '#include <emissivemap_fragment>','#include <emissivemap_fragment>\ntotalEmissiveRadiance+=vRainLight*rainPower;')
    }
    optics.material=material
    car.rearLights={visible:false,power,dispose(){optics.material=original;material.dispose()}}
    return
  }
  // Older, externally supplied garage exports have no coloured optics.
  const vertices=[]
  for(const [x,y,w] of [[0,.311,.05],[-.567,.806,.009],[.567,.806,.009]]){
    for(let i=-4;i<=4;i++){
      const low=y+i*.019-.008,high=low+.016,z=-2.652
      vertices.push(x-w,low,z,x-w,high,z,x+w,low,z,x+w,low,z,x-w,high,z,x+w,high,z)
    }
  }
  const geometry=new T.BufferGeometry()
  geometry.setAttribute('position',new T.Float32BufferAttribute(vertices,3))
  const material=new T.MeshBasicMaterial({color:0xff2010,toneMapped:false})
  const lights=new T.Mesh(geometry,material)
  lights.name='RearLights'
  lights.visible=false
  lights.dispose=()=>{lights.removeFromParent();geometry.dispose();material.dispose()}
  car.parts.body.add(lights)
  car.rearLights=lights
}

export function updateRearLights(cars,time,raining,night){
  // 使用比赛秒数，暂停、变速和跳转都保持相同相位。 Use race time so seeks and pauses preserve phase.
  const on=raining?time%4<2:night
  for(const car of cars){
    const lamp=car.rearLights
    lamp.visible=on
    if(lamp.power)lamp.power.value=on?(raining?1.85:.82):0
    else if(on)lamp.material.color.setHex(raining?0xff2010:0xc61209)
  }
}
