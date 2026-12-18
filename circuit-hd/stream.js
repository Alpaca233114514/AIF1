import * as T from 'three'

// 两种回放分别用回合号和秒数。 Look up recorded poses, including sparse frames and pit stops.
export function previewDistances(frames,now,rate,seat,dt){
  if(!frames?.length||!Number.isFinite(now))return []
  return [.45,1.2].map(delay=>{
    const at=now+delay*rate
    let lo=0,hi=frames.length-1
    while(lo<hi){
      const mid=(lo+hi)>>1,row=frames[mid]
      if((dt?row.turn*dt:row[0])<at)lo=mid+1
      else hi=mid
    }
    return dt?frames[lo].cars[seat].s:frames[lo][seat+1]
  })
}

const V=T.Vector3,cell=48
const limits={Tuft:52,Bolt:58,Shale:94,Mesh:260}
const reflectors=new Set(['Canopy','Fir','Frond','Glass','DarkGlass','Stucco','Marble','Cloud',
  'Stone','Sand','Limestone','Turret','Skyline','OchreWall','Roof','Guardrail','Panel','Audience','Concrete'])
const plants=new Set(['Canopy','Fir','Frond'])
const key=(x,z)=>Math.floor(x/cell)*65536+Math.floor(z/cell)
const tau=2*Math.PI
const panoDepth=new Float32Array(128*32)
function boxDistSq(box,p){
  const dx=p.x<box.min.x?box.min.x-p.x:p.x>box.max.x?p.x-box.max.x:0
  const dy=p.y<box.min.y?box.min.y-p.y:p.y>box.max.y?p.y-box.max.y:0
  const dz=p.z<box.min.z?box.min.z-p.z:p.z>box.max.z?p.z-box.max.z:0
  return dx*dx+dy*dy+dz*dz
}

// 轨旁立面简化为方位与仰角覆盖。 Rasterize local silhouettes into a small linear-light panorama.
function panorama(center,tiles){
  const width=128,height=32,rgba=new Uint8Array(width*height*4)
  const depth=panoDepth
  depth.fill(Infinity)
  const x0=Math.floor(center.x/cell),z0=Math.floor(center.z/cell)
  const invTau=width/tau,hHalf=height*.5,invPi=height/Math.PI,cx=center.x,cy=center.y,cz=center.z
  for(let x=x0-2;x<=x0+2;x++){
    const bx=x*65536
    for(let z=z0-2;z<=z0+2;z++){
      const tile=tiles.get(bx+z)
      if(!tile)continue
      const walls=tile.walls
      for(let w=0;w<walls.length;w++){
        const p=walls[w]
        const dx=p.x-cx,dz=p.z-cz,dSq=dx*dx+dz*dz
        if(dSq>8464||dSq<.25)continue
        const d=Math.sqrt(dSq)
        const low=Math.max(0,Math.floor(hHalf+Math.atan2(p.low-cy,d)*invPi))
        const high=Math.min(height,Math.ceil(hHalf+Math.atan2(p.high-cy,d)*invPi))
        if(low>=high)continue
        const u=width*.5+Math.atan2(dz,dx)*invTau,r=Math.atan2(p.r,d)*invTau
        const iStart=Math.floor(u-r),iEnd=Math.ceil(u+r)
        const span=Math.max(1,high-low),invR=1/Math.max(1,r),baseF=1-d/110
        const cr=p.color.r*255,cg=p.color.g*255,cb=p.color.b*255,isLeaf=p.leaf
        for(let i=iStart;i<iEnd;i++){
          let top=high
          if(isLeaf){
            const t=(i+.5-u)*invR
            top=high-span*.45*t*t
          }
          const col=(i+width)%width
          for(let j=low;j<top;j++){
            const k=j*width+col
            if(depth[k]<=d)continue
            depth[k]=d
            const f=baseF*(.74+.26*(j-low)/span)
            const o=4*k
            rgba[o]=cr*f
            rgba[o+1]=cg*f
            rgba[o+2]=cb*f
            rgba[o+3]=255*f
          }
        }
      }
    }
  }
  const texture=new T.DataTexture(rgba,width,height)
  texture.wrapS=T.RepeatWrapping
  texture.magFilter=texture.minFilter=T.LinearFilter
  texture.needsUpdate=true
  const bounce=new T.Vector3()
  let weight=0
  for(let i=width*height/2;i<width*height;i++){
    const w=1-(Math.floor(i/width)-height/2)/(height/2)
    for(let k=0;k<3;k++)bounce.setComponent(k,bounce.getComponent(k)+w*(rgba[i*4+k]*.66-rgba[i*4+3]*.49))
    weight+=w*255
  }
  bounce.divideScalar(weight).addScalar(1)
  return {texture,bounce}
}

