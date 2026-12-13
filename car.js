import * as T from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js'

export const teams = {
  gemini: { label:'GEMINI', no:'04', base:'#191568', dark:'#100e3b', flash:'#fb56e1', line:'#68dcff', ink:'#ffffff' },
  gpt: { label:'GPT', no:'06', base:'#eff4ff', dark:'#003c50', flash:'#25e0c1', line:'#a392fc', ink:'#003448' },
  claude: { label:'CLAUDE', no:'03', base:'#da490e', dark:'#221819', flash:'#ffb540', line:'#fff0dc', ink:'#fff7e3' }
}

function paintAtlas(t, image) {
  const canvas = document.createElement('canvas')
  canvas.width=3072
  canvas.height=2048
  const ctx=canvas.getContext('2d')
  function fill(color,x=0,y=0,w=3072,h=2048) {
    ctx.fillStyle=color
    ctx.fillRect(x,y,w,h)
  }
  function stripe(color, ...coords) {
    ctx.beginPath()
    for(let i=0;i<coords.length;i+=2) ctx.lineTo(coords[i],coords[i+1])
    ctx.fillStyle=color
    ctx.fill()
  }
  function text(str,x,y,w,h,color) {
    ctx.save()
    ctx.translate(x,y)
    ctx.font='900 italic 160px Arial, sans-serif'
    ctx.textAlign='center'
    ctx.textBaseline='middle'
    ctx.scale(w/ctx.measureText(str).width,h/116)
    ctx.fillStyle=color
    ctx.fillText(str,0,6)
    ctx.restore()
  }
  fill(t.base)
  // 1 px/mm on the side elevation. 侧面投影每毫米一像素。
  stripe(t.dark,0,380,1500,740,1500,1250,0,1250)
  stripe(t.flash,0,330,1510,740,1420,745,0,372)
  stripe(t.line,0,310,1400,690,0,321)
  stripe(t.line,0,970,1600,845,1560,875,0,1120)
  stripe(t.flash,0,1130,1500,890,1420,912,0,1180)
  ctx.drawImage(image,1420,376,1420,710)
  for(const [x,y,x1,y1,w,h] of [[1419,0,1640,0,222,1200],[2841,0,2630,0,-213,1200],[0,375,0,431,3072,57],[0,1087,0,1000,3072,-89]]) {
    const fade=ctx.createLinearGradient(x,y,x1,y1)
    fade.addColorStop(0,t.base)
    fade.addColorStop(1,t.base+'00')
    fill(fade,x,y,w,h)
  }
  text(t.label,475,679,t.label==='GPT'?294:466,99,'#fff')
  // Nose and endplate islands. 鼻锥和翼端板独立展开。
  fill(t.dark,0,1260,3072,788)
  fill(t.base,0,1280,1880,760)
  for(const sign of [-1,1]) {
    const mid=1650
    stripe(t.dark,0,mid+sign*99,1860,mid+sign*40,1860,mid+sign*210,0,mid+sign*310)
    stripe(t.flash,0,mid+sign*83,1860,mid+sign*25,1860,mid+sign*35,0,mid+sign*95)
    stripe(t.line,0,mid+sign*118,1860,mid+sign*47,1860,mid+sign*54,0,mid+sign*148)
  }
  ctx.save()
  ctx.translate(562,1650)
  ctx.rotate(-Math.PI/2)
  text(t.no,0,0,153,168,t.ink)
  ctx.restore()
  stripe(t.line,1920,1870,2500,1600,2500,1635,1920,1990)
  stripe(t.flash,1920,1840,2500,1590,1920,1853)
  text(t.no,2210,1447,270,142,'#fff')
  fill(t.base,2540,1270,530,770)
  stripe(t.dark,2540,1300,3060,1300,3060,1600,2540,1850)
  stripe(t.flash,2540,1870,3060,1615,3060,1650,2540,1910)
  fill(t.base,0,0,1870,260)
  stripe(t.line,0,11,1790,100,0,40)
  stripe(t.flash,0,230,1790,148,0,248)
  fill(t.dark,0,80,1830,92)
  const map=new T.CanvasTexture(canvas)
  map.colorSpace=T.SRGBColorSpace
  map.flipY=false
  map.anisotropy=8
  return map
}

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
  next.setAttribute('uv',new T.Float32BufferAttribute(original.flatMap(p=>[p.u,p.w]),2))
  next.setIndex(index)
  mesh.geometry=next
}

export async function createCar(){
  const {scene:car}=await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).loadAsync('./assets/chassis.glb')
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
      unwrap(o)
      o.material=paint
    }
    else if(o.material.name==='EXT_TYRE'){
      o.material.color.set('#25262b')
      o.material.roughness=.77
    }
    else if(o.material.name==='EXT_carbon')o.material.color.set('#252732')
  })
  car.name='AIF1'
  car.userData.credits='F1 2026 concept (polygon model) by Qvist Designs https://qvistdesigns.framer.website/ and AM26 steering wheel by DeX https://skfb.ly/pKNCK via https://github.com/librecorsa/librecorsa/blob/main/CREDITS.md, https://creativecommons.org/licenses/by/4.0/. AIF1 added UVs, wheel markings and wrap. Character design: ZipZipPipe https://space.bilibili.com/4168597, rights reserved.'
  const maps=new Map()
  let requested
  async function setLivery(key){
    requested=key
    if(!maps.has(key)){
      const img=new Image()
      img.src='./assets/'+key+'.png'
      maps.set(key,img.decode().then(()=>paintAtlas(teams[key],img)))
    }
    const map=await maps.get(key)
    if(requested!==key)return false
    paint.map=map
    paint.needsUpdate=true
    car.userData.livery=key
    return true
  }
  return {car,setLivery}
}
