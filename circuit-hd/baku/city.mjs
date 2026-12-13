import {Vector3 as V} from 'three'

export function bakuCity({frame,frames,world,ground,box,beam,quad,lettering,tree,block,rand,uhd}){
  const tau=Math.PI*2
  const vacant=(p,r)=>frames.every(f=>Math.abs(f.p.x-p.x)>r+8||Math.hypot(f.p.x-p.x,f.p.z-p.z)>r+f.w+1.5)
  const oriented=(x,z,a)=>({pos:(u,h,v)=>new V(x+u*Math.cos(a)-v*Math.sin(a),h,z+u*Math.sin(a)+v*Math.cos(a))})
  // 城墙按街角折线砌筑，圆塔展开贴图。 Unroll the masonry around each bastion.
  function tower(x,z,r,h){
    const n=uhd?96:32,at=(i,r,y)=>new V(x+Math.cos(i*tau/n)*r,y,z+Math.sin(i*tau/n)*r)
    function ring(key,y,top,a,b){
      for(let i=0;i<n;i++){
        const u=i*6/n,v=(i+1)*6/n
        quad(key,at(i,a,y),at(i,b,top),at(i+1,b,top),at(i+1,a,y),
          [u,y/5.6,u,top/5.6,v,top/5.6,v,y/5.6])
      }
    }
    ring('Limestone',ground,h-1.5,r+.42,r)
    ring('Sand',h-1.5,h-1.1,r,r+.43)
    ring('Turret',h-1.1,h,r+.43,r+.43)
    if(uhd){
      ring('Stone',h-1.72,h-1.62,r+.06,r+.21)
      ring('Sand',h-1.62,h-1.35,r+.21,r+.21)
      ring('Stone',h-.1,h+.03,r+.48,r+.48)
    }
    for(let i=0;i<n;i++){
      const a=i*tau/n,f=oriented(x,z,a)
      quad('Sand',at(i,r+.43,h),at(i+1,r+.43,h),at(i+1,.01,h),at(i,.01,h))
      if(i%(n/16)===0){
        box('Turret',f,r,h,0,.86,1.16,r*.22)
        box('Sand',f,r,h+1.16,0,.92,.13,r*.22+.09)
        box('Stone',f,r+.12,h-1.88,0,.58,.56,.36)
      }
      if(i%(n/8)===0)for(const y of [h-4.3,h-8.4]){
        box('DarkGlass',f,r+.13,y,0,.23,1.17,.19)
        box('Stone',f,r+.21,y+1.17,0,.16,.12,.48)
      }
    }
  }
  const walls=[[-1214,500,12],[-1230,452,13],[-1249,403,14],[-1262,401,14],
    [-1293,387,16],[-1338,387,18],[-1357,346,20],[-1374,326,22],[-1432,346,25]]
  for(let i=1;i<walls.length;i++){
    const [x,z,h]=walls[i-1],[xx,zz,hh]=walls[i],len=Math.hypot(xx-x,zz-z)
    const f=oriented((x+xx)/2,(z+zz)/2,Math.atan2(x-xx,zz-z)),roof=(h+hh)/2
    box('Limestone',f,0,ground,0,3.2,roof-ground,len+.4)
    box('Sand',f,0,roof-.65,0,3.63,.24,len+.4)
    for(let j=-len/2+1;j<len/2;j+=1.94){
      box('Turret',f,0,roof,j,3.18,1,.98)
      box('Sand',f,0,roof+1,j,3.28,.11,1.05)
    }
  }
  for(const i of [1,2,4,5,7]){
    const [x,z,h]=walls[i]
    tower(x,z,i===2?5.55:4.3,h+(i===2?6:4))
  }
  function flag(f,x,y,z){
    box('Alloy',f,x,y,z,.085,6,.085)
    for(let i=0;i<12;i++){
      const p=(j,k)=>f.pos(x+j*.28,y+5.94-k*.53+.09*Math.sin(j*.7),z+.29*Math.sin(j*.7))
      for(const [k,key] of ['Blue','Red','Tree'].entries())quad(key,p(i,k),p(i+1,k),p(i+1,k+1),p(i,k+1))
    }
  }
  flag(world,-1249,17,403)
  for(let x=-1360;x<=-1260;x+=19)for(let z=413;z<=505;z+=22){
    if(!vacant(new V(x,0,z),18))continue
    const h=7+rand()*6
    box('Sand',world,x,ground,z,16,h-ground,18)
    box('Stone',world,x,h,z,16.4,.32,18.4)
    box('Cloud',world,x-3,h,z,7,1.35,8)
  }
  for(const s of [2752,2773,2798,2813,2829])tree(frame(s),19,false)
  // 古城对街的窗楣、挑廊和铁栏杆。 Projecting balconies face the castle.
  function facade(f,x,w,floors,key){
    const side=Math.sign(x),front=x-side*6,base=ground-f.p.y,h=4.6+floors*3.65
    const trim=(c,u,y,z,d,b,l)=>box(c,f,front-side*u,y,z,d,b,l)
    box(key,f,x,base,0,12,h-base,w)
    for(const y of [4.1,h-.5,h])trim('Cloud',.1,y,0,.85,.32,w+.27)
    box('Sand',f,x,h,0,12.7,.38,w+.38)
    for(let z=-w/2+1.6;z<w/2;z+=3.25){
      trim('DarkGlass',0,.12,z,.17,3.55,2.3)
      trim('Cloud',.14,3.55,z,.42,.23,2.7)
      for(let i=0;i<floors;i++){
        const y=4.6+i*3.65
        trim('Cloud',.02,y,z,.28,2.75,1.7)
        trim(i%2?'Glass':'DarkGlass',.17,y+.1,z,.09,2.45,1.34)
        trim('Stone',.25,y,z,.1,2.55,.07)
        if(uhd){
          trim('Stone',.26,y+1.74,z,.12,.072,1.38)
          trim('Sand',.29,y+.03,z,.48,.1,1.65)
          for(const sign of [-1,1])trim('Trim',.24,y,z+sign*.69,.12,2.59,.064)
        }
        trim('Cloud',.2,y+2.75,z,.52,.2,2)
        if(i===1||i===0){
          trim('Sand',.62,y-.1,z,1.54,.22,2.84)
          trim('Panel',1.33,y+1,z,.065,.09,2.8)
          for(let j=-5;j<=5;j++)trim('Panel',1.33,y,z+j*.27,.045,1,.045)
          for(const end of [-1,1])trim('Panel',.72,y+1,z+end*1.36,1.3,.08,.09)
        }
      }
    }
  }
  for(const s of [2580,2604,2628,2652,2676,2772,2795,2818,2865,2890]){
    const f=frame(s),x=-(f.w+11.5)
    if(vacant(f.pos(x),9))facade(f,x,22.7,s===2772?2:3,s%3?'Stone':'Cloud')
  }
  for(const s of [2618,2651,2681,2706,2850,2885])tree(frame(s),-9.8,false)
  const end=oriented(-1242,379.5,.06)
  for(let i=-1;i<=1;i++)facade({...end,p:new V(0,0,0),pos:(x,y,z)=>end.pos(z+i*20,y+3.8,-x)},6,19.8,3,i?'Stone':'Sand')
  for(let s=2730;s<=2756;s+=1.5){
    const f=frame(s)
    box('Blue',f,-f.w-.99,-.22,0,.34,1.57,1.55)
  }
  const sign=frame(2743)
  box('Panel',sign,-6,1.48,0,.24,1.6,11)
  const face={pos:(x,y,z)=>sign.pos(-5.84-z,y,x)}
  lettering(face,'BAKU',0,1.81,0,.98)
  for(const z of [-4,4])for(let i=0;i<3;i++){
    const p=(x,y)=>face.pos(z+x,y,-.08)
    beam('Grid',p(i*.48,1.83),p(i*.48+.45,2.28),.085)
    beam('Grid',p(i*.48+.45,2.28),p(i*.48,2.73),.085)
  }
  // 滨海大道外缘与里海。 Keep the waterfront outside the racing line.
  const shore=[[-1810,1850],[-1370,1100],[-1080,795],[-965,582],[-718,412],[600,-135],[1250,-420]]
  for(let i=1;i<shore.length;i++){
    const [x,z]=shore[i-1],[xx,zz]=shore[i]
    const p=(x,z)=>new V(x,ground+.18,z)
    quad('Caspian',p(x,z),p(x,2500),p(xx,2500),p(xx,zz))
    beam('Stone',p(x,z),p(xx,zz),.62)
  }
  for(let s=345;s<5760;s+=37){
    if(s>2520&&s<2950)continue
    const f=frame(s)
    for(const side of [-1,1]){
      const x=side*(f.w+19)
      if((s>4150&&side===-1)||rand()<.28){
        if(vacant(f.pos(side*15),5))tree(f,side*15,false)
      }else if(vacant(f.pos(x),15)){
        const h=12+rand()*18,base=ground-f.p.y
        box(rand()>.5?'Cloud':'Stone',f,x,base,0,16,h-base,29)
        box('Roof',f,x,h,0,17,.48,30)
        for(let y=3;y<h-1;y+=3.6)box('Glass',f,x-side*8,y,0,.28,1.8,27)
        for(let j=-12;j<=12;j+=4)box('Sand',f,x-side*8.1,0,j,.25,h,1.3)
      }
    }
  }
  for(let x=-1900;x<410;x+=85)for(let z=-484;z<490;z+=84){
    if(rand()<.64||z>170-.43*x||!vacant(new V(x,0,z),72))continue
    block(x,z,19+rand()*32,31,28)
  }
  // 三座曲面塔楼的分层玻璃幕墙。 Tapered glass bands form the three Flame Towers.
  for(const [x,z,h,lean] of [[-2090,1190,182,-38],[-2020,1256,165,47],[-2130,1310,154,33]]){
    const point=(j,t)=>{
      const a=tau*j/24,k=Math.sqrt(1-t*t)
      return new V(x+lean*t**3+34*Math.cos(a)*k,ground+t*h,z+22*Math.sin(a)*k)
    }
    for(let j=0;j<24;j++)for(let floor=0;floor<40;floor++){
      const a=floor/40,b=a+.023,c=a+.025
      quad(j%4?'Glass':'Blue',point(j,a),point(j,b),point(j+1,b),point(j+1,a))
      quad('Rib',point(j,b),point(j,c),point(j+1,c),point(j+1,b))
    }
  }
  for(let s=-160;s<177;s+=42)flag(frame(s),-25,13,0)
}