export function localLight(){
  const blank=new T.DataTexture(new Uint8Array(4),1,1)
  blank.needsUpdate=true
  const uniforms={fmA:{value:blank},fmB:{value:blank},fmBlend:{value:0},fmBounce:{value:new V(1,1,1)}}
  function bind(a,b,t){
    uniforms.fmA.value=a.texture;uniforms.fmB.value=b.texture;uniforms.fmBlend.value=t
    uniforms.fmBounce.value.copy(a.bounce).lerp(b.bounce,t)
  }
  function clear(){
    uniforms.fmA.value=uniforms.fmB.value=blank
    uniforms.fmBounce.value.setScalar(1)
  }
  function apply(m,paint){
    const patch=m.onBeforeCompile,base=m.customProgramCacheKey()
    m.customProgramCacheKey=()=>base+(paint?'-probe':'-fill')
    m.onBeforeCompile=(shader,renderer)=>{
      patch(shader,renderer)
      Object.assign(shader.uniforms,uniforms)
      shader.fragmentShader=`
        uniform vec3 fmBounce;
        uniform sampler2D fmA,fmB;
        uniform float fmBlend;
      `+shader.fragmentShader.replace('#include <lights_fragment_end>',(paint?`
        vec3 fmRay=reflect(normalize(trackPosition-cameraPosition),inverseTransformDirection(normal,viewMatrix));
        vec2 fmUV=.5+vec2(atan(fmRay.z,fmRay.x)/6.2831853,asin(clamp(fmRay.y,-1.,1.))/3.14159265);
        vec4 fmLocal=mix(texture2D(fmA,fmUV),texture2D(fmB,fmUV),fmBlend);
        float fmNear=1.-smoothstep(12.,46.,distance(cameraPosition,trackPosition));
        radiance+=fmNear*.75*(fmLocal.rgb-fmLocal.a*radiance);
        #ifdef USE_CLEARCOAT
          clearcoatRadiance+=fmNear*.86*(fmLocal.rgb-fmLocal.a*clearcoatRadiance);
        #endif
      `:'')+`
        #include <lights_fragment_end>
        reflectedLight.indirectDiffuse*=fmBounce;
      `)
    }
  }
  return {bind,clear,apply,dispose:()=>blank.dispose()}
}

// 近景树冠按视野加一层小枝，远处沿用原剪影。 Add small boughs only around visible crowns.
function boughs(model,foliage){
  const meshes=[]
  for(const [name,material] of foliage){
    const plane=new T.PlaneGeometry(1,1)
    const uv=plane.attributes.uv
    for(let i=0;i<uv.count;i++)uv.setY(i,1-uv.getY(i))
    const mesh=new T.InstancedMesh(plane,material,512)
    mesh.name='Near'+name
    mesh.instanceMatrix.setUsage(T.DynamicDrawUsage)
    mesh.castShadow=false
    mesh.receiveShadow=true
    mesh.frustumCulled=false
    mesh.count=0
    model.add(mesh)
    meshes.push([mesh,name])
  }
  const mat=new T.Matrix4(),p=new V()
  function update(crownTiles,eye,frustum){
    for(let m=0;m<meshes.length;m++){
      const [mesh,name]=meshes[m]
      let count=0
      const cap=mesh.instanceMatrix.count,isFir=name==='Fir'
      for(let t=0;t<crownTiles.length;t++){
        const tile=crownTiles[t]
        if(boxDistSq(tile.box,eye)>3364||!frustum.intersectsBox(tile.box))continue
        const crowns=tile.crowns
        for(let c=0;c<crowns.length;c++){
          const crown=crowns[c]
          if(crown.name!==name)continue
          p.set(crown.x,(crown.low+crown.high)*.5,crown.z)
          const dSq=p.distanceToSquared(eye)
          if(dSq>=2916)continue
          const fade=1-T.MathUtils.smoothstep(Math.sqrt(dSq),29,54)
          if(fade<=0)continue
          for(let k=0;k<3&&count<cap;k++){
            const a=crown.x+2.4*k,size=crown.r*(isFir?.78:.64)*fade
            const r=crown.r*(isFir?.44:.76)
            mat.makeRotationY(a).scale(p.set(size,size*1.22,1))
            mat.setPosition(crown.x+Math.cos(a)*r,crown.low+(crown.high-crown.low)*(.28+.18*k),crown.z-Math.sin(a)*r)
            mesh.setMatrixAt(count++,mat)
          }
        }
      }
      mesh.visible=count>0
      mesh.count=count
      if(count){
        mesh.instanceMatrix.clearUpdateRanges()
        mesh.instanceMatrix.addUpdateRange(0,count*16)
        mesh.instanceMatrix.needsUpdate=true
      }
    }
  }
  return {update,dispose(){for(const [mesh] of meshes)mesh.dispose()}}
}

