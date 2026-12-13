import {deflateSync,crc32} from 'node:zlib'

export function randomStream(seed){
  return ()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296)
}

function word(n){
  const b=Buffer.alloc(4)
  b.writeUInt32BE(n)
  return b
}
function chunk(key,data){
  const body=Buffer.concat([Buffer.from(key),data])
  return Buffer.concat([word(data.length),body,word(crc32(body))])
}
function texture(w,h,pixel,alpha=false){
  const channels=alpha?4:3,row=1+w*channels,raw=Buffer.alloc(row*h)
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const rgb=pixel(x,y)
    for(let c=0;c<channels;c++)raw[row*y+1+channels*x+c]=Math.min(255,Math.max(0,Math.round(rgb[c])))
  }
  const ihdr=Buffer.concat([word(w),word(h),Buffer.from([8,alpha?6:2,0,0,0])])
  return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',ihdr),
    chunk('IDAT',deflateSync(raw)),chunk('IEND',Buffer.alloc(0))])
}

// 周期噪声保证纹理首尾相接。 Periodic noise keeps tiles seamless.
const rand=randomStream(314159)
const grid=Float32Array.from({length:65536},()=>rand()-.5)
const mix=(a,b,t)=>a+(b-a)*t
function noise(x,y,n,m=n){
  x*=n;y*=m
  const i=Math.floor(x),j=Math.floor(y)
  const at=(u,v)=>grid[(u%n)+256*(v%m)]
  return mix(mix(at(i,j),at(i+1,j),x-i),mix(at(i,j+1),at(i+1,j+1),x-i),y-j)
}
const gray=c=>[c,c,c]
const cache=new Map()
export function surface(name){
  if(cache.has(name))return cache.get(name)
  let bytes
  if(name==='masonry'){
    const grain=randomStream(821)
    bytes=texture(1024,1024,(x,y)=>{
      const row=y>>6,u=(x+(row%2)*64)%1024
      const a=noise(x/1024,y/1024,64),b=noise(x/1024,y/1024,15)
      const d=Math.min(u%128,128-u%128,y%64,64-y%64)+a*4
      const stone=214+Math.sin(row*918+(u>>7)*31)*14+31*b+28*a
      return gray((d<1.5?114:d<4?179:stone)+(grain()-.5)*47)
    })
  }else if(name==='road'){
    bytes=texture(1024,512,(x,y)=>{
      const u=x/1024,v=y/512
      const grain=(rand()+rand()-1)*66
      const strata=17*noise(u,v,64)+15*noise(u,v,14)+14*noise(u,v,5)
      const lanes=23*noise(u,v,256,3)+14*noise(u,v,50,2)
      const fade=Math.min(1,Math.min(u,1-u)*12)
      return gray(201+grain+strata+lanes-23*fade-(x%256===0?16:0))
    })
  }else if(name==='rubber'){
    bytes=texture(256,256,(x,y)=>{
      const u=x/256,v=y/256,d=Math.abs(u-.5)*2
      const tread=Math.max(0,1-Math.abs(d-.43)*7)
      const a=(1-d*d)*(37+tread*53+noise(u,v,128,2)*52+noise(u,v,24,4)*39+(rand()-.5)*28)
      return [38,33,33,a]
    },true)
  }else if(name==='net'){
    bytes=texture(128,128,(x,y)=>{
      const k=x%64<2||y%32<2||(x+y)%16===0||(x+128-y)%16===0
      return [53,61,64,k?196:0]
    },true)
  }else if(name==='crowd'){
    const palette=[[246,237,223],[196,42,34],[65,111,161],[240,168,60],[32,44,67],[35,58,77],[228,225,206],[66,77,95]]
    const people=Array.from({length:64},()=>[palette[Math.floor(rand()*palette.length)],rand(),rand(),rand()])
    bytes=texture(1024,48,(x,y)=>{
      const [shirt,size,skin,hat]=people[x>>4],dx=Math.abs(x%16-7.5),dy=y-7-8*size
      if(dx*dx+dy*dy<20)return dy<-1?(hat>.4?[45,46,48]:shirt):[221-80*skin,167-74*skin,120-50*skin]
      if(dy>3&&dx<6.8-Math.max(0,7-dy)*.56)return shirt.map(c=>c*(1-dy*.018+rand()*.14))
      return [31,38,48]
    })
  }else{
    bytes=texture(512,512,(x,y)=>{
      const u=x/512,v=y/512
      const a=noise(u,v,8),b=noise(u,v,35),c=noise(u,v,128)
      if(name==='leaves')return gray(207+a*36+b*81+c*76+(rand()-.5)*44)
      if(name==='grass')return gray(191+a*54+b*39+c*36+60*(rand()-.5)+(x%256<128?8:-8))
      if(name==='grit')return gray(199+a*25+b*27+c*54+99*(rand()-.5))
      if(name==='water')return gray(178+noise(u,v,9,85)*92+noise(u,v,20,190)*82+rand()*25)
      return gray(212+a*21+b*14+c*22+41*(rand()-.5))
    })
  }
  cache.set(name,bytes)
  return bytes
}
