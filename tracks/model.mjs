import {guardrail,railColors,pitEdge,pitPassage} from './guardrails.mjs'
import {Vector3 as V, Color} from 'three'

const colors={
  ...railColors,
  Asphalt:0x434955, White:0xf9f6e9, Red:0xed394b, Rubber:0x383e48, Verge:0x627a57,
  Gravel:0xcba982, Concrete:0xadb6bf, Steel:0x4c5c73, Glass:0x20425d, Roof:0xe9e9e5,
  Fence:0x788994, Grid:0xffc85d, Black:0x141e2a, Tree:0x317563, Pine:0x254f49, Bark:0x785448,
  Stone:0xe4c7a2, Coral:0xdb8c70, Aqua:0x17bfc0, Pink:0xfc4a97, Lane:0x2f997f,
  S1:0xff644a,S2:0x46bcff,S3:0xffcc48, Lamp:0xfff6c7, Checkpoint:0xc2ff33,
  Ground:0x637751, Dry:0x9b935d, Urban:0x8996a1, Water:0x197b92, Field:0x458e69
}
const up=new V(0,1,0)
const vec=(p,...moves)=>{
  const v=p.clone()
  for(const [axis,d] of moves)v.addScaledVector(axis,d)
  return v
}
function writer(buildScene){
  const batches=new Map()
  function quad(key,a,b,c,d){
    if(!batches.has(key))batches.set(key,{xyz:[],normals:[],indices:[],min:new V(Infinity,Infinity,Infinity),max:new V(-Infinity,-Infinity,-Infinity)})
    const m=batches.get(key),k=m.xyz.length/3
    const normal=b.clone().sub(a).cross(d.clone().sub(a)).normalize()
    for(const p of [a,b,c,d]){
      m.min.min(p);m.max.max(p)
      m.xyz.push(p.x,p.y,p.z)
      m.normals.push(...normal.toArray())
    }
    m.indices.push(k,k+1,k+2,k,k+2,k+3)
  }
  function finish(track){
    // 内嵌观赛器直接构建网格，省去 GLB 编解码。 Embedded playback consumes the same mesh batches directly.
    if(buildScene)return buildScene(batches,colors)
    const doc={asset:{version:'2.0',generator:'AIF1',copyright:track.attribution??'Layout derived from Tomislav Bacinger (MIT), see source/LICENSE.md'},
      scene:0,scenes:[{nodes:[]}],nodes:[],meshes:[],materials:[],buffers:[],bufferViews:[],accessors:[],
      extras:{id:track.id,length:track.length,sectors:track.sectors,checkpoints:track.checkpoints,axes:track.axes,estimates:track.estimates}}
    const bin=[]
    let offset=0
    function store(data,index,extra={}){
      const buf=Buffer.from(new (index?Uint32Array:Float32Array)(data).buffer)
      const i=bin.length
      doc.bufferViews.push({buffer:0,byteOffset:offset,byteLength:buf.length,target:index?34963:34962})
      doc.accessors.push({bufferView:i,componentType:index?5125:5126,count:data.length/(index?1:3),type:index?'SCALAR':'VEC3',...extra})
      bin.push(buf);offset+=buf.length
      return i
    }
    for(const [name,b] of batches){
      const i=doc.nodes.length
      const baseColorFactor=[...new Color(colors[name]).toArray(),1]
      const mat={name,doubleSided:true,pbrMetallicRoughness:{baseColorFactor,metallicFactor:0,roughnessFactor:.88}}
      if(name==='Guardrail')Object.assign(mat.pbrMetallicRoughness,{metallicFactor:.42,roughnessFactor:.39})
      if(name==='Lamp')mat.emissiveFactor=[1,.94,.72]
      doc.materials.push(mat)
      const POSITION=store(b.xyz,false,{min:b.min.toArray().map(Math.fround),max:b.max.toArray().map(Math.fround)})
      const NORMAL=store(b.normals,false)
      doc.meshes.push({name,primitives:[{attributes:{POSITION,NORMAL},indices:store(b.indices,true),material:i}]})
      doc.nodes.push({name,mesh:i});doc.scenes[0].nodes.push(i)
    }
    doc.buffers=[{byteLength:offset}]
    const json=Buffer.from(JSON.stringify(doc))
    const chunk=Buffer.concat([json,Buffer.alloc((4-json.length%4)%4,32)])
    return Buffer.concat([Buffer.from(new Uint32Array([0x46546c67,2,28+chunk.length+offset,chunk.length,0x4e4f534a]).buffer),
      chunk,Buffer.from(new Uint32Array([offset,0x004e4942]).buffer),...bin])
  }
  return {quad,finish}
}
export function makeModel(track,pit=null,rails=true,buildScene=null){
  const {quad,finish}=writer(buildScene)
  const {id,samples,length,sectors,grid}=track,n=samples.length
  const sakhir=id==='bahrain',ring=id==='nordschleife'
  const mon=id==='monaco',mia=id==='miami',sha=id==='shanghai'
  const theme=sakhir?'Red':ring?'White':id==='abudhabi'?'Aqua':mon?'Red':mia?'Aqua':sha?'Red':'Grid'
  const frames=samples.map(([s,x,y,z,tx,ty,tz,w,k])=>{
    const p=new V(x,y,z),l=new V(tz,0,-tx).normalize(),t=new V(tx,ty,tz).normalize()
    const pos=(u,h=0,v=0)=>vec(p,[l,u],[up,h],[t,v])
    return {p,l,t,pos,w,k,s}
  })
  function frame(s){
    const i=Math.round(s*n/length),f=frames[(i%n+n)%n]
    return {...f,pos:(u,h=0,v=0)=>f.pos(u,h,v+s-i*length/n)}
  }
  // 局部坐标依次为左、高、前。 Local coordinates are left, up, forward.
  function box(color,f,x,y,z,w,h,d){
    const a=f.pos(x-w/2,y,z-d/2),b=f.pos(x+w/2,y,z-d/2),c=f.pos(x+w/2,y,z+d/2),e=f.pos(x-w/2,y,z+d/2)
    const [A,B,C,E]=[a,b,c,e].map(v=>vec(v,[up,h]))
    quad(color,A,E,C,B);quad(color,a,b,c,e)
    quad(color,a,A,B,b);quad(color,b,B,C,c);quad(color,c,C,E,e);quad(color,e,E,A,a)
  }
  const limit=mon?1.35:mia?3.2:sha?5.5:7.5
  const tunnel=track.pitUnderpass
  const ground=Math.min(...samples.map(r=>r[2]))-1-(tunnel?.drop??0)
  const world={pos:(x,y,z)=>new V(x,y,z)}
  const land=tunnel?'Urban':mon?'Urban':sakhir?'Gravel':id==='barcelona'?'Dry':'Ground'
  const bounds=['x','z'].map(k=>[Math.min(...frames.map(f=>f.p[k]))-90,Math.max(...frames.map(f=>f.p[k]))+90])
  const [[x0,x1],[z0,z1]]=bounds
  // 路边地面随坡度过渡，近邻赛段取较低值。 Use the lower envelope near adjacent sections.
  const cell=ring?28:18
  const terrain=(x,z)=>{
    if(tunnel)return new V(x,ground,z)
    if(mon||mia)return new V(x,ground,z)
    // 北环远山融合邻近山脊，避免相邻谷地切出竖墙。 Blend the distant slopes between valleys.
    let nearest=Infinity,ceiling=Infinity,h=ground,ringWeight=0,ringHeight=0
    for(let i=0;i<n;i+=ring?8:4){
      const p=frames[i].p,d2=(p.x-x)**2+(p.z-z)**2
      if(ring){
        const q=1/(d2+196)
        ringHeight+=p.y*q*q
        ringWeight+=q*q
      }
      if(d2<nearest){nearest=d2;h=p.y}
      if(d2<(ring?52:44)**2)ceiling=Math.min(ceiling,p.y-1)
    }
    if(ring)h=ringHeight/ringWeight
    return new V(x,Math.min(ceiling,h-1.5+Math.min(11,Math.sqrt(nearest)*.09)*Math.sin(x*.025)*Math.sin(z*.03)),z)
  }
  if(mon||mia)quad(land,new V(x0,ground,z0),new V(x0,ground,z1),new V(x1,ground,z1),new V(x1,ground,z0))
  else{
    const cols=[]
    for(let x=x0;x<x1+cell;x+=cell){
      const row=[]
      for(let z=z0;z<z1+cell;z+=cell)row.push(terrain(x,z))
      if(cols.length){
        const last=cols.at(-1)
        for(let j=1;j<row.length;j++)quad(land,last[j-1],last[j],row[j],row[j-1])
      }
      cols.push(row)
    }
  }
  for(const [i,a] of frames.entries()){
    const b=frames[(i+1)%n]
    const band=(color,x,y,h=0,r=h)=>quad(color,a.pos(x,h),b.pos(x,h),b.pos(y,r),a.pos(y,r))
    const w=a.w
    // 桥跨下方不封到地面，给下层赛道留净空。 Keep the lower road clear beneath the bridge.
    const bridge=id==='suzuka'&&Math.abs(a.s-4925)<38
    if(bridge){
      band('Concrete',-w-limit-.24,w+limit+.24,-.9)
      for(const x of [-12,-6,0,6,12])band('Steel',x-.3,x+.3,-1.2)
    }
    quad('Asphalt',a.pos(-w),b.pos(-b.w),b.pos(b.w),a.pos(w))
    for(const sign of [-1,1]){
      const along=a.s>length/2?a.s-length:a.s
      const crossing=pit&&tunnel&&along>=tunnel.down&&along<tunnel.up
      const lane=pit&&sign===(tunnel&&along>=tunnel.open?-pit.side:pit.side)&&along>=pit.entry-4&&along<=pit.exit+4
      // 收窄上海 T14 内侧缓冲区，防止防撞墙折返。 Keep the T14 inner wall inside the bend radius.
      const inset=f=>sha&&sign<0?4*Math.max(0,Math.min(1,(75-Math.abs(f.s-4801))/45)):0
      const wall=(f,u)=>u-(u>=limit?inset(f):0)
      const edge=(color,u,v,h=0,r=h)=>quad(color,a.pos(sign*(w+wall(a,u)),h),b.pos(sign*(b.w+wall(b,u)),h),b.pos(sign*(b.w+wall(b,v)),r),a.pos(sign*(w+wall(a,v)),r))
      edge('White',-.21,-.02,.018)
      if(crossing){
        const roof=along>=tunnel.portal&&along<tunnel.open
        if(roof?sign===1:lane)pitPassage(quad,box,a,b,i,sign,tunnel,'Asphalt','Lamp')
        if(!roof&&lane)continue
      }
      if(lane&&!crossing){
        const x=mon?10:13
        pitEdge(quad,box,a,b,sign,i,length,pit,limit,x,theme,'Asphalt')
        if(along>pit.entry+(pit.geometry?72:48)&&along<pit.exit-(pit.geometry?.bend??45)){
          if(rails)guardrail(quad,box,a,b,sign,x-2.4,x-2.4,i,true)
          band('Grid',sign*(x-2.3),sign*(x-2.1),.025)
          band('Concrete',sign*(x-2.4),sign*(x-2.4),0,.64)
          band('White',sign*(x-2.4),sign*(x-2.15),.64)
        }
        continue
      }
      const curve=Math.abs(a.k)>.0025
      const inner=a.k*sign>0
      const verge=sakhir?(curve&&!inner?'Gravel':'Concrete'):tunnel?'Aqua':mon?'Concrete':mia?'Aqua':curve&&!inner?'Gravel':'Verge'
      edge(verge,0,limit,-.012)
      if(curve||Math.abs(frames[(i+8)%n].k)>.005||Math.abs(frames[(i+n-8)%n].k)>.005){
        edge(i%2?'White':mia?'Pink':'Red',0,mon?.52:.94,.025,.062)
      }else if(!mon)edge('Lane',.04,1.3,.004)
      const layer=mon?1.0:1.18
      edge(i%12<4?theme:'Concrete',limit,limit,0,layer)
      if(rails)guardrail(quad,box,a,b,sign,w+wall(a,limit),b.w+wall(b,limit),i)
      edge('White',limit,limit+.24,layer)
      edge('Steel',limit+.24,limit+.24,layer,-.38)
      // 下穿段仅封桥面边缘，竖向封板不能伸入隧道。 End the deck fascia above the tunnel.
      if(bridge||crossing&&along>=tunnel.portal&&along<tunnel.open)edge('Concrete',limit+.24,limit+.24,-.38,-.9)
      else quad(land,a.pos(sign*(w+wall(a,limit+.24)),-.38),b.pos(sign*(b.w+wall(b,limit+.24)),-.38),
        b.pos(sign*(b.w+wall(b,limit+.24)),ground-b.p.y),a.pos(sign*(w+wall(a,limit+.24)),ground-a.p.y))
      if(rails)for(const h of [1.56,1.98,2.40])edge('Fence',limit,limit,h,h+.033)
      edge('Fence',limit,limit,2.79,2.86)
      if(i%3===0)box('Fence',a,sign*(w+wall(a,limit)),layer,0,.095,1.68,.095)
      band('Rubber',sign*.78,sign*1.16,.009)
    }
    if(mon&&a.s>=1430&&a.s<1890){
      band('Steel',-7,7,5.7)
      band('Concrete',-7,7,6)
      band('Concrete',6.85,6.85,0,6)
      if(i%5===0)box('Concrete',a,-6.7,0,0,.68,6,1.1)
      for(const v of [-3.5,3.5])band('Lamp',v,v+.24,5.65)
    }
  }
  function paint(f,x,z,w,d,color='White'){
    quad(color,f.pos(x-w/2,.035,z-d/2),f.pos(x-w/2,.035,z+d/2),f.pos(x+w/2,.035,z+d/2),f.pos(x+w/2,.035,z-d/2))
  }
  if(pit){
    const x=pit.side*(mon?10:13)
    for(const [i,s] of pit.boxes.entries()){
      const f=frame(s)
      for(const side of [-1,1])paint(f,x+side*1.4,0,.14,6)
      paint(f,x,3,2.9,.24,'Grid')
      box(['S1','S2','S3'][i%3],f,x+pit.side*3,1.1,0,.3,.55,7)
    }
    paint(frame(0),x,0,4.7,.38)
  }
  for(const {s,phase,halfWidth} of track.checkpoints){
    const f=frame(s),h=phase==='apex'?3.5:2.45
    for(const sign of [-1,1]){
      const x=sign*(halfWidth+.24+(rails?(mon?.52:.94):0))
      box('Black',f,x,0,0,.46,h,.18)
      box('Checkpoint',f,x,.44,0,.38,h-.49,.21)
      const u=x-sign*.16,v=x+sign*.16
      for(let j=0;j<2;j++){
        const y=h-.43-j*.48
        for(const side of [-1,1]){
          const a=y+.24*side
          quad('Black',f.pos(u,y,-.12),f.pos(v,a,-.12),f.pos(v,a-.16,-.12),f.pos(u,y-.16,-.12))
        }
      }
      paint(f,sign*(halfWidth-.62),0,1.18,.22,'Checkpoint')
    }
  }
  for(const {s,left} of grid){
    const f=frame(s)
    paint(f,left,2.82,2.7,.16)
    for(const sign of [-1,1])paint(f,left+sign*1.27,1.9,.15,1.8)
    paint(f,left,1.45,.95,.1,'Grid')
  }
  for(const [i,s] of [0,sectors[0],sectors[0]+sectors[1]].entries()){
    const f=frame(s),width=f.w+limit-.22
    if(!i){
      for(let j=0;j<32;j++)for(let k=0;k<3;k++)paint(f,(j-15.5)*f.w/16,(k-1)*.42,f.w/16,.42,(j+k)%2?'White':'Black')
    }else paint(f,0,0,2*f.w,.18)
    for(const sign of [-1,1])box('Steel',f,(!i&&pit&&sign===pit.side?(mon?7.6:10.6):width)*sign,0,0,.38,6.3,.55)
    box('Black',f,0,5.25,0,width*2+.6,1.6,1.1)
    box('S'+(i+1),f,0,5.28,0,width*2+.7,.22,1.18)
    for(let j=-2;j<=2;j++){
      box('White',f,j*.85,5.82,-.57,.48,.53,.09)
      if(i===0)box('Red',f,j*.85,5.87,-.63,.34,.4,.08)
    }
  }
  function stand(f,sign){
    const base=ground-f.p.y-2
    box('Concrete',f,sign*(f.w+limit+12),base,0,17,-base,29)
    for(let j=0;j<10;j++){
      box(j%4===0?'White':theme,f,sign*(f.w+limit+5+j*1.5),-.6,0,1.5,2+j*.83,28)
      if(j%2===0)box('Steel',f,sign*(f.w+limit+20),0,j*3-12,.32,13,.32)
    }
    box('Roof',f,sign*(f.w+limit+12),12.8,0,18,.55,29)
    box('Steel',f,sign*(f.w+limit+3),12.8,0,.2,.73,29)
  }
  function clear(f,x,r){
    const c=f.pos(x)
    return frames.every(b=>Math.abs(c.x-b.p.x)>r+17||Math.hypot(c.x-b.p.x,c.z-b.p.z)>b.w+limit+r)
  }
  if(sakhir){
    // 萨基尔分层环形塔与直道灯阵。 Sakhir ring balconies and floodlight banks.
    const f=frame(-81)
    const point=(angle,r,h)=>f.pos(-63+r*Math.cos(angle),h,r*Math.sin(angle))
    for(let j=0;j<8;j++){
      const r=10+j*.88,h=5*j
      for(let k=0;k<32;k++){
        const a=k*Math.PI/16,b=(k+1)*Math.PI/16
        quad(k%4?'Glass':'White',point(a,r,h-1),point(b,r,h-1),point(b,r,h+4),point(a,r,h+4))
        quad('Roof',point(a,r+2,h+4),point(b,r+2,h+4),point(b,0,h+4),point(a,0,h+4))
        quad(j===7?'Red':'White',point(a,r+2,h+3),point(b,r+2,h+3),point(b,r+2,h+4),point(a,r+2,h+4))
      }
    }
    box('Steel',f,-63,39,0,.35,13,.35)
    for(let s=-423;s<510;s+=62){
      const at=frame(s)
      box('Steel',at,17,0,0,.34,23,.34)
      box('Steel',at,15,22.1,0,4.3,1,.4)
      for(let j=0;j<4;j++)box('Lamp',at,13.35+j,22.2,-.25,.85,.72,.12)
    }
  }
  for(let i=ring?-1:mon?-3:-6;i<=(ring?3:mon?2:5);i++){
    const f=frame(i*31)
    if(clear(f,f.w+limit+13,4)&&(!mia||i>=-4))stand(f,1)
    const x=pit?(mon?-24:-27):-f.w-limit-14
    if(clear(f,x,3)){
      const base=ground-f.p.y-2
      box('Concrete',f,x,base,0,21,9-base,30)
      for(const y of [4.5,7.5])box('Glass',f,x,y,0,21.4,1.4,29)
      box('Roof',f,x,9,0,23,.5,31)
      for(let j=-2;j<=2;j++)box(j%2?'Steel':'Black',f,x+10.6,0,j*5.9,.3,3.8,5.35)
      box(theme,f,x+10.6,3.8,0,.6,.5,30)
    }
  }
  if(sha){
    for(const s of [-106,116]){
      const f=frame(s)
      for(const sign of [-1,1])box('Steel',f,sign*31,0,0,2.9,25,8)
      box('Glass',f,0,19,0,80,5,13)
      box('Roof',f,0,24,0,88,1,18)
      for(let j=-5;j<=5;j++)box('White',f,j*7,18.6,0,.5,5.9,13.4)
    }
  }
  if(mon){
    const coast=[[114,-129],[345,-151],[534,-201],[695,-307],[x1,-465],[x1,z1],[218,z1],[218,319],[137,145],[123,48]]
    const sea=([x,z])=>new V(x,ground+.6,z)
    for(let i=0;i<coast.length;i++){
      const a=sea(coast[i]),b=sea(coast[(i+1)%coast.length]),mid=sea([413,60])
      quad('Water',mid,a,a.clone().lerp(b,.5),b)
    }
    for(let i=0;i<4;i++){
      box('Stone',world,198+i*60,ground+.61,-65,5,1.3,210)
      for(let j=0;j<7;j++){
        const x=184+i*60,z=-94+j*20
        box('White',world,x,ground+.1,z,20,2.2,7)
        box('Glass',world,x,ground+2.3,z,12,1.9,5.6)
        box('White',world,x,ground+4.2,z,13,.45,6.3)
      }
    }
    for(let s=285;s<1430;s+=32){
      const f=frame(s)
      for(const sign of [-1,1]){
        if(!clear(f,sign*24,14))continue
        const h=14+(s%23)
        const base=ground-f.p.y-3
        box(s%3?'Stone':'Coral',f,sign*24,base,0,17,h-base,23)
        box('Roof',f,sign*24,h,0,18,.55,24)
        for(let j=3;j<h-1;j+=3){
          box('Glass',f,sign*15.45,j,0,.2,1.65,20)
          box('Roof',f,sign*15.2,j-.35,0,1,.3,21)
        }
      }
    }
  }else{
    if(mia){
      const stadium={pos:(x,y,z)=>new V(-90+x,y,145+z)}
      box('Field',stadium,0,ground+.03,0,130,.2,76)
      for(let i=-5;i<=5;i++)box('White',stadium,10*i,ground+.23,0,.26,.05,58)
      for(const side of [-1,1]){
        for(let j=0;j<6;j++){
          box(j%2?'Glass':'Aqua',stadium,0,ground,side*(44+6*j),204,6+5*j,6)
          box(j%2?'Glass':'Aqua',stadium,side*(68+6*j),ground,0,6,6+5*j,82)
        }
        box('Roof',stadium,0,37,side*62,224,2.8,50)
        box('Roof',stadium,side*89,37,0,46,2.8,74)
        for(const end of [-1,1])box('White',stadium,side*96,ground,end*72,4,66,4)
      }
    }
    if(!sakhir)for(let s=210;s<length-225;s+=14){
      const f=frame(s),sign=s%4?1:-1,x=sign*(f.w+limit+6+(s%11))
      if(!clear(f,x,4))continue
      const base=ground-f.p.y-4
      box('Bark',f,x,base,0,.48,6.1-base,.48)
      if(mia){
        for(let j=0;j<7;j++){
          const u=Math.cos(j*2*Math.PI/7),v=Math.sin(j*2*Math.PI/7)
          quad(j%2?'Tree':'Pine',f.pos(x,6),f.pos(x+2*u-v*.65,6.6,2*v+u*.65),f.pos(x+4*u,5.5,4*v),f.pos(x+2*u+v*.65,6.6,2*v-u*.65))
        }
      }else{
        for(let j=0;j<3;j++)box(j===0?'Pine':'Tree',f,x,2+j*1.75,0,5-j,2.2,5-j)
      }
    }
    if(!sha&&!mia&&!ring)for(let s=1110;s<=1350;s+=32)stand(frame(s),1)
  }
  return finish(track)
}
