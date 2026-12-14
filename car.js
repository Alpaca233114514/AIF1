import * as T from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'

import { paintAtlas, unwrap } from './paint.js'
import { teams } from './liveries.js'
import { assetURL } from './show-car.js'

export { teams }

export async function createCar(layout){
  const {scene:car}=await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).loadAsync(assetURL('chassis'))
  car.updateMatrixWorld(true)
  const paint=new T.MeshStandardMaterial({metalness:.18,roughness:.32})
  paint.name='AIF1_Wrap'
  const marking=new T.MeshStandardMaterial({color:0xe3e0d6,roughness:.72})
  for(const pos of ['LF','RF','LR','RR']){
    const wheel=car.getObjectByName('WHEEL_'+pos)
    const side=pos[0]==='L'?1:-1
    for(let i=0;i<4;i++){
      const stripe=new T.Mesh(new T.RingGeometry(.277,.289,40,1,.3+i*Math.PI/2,1.28),marking)
      stripe.position.x=side*(pos[1]==='F'?.1675:.2133)
      stripe.rotation.y=side*Math.PI/2
      wheel.add(stripe)
    }
  }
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
    let map=null
    if(team){
      const image=new Image()
      image.src=assetURL(key)
      await image.decode()
      if(request!==revision)return false
      map=paintAtlas(team,image)
    }
    // Retain one live atlas, even after rapid clicks. 快速切换也只保留一张活动贴图。
    paint.map?.dispose()
    paint.map=map
    paint.color.set(map?'#ffffff':'#e8ebee')
    paint.needsUpdate=true
    car.userData.livery=key
    car.userData.credits=team?credits+' '+team.credit:credits
    return true
  }
  return {car,setLivery,paint}
}
