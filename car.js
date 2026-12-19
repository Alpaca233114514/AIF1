import * as T from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'
import { mergeGeometries } from 'three/addons/utils/BufferGeometryUtils.js'

import { paintAtlas, unwrap, unwrapRaceCar } from './paint.js'
import { teams } from './liveries.js'
import { assetURL } from './show-car.js'

export { teams }

export async function createCar(layout){
  const {scene:car}=await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).loadAsync(assetURL(layout?.chassis??'chassis'))
  car.updateMatrixWorld(true)
  if(layout?.chassis==='chassis-low'){
    // Race wheels have their own sidewalls and stripes. Retain the original
    // optics, moving parts, materials and attribution in the exported GLB.
    const paint=unwrapRaceCar(car,layout)
    // The blank chassis uses vertex tints. The printed panels get their
    // full colour from the new atlas and no longer carry COLOR_0.
    paint.vertexColors=false
    paint.clearcoat=.22
    car.name='AIF1'
    car.userData.chassis=layout.chassis
    car.userData.credits=car.getObjectByName('LC26').userData.credits
    car.traverse(o=>{if(o.isMesh)o.castShadow=o.receiveShadow=true})
    return {car,paint}
  }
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
      unwrap(o,layout)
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
  const credits='F1 2026 concept (polygon model) by Qvist Designs https://qvistdesigns.framer.website/ and AM26 steering wheel by DeX https://skfb.ly/pKNCK via https://github.com/librecorsa/librecorsa/blob/main/CREDITS.md, https://creativecommons.org/licenses/by/4.0/. Formula Meow added UVs and wheel markings.'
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
    car.userData.numbered=numbered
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
