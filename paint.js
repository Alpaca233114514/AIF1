import * as T from 'three'

export function paintAtlas(t, image, scale=1) {
  const canvas = document.createElement('canvas')
  canvas.width=3072*scale
  canvas.height=2048*scale
  const ctx=canvas.getContext('2d')
  ctx.scale(scale,scale)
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
  function text(str,x,y,w,h,color,outline) {
    ctx.save()
    ctx.translate(x,y)
    ctx.font='900 italic 160px Arial, sans-serif'
    ctx.textAlign='center'
    ctx.textBaseline='middle'
    ctx.scale(w/ctx.measureText(str).width,h/116)
    if(outline){
      ctx.strokeStyle=outline
      ctx.lineJoin='round'
      ctx.lineWidth=9
      ctx.strokeText(str,0,6)
    }
    ctx.fillStyle=color
    ctx.fillText(str,0,6)
    ctx.restore()
  }
  fill(t.base)
  if(t.numbered)paintNumbers(t,ctx,stripe,text)
  else paintArtwork(t,image,ctx,fill,stripe,text)
  paintWings(t,ctx,fill,stripe,text)
  const map=new T.CanvasTexture(canvas)
  map.colorSpace=T.SRGBColorSpace
  map.flipY=false
  map.anisotropy=8
  return map
}

function paintNumbers(t,ctx,stripe,text){
  // Mirror the sweep, then reverse the text transform on the right flank.
  for(const side of [1,-1]){
    ctx.save()
    ctx.translate(side===1?0:3072,0)
    ctx.scale(side*.5,1)
    stripe(t.dark,0,380,1480,753,2820,333,3072,333,3072,1260,0,1260)
    stripe(t.flash,0,315,1460,698,2760,320,2960,320,1480,753,0,380)
    stripe(t.line,0,298,1455,677,2480,387,1455,693,0,308)
    stripe(t.flash,0,1030,1430,930,1820,1030,2920,542,3072,542,1840,1110,1430,965,0,1140)
    stripe(t.line,0,1010,1430,912,1815,1008,2850,550,1815,1026,1430,928)
    ctx.scale(side,1)
    text(t.label,side*490,681,Math.min(480,t.label.length*94),95,'#fff')
    text(t.no,side*2120,766,520,270,'#fff',t.dark)
    ctx.restore()
  }
}

function paintArtwork(t,image,ctx,fill,stripe,text){
  // 1 px/mm on the side elevation. 侧面投影每毫米一像素。
  stripe(t.dark,0,380,1500,740,1500,1250,0,1250)
  stripe(t.flash,0,330,1510,740,1420,745,0,372)
  stripe(t.line,0,310,1400,690,0,321)
  stripe(t.line,0,970,1600,845,1560,875,0,1120)
  stripe(t.flash,0,1130,1500,890,1420,912,0,1180)
  if(image && t.blend) {
    // Feather into body paint, keeping the faces clear. 人物中心保留原图，边缘融入车漆。
    ctx.drawImage(image,1420,376,1420,710)
    ctx.save()
    ctx.translate(2130,731)
    ctx.scale(710,355)
    const blend=ctx.createRadialGradient(0,0,0,0,0,1)
    blend.addColorStop(.56,t.base+'00')
    blend.addColorStop(.76,t.base+'38')
    blend.addColorStop(1,t.base)
    fill(blend,-1,-1,2,2)
    ctx.restore()
  }
  else if(image) ctx.drawImage(image,1420,376,1420,710)
  else {
    stripe(t.dark,1420,950,2590,376,2840,376,2840,1086,1420,1086)
    stripe(t.flash,1420,892,2530,376,2590,376,1420,950)
    stripe(t.line,1850,1086,2840,571,2840,622,1920,1086)
    text(t.no,2070,769,460,280,t.ink)
  }
  for(const [x,y,x1,y1,w,h] of [[1419,0,1640,0,222,1200],[2841,0,2630,0,-213,1200],[0,375,0,431,3072,57],[0,1087,0,1000,3072,-89]]) {
    const fade=ctx.createLinearGradient(x,y,x1,y1)
    fade.addColorStop(0,t.base)
    fade.addColorStop(1,t.base+'00')
    fill(fade,x,y,w,h)
  }
  text(t.label,475,679,Math.min(490,t.label.length*94),99,'#fff')
}

function paintWings(t,ctx,fill,stripe,text){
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
}

function islands({index,attributes:{position:p}}){
  // Some unprinted returns share the same paint swatch as unrelated parts.
  // Follow the existing UV islands all the way to the lip, including seams
  // where a triangle has two printed vertices and one swatch vertex.
  const root=Uint32Array.from({length:p.count},(_,i)=>i)
  function find(i){
    while(i!==root[i])i=root[i]=root[root[i]]
    return i
  }
  for(let i=0;i<index.count;i+=3){
    const a=find(index.getX(i))
    root[find(index.getX(i+1))]=a
    root[find(index.getX(i+2))]=a
  }
  return find
}

