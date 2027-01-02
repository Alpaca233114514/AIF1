import {guardrail,railColors,pitEdge,pitPassage} from '../tracks/guardrails.mjs'
import {Vector3 as V, Color} from 'three'

import {bakuCity} from './baku/city.mjs'
import {randomStream,surface} from './surfaces.mjs'
const colors={
  YasWindows:0xffffff, NightGround:0x272932, Flood:0xf1fbff, Violet:0xc94aff, Ice:0x80edff,
  Fir:0xffffff, Tuft:0xffffff, Crag:0x77816c, Forest:0x3c5545, Bolt:0x667078,
  ...railColors,
  Canopy:0xffffff, Frond:0xffffff, Shale:0x7f8287, Stucco:0xffe5c1, Marble:0xdfeefe,
  Limestone:0xe0bf8d, Turret:0xf2d3a1, Caspian:0x157fa1,
  Mist:0x7d9691, Ridge:0x789087, Sand:0xbaa98a, Cloud:0xd5d1c5, OchreWall:0xce9879, Skyline:0x819cac,
  Mesh:0xffffff, Audience:0xffffff, Pit:0x87898b, ShadowLine:0xffffff, Drain:0x343a40, Stripe:0xe9ecda,
  Cedar:0x4d713b, Leaf:0x69833e, Olive:0x879044, Deep:0x203e35, Palm:0x709544, Timber:0x846650,
  Panel:0x1d2934, Alloy:0x92a0a7, Rib:0xadbcc4, Trim:0xd1d9dc, Cyan:0x2ba6b1, DarkGlass:0x172f3e,
  Seat:0x454b54, Signal:0xee2019, Apron:0x51606b, Blue:0x15618b, Ochre:0xdda343,
  Asphalt:0x73777b, White:0xf9f6e9, Red:0xed394b, Rubber:0x383e48, Verge:0x80994b,
  Gravel:0xcba982, Concrete:0xadb6bf, Steel:0x4c5c73, Glass:0x20425d, Roof:0xe9e9e5,
  Fence:0x788994, Grid:0xffc85d, Black:0x141e2a, Tree:0x317563, Pine:0x254f49, Bark:0x785448,
  Stone:0xe4c7a2, Coral:0xdb8c70, Aqua:0x17bfc0, Pink:0xfc4a97, Lane:0x2f997f,
  S1:0xff644a,S2:0x46bcff,S3:0xffcc48, Lamp:0xfff6c7, Checkpoint:0xc2ff33,
  Ground:0x819349, Dry:0xb5a365, Urban:0x8996a1, Water:0x197b92, Field:0x458e69
}
const up=new V(0,1,0)
const vec=(p,...moves)=>{
  const v=p.clone()
  for(const [axis,d] of moves)v.addScaledVector(axis,d)
  return v
}
const textures={
  YasWindows:['yasWindows',128],
  Fir:['fir',1],Tuft:['tuft',1],Crag:['stone',30],Forest:['leaves',16],
  Canopy:['canopy',1],Frond:['frond',1],Shale:['kerb',1],Stucco:['facade',1],Marble:['facade',1],
  Limestone:['masonry',5.6],Turret:['masonry',5.6],Caspian:['water',20],
  Cloud:['stone',12],OchreWall:['stone',12],Sand:['stone',12],
  Cedar:['leaves',4],Leaf:['leaves',3],Olive:['leaves',4],Deep:['leaves',5],Pine:['leaves',4],Palm:['leaves',3],
  Asphalt:['road',12],Pit:['road',8],ShadowLine:['rubber',8], Mesh:['net',1],Audience:['crowd',1],
  Ground:['grass',25],Dry:['grass',21],Verge:['grass',6],Gravel:['grit',7],Urban:['stone',11],
  Water:['water',16],Concrete:['stone',4],White:['stone',4],Red:['stone',4],Lane:['stone',4],
  Roof:['stone',9],Aqua:['stone',5],Pink:['stone',5],Grid:['stone',4]
}
const large=new Set(['Fir','Tuft','Bolt','Guardrail','RailWeb','RailPost','Steel','White','Red','Timber','Canopy','Frond','Glass',
  'DarkGlass','Skyline','Roof','Trim','Stone','Cloud','Sand','OchreWall','Panel','Shale','Mesh','Reflector'])
