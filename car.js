import * as T from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'

import { paintAtlas } from './paint.js'
import { teams } from './liveries.js'
import { assetURL } from './show-car.js'

export { teams }

function unwrap(mesh) {
  const g=mesh.geometry
  const attr=g.attributes.position, point=new T.Vector3()
  const byZone=new Map()
  const abc=[new T.Vector3(),new T.Vector3(),new T.Vector3()]
  const index=[]
  // Duplicate only vertices straddling a UV seam. 仅复制跨越贴图接缝的顶点。
  const original=[]
  for(let i=0;i<g.index.count;i+=3){
    for(let j=0;j<3;j++) abc[j].fromBufferAttribute(attr,g.index.getX(i+j)).applyMatrix4(mesh.matrixWorld)
    point.copy(abc[0]).add(abc[1]).add(abc[2]).multiplyScalar(1/3)
    const {x,y,z}=point, a=Math.abs(x)
    let zone='side'
    if(z < -2.02) zone=a>.54?'rear':'wing'
    else if(z>1.84 && (a>.16 || y<.235)) zone=a>.842?'front':'wing'
    else if(z>1.12 || (z>.54 && y>.55 && a<.25)) zone='nose'
    else if(z < -1.72 || (z>.29 && a>.47) || (z>-.32 && y>.75) || y>.92) zone='wing'
    else if(z<-.27 && a<.19 && y>.63) zone='spine'
    else if(z<-.25 && a<.223 && y>.45) zone='wing'
    if(zone==='side' && x<0 && z>.17)zone='label'
    for(let j=0;j<3;j++){
      const id=g.index.getX(i+j), v=abc[j]
      const key=zone+':'+id+':'+Math.sign(x)
      if(!byZone.has(key)){
        let u=2600,w=1980
        const side=x>0?1:-1
        if(zone==='side'||zone==='label'){
          u=zone==='label'?v.z*1000-250:1200-v.z*1000
          w=1170-v.y*1000
        }else if(zone==='spine'){
          u=Math.max(10,Math.min(1800,(-v.z-.18)*1070))
          w=Math.max(6,Math.min(245,125+v.x*470))
        }else if(zone==='nose'){
          u=(2.79-v.z)*810
          w=1650+v.x*820
        }else if(zone==='rear'){
          u=Math.max(1930,Math.min(2480,2210+side*(-v.z-2.357)*850))
          w=Math.max(1280,Math.min(2020,1447+(.765-v.y)*900))
        }else if(zone==='front'){
          u=Math.max(2550,Math.min(3050,2800+side*(-v.z+2.226)*910))
          w=Math.max(1305,Math.min(2010,1510+(.184-v.y)*1500))
        }else if(mesh.material.name.endsWith('SECONDARY')){u=2508;w=2010}
        byZone.set(key,original.length)
        original.push({id,u:Math.max(5,Math.min(3067,u))/3072,w:Math.max(5,Math.min(2043,w))/2048})
      }
      index.push(byZone.get(key))
    }
  }
  const next=new T.BufferGeometry()
  for(const name of ['position','normal']){
    const a=g.attributes[name], dst=new T.Float32BufferAttribute(new Float32Array(original.length*3),3)
    // Decode interleaved, normalized normals. 解码交错存储的归一化法线。
    original.forEach(({id},i)=>dst.setXYZ(i,a.getX(id),a.getY(id),a.getZ(id)))
    next.setAttribute(name,dst)
  }
  next.normalizeNormals()
  next.setAttribute('uv',new T.Float32BufferAttribute(original.flatMap(p=>[p.u,p.w]),2))
  next.setIndex(index)
  mesh.geometry=next
}