// 巴库沿街窗带每层有六个开间。 Keep the original glass behind six detailed street-facing bays.
function streetWindows(model,track,atlas){
  if(track.id!=='baku')return
  const rows=[]
  const up=new V(0,1,0)
  model.traverse(o=>{
    if(o.material?.name!=='Glass')return
    const pos=o.geometry.attributes.position
    for(let i=0;i<pos.count;i+=4){
      if(Math.abs(pos.getY(i+1)-pos.getY(i)-1.8)>.003)continue
      const a=new V().fromBufferAttribute(pos,i),b=new V().fromBufferAttribute(pos,i+3)
      const across=b.clone().sub(a)
      if(Math.abs(across.length()-27)>.01)continue
      across.normalize()
      const out=new V().crossVectors(up,across).normalize()
      const center=a.lerp(b,.5)
      let closest=Infinity,facing=false
      for(let j=0;j<track.samples.length;j+=6){
        const s=track.samples[j],x=s[1]-center.x,z=s[3]-center.z
        const d=x*x+z*z
        if(d>=closest)continue
        closest=d
        facing=x*out.x+z*out.z>0
      }
      if(facing)rows.push({center,across,out,bounds:new T.Sphere(center,14)})
    }
  })
  if(!rows.length)return
  const geometry=new T.BoxGeometry()
  function instances(name,roughness,metalness,capacity){
    const m=new T.MeshStandardMaterial({name,roughness,metalness})
    atlas.receive(m)
    const mesh=new T.InstancedMesh(geometry,m,capacity)
    mesh.count=0
    mesh.name=name
    mesh.receiveShadow=true
    mesh.frustumCulled=false
    mesh.visible=false
    mesh.instanceMatrix.setUsage(T.DynamicDrawUsage)
    model.add(mesh)
    return mesh
  }
  const frames=instances('WindowSurround',.72,.07,3072)
  const panes=instances('WindowPane',.21,.42,384)
  const position=new V(),scale=new V(),matrix=new T.Matrix4(),color=new T.Color()
  const tones=[0x1a2c38,0x203648,0x344b58,0x152737,0x273746]
  let lastVisible=null
  const visible=[]
  function update(eye,frustum){
    visible.length=0
    for(let i=0;i<rows.length;i++){
      const {center,out,bounds}=rows[i]
      if(center.distanceToSquared(eye)>12100||!frustum.intersectsSphere(bounds))continue
      if(position.subVectors(eye,center).dot(out)>0)visible.push(i)
    }
    if(lastVisible&&lastVisible.length===visible.length){
      let same=true
      for(let i=0;i<visible.length;i++)if(visible[i]!==lastVisible[i]){same=false;break}
      if(same)return
    }
    lastVisible=visible.slice()
    frames.count=panes.count=0
    for(let v=0;v<visible.length;v++){
      const i=visible[v]
      const {center,across,out}=rows[i]
      if(panes.count+6>panes.instanceMatrix.count)break
      for(let j=0;j<6;j++){
        const x=4*j-10
        const piece=(mesh,u,y,z,w,h,d,tint)=>{
          position.copy(center).addScaledVector(across,x+u).addScaledVector(up,y).addScaledVector(out,z)
          matrix.makeBasis(across,up,out).scale(scale.set(w,h,-d)).setPosition(position)
          mesh.setMatrixAt(mesh.count,matrix)
          mesh.setColorAt(mesh.count++,color.setHex(tint))
        }
        const seed=(i*47+j*31+i*j*7)%29
        piece(panes,0,.9,.017,2.7,1.8,.022,tones[seed%tones.length])
        for(const u of [-1.32,1.32])piece(frames,u,.9,.102,.11,1.85,.2,0xc6b090)
        piece(frames,0,0,.15,2.97,.14,.38,0xe2cba8)
        piece(frames,0,-.11,.05,2.75,.08,.12,0x796653)
        piece(frames,0,1.82,.09,2.93,.15,.25,0xdcc4a0)
        piece(frames,0,1.29,.065,2.6,.056,.07,0x9f9683)
        piece(frames,0,.65,.062,.058,1.28,.07,0x938779)
        if(seed%3===0)piece(frames,0,1.51,.038,2.53,.46,.014,0x968d7c)
      }
    }
    for(const mesh of [frames,panes]){
      mesh.visible=mesh.count>0
      if(mesh.visible){
        mesh.instanceMatrix.clearUpdateRanges()
        mesh.instanceMatrix.addUpdateRange(0,mesh.count*16)
        mesh.instanceMatrix.needsUpdate=true
        mesh.instanceColor.clearUpdateRanges()
        mesh.instanceColor.addUpdateRange(0,mesh.count*3)
        mesh.instanceColor.needsUpdate=true
      }
    }
  }
  return {update,dispose(){frames.dispose();panes.dispose()}}
}