function writer(uhd,buildScene,fuhd,ring){
  const batches=new Map()
  function quad(key,a,b,c,d,uv){
    // 分区后相机和阴影分别剔除不可见几何。 Both cameras can cull independent spatial batches.
    const tile=ring?Math.floor((a.x+c.x)/640)+'_'+Math.floor((a.z+c.z)/640):null
    const cell=ring?key+'_'+tile:uhd&&large.has(key)?key+'_'+Math.floor((a.x+c.x)/480)+'_'+Math.floor((a.z+c.z)/480):key
    if(!batches.has(cell))batches.set(cell,{key,tile,xyz:[],uv:[],normals:[],indices:[],min:new V(Infinity,Infinity,Infinity),max:new V(-Infinity,-Infinity,-Infinity)})
    const m=batches.get(cell),k=m.xyz.length/3
    const normal=b.clone().sub(a).cross(d.clone().sub(a)).normalize()
    if(textures[key]){
      const scale=textures[key][1]
      const flat=Math.abs(normal.y)>.65
      if(uv)m.uv.push(...uv)
      else for(const p of [a,b,c,d])m.uv.push((flat||Math.abs(normal.z)>.7?p.x:p.z)/scale,(flat?p.z:p.y)/scale)
    }
    for(const p of [a,b,c,d]){
      m.min.min(p);m.max.max(p)
      m.xyz.push(p.x,p.y,p.z)
      m.normals.push(...normal.toArray())
    }
    m.indices.push(k,k+1,k+2,k,k+2,k+3)
  }
  function appearance(name){
    const baseColorFactor=[...new Color(colors[name]).toArray(),1]
    const mat={name,doubleSided:true,pbrMetallicRoughness:{baseColorFactor,metallicFactor:0,roughnessFactor:.88}}
    if(name==='Guardrail')Object.assign(mat.pbrMetallicRoughness,{metallicFactor:.42,roughnessFactor:.39})
    if(name==='Flood')mat.emissiveFactor=[.82,.95,1]
    if(name==='Violet')mat.emissiveFactor=[.65,.05,1]
    if(name==='Ice')mat.emissiveFactor=[.06,.76,1]
    if(name==='Lamp')mat.emissiveFactor=[1,.94,.72]
    const pbr=mat.pbrMetallicRoughness
    if(['Glass','DarkGlass','Water'].includes(name)){pbr.roughnessFactor=.22;pbr.metallicFactor=.44}
    if(['Alloy','Rib','Steel','Trim'].includes(name)){pbr.roughnessFactor=.38;pbr.metallicFactor=.57}
    if(name==='Signal')mat.emissiveFactor=[.86,.018,.005]
    if(name==='ShadowLine'||name==='Mesh')mat.alphaMode='BLEND'
    if(['Canopy','Frond','Fir','Tuft'].includes(name))Object.assign(mat,{alphaMode:'MASK',alphaCutoff:.39})
    if(uhd&&['Glass','DarkGlass'].includes(name))Object.assign(pbr,{roughnessFactor:.17,metallicFactor:.58})
    if(uhd&&name==='Asphalt')pbr.roughnessFactor=.76
    const key=textures[name] && ((uhd&&({Asphalt:'tarmac',Audience:'spectators'})[name])||textures[name][0])
    return {mat,key}
  }
  function finish(track){
    if(buildScene)return buildScene(batches,colors,appearance)
    const doc={asset:{version:'2.0',generator:'AIF1 Circuit HD',copyright:track.attribution??'Layout derived from Tomislav Bacinger (MIT), see source/LICENSE.md'},
      scene:0,scenes:[{nodes:[]}],nodes:[],meshes:[],materials:[],buffers:[],bufferViews:[],accessors:[],
      extras:{id:track.id,length:track.length,sectors:track.sectors,checkpoints:track.checkpoints,axes:track.axes,estimates:track.estimates}}
    const bin=[],images=new Map(),materials=new Map()
    if(uhd)doc.asset.generator=fuhd?'AIF1 Circuit FUHD':'AIF1 Circuit UHD'
    doc.images=[];doc.textures=[]
    let offset=0
    function store(data,index,extra={},size=3){
      const buf=Buffer.from(new (index?Uint32Array:Float32Array)(data).buffer)
      const i=doc.accessors.length,view=doc.bufferViews.length
      doc.bufferViews.push({buffer:0,byteOffset:offset,byteLength:buf.length,target:index?34963:34962})
      doc.accessors.push({bufferView:view,componentType:index?5125:5126,count:data.length/(index?1:size),type:index?'SCALAR':'VEC'+size,...extra})
      bin.push(buf);offset+=buf.length
      return i
    }
    // 四边形共用索引前缀，保留全精度坐标。 Share a quad index stream without quantizing positions.
    let shared
    if(uhd){
      const longest=Array.from(batches.values()).reduce((a,b)=>a.length>b.indices.length?a:b.indices,[])
      shared=store(longest,true)
    }
    function indices(b){
      if(!uhd)return store(b.indices,true)
      if(doc.accessors[shared].count===b.indices.length)return shared
      return doc.accessors.push({...doc.accessors[shared],count:b.indices.length})-1
    }
    function material(name){
      if(materials.has(name))return materials.get(name)
      const {mat,key}=appearance(name)
      if(key){
        const pbr=mat.pbrMetallicRoughness
        if(!images.has(key)){
          const png=surface(key),pad=Buffer.alloc((4-png.length%4)%4)
          const index=doc.images.length
          doc.images.push({name:key,bufferView:doc.bufferViews.length,mimeType:'image/png'})
          doc.bufferViews.push({buffer:0,byteOffset:offset,byteLength:png.length})
          doc.textures.push({source:index});images.set(key,index)
          bin.push(png,pad);offset+=png.length+pad.length
        }
        pbr.baseColorTexture={index:images.get(key)}
      }
      const index=doc.materials.push(mat)-1
      materials.set(name,index)
      return index
    }
    for(const [name,b] of batches){
      const i=doc.nodes.length,mat=material(b.key)
      const POSITION=store(b.xyz,false,{min:b.min.toArray().map(Math.fround),max:b.max.toArray().map(Math.fround)})
      const NORMAL=store(b.normals,false)
      const attributes={POSITION,NORMAL}
      if(b.uv.length)attributes.TEXCOORD_0=store(b.uv,false,{},2)
      doc.meshes.push({name,primitives:[{attributes,indices:indices(b),material:mat}]})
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
export function makeModel(track,pit=null,rails=true,uhd=false,buildScene,fuhd=false){
  const {quad,finish}=writer(uhd,buildScene,fuhd,track.id==='nordschleife'&&!!buildScene&&!fuhd)
  const {id,samples,length,sectors,grid}=track,n=samples.length
  const sakhir=id==='bahrain',ring=id==='nordschleife'
  const mon=id==='monaco',mia=id==='miami',sha=id==='shanghai'
  const baku=id==='baku',street=mon||baku
  const accents={bahrain:'Red',nordschleife:'White',monza:'Lane',silverstone:'Blue',suzuka:'Red',spa:'Grid'}
  const theme=sakhir?'Red':ring?'White':id==='abudhabi'?'Aqua':accents[id]??(baku?'Cyan':mon?'Red':mia?'Aqua':sha?'Red':'Grid')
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
  const rand=randomStream(6398)
  // 新细节独立采样，保持原赛道地标位置。 Separate streams preserve existing landmarks.
  const extra=randomStream(913)
  function beam(key,a,b,r){
    const dir=b.clone().sub(a).normalize()
    const u=new V().crossVectors(dir,Math.abs(dir.y)>.98?new V(1,0,0):up).normalize()
    const v=dir.clone().cross(u)
    const side=(p,k)=>vec(p,[u,k&1?r:-r],[v,k&2?r:-r])
    for(const [i,j] of [[0,1],[1,3],[3,2],[2,0]])quad(key,side(a,i),side(a,j),side(b,j),side(b,i))
  }
  const limit=street?1.35:mia?3.2:sha?5.5:7.5
  const tunnel=track.pitUnderpass
  const ground=Math.min(...samples.map(r=>r[2]))-1-(tunnel?.drop??0)
  const world={pos:(x,y,z)=>new V(x,y,z)}
  const land=tunnel?'NightGround':street?'Urban':sakhir?'Gravel':id==='barcelona'?'Dry':'Ground'
  const bounds=['x','z'].map(k=>[Math.min(...frames.map(f=>f.p[k]))-90,Math.max(...frames.map(f=>f.p[k]))+90])
  const [[x0,x1],[z0,z1]]=bounds
  // 路边地面随坡度过渡，近邻赛段取较低值。 Use the lower envelope near adjacent sections.
  const cell=ring?28:18
  const terrain=(x,z)=>{
    if(tunnel)return new V(x,ground,z)
    if(street||mia)return new V(x,ground,z)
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
  if(street||mia){
    const apron=mia?950:460
    quad(land,new V(x0-apron,ground,z0-apron),new V(x0-apron,ground,z1+apron),new V(x1+apron,ground,z1+apron),new V(x1+apron,ground,z0-apron))
  }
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
  const tex=(u,v,w,h)=>[u,v,u,h,w,h,w,v]
  // 胎印只用于表现磨耗，不参与控制。 Rubber is a visual wear pattern only.
  const wear=frames.map((a,i)=>{
    const bend=j=>Math.tanh(frames[(i+n+j)%n].k*74)
    let offset=0
    for(let j=-10;j<=10;j++)offset+=(bend(j)-.52*bend(j+42)-.38*bend(j-35))*(11-Math.abs(j))/121
    return Math.max(-1,Math.min(1,offset))*(a.w-2.7)
  })
  if(!mia&&!street)quad(land,new V(x0-800,ground-15,z0-800),new V(x0-800,ground-15,z1+800),new V(x1+800,ground-15,z1+800),new V(x1+800,ground-15,z0-800))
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
    const v=i*8/n*Math.round(length/8),end=(i+1)*8/n*Math.round(length/8)
    quad('Asphalt',a.pos(-w),b.pos(-b.w),b.pos(b.w),a.pos(w),tex(0,v/8,1,end/8))
    const ra=wear[i],rb=wear[(i+1)%n]
    quad('ShadowLine',a.pos(ra-2.14,.008),b.pos(rb-2.14,.008),b.pos(rb+2.14,.008),a.pos(ra+2.14,.008),tex(0,v/19,1,end/19))
    for(const sign of [-1,1]){
      const along=a.s>length/2?a.s-length:a.s
      const crossing=pit&&tunnel&&along>=tunnel.down&&along<tunnel.up
      const lane=pit&&sign===(tunnel&&along>=tunnel.open?-pit.side:pit.side)&&along>=pit.entry-4&&along<=pit.exit+4
      // 收窄上海 T14 内侧缓冲区，防止防撞墙折返。 Keep the T14 inner wall inside the bend radius.
      const inset=f=>sha&&sign<0?4*Math.max(0,Math.min(1,(75-Math.abs(f.s-4801))/45)):0
      // 两段对向街道共用中央隔离带。 Compact verges along the two opposing straights.
      const narrow=s=>{
        const median=sign>0?(228-Math.min(Math.abs(s-2338),Math.abs(s-4894)))/40:0
        return Math.min(1,Math.max(0,median,(65-Math.abs(s-2750))/36))
      }
      const wall=(f,u)=>u-(u>=limit-.04?inset(f)+(baku?.8*narrow(f.s):0):0)
      const edge=(color,u,v,h=0,r=h)=>quad(color,a.pos(sign*(w+wall(a,u)),h),b.pos(sign*(b.w+wall(b,u)),h),b.pos(sign*(b.w+wall(b,v)),r),a.pos(sign*(w+wall(a,v)),r))
      edge('White',-.21,-.02,.018)
      if(crossing){
        const roof=along>=tunnel.portal&&along<tunnel.open
        if(roof?sign===1:lane)pitPassage(quad,box,a,b,i,sign,tunnel,'Pit','Lamp')
        if(!roof&&lane)continue
      }
      if(lane&&!crossing){
        const x=mon?10:13
        pitEdge(quad,box,a,b,sign,i,length,pit,limit,x,theme,'Pit')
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
      const verge=sakhir?(curve&&!inner?'Gravel':'Concrete'):tunnel?'Aqua':street?'Concrete':mia?'Aqua':curve&&!inner?'Gravel':'Verge'
      edge(verge,0,limit,-.012)
      if(sakhir&&curve&&!inner){
        edge('Red',1.6,2.1,.008)
        edge('White',2.1,2.4,.008)
        edge(i%8<4?'White':'Red',4.2,6.7,.01)
      }
      if(fuhd&&verge==='Verge'){
        for(let j=0;j<8;j++){
          const x=1.76+(limit-2.2)*extra(),t=extra(),h=.044+.093*extra()
          const p=a.pos(sign*(w+x),-.033).lerp(b.pos(sign*(b.w+x),-.033),t)
          const angle=extra()*Math.PI
          const r=a.l.clone().multiplyScalar(.29*Math.cos(angle)).addScaledVector(a.t,.31*Math.sin(angle))
          const blade=(side,y)=>vec(p,[r,side],[up,y])
          quad('Tuft',blade(-1,0),blade(-1,h),blade(1,h),blade(1,0),tex(0,1,1,0))
        }
      }
      if(curve||Math.abs(frames[(i+8)%n].k)>.005||Math.abs(frames[(i+n-8)%n].k)>.005){
        const curb=i%2?'White':mia?'Pink':'Red',cw=street?.54:sha?1.02:1.12
        edge(curb,0,cw*.23,.007,.045)
        if(uhd){
          // 路肩分缝与倒角。 Bevel both ends of the kerb stone.
          const start=[.23,.82].map((u,j)=>a.pos(sign*(w+cw*u),j?.069:.033))
          const end=[.23,.82].map((u,j)=>b.pos(sign*(b.w+cw*u),j?.069:.033))
          const lip=t=>start.map((p,j)=>vec(p.clone().lerp(end[j],t),[up,.012]))
          const l=lip(.025),r=lip(.975)
          quad('Shale',start[0],l[0],l[1],start[1],tex(0,0,1,1))
          quad(curb,l[0],r[0],r[1],l[1])
          quad('Shale',r[0],end[0],end[1],r[1],tex(0,0,1,1))
        }else edge(curb,cw*.23,cw*.82,.045,.081)
        edge(curb,cw*.82,cw,.081,-.01)
        edge(street?'Drain':mia?'White':'Lane',cw,cw+(street?.22:.33),.001)
        if(!street)edge('White',cw+.33,cw+.43,.006)
      }else if(!street)edge('Lane',.04,1.3,.004)
      const layer=street?1.0:1.18
      edge(i%16<5?theme:'Concrete',limit,limit,-.06,layer)
      edge('Drain',limit-.015,limit-.015,0,.16)
      edge(i%16<5?'White':theme,limit-.015,limit-.015,layer-.21,layer-.13)
      const post=f=>sign*(f.w+wall(f,limit))
      quad('Mesh',a.pos(post(a),layer),b.pos(post(b),layer),b.pos(post(b),3.34),a.pos(post(a),3.34),tex(0,0,1,1))
      if(rails)guardrail(quad,box,a,b,sign,w+wall(a,limit),b.w+wall(b,limit),i)
      if(fuhd&&rails&&i%2===0){
        for(const h of [.322,.632,.942])box('Bolt',a,post(a)-sign*.158,h,0,.033,.045,.052)
      }
      edge('White',limit,limit+.24,layer)
      edge('Steel',limit+.24,limit+.24,layer,-.38)
      // 下穿段仅封桥面边缘，竖向封板不能伸入隧道。 End the deck fascia above the tunnel.
      if(bridge||crossing&&along>=tunnel.portal&&along<tunnel.open)edge('Concrete',limit+.24,limit+.24,-.38,-.9)
      else quad(land,a.pos(sign*(w+wall(a,limit+.24)),-.38),b.pos(sign*(b.w+wall(b,limit+.24)),-.38),
        b.pos(sign*(b.w+wall(b,limit+.24)),ground-b.p.y),a.pos(sign*(w+wall(a,limit+.24)),ground-a.p.y))
      if(baku&&a.s>2540&&a.s<2930){
        const extent=sign<0&&a.s<2780?13:5.1
        quad('Urban',a.pos(post(a),-.16),b.pos(post(b),-.16),
          b.pos(sign*(b.w+extent),-.16),a.pos(sign*(a.w+extent),-.16))
      }
      edge('Steel',limit,limit,3.29,3.36)
      if(i%3===0){
        box('Steel',a,post(a),layer,0,.105,3.36-layer,.105)
        beam('Steel',a.pos(post(a),3.34),a.pos(post(a)-sign*.32,3.8),.036)
        if(uhd&&i%12===0){
          const end=frames[(i+3)%n]
          beam('Steel',a.pos(post(a),layer),end.pos(post(end),3.31),.03)
          beam('Steel',a.pos(post(a),3.31),end.pos(post(end),layer),.03)
        }
      }
      quad('Fence',a.pos(post(a)-sign*.32,3.78),b.pos(post(b)-sign*.32,3.78),b.pos(post(b)-sign*.32,3.82),a.pos(post(a)-sign*.32,3.82))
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
      const key=['S1','S2','S3'][i%3]
      box(key,f,x+pit.side*3,1.1,0,.3,.55,7)
      box('Steel',f,x+pit.side*3.05,1.6,-2.72,.21,2.65,.22)
      box(key,f,x+pit.side*1.53,4.19,-2.72,3.23,.27,.25)
      box('Lamp',f,x+pit.side*1.53,4.12,-2.72,2.72,.07,.18)
      box('Panel',f,x,3.65,-2.72,.73,.7,.24)
      box('Signal',f,x,3.8,-2.86,.38,.38,.065)
    }
    paint(frame(0),x,0,4.7,.38)
  }
  for(const {s,phase,halfWidth} of track.checkpoints){
    const f=frame(s),h=phase==='apex'?3.5:2.45
    for(const sign of [-1,1]){
      const x=sign*(halfWidth+.24+(street?.54:sha?1.02:1.12))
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
  const letters={
    A:'0601204146 0343',B:baku?'0006 003041423303 3344453606':'00063045443303 0030414233',C:'41010006064645',E:'40000646 0333',
    F:'400006 0333',G:'4101000606464323',H:'0006 4046 0343',I:'0040 2026 0646',K:'0006 400346',L:'000646',
    M:'0600234046',N:'06004640',O:'100105163645413010',R:'06003041423303 2346',
    P:'06003041423303',V:'0014263440',Z:'00400646',S:'400003434606',T:'0040 2026',U:'000516364540',Y:'002340 2326',
    0:'100105163645413010',1:'012026 0646',5:'400003434606'
  }
  function lettering(f,word,x,y,z,h,key='White'){
    const unit=h/6
    for(const [i,char] of [...word].entries()){
      if(!letters[char])continue
      for(const stroke of letters[char].split(' ')){
        let prev
        for(let k=0;k<stroke.length;k+=2){
          const a=+stroke[k],b=+stroke[k+1]
          const pt=f.pos(x+((word.length-1)*3-i*6+2-a-(6-b)*.13)*unit,y+(6-b)*unit,z)
          if(prev)beam(key,prev,pt,unit*.53)
          prev=pt
        }
      }
    }
  }
  const city=tunnel?'YAS MARINA':id.toUpperCase()
  for(const [i,s] of track.turns.entries()){
    const prior=i?track.turns[i-1]:track.turns.at(-1)-length
    for(const d of [150,100,50]){
      if(s-prior<d+75||s-d<(pit?.exit||0)+10)continue
      const f=frame(s-d),sign=baku&&(i===6||i===19)?-1:frame(s).k>0?-1:1
      const x=sign*(f.w+limit-(baku?.15:1.16))
      box('Panel',f,x,2,0,2.25,1.22,.14)
      box(theme,f,x,2,0,2.27,.14,.16)
      lettering(f,String(d),x,2.33,-.09,.62)
    }
  }
  for(const [i,s] of [0,sectors[0],sectors[0]+sectors[1]].entries()){
    const f=frame(s),width=baku&&!i&&pit?10.6:f.w+limit-.22
    if(!i){
      for(let j=0;j<32;j++)for(let k=0;k<3;k++)paint(f,(j-15.5)*f.w/16,(k-1)*.42,f.w/16,.42,(j+k)%2?'White':'Black')
    }else paint(f,0,0,2*f.w,.18)
    for(const sign of [-1,1])box('Steel',f,(!i&&pit&&sign===pit.side?(mon?7.6:10.6):width)*sign,0,0,.38,6.3,.55)
    box('Panel',f,0,5.36,0,width*2+.6,1.86,1.1)
    box(i?'S'+(i+1):theme,f,0,5.36,0,width*2+.7,.16,1.18)
    box('Alloy',f,0,7.19,0,width*2+.7,.13,1.2)
    for(let j=-2;j<=2;j++){
      box('Black',f,j*.74,5.05,-.58,.65,1.39,.32)
      for(let k=0;k<2;k++){
        const x=j*.74,y=5.21+k*.56,key=i?'Lamp':'Signal'
        if(!uhd){box(key,f,x,y,-.765,.38,.38,.07);continue}
        const disk=(m,r,z)=>f.pos(x+Math.cos(m*Math.PI/10)*r,y+Math.sin(m*Math.PI/10)*r,z)
        for(let m=0;m<20;m++){
          quad(key,disk(m,.18,-.81),disk(m+1,.18,-.81),disk(m+1,.001,-.835),disk(m,.001,-.835))
          quad('RailPost',disk(m,.18,-.81),disk(m,.234,-.8),disk(m+1,.234,-.8),disk(m+1,.18,-.81))
          quad('Black',disk(m,.234,-.8),disk(m,.234,-.74),disk(m+1,.234,-.74),disk(m+1,.234,-.8))
          if(m<10)quad('Panel',disk(m,.23,-.8),disk(m,.23,-1.02),disk(m+1,.23,-1.02),disk(m+1,.23,-.8))
        }
      }
    }
    lettering(f,city,width*.55+1,5.97,-.61,Math.min(.84,(width-2.6)/city.length))
    lettering(f,i?'S '+(i===1?'II':'III'):'AIF1',-width*.55-1,5.95,-.61,.83)
    for(let j=-width;j<=width;j+=2){
      beam('Trim',f.pos(j,7.25),f.pos(j,7.98),.035)
      if(uhd&&j+2<=width)beam('Alloy',f.pos(j,7.27),f.pos(j+2,7.94),.034)
    }
    box('Trim',f,0,7.96,0,width*2+.2,.06,.06)
  }
  function stand(f,sign){
    const base=ground-f.p.y-2,u=f.w+limit
    const p=(x,y,z)=>f.pos(sign*(u+x),y,z)
    box('Concrete',f,sign*(u+12),base,0,17,.5-base,30.7)
    for(let j=0;j<14;j++){
      const x=5+j*1.09,y=1.28+j*.68
      box(j%4===0?theme:'Seat',f,sign*(u+x),.4,0,1.09,y-.4,30.6)
      const offset=uhd?(j*.38197+f.s*.016)%1:0
      quad('Audience',p(x,y,-14),p(x,y,14),p(x,y+1.18,14),p(x,y+1.18,-14),[offset,1,offset+1,1,offset+1,0,offset,0])
      for(const z of [-14.6,14.6])box('Concrete',f,sign*(u+x),y,z,1.09,.09,1.1)
    }
    if(tunnel)box('Flood',f,sign*(u+3.1),12.68,0,.32,.14,30.75)
    box(theme,f,sign*(u+4.15),.46,0,.24,1.13,30.5)
    const crown=(x,z)=>12.6+(x-11)**2*.016+(sha?1.6:.6)*Math.cos(z*.2)
    for(let k=0;k<10;k++){
      const z=-15.5+k*3.1
      for(let j=0;j<5;j++){
        const x=3+j*3.8
        const roof=(a,b)=>p(a,crown(a,b),b)
        quad(k%5===0?'Trim':'Roof',roof(x,z),roof(x+3.8,z),roof(x+3.8,z+3.1),roof(x,z+3.1))
        beam('Rib',roof(x,z),roof(x+3.8,z),.085)
      }
      beam(theme,p(3,crown(3,z),z),p(3,crown(3,z+3.1),z+3.1),.18)
    }
    for(const z of [-12.4,0,12.4]){
      beam('Alloy',p(20,.25,z),p(18,18.2,z),.23)
      for(const x of [3,10,22])beam('White',p(18,18.1,z),p(x,crown(x,z),z),.065)
      beam('Steel',p(19,10,z),p(4,crown(4,z)-.11,z),.13)
    }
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
    const side=baku?-1:1
    if(clear(f,side*(f.w+limit+13),4)&&(!mia||i>=-4))stand(f,side)
    const x=side*(pit?(mon?-24.4:-27.5):-f.w-limit-14)
    if(clear(f,x,3)){
      const base=ground-f.p.y-2
      box('Concrete',f,x,base,0,21,9-base,30)
      for(const y of [4.5,7.5])box('Glass',f,x,y,0,21.4,1.4,29)
      box('Roof',f,x,9,0,23,.5,31)
      for(const end of [-1,1]){
        for(const y of [4.5,7.5])box('Glass',f,x,y,end*15,20.6,1.45,.2)
        box(theme,f,x,3.8,end*15,21,.5,.3)
        for(let j=-2;j<=2;j++)box('Steel',f,x+j*3.82,0,end*15,3.38,3.6,.25)
      }
      for(let j=-2;j<=2;j++)box(j%2?'Steel':'Black',f,x+side*10.6,0,j*5.9,.3,3.8,5.35)
      if(tunnel)for(const y of [4.15,8.88])box(y>5?'Ice':'Lamp',f,x+side*11.25,y,0,.24,.16,30.8)
      box(theme,f,x+side*10.6,3.8,0,.6,.5,30)
      for(const y of [4.39,7.37,9.02]){
        box('Trim',f,x+side*11,y,0,1.6,.15,30.8)
        for(let z=-14.5;z<=14.5;z+=2.9)box('Rib',f,x+side*10.76,y,z,.19,y>9?.63:1.62,.095)
      }
      for(let j=-2;j<=2;j++){
        const z=j*5.9
        box('Alloy',f,x+side*10.82,0,z+2.73,.53,3.84,.32)
        box('Lamp',f,x+side*10.87,3.42,z,.28,.086,4.8)
        box(['S1','S2','S3','Cyan','White'][j+2],f,x+side*10.84,2.89,z,.22,.38,5.31)
        box('Apron',f,x-3,9.5,z,12,.32,4.8)
        for(let k=-4;k<=4;k++)box('Steel',f,x-3+k*1.27,9.82,z,.052,.03,4.8)
      }
    }
  }
  if(tunnel){
    for(let i=0;i<n;i+=16){
      const f=frames[i],side=i%32?1:-1
      const x=side*(f.s<550||f.s>5080?18:15)
      box('Steel',f,x,-11,0,.26,28,.26)
      box('Flood',f,x-side*3,15.54,0,.6,.09,4.72)
      for(const z of [-2.36,2.36])box('Flood',f,x-side*3,15.6,z,.52,1.56,.06)
      box('Alloy',f,x-side*1.4,16.8,0,3.2,.18,.28)
      for(let j=-2;j<=2;j++){
        box('Panel',f,x-side*3,15.6,j*.94,.55,1.63,.92)
        for(const y of [15.65,16.42])box('Flood',f,x-side*3.29,y,j*.94,.07,.68,.83)
      }
    }
    // 跨道酒店的双曲网壳。 A diamond lattice wraps the hotel and its track bridge.
    const hotel=frame(4370)
    for(const d of [-1,1]){
      for(let j=-7;j<=7;j++){
        const depth=44*Math.sqrt(1-(j/8)**2)
        const x=d*(44+2.5*j)
        box('DarkGlass',hotel,x,-11,0,2.55,30,depth)
        for(let y=3;y<=18;y+=3)box(y===12?'Ice':'Lamp',hotel,x,y,0,2.55,.18,depth+.3)
      }
    }
    // 灯带独占桥底，避免与玻璃底面争夺深度。 Only the light strip owns the underside.
    box('DarkGlass',hotel,0,8.30,0,50,5.70,12)
    box('Violet',hotel,0,8,0,51,.32,12.4)
    const skin=(i,j)=>{
      const x=i*3,a=j*Math.PI/26,k=1-Math.exp(-((x/26)**2))
      return hotel.pos(x,10+(7+12*k)*Math.sin(a),(.9+.1*Math.cos(x/12))*(10+26*k)*Math.cos(a))
    }
    for(let i=-22;i<22;i++)for(let j=0;j<26;j++){
      const key=(i+j)%2?'Violet':'Ice'
      beam(key,skin(i,j),skin(i+1,j+1),.094)
      beam(key,skin(i+1,j),skin(i,j+1),.094)
    }
    // T8 至 T9 的直道斜穿港区边缘，按斜岸线收短栈桥。 Taper berths along the T8–T9 straight.
    const west=-108,east=31,slope=.67,shore=x=>385+(x-west)*slope
    quad('Water',new V(west,-3.6,277),new V(west,-3.6,shore(west)),
      new V(east,-3.6,shore(east)),new V(east,-3.6,277))
    for(let i=0;i<6;i++){
      const z=282+i*33
      const start=Math.max(west,west+(z+24-shore(west))/slope)
      box('Timber',world,(start+east)/2,-3,z,east-start,1,3)
      for(let x=east-11;x>=start+4;x-=25){
        box('Roof',world,x,-3.9,z+12,7,2.5,18)
        box('Glass',world,x,-1.4,z+10,5.8,2,11)
        box('Lamp',world,x,.6,z+10,6,.2,12)
        box('Steel',world,x,.6,z+9,.12,9,.12)
      }
    }
    for(let i=0;i<76;i++){
      const angle=i*Math.PI/38,x=920*Math.cos(angle),z=1250*Math.sin(angle)-135
      const height=22+extra()**3*126
      const corners=[[-23,-19],[23,-19],[23,19],[-23,19]]
      const point=(j,h)=>new V(x+corners[j%4][0],h,z+corners[j%4][1])
      quad('Panel',point(0,height),point(1,height),point(2,height),point(3,height))
      for(let j=0;j<4;j++){
        const u=((i*37+j*43)%128)/128,v=(i%16)/32
        const right=u+(j%2?38:46)/128,top=v+(height+12)/128
        quad('YasWindows',point(j,-12),point(j+1,-12),point(j+1,height),point(j,height),
          [u,v,right,v,right,top,u,top])
      }
    }
    // 用上层平台封住敞开坡道外沿。 Cap the exposed ground alongside both ramps.
    for(const [start,end,side] of [[158,280,-1],[382,470,1]]){
      for(let i=start/2;i<end/2;i++){
        const a=frames[i],b=frames[i+1]
        const apron=(key,x,y,h)=>quad(key,a.pos(x*side,h),b.pos(x*side,h),b.pos(y*side,h),a.pos(y*side,h))
        apron('Concrete',15.7,19,-.06)
        apron('NightGround',19,61,-.12)
        apron('Aqua',15.71,16.3,.02)
        apron('White',16.36,16.54,.02)
        quad('Concrete',a.pos(61*side,-.12),b.pos(61*side,-.12),b.pos(61*side,-15),a.pos(61*side,-15))
        if(i%4===0)box('Lamp',a,side*15.96,.96,0,.34,.09,4.3)
      }
    }
    for(const f of frames){
      if(f.s>580&&f.s<5080||Math.round(f.s)%8)continue
      for(const sign of [-1,1]){
        if(sign<0&&f.s<275||sign>0&&f.s>380&&f.s<550)continue
        box('Ice',f,sign*(f.w+limit-.16),1.16,0,.09,.08,2.4)
      }
    }
    const tower=frame(228)
    for(let j=0;j<36;j++){
      const rim=(k,y,r)=>tower.pos(-37+r*Math.cos(k*Math.PI/18),y,r*Math.sin(k*Math.PI/18))
      for(const [y,r,h,w,key] of [[-10,7,25,6,'Roof'],[25,6,37,12,'Glass'],[37,12,38,12,'Ice'],[38,12,43,0,'Roof']])
        quad(key,rim(j,y,r),rim(j+1,y,r),rim(j+1,h,w),rim(j,h,w))
      beam('Lamp',rim(j,25,6),rim(j,37,12),.07)
    }
    return finish(track)
  }
  if(id==='silverstone'){
    // 折面翼顶沿维修楼延伸。 Folded roof along the pit building.
    const f=frame(0)
    const roof=(j,x)=>f.pos(x,10.6+Math.abs(Math.sin(j*Math.PI/5))*(x===-15?8:2),j*15)
    for(let j=-10;j<10;j++){
      for(const x of [-39,-15])beam('Rib',roof(j,x),roof(j+1,x),.21)
      quad('Roof',roof(j,-39),roof(j,-15),roof(j+1,-15),roof(j+1,-39))
      beam('White',roof(j,-15),f.pos(-18,9,j*15),.17)
      beam('Blue',roof(j,-15),roof(j+1,-15),.29)
      beam('Steel',roof(j,-15),roof(j,-39),.14)
    }
  }
  if(id==='monza'||id==='spa'){
    const f=frame(id==='monza'?720:1305)
    const stripes=id==='monza'?['Lane','White','Red']:['Black','Grid','Red']
    for(const sign of [-1,1]){
      box('Concrete',f,sign*17,-4,0,2,11,5)
      beam('Steel',f.pos(17*sign,6,0),f.pos(9*sign,8,0),.36)
    }
    box('Panel',f,0,6,0,37,2.6,4)
    for(const [i,key] of stripes.entries())box(key,f,(1-i)*12,6,-2,12,.38,.16)
    lettering(f,city,0,6.74,-2.12,1.55)
    for(let j=-18;j<18;j++){
      beam('Trim',f.pos(j,8.6,-2),f.pos(j,9.8,-2),.05)
      beam('Trim',f.pos(j,9.8,-2),f.pos(j+1,9.8,-2),.07)
    }
  }
  if(id==='suzuka'){
    const f=frame(5430),x=78
    for(const sign of [-1,1]){
      const hub=f.pos(x+sign*2,39,0)
      for(const z of [-14,14])beam('White',hub,f.pos(x+sign*7,-12,z),.64)
      const rim=j=>f.pos(x+sign*2,39+30*Math.cos(j*Math.PI/24),30*Math.sin(j*Math.PI/24))
      for(let j=0;j<48;j++){
        beam('White',rim(j),rim(j+1),.2)
        beam('Red',hub,rim(j),.08)
        if(j%2===0&&sign===1){
          const y=39+30*Math.cos(j*Math.PI/24),z=30*Math.sin(j*Math.PI/24)
          box('DarkGlass',f,x,y-2,z,3.6,2.1,2.4)
          box(['Grid','Red','Blue'][j/2%3],f,x,y-2,z,3.7,.9,2.5)
        }
      }
    }
    for(const s of [4893,4957]){
      const pier=frame(s)
      box('Concrete',pier,0,-16,0,29,15.1,2.4)
      box('Red',pier,0,-1.7,0,29,.42,2.5)
    }
  }
  const grandstand=({bahrain:[1020,1],nordschleife:[14020,-1],monza:[805,1],silverstone:[2990,1],suzuka:[1040,-1],spa:[920,1]})[id]
  if(sha){
    for(const s of [-106,116]){
      const f=frame(s)
      for(const sign of [-1,1])box('Steel',f,sign*31,0,0,2.9,25,8)
      box('Glass',f,0,19,0,80,5,13)
      box('Roof',f,0,24,0,88,1,18)
      box('Red',f,0,18.55,0,80,.44,13.5)
      lettering(f,'SHANGHAI',0,19.8,-6.9,3.1)
      for(let j=-20;j<20;j++){
        const arch=x=>f.pos(x,29-x*x*.003,-7)
        beam('Trim',arch(j*2),arch(j*2+2),.35)
        beam('Rib',arch(j*2),f.pos(j*2,24,-7),.083)
      }
      for(let j=-5;j<=5;j++)if(Math.abs(j)>=2)box('White',f,j*7,18.6,0,.5,5.9,13.4)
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
        box('DarkGlass',world,x,ground+1.5,z,19.75,.23,7.08)
        box('Roof',world,x+1,ground+4.65,z,6,.6,3.8)
        for(const side of [-1,1]){
          for(let k=-4;k<=4;k++)box('Trim',world,x+k*1.23,ground+2.3,z+2.81*side,.084,1.93,.08)
        }
        box('Steel',world,x,ground+4.65,z,.12,4.3,.12)
        beam('White',world.pos(x,ground+9,z),world.pos(x+7,ground+4.5,z),.035)
        for(const sign of [-1,1]){
          const tip=world.pos(x-14,ground+2.3,z)
          quad('Roof',tip,world.pos(x-10,ground+2.3,z+sign*3.5),world.pos(x-10,ground+.8,z+sign*3.5),world.pos(x-13,ground+.8,z))
        }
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
          box('Glass',f,sign*32.52,j,0,.26,1.65,20)
          box('Roof',f,sign*32.8,j-.35,0,1,.3,21)
          for(const end of [-1,1])box('Glass',f,sign*24,j,11.51*end,14,1.65,.23)
          box('Glass',f,sign*15.45,j,0,.2,1.65,20)
          box('Roof',f,sign*15.2,j-.35,0,1,.3,21)
          for(let z=-9;z<10;z+=3)box('Stone',f,sign*15.25,j,z,.39,1.78,.34)
          box('Steel',f,sign*14.77,j+.48,0,.09,.075,20.8)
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
        for(const end of [-1,1]){
          const apex=stadium.pos(side*96,ground+66,end*72)
          box('White',stadium,side*96,ground,end*72,4,66,4)
          for(let k=0;k<=5;k++){
            beam('Alloy',apex,stadium.pos(side*(110-k*21),39.8,end*38),.23)
            beam('Alloy',apex,stadium.pos(side*66,39.8,end*(83-k*15)),.23)
          }
          for(let j=0;j<6;j++)for(let k=0;k<4;k++){
            const x=side*(3.9+18*j),z=end*(41+12*k)
            box('Rib',stadium,x,39.8,z,17.8,.26,.37)
            box('Trim',stadium,x-8,39.8,z,.38,.33,12)
          }
        }
        box('Pink',stadium,0,34,side*77,204,1.5,2)
        box('Aqua',stadium,0,36,side*77,204,1.5,2)
        for(let j=-9;j<=9;j++)beam('White',stadium.pos(j*10,ground,side*70),stadium.pos(j*10,37,side*81),.68)
        for(let j=0;j<6;j++){
          const z=side*(41+6*j),y=ground+6+5*j
          for(let k=-3;k<4;k++){
            const pt=(u,h)=>stadium.pos(k*28+u,y+h,z)
            quad('Audience',pt(-14,0),pt(14,0),pt(14,2.8),pt(-14,2.8),[0,1,1,1,1,0,0,0])
          }
        }
      }
    }
    if(!sha&&!mia&&!baku){
      const [start,side]=grandstand??[1110,1]
      for(let s=start;s<=start+240;s+=32){
        const f=frame(s)
        if(!accents[id]||clear(f,side*(f.w+limit+13),9))stand(f,side)
      }
    }
  }
  function block(x,z,h,w,d){
    const paint=mon?['Stone','Cloud','OchreWall','Sand']:['Skyline','Cloud','Trim','Stone']
    const key=paint[Math.floor(rand()*4)]
    if(!uhd)box(key,world,x,ground,z,w,h,d)
    box('Roof',world,x,ground+h,z,w+1,.45,d+1)
    box('Alloy',world,x+2,ground+h,z,w*.4,1.84,d*.6)
    const face=rand()>.5?'Glass':'Skyline'
    if(uhd){
      // 远景窗格烘入外墙，阳台保留立体轮廓。 Bake distant windows but retain projecting balconies.
      const levels=Math.max(1,Math.round(h/3.65))
      for(const sign of [-1,1]){
        const wall=(dx,dz,ux,uz,len)=>{
          const pt=(u,v)=>new V(x+dx+ux*u,ground+v,z+dz+uz*u)
          quad(face==='Glass'?'Stucco':'Marble',pt(0,0),pt(0,h),pt(len,h),pt(len,0),
            tex(0,levels/2,Math.max(1,Math.round(len/3))/4,0))
        }
        wall(-w/2,sign*d/2,1,0,w)
        wall(sign*w/2,-d/2,0,1,d)
      }
      for(let i=1;i<levels;i+=mon?2:4)box('Roof',world,x,ground+i*h/levels,z,w+1.3,.25,d+1.3)
      return
    }
    for(let y=4;y<h-2;y+=3.65){
      for(const sign of [-1,1]){
        box(face,world,x,ground+y,z+sign*d*.5,w-.98,1.81,.13)
        box(face,world,x+sign*w*.5,ground+y,z,.13,1.81,d-.98)
      }
      if(mon||y%3<1)box('Roof',world,x,ground+y-.48,z,w+1.3,.34,d+1.3)
    }
    for(let u=-w/2+3;u<w/2;u+=4)box(key,world,x+u,ground,z,.46,h,d+.28)
    for(let u=-d/2+4;u<d/2;u+=4)box(key,world,x,ground,z+u,w+.28,h,.46)
  }
  if(baku){
    bakuCity({frame,frames,world,ground,box,beam,quad,lettering,tree,block,rand,uhd})
  }else if(mon||mia){
    const vacant=(x,z,r)=>frames.every(f=>Math.abs(f.p.x-x)>r||Math.hypot(f.p.x-x,f.p.z-z)>r)
    if(mon){
      for(let x=-72;x<720;x+=34)for(let z=-688;z<315;z+=32){
        if((z>-148-x*.48&&x>-36)||rand()<.4)continue
        if(vacant(x,z,46))block(x,z,22+rand()*32+Math.min(67,Math.max(0,-z-.5*x-190)*.42),18+rand()*11,18+rand()*8)
      }
    }else{
      for(let j=0;j<80;j++){
        const x=rand()*1600-700,z=rand()>.5?-230-rand()*300:590+rand()*240
        const h=22+rand()*76
        box(j%2?'Skyline':'Cloud',world,x,ground,z,34,h,30)
        for(let y=5;y<h-3;y+=6)box('Glass',world,x,ground+y,z,34.2,2.5,30.3)
      }
      for(let x=-695;x<880;x+=44)for(const z of [-176,529]){
        if(rand()>.49&&vacant(x,z,45))block(x,z,22+rand()*56,23+rand()*13,25)
      }
      for(let x=327;x<=580;x+=41)for(const z of [19,82,134]){
        if(rand()>.32&&vacant(x,z,51))block(x,z,14+rand()*26,29,23)
      }
    }
  }else{
    const cx=(x0+x1)/2,cz=(z0+z1)/2
    const ridge=Array.from({length:128},(_,j)=>{
      const a=j*Math.PI/64,h=(sha||id==='silverstone'||id==='monza'?23:id==='spa'?135:70)*(1.3+.38*Math.cos(7*a)+.31*Math.sin(13*a)+rand()*.27)
      return [0,1,2].map(k=>new V(cx+Math.cos(a)*((x1-x0)*.72+k*78),ground+(k===0?-12:k===1?h*.52:h),cz+Math.sin(a)*((z1-z0)*.72+k*78)))
    })
    if(fuhd){
      // 多重山脊共用闭合断面。 Closed profiles keep the layered silhouettes continuous.
      const count=640,high=id==='spa'?133:id==='suzuka'?91:id==='barcelona'?74:22
      const contours=Array.from({length:count},(_,i)=>{
        const a=i*Math.PI*2/count
        return Array.from({length:12},(_,j)=>{
          const r=38*j+12*Math.sin(19*a+j*.5)
          const h=high*(1.1+.32*Math.sin(6*a+j*.4)+.18*Math.cos(17*a-j*.2)
            +.1*Math.sin(39*a+j*.67)+.055*Math.sin(81*a)+.052*extra())
          return new V(cx+Math.cos(a)*((x1-x0)*.74+r),
            ground-19+(h+19)*j/11,cz+Math.sin(a)*((z1-z0)*.74+r))
        })
      })
      for(const [i,row] of contours.entries()){
        const next=contours[(i+1)%count]
        for(let j=0;j<11;j++)quad(j<7?'Forest':'Crag',row[j],row[j+1],next[j+1],next[j])
      }
    }else for(const [j,a] of ridge.entries()){
      const b=ridge[(j+1)%ridge.length]
      for(let k=0;k<2;k++)quad(k===0?'Ridge':'Mist',a[k],a[k+1],b[k+1],b[k])
    }
  }
  function fir(p,top,angle){
    const width=top*(.19+.12*extra())
    for(let j=0;j<3;j++){
      const a=angle+j*Math.PI/3
      const point=(s,y)=>p(width*s*Math.cos(a),y,width*s*Math.sin(a))
      quad('Fir',point(-1,-2),point(-1,top),point(1,top),point(1,-2),tex(0,1,1,0))
    }
  }
  function tree(f,x,outer){
    if(ring){
      const top=9+rand()*8+(outer?4:0)
      if(uhd){
        fir((a,b,c)=>f.pos(x+a,b,c),top,rand()*2)
        for(let j=0;j<(outer?5:2);j++){
          const offset=x+Math.sign(x)*(4+extra()*(outer?46:15)),along=extra()*12-6
          if(!clear(f,offset,7))continue
          fir((a,b,c)=>f.pos(offset+a,b,c+along),top*(.60+.66*extra()),extra()*3)
        }
      }
      else{
        const p=(k,r,y)=>f.pos(x+r*Math.cos(k*Math.PI/3),y,r*Math.sin(k*Math.PI/3))
        for(let k=0;k<6;k++)quad(outer?'Deep':'Cedar',p(k,3.6,-2),p(k+1,3.6,-2),p(k+1,.22,top),p(k,.22,top))
      }
      return
    }
    const base=ground-f.p.y-3,height=(mia?7.5:5.6)+rand()*5+(outer?3:0)
    const p=(a,b,c)=>f.pos(x+a,b,c)
    const lean=rand()*1.6-.8
    if(fuhd&&!mia&&!street&&id!=='silverstone'&&(outer||extra()<(id==='spa'?.75:.23))){
      const top=height*(id==='spa'?1.85:1.41)
      beam('Timber',p(0,base,0),p(0,top*.22,0),.14)
      fir(p,top,lean)
      if(outer||id==='spa'){
        for(let j=0;j<(id==='spa'?5:2);j++){
          const offset=x+Math.sign(x)*(6+extra()*34)
          if(!clear(f,offset,7))continue
          const along=extra()*7-3.5
          fir((a,b,c)=>f.pos(offset+a,b,c+along),top*(.52+extra()*.62),extra()*3)
        }
      }
      rand();rand()
      return
    }
    beam('Timber',p(0,base,0),p(lean,height,0),mia?.17:.22)
    if(mia){
      for(let j=0;j<15;j++){
        const angle=2.4*j+lean,u=Math.cos(angle),v=Math.sin(angle),length=2.5+rand()*2.7
        const lift=2.8+rand()*3.1
        const leaf=(t,w)=>p(lean+t*length*u-w*v,height+t*lift-t*t*length*1.32,t*length*v+w*u)
        for(let k=0;k<4;k++){
          const a=k/4,b=a+.25,w=.52*Math.sin(Math.PI*a)+.04,r=.52*Math.sin(Math.PI*b)+.04
          if(uhd)quad('Frond',leaf(a,-w),leaf(b,-r),leaf(b,r),leaf(a,w),tex(0,a,1,b))
          else quad(j%3?'Palm':'Cedar',leaf(a,-w),leaf(b,-r),leaf(b,r),leaf(a,w))
        }
      }
    }else{
      const radius=2.2+rand()*2.32,angle=rand()*6.28
      if(uhd){
        const leafRand=randomStream(Math.round(f.s*749+x*143))
        for(let j=0;j<(outer?4:7);j++){
          const a=angle+j*2.4,u=Math.cos(a),v=Math.sin(a)
          const h=height+radius*(j===0?.52:leafRand()*.78-.46),d=j===0?0:radius*.58
          const r=radius*(j===0?.91:.53+.21*leafRand())
          const branch=p(lean+d*u,h,d*v)
          if(j)beam('Timber',p(lean,height-radius*.92,0),branch,.073)
          for(let k=0;k<2;k++){
            const reach=(side,t)=>vec(branch,[up,(t-.5)*r*1.9],
              [new V(k?u:v,0,k?v:-u),r*side],[new V(k?-v:u,0,k?u:v),(t-.5)*r*.67])
            quad('Canopy',reach(-1,0),reach(-1,1),reach(1,1),reach(1,0),tex(0,1,1,0))
          }
        }
        return
      }
      const rings=[[-1,.13],[-.61,.87],[.13,1],[.75,.63],[1,.08]].map(([y,r])=>
        Array.from({length:7},(_,i)=>{
          const a=angle+i*Math.PI*2/7+y*.31,b=r*radius*(.8+rand()*.4)
          return p(lean+b*Math.cos(a),height+radius*(y+.41*rand()),b*Math.sin(a))
        }))
      const shade=sha?['Deep','Pine','Cedar','Leaf']:['Deep','Cedar','Leaf','Olive']
      const tone=rand()>.5?1:0
      for(let j=0;j<4;j++)for(let k=0;k<7;k++){
        const a=rings[j],b=rings[j+1],l=(k+1)%7
        quad(shade[Math.min(3,Math.max(0,j+tone-(rand()>.48?1:0)))],a[k],b[k],b[l],a[l])
      }
      if(!outer){
        for(let i=0;i<3;i++){
          const a=angle+i*2.094,dx=Math.sin(a)*radius*.81,dz=Math.cos(a)*radius*.81
          const h=height+radius*(rand()-.57),r=radius*(.48+.31*rand())
          const cap=p(lean+dx,h+r,dz),low=p(lean+dx,h-r*.81,dz)
          const ring=Array.from({length:6},(_,j)=>p(lean+dx+Math.cos(j*1.047)*r,h+rand()*r*.55,dz+Math.sin(j*1.047)*r))
          for(let j=0;j<6;j++){
            const b=ring[j],c=ring[(j+1)%6],mid=b.clone().lerp(c,.5)
            quad(shade[2+tone],cap,b,mid,c)
            quad(shade[tone+1],low,c,mid,b)
          }
        }
      }
      const top=rings[4]
      for(let i=1;i<6;i++)quad(shade[3],top[0],top[i],top[i].clone().lerp(top[i+1],.5),top[i+1])
    }
  }
  if(sakhir&&uhd){
    for(let s=-333;s<410;s+=20){
      const f=frame(s),x=47+5*extra()
      const p=(u,y,z)=>f.pos(x+u,y,z)
      const h=7+extra()*5
      beam('Timber',p(0,-3,0),p(1,h,0),.26)
      for(let j=0;j<13;j++){
        const a=j*2.4,len=3+extra()*2
        const leaf=(t,w)=>p(1+len*t*Math.cos(a)+w*Math.sin(a),h+5*t-6*t*t,len*t*Math.sin(a)-w*Math.cos(a))
        for(let i=0;i<4;i++)quad('Frond',leaf(i/4,-.57),leaf(i/4,.57),leaf((i+1)/4,.57),leaf((i+1)/4,-.57),tex(0,i/4,1,(i+1)/4))
      }
    }
  }
  if(!baku&&!sakhir)for(let s=mon?220:210;s<length-225;s+=mon?22:mia?12:ring?13:8){
    const f=frame(s+rand()*5)
    for(const sign of [-1,1]){
      if(mon&&(s>1450||rand()>.38))continue
      if(id==='barcelona'&&s>1070&&s<1390&&sign===1)continue
      if(id==='silverstone'&&rand()<.84)continue
      if(id==='suzuka'&&Math.abs(s-4925)<55)continue
      if(grandstand&&sign===grandstand[1]&&s>grandstand[0]-30&&s<grandstand[0]+270)continue
      if(pit&&sign===pit.side&&s<pit.exit+12)continue
      if(mia&&rand()>.84)continue
      const x=sign*(f.w+limit+6+rand()*(mon?3:11))
      if(clear(f,x,5.4)&&(!mia||Math.abs(f.pos(x).x+90)>116||Math.abs(f.pos(x).z-145)>96))tree(f,x,false)
      if(!mon&&!mia&&rand()<.72){
        const far=x+sign*(13+rand()*25)
        if(clear(f,far,6))tree(f,far,true)
      }
    }
  }
  return finish(track)
}