export async function createCar(){
  const {scene:car}=await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).loadAsync(assetURL('chassis'))
  car.updateMatrixWorld(true)
  const paint=new T.MeshStandardMaterial({metalness:.18,roughness:.32})
  paint.name='AIF1_Wrap'
  const marking=new T.MeshStandardMaterial({color:0xe3e0d6,roughness:.72})
  const band=mergeGeometries(Array.from({length:4},(_,i)=>
    new T.RingGeometry(.277,.289,40,1,.3+i*Math.PI/2,1.28)))
  for(const pos of ['LF','RF','LR','RR']){
    const wheel=car.getObjectByName('WHEEL_'+pos)
    const side=pos[0]==='L'?1:-1
    const stripe=new T.Mesh(band,marking)
    stripe.position.x=side*(pos[1]==='F'?.1675:.2133)
    stripe.rotation.y=side*Math.PI/2
    wheel.add(stripe)
  }
  const panels=[]
  car.traverse(o=>{
    if(!o.isMesh)return
    o.castShadow=o.receiveShadow=true
    const normal=o.geometry.attributes.normal
    if(normal?.normalized && !o.material.name.startsWith('EXT_PAINT')){
      const floats=new T.Float32BufferAttribute(new Float32Array(normal.count*3),3)
      const n=new T.Vector3()
      for(let i=0;i<normal.count;i++){
        n.fromBufferAttribute(normal,i).normalize()
        floats.setXYZ(i,n.x,n.y,n.z)
      }
      o.geometry.setAttribute('normal',floats)
    }
    if(o.material.name.startsWith('EXT_PAINT')){
      unwrap(o)
      panels.push(sidePanels(o))
      o.material=paint
    }
    else if(o.material.name==='EXT_TYRE'){
      o.material.color.set('#25262b')
      o.material.roughness=.77
    }
    else if(o.material.name==='EXT_carbon')o.material.color.set('#252732')
  })
  car.name='AIF1'
  const credits='F1 2026 concept (polygon model) by Qvist Designs https://qvistdesigns.framer.website/ and AM26 steering wheel by DeX https://skfb.ly/pKNCK via https://github.com/librecorsa/librecorsa/blob/main/CREDITS.md, https://creativecommons.org/licenses/by/4.0/. AIF1 added UVs and wheel markings.'
  car.userData.credits=credits
  paint.color.set('#e8ebee')
  let revision=0
  async function setLivery(key){
    const team=teams[key]
    if(key!==null&&!Object.hasOwn(teams,key))throw new Error('Unknown livery: '+key)
    const request=++revision
    let map=null,numbered=false
    if(team){
      const response=await fetch(assetURL(key))
      if(!response.ok)throw new Error('Cannot load livery: '+key)
      const blob=await response.blob()
      if(request!==revision)return false
      numbered=blob.type.startsWith('image/svg+xml')
      const image=numbered?null:await createImageBitmap(blob)
      try{
        if(request!==revision)return false
        map=paintAtlas({...team,numbered},image)
      }finally{image?.close()}
    }
    for(const update of panels)update(numbered)
    // Retain one live atlas, even after rapid clicks. 快速切换也只保留一张活动贴图。
    paint.map?.dispose()
    paint.map=map
    paint.color.set(map?'#ffffff':'#e8ebee')
    paint.needsUpdate=true
    car.userData.livery=key
    car.userData.credits=numbered?credits+' AIF1 team colours and numbers.':team?credits+' '+team.credit:credits
    return true
  }
  return {car,setLivery,paint}
}

// The side elevation occupies the strip between the spine and the nose islands.
// Use opposite U directions for numbered liveries, retaining the original UVs for PNGs.
function sidePanels(mesh){
  const {attributes:{position,uv},index}=mesh.geometry
  const art=uv.array,race=art.slice()
  const points=[new T.Vector3(),new T.Vector3(),new T.Vector3()]
  for(let i=0;i<index.count;i+=3){
    const y=uv.getY(index.getX(i))*2048
    if(y<260||y>=1260)continue
    // Match unwrap's face classification even for vertices on the centreline.
    points.forEach((p,j)=>p.fromBufferAttribute(position,index.getX(i+j)).applyMatrix4(mesh.matrixWorld))
    const right=points[0].x+points[1].x+points[2].x<=0
    points.forEach((p,j)=>{
      const u=T.MathUtils.clamp(1200-p.z*1000,10,3062)/(2*3072)
      race[2*index.getX(i+j)]=right?1-u:u
    })
  }
  return numbered=>{
    const target=numbered?race:art
    if(uv.array===target)return
    uv.array=target
    uv.needsUpdate=true
  }
}