// The race chassis already separates the nose, wings and side panels.
// Stock numbered atlases pack two side elevations into the artwork strip.
export function alignRaceWrap(mesh,numbered){
  if(mesh.name!=='BODY_1')return
  const {attributes:{position:p,uv}}=mesh.geometry
  const {smoothstep,clamp,lerp}=T.MathUtils
  const find=islands(mesh.geometry)
  const zones=new Map(),sides=new Map()
  for(let i=0;i<p.count;i++){
    const k=find(i),x=p.getX(i),y=p.getY(i),z=p.getZ(i)
    const u=uv.getX(i)*3072,v=uv.getY(i)*2048
    if(Math.abs(x)>.001)sides.set(k,Math.sign(x))
    if(v>260&&v<1260)zones.set(k,!numbered&&u>1419?'art':'side')
    else if(v>1280&&u<1880)zones.set(k,'nose')
    else if(v>1280&&v<1900&&u>2540)zones.set(k,'front')
    else if(z<-.40&&z>-1.60&&Math.abs(x)<.20&&y>.755)zones.set(k,'spine')
    else if(Math.abs(x)<.70&&z>.32&&z<.95&&y<.54)zones.set(k,'side')
  }
  for(let i=0;i<p.count;i++){
    const k=find(i),zone=zones.get(k)
    if(!zone)continue
    const x=p.getX(i),y=p.getY(i),z=p.getZ(i),a=Math.abs(x)
    const sign=sides.get(k)
    if(zone==='art'){
      // The two copies of a centreline vertex belong to opposite side panels.
      if(sign>0&&x===0)uv.setX(i,4260/3072-uv.getX(i))
    }else if(zone==='spine'){
      const roof=Math.max(.748,.632+.37*smoothstep(z,-1.85,-.57))
      const drop=smoothstep(roof-y,.005,.084)
      const offset=lerp(Math.min(118,a*560+118*drop),118,smoothstep(z,-.48,-.37))
      uv.setXY(i,clamp((-z-.18)*1070,290,1780)/3072,(125+sign*offset)/2048)
    }else if(zone==='front'){
      const band=clamp(1510+(.184-y)*1500,1305,2010)
      uv.setXY(i,clamp(2800+sign*(2.226-z)*910,2550,3050)/3072,
        lerp(1285,band,smoothstep(a,.792,.86))/2048)
    }else if(zone==='nose'){
      const width=.136+.043*(1-smoothstep(z,1,1.5))-.023*smoothstep(z,2.2,2.7)
      // Read the number from in front of the car. The stripe rounds off
      // before the cockpit without sampling the opposite edge of the atlas.
      const dz=z-2.08,column=562+195*dz+488*(smoothstep(dz,-.5,.5)-.5)
      const cap=330*(1-smoothstep(z,.78,1.08)+smoothstep(z,2.53,2.74))
      const offset=Math.min(338,Math.hypot(805*a+245*(a/width)**6,cap))
      uv.setXY(i,column/3072,(1650-sign*offset)/2048)
    }else{
      // Keep lettering clear of the intake. The blank row above the artwork
      // lets the belt line finish inside the shoulder instead of at a mesh edge.
      const half=clamp(1200-1000*z+95*smoothstep(z,.32,.58),10,3062)/2
      const column=numbered?(sign>0?half:3072-half):clamp(475+sign*(.844-z)*1050,10,1405)
      const top=smoothstep(y,.53,.66-.085*smoothstep(z,1.08,1.73))
      const span=(numbered?1:smoothstep(z,.35,.56))*(1-smoothstep(z,1.14,1.73))
      const row=lerp(276,lerp(1200,1170-y*1000,smoothstep(y,.16,.26)),(1-top)*span)
      uv.setXY(i,column/3072,row/2048)
    }
  }
  uv.needsUpdate=true
}

// Resolve transforms before projecting the moving wings. unwrap() replaces
// the geometry on this instance so a shared race chassis can be cloned safely.
export function unwrapRaceCar(car,layout) {
  car.updateMatrixWorld(true)
  let paint
  car.traverse(mesh=>{
    if(mesh.isMesh&&mesh.material.name==='AIF1_Wrap'){
      unwrap(mesh,layout)
      paint=mesh.material
    }
  })
  return paint
}

// Custom layouts can reuse seam splitting and the decoded geometry.
export function unwrap(mesh,layout) {
  const {width=3072,height=2048}=layout??{}
  const g=mesh.geometry
  const attr=g.attributes.position, point=new T.Vector3()
  const zoneFor=layout?.zones?.(mesh,islands)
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
    if(zoneFor) zone=zoneFor(g.index.getX(i))
    else if(layout) zone=layout.island(point,mesh)
    else if(z < -2.02) zone=a>.54?'rear':'wing'
    else if(z>1.84 && (a>.16 || y<.235)) zone=a>.842?'front':'wing'
    else if(z>1.12 || (z>.54 && y>.55 && a<.25)) zone='nose'
    else if(z < -1.72 || (z>.29 && a>.47) || (z>-.32 && y>.75) || y>.92) zone='wing'
    else if(z<-.27 && a<.19 && y>.63) zone='spine'
    else if(z<-.25 && a<.223 && y>.45) zone='wing'
    if(!layout && zone==='side' && x<0 && z>.17)zone='label'
    for(let j=0;j<3;j++){
      const id=g.index.getX(i+j), v=abc[j]
      const key=zone+':'+id+':'+Math.sign(x)
      if(!byZone.has(key)){
        let u=2600,w=1980
        const side=x>0?1:-1
        if(layout){
          [u,w]=layout.project(zone,v,side)
        }else if(zone==='side'||zone==='label'){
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
        original.push({id,u:Math.max(5,Math.min(width-5,u))/width,w:Math.max(5,Math.min(height-5,w))/height})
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
