import * as T from 'three'

// 保留 UV 岛边界，远景只换索引。 Share vertex buffers and avoid collapsing across UV islands.
const middle=new WeakMap(),distant=new WeakMap()
function simplify(g,reduced,scale){
  if(reduced.has(g))return reduced.get(g)
  const {position:p,uv}=g.attributes,source=g.index.array
  const count=Math.min(source.length,g.drawRange.count)
  const buckets=new Map(),ids=new Uint32Array(p.count)
  for(let i=0;i<p.count;i++){
    let key=Math.round(p.getX(i)*scale)+512*(Math.round(p.getY(i)*scale)+512*Math.round(p.getZ(i)*scale))
    if(uv)key+=134217728*(Math.floor(uv.getX(i)*12)+64*Math.floor(uv.getY(i)*12))
    if(!buckets.has(key))buckets.set(key,i)
    ids[i]=buckets.get(key)
  }
  const indices=[]
  for(let i=0;i<count;i+=3){
    const a=ids[source[i]],b=ids[source[i+1]],c=ids[source[i+2]]
    if(a!==b&&b!==c&&c!==a)indices.push(a,b,c)
  }
  let far=g
  if(indices.length&&indices.length<count*.85){
    far=new T.BufferGeometry()
    for(const [name,attr] of Object.entries(g.attributes))far.setAttribute(name,attr)
    far.setIndex(indices)
    g.addEventListener('dispose',()=>far.dispose())
  }
  reduced.set(g,far)
  return far
}

export function bindDetail(car){
  const parts=[]
  car.traverse(mesh=>{
    if(!mesh.isMesh||mesh.name==='GroundShadow')return
    const near=mesh.geometry
    const hidden=mesh.parent.name==='STEER_BASE'||/^BODY_[689]$|^BODY_10$/.test(mesh.name)
    if(!hidden&&(!near.index||near.index.count<3000))return
    parts.push({mesh,near,mid:hidden?null:simplify(near,middle,52),far:hidden?null:simplify(near,distant,20)})
  })
  car.detailParts=parts
  car.detailLevel=0
}

export function updateDetail(cars,camera){
  const focal=camera.projectionMatrix.elements[5]
  for(const car of cars){
    if(!car.visible||!car.detailParts)continue
    const distance=car.position.distanceToSquared(camera.position)/(focal*focal)
    const level=distance>(car.detailLevel===2?8:10)**2?2:distance>(car.detailLevel?3.2:4)**2?1:0
    if(car.detailLevel===level)continue
    car.detailLevel=level
    for(const {mesh,near,mid,far} of car.detailParts){
      if(!far)mesh.visible=level===0
      else mesh.geometry=level===2?far:level===1?mid:near
    }
    // 同步幽灵车的深度预绘。 Keep the ghost depth pass aligned with its shell.
    if(car.ghost)for(const part of car.ghost.parts)if(part.depth)part.depth.geometry=part.mesh.geometry
  }
}
