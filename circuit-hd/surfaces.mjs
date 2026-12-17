import {texture} from './png.mjs'


export function randomStream(seed){
  return ()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296)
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
  if(name==='yasWindows'){
    // 窗灯随立面纹理一起缩小，避免亚像素灯线跳闪。 Mip-filter windows with the facade at distance.
    const random=randomStream(4370)
    const suites=Array.from({length:32*16},()=>random())
    const windows=Array.from({length:32*64},()=>random())
    bytes=texture(512,512,(x,y)=>{
      const suite=suites[(y>>4)*16+(x>>5)]
      const value=windows[(y>>4)*64+(x>>3)]
      const edge=Math.min(x%8,7-x%8,y%16-2,13-y%16)
      const light=Math.min(1,Math.max(0,(edge+.5)/2))*(suite>.55?1:.08)
      const c=(58+55*value)*light
      return suite>.86?[10+c,16+c*.82,26+c*.54]:[10+c*.57,16+c*.81,26+c]
    })
  }else if(name==='fir'){
    const seed=randomStream(937)
    bytes=texture(384,768,(x,y)=>{
      const u=x/384,v=y/768,t=Math.abs(u*2-1)
      const a=noise(u,v,18,38),b=noise(u,v,94,128)
      const tier=Math.sin(85*v-8*t+4*a+9*Math.sin(v*6))
      const spread=(.05+.86*v)*(.84+.14*tier+.38*a+.31*b)
      const c=1.13+.27*tier+.76*a+.81*b+.28*seed()-.27*v
      return [54*c,81*c,57*c,255*Math.min((spread-t)*24,(.96-v+.08*a+.09*b)*29)]
    },true)
  }else if(name==='tuft'){
    const seed=randomStream(484)
    const blades=Array.from({length:110},()=>[.09+seed()*.82,.08+seed()*.75,seed()*.18-.05,.65+seed()*.65])
    bytes=texture(256,64,(x,y)=>{
      const u=x/256,v=y/64
      let c=0
      for(const [base,tip,bend,tone] of blades){
        if(v>tip&&Math.abs(u-base-bend*(1-v)**2)<.003+.008*(v-tip))c=tone*(1.52-v)
      }
      return [130*c,144*c,71*c,c?255:0]
    },true)
  }else if(name==='canopy'){
    const leaf=randomStream(612)
    bytes=texture(512,512,(x,y)=>{
      const u=x/512,v=y/512
      const broad=noise(u,v,9),clump=noise(u,v,22),fine=noise(u,v,93,122)
      const d=1-Math.hypot(2*u-1,2*v-1)
      const density=d+.45*broad+.33*clump+.44*fine+leaf()*.15
      const c=(1.11-.58*v+.65*broad+.74*clump+fine*.83+.33*leaf())
      return [55*c,85*c,45*c,Math.min(d*30,density*7-.98)*255]
    },true)
  }else if(name==='frond'){
    bytes=texture(256,512,(x,y)=>{
      const u=Math.abs(x-128)/128,v=y/512
      const rib=(v*35-u*(1+2*v)+5)%1
      const c=.79+rib*.42+.24*noise(u,v,14,90)
      return [91*c,127*c,51*c,u<.037||rib>.11+u*.24&&u<.96?255:0]
    },true)
  }else if(name==='kerb'){
    bytes=texture(128,32,(x,y)=>gray(175+50*noise(x/128,y/32,56,17)+40*Math.sin(y*.53)))
  }else if(name==='facade'){
    bytes=texture(1024,640,(x,y)=>{
      const u=x%256,v=y%320,i=(x>>8)+4*Math.floor(y/320)
      const shade=14*noise(x/1024,y/640,93,64)
      if(v<10)return gray(126+shade)
      if(v<49||v>256||u<16||u>239)return gray(219+shade-68*Math.exp(-v/28))
      if(v>247)return gray(246)
      if(u<22||u>233||v<58||Math.abs(u-128)<3||Math.abs(v-103)<3)return gray(126+shade)
      const blind=v<[80,143,212,114,60,152,95,189][i]
      const c=blind?152+(v%6)*5:98-v*.29+15*Math.sin(i*74)+shade
      return [c*.76,c,c*1.18]
    })
  }else if(name==='spectators'){
    const seat=randomStream(743)
    const colors=[[220,42,44],[232,136,36],[232,229,204],[51,108,159],[27,48,73],[47,123,118]]
    const rows=Array.from({length:56},()=>({
      shirt:colors[Math.floor(seat()*colors.length)],skin:seat(),cap:seat()>.44,
      height:seat()*13,lean:seat()*6-3,empty:seat()<.09
    }))
    bytes=texture(1792,80,(x,y)=>{
      const {shirt,skin,cap,height,lean,empty}=rows[x>>5]
      const dy=y-16-height,dx=x%32-15.5-lean*(1-y/80)
      if(!empty){
        const tone=[226-87*skin,175-89*skin,138-70*skin]
        if(cap&&Math.abs(dx)<10&&dy>-10&&dy<-5)return shirt
        if((dx/7)**2+(dy/10)**2<1)return dy<-4?[52,39,32]:tone
        if(dy>7&&Math.abs(dx)<Math.min(14,5+(dy-7)*1.25)){
          if(dy<11&&Math.abs(dx)<4)return tone
          return shirt.map(c=>c*(1.21-y*.009+dx*.013+(seat()-.5)*.13))
        }
      }
      return y>38?[40,53,70]:[18,25,36]
    })
  }else if(name==='tarmac'){
    const pebble=randomStream(1445)
    bytes=texture(2048,1024,(x,y)=>{
      const u=x/2048,v=y/1024
      const stone=pebble()+pebble()-1
      const lanes=32*noise(u,v,185,4)+17*noise(u,v,56,2)
      const shoulder=Math.max(0,1-9*Math.min(1-u,u))
      const joint=x%512<2?23:0
      const c=168+stone*62+23*noise(u,v,118,75)+17*noise(u,v,8)+lanes-joint
      return gray(c+shoulder*(9-80*(pebble()<.18)))
    })
  }else if(name==='masonry'){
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