export function corridor(model,track,light,renderer,atlas){
  const tiles=new Map(),draws=[],batches=[],probes=new Map(),crownTiles=[]
  const foliage=new Map()
  const frustum=new T.Frustum(),matrix=new T.Matrix4(),point=new V()
  const sectors=Math.ceil(track.length/28)
  const sector=s=>((s%track.length+track.length)%track.length)*sectors/track.length
  let lastProbePair=-1
  function center(i){
    const row=track.samples[Math.round((i%sectors)*track.samples.length/sectors)%track.samples.length]
    return new V(row[1],row[2]+1.05,row[3])
  }
  function probe(i,touchLRU=true){
    i%=sectors
    let p=probes.get(i)
    if(p){
      if(touchLRU){probes.delete(i);probes.set(i,p)}
      return p
    }
    p=panorama(center(i),tiles)
    probes.set(i,p)
    if(probes.size>8){
      const first=probes.keys().next().value
      probes.get(first).texture.dispose()
      probes.delete(first)
    }
    return p
  }
  model.traverse(o=>{
    if(!o.isMesh||o.material.name==='Checkpoint')return
    const g=o.geometry,m=o.material,name=m.name
    if(!g.boundingBox)g.computeBoundingBox()
    const box=g.boundingBox
    if(!limits[name])draws.push({o,box})
    if(!limits[name]&&!reflectors.has(name))return
    const pos=g.attributes.position,leaf=plants.has(name),parts=new Map()
    const color=leaf?new T.Color(0x3b5833):m.color.clone().multiplyScalar(name==='Guardrail'?.48:.68)
    for(let i=0;i<pos.count;i+=4){
      const x=(pos.getX(i)+pos.getX(i+2))*.5,z=(pos.getZ(i)+pos.getZ(i+2))*.5
      const id=key(x,z)
      let tile=tiles.get(id)
      if(!tile){
        tile={walls:[],chunks:[],box:new T.Box3()}
        tiles.set(id,tile)
      }
      if(limits[name]){
        let part=parts.get(id)
        if(!part){
          part={tile,starts:[],active:false}
          parts.set(id,part)
          tile.chunks.push(part)
        }
        part.starts.push(i)
        for(let j=i;j<i+4;j++)tile.box.expandByPoint(point.fromBufferAttribute(pos,j))
      }else{
        const low=Math.min(pos.getY(i),pos.getY(i+1),pos.getY(i+2),pos.getY(i+3))
        const high=Math.max(pos.getY(i),pos.getY(i+1),pos.getY(i+2),pos.getY(i+3))
        if(high-low<(name==='Guardrail'?.12:1.2))continue
        const r=Math.hypot(x-pos.getX(i),z-pos.getZ(i))
        if(r>.45){
          const wall={x,z,low,high,r,leaf,color,name}
          tile.walls.push(wall)
          if((name==='Fir'||name==='Canopy')&&i%(name==='Fir'?12:8)===0){
            foliage.set(name,m)
            if(!tile.crowns){tile.crowns=[];crownTiles.push(tile)}
            tile.crowns.push(wall)
            tile.box.expandByPoint(point.set(x-r,low,z-r))
            tile.box.expandByPoint(point.set(x+r,high,z+r))
          }
        }
      }
    }
    if(parts.size){
      // 仅替换细节索引，保留共享顶点及原始 GLB。 Compact visible detail indices without copying vertices.
      o.castShadow=false
      const index=new T.BufferAttribute(new Uint32Array(g.index.count),1).setUsage(T.DynamicDrawUsage)
      g.setIndex(index)
      g.setDrawRange(0,0)
      batches.push({o,g,index,parts:[...parts.values()],limit:limits[name]})
    }
  })
  const branches=boughs(model,foliage)
  const windows=streetWindows(model,track,atlas)
  function prepare(part){
    if(part.indices)return
    const indices=new Uint32Array(part.starts.length*6)
    let j=0
    for(const i of part.starts){
      indices[j++]=i;indices[j++]=i+1;indices[j++]=i+2
      indices[j++]=i;indices[j++]=i+2;indices[j++]=i+3
    }
    part.indices=indices
    part.starts=null
  }
  let pending,queue=[]
  function prefetch(){
    pending=undefined
    const i=queue.shift()
    if(i===undefined)return
    const at=center(i)
    renderer.initTexture(probe(i).texture)
    for(const tile of tiles.values()){
      if(tile.box.distanceToPoint(at)<80)for(const part of tile.chunks)prepare(part)
    }
    if(queue.length)schedule()
  }
  function schedule(){
    if(pending===undefined&&window.requestIdleCallback)pending=window.requestIdleCallback(prefetch,{timeout:180})
  }
  function view(camera,sun,s,ahead){
    camera.updateMatrixWorld()
    frustum.setFromProjectionMatrix(matrix.multiplyMatrices(camera.projectionMatrix,camera.matrixWorldInverse))
    sun.updateMatrixWorld()
    sun.target.updateMatrixWorld()
    sun.shadow.updateMatrices(sun)
    const shadow=sun.shadow.getFrustum(),eye=camera.position
    for(let i=0;i<draws.length;i++){
      const {o,box}=draws[i]
      o.visible=frustum.intersectsBox(box)||(o.castShadow&&shadow.intersectsBox(box))
    }
    branches.update(crownTiles,eye,frustum)
    windows?.update(eye,frustum)
    const zoom=Math.max(1,50/camera.fov)
    for(let bIdx=0;bIdx<batches.length;bIdx++){
      const {o,g,index,parts,limit}=batches[bIdx]
      const baseLimit=limit*zoom,hystLimit=baseLimit+10
      const baseSq=baseLimit*baseLimit,hystSq=hystLimit*hystLimit
      let changed=false
      for(let pIdx=0;pIdx<parts.length;pIdx++){
        const part=parts[pIdx],b=part.tile.box
        const active=boxDistSq(b,eye)<(part.active?hystSq:baseSq)&&frustum.intersectsBox(b)
        if(active!==part.active){changed=true;part.active=active}
      }
      if(!changed){o.visible=g.drawRange.count>0;continue}
      let count=0
      for(let pIdx=0;pIdx<parts.length;pIdx++){
        const part=parts[pIdx]
        if(part.active){
          prepare(part)
          index.array.set(part.indices,count)
          count+=part.indices.length
        }
      }
      g.setDrawRange(0,count)
      o.visible=count>0
      if(count){
        index.clearUpdateRanges()
        index.addUpdateRange(0,count)
        index.needsUpdate=true
      }
    }
    queue.length=0
    if(!Number.isFinite(s)){lastProbePair=-1;light.clear();return}
    const u=sector(s),i=Math.floor(u),jNext=(i+1)%sectors
    const pairKey=i*65536+jNext
    const touch=pairKey!==lastProbePair
    lastProbePair=pairKey
    light.bind(probe(i,touch),probe(jNext,touch),u-i)
    for(let aIdx=0;aIdx<ahead.length;aIdx++){
      const j=Math.floor(sector(ahead[aIdx]))
      for(const slot of [j,(j+1)%sectors]){
        if(!probes.has(slot)&&!queue.includes(slot))queue.push(slot)
      }
    }
    if(queue.length)schedule()
  }
  function dispose(){
    branches.dispose()
    windows?.dispose()
    if(pending!==undefined)window.cancelIdleCallback(pending)
    for(const p of probes.values())p.texture.dispose()
    probes.clear()
  }
  return {view,dispose}
}
