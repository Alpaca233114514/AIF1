// FM · Autumn edition. Coordinates are in atlas pixels, +Z is the nose.
// Pack the two elevations separately so lettering reads from either side.
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v))
const smooth=(a,b,x)=>{
  const t=clamp((x-a)/(b-a),0,1)
  return t*t*(3-2*t)
}
// Two full-resolution flanks fit above the nose. Keep the shoulder wordmark
// in the navy margin above them and the original drawing coordinates below.
const flank=2048,cropX=848,offsetY=136,wordOffset=440
// Three front plate prints occupy the space beside the shoulder wordmark.
const plateX=side=>208+(side+1)*940,plateScaleX=1.7,plateScaleY=1.28
const sidePanel=[1420,376,1420,710]
// Meow's 2:1 WebP is the finished left print, not the full car atlas.
export const panelRect=[sidePanel[0]-cropX,sidePanel[1]+offsetY,sidePanel[2],sidePanel[3]]
export const autumn={
  chassis:'chassis-low',
  width:4096,height:3072,
  // The current race shell comes with separate UV islands, including the
  // small folded lips. Classify entire pieces to keep lettering off the halo
  // and stripes continuous around the sidepod, even on long triangles.
  zones(mesh,islands){
    if(mesh.name!=='BODY_1')return
    const {position:p,uv,normal}=mesh.geometry.attributes
    const find=islands(mesh.geometry),parts=new Map()
    for(let i=0;i<p.count;i++){
      const id=find(i)
      if(!parts.has(id))parts.set(id,{x:0,y:0,z:-Infinity,minZ:Infinity,zone:null})
      const piece=parts.get(id),u=uv.getX(i)*3072,v=uv.getY(i)*2048
      piece.x=Math.max(piece.x,Math.abs(p.getX(i)))
      piece.y=Math.max(piece.y,p.getY(i))
      piece.z=Math.max(piece.z,p.getZ(i))
      piece.minZ=Math.min(piece.minZ,p.getZ(i))
      if(p.getZ(i)>2.05&&p.getY(i)>.235&&Math.abs(p.getX(i))>.6&&
        normal.getX(i)*Math.sign(p.getX(i))<-.85)piece.inward=true
      if(v>260&&v<1260)piece.zone=u>1419?'side':'word'
      else if(v>1280&&u<1880)piece.zone='nose'
      else if(v>1280&&v<1900&&u>2540)piece.zone='front'
      else if(v>1280&&v<1900&&u>1900&&u<2490)piece.zone='rear'
    }
    for(const piece of parts.values()){
      const {x,y,z,minZ}=piece
      // Both skins and the rim of the short, horizontal endplate winglet.
      if(piece.zone==='front'&&minZ>2.06&&z<2.39)piece.zone='winglet'
      else if(piece.zone==='front'&&piece.inward)piece.zone='inner'
      if(piece.zone)continue
      piece.zone=z<-.25&&x<.21&&y>.73?'fin':
        minZ>1.9?'plane':
        minZ>.15&&x>.7&&y<.53?'barge':
        minZ>.28&&y<.7?'word':'trim'
    }
    return i=>parts.get(find(i)).zone
  },
  island({x,y,z},mesh){
    const a=Math.abs(x)
    if(mesh.name==='WING_REAR_2')return 'flap'
    if(mesh.name==='WING_REAR_1')return 'beam'
    if(z < -2.02)return a>.54?'rear':'carbon'
    if(z>1.84 && (a>.16||y<.235))return a>.59 && !mesh.name.startsWith('FRONTWING')?'front':'plane'
    if(z>1.12||z>.54&&y>.55&&a<.25)return 'nose'
    if(z>.29&&a>.47)return 'barge'
    if(z< -1.72 || z>-.32&&y>.75)return 'trim'
    if(z<-.27 && a<.22 && y>.645)return 'fin'
    if(z<-.25 && a<.223 && y>.45)return 'trim'
    if(z>.17&&a<.46)return 'word'
    return 'side'
  },
  project(zone,{x,y,z},s){
    switch(zone){
      case 'side':{
        // Turn the printed band over the curved shoulder before the flat deck.
        const crown=clamp((.365-Math.abs(x))/.19,0,1)*clamp((y-.51)/.11,0,1)
        const u=clamp(1200-z*1000-cropX,16,flank-16)
        const v=clamp(1170-y*1000-225*crown*crown+offsetY,panelRect[1],1228)
        return [s>0?u:flank+u,v]
      }
      case 'word':return [clamp(3570+(.78-z)*s*1080,3090,4070),clamp(1132-y*1000-wordOffset,18,480)]
      case 'fin':return [clamp(820+(-.96-z)*1000,40,1580),clamp(2480+(1.064-y)*1150,2450,3050)]
      case 'nose':{
        // Fade to the navy swatch on the outer radius. Keep the centre
        // linear so the upright number and Japanese lettering stay legible.
        const width=.136+.043*(1-smooth(1,1.5,z))-.023*smooth(2.2,2.7,z)
        const edge=smooth(.67,1,Math.abs(x)/width)
        const tip=1-smooth(.63,.818,z)+smooth(2.54,2.75,z)
        const row=Math.min(350,Math.hypot(820*Math.abs(x)+208*edge,328*tip))
        return [clamp((2.79-z)*810,12,1860),1650+s*row]
      }
      case 'rear':return [clamp(2210+s*(-z-2.357)*850,1930,2480),clamp(1447+(.765-y)*900,1280,2020)]
      case 'inner':case 'front':{
        // Unfold the curved foot into the last third of each plate. A side
        // projection alone doubles the stripe back across the horizontal lip.
        const a=Math.abs(x),bend=smooth(.675,.735,a)
        const row=22+730*(.405-y+bend*(y-.115))+560*Math.max(0,a-.675)
        return [plateX(zone==='inner'?0:s)+(275+(2.204-z)*730)*plateScaleX,row*plateScaleY]
      }
      case 'winglet':return [2562+(2.342-z)*1980,1272+(Math.abs(x)-.66)*1980]
      case 'barge':return [clamp(3590+(.695-z)*940,3110,4070),clamp(1310+(.54-y)*1450,1280,2020)]
      case 'plane':return [2820+x*1190,clamp(2120+(z-1.85)*990,2100,3055)]
      case 'flap':return [740-x*1370,clamp(2096+(.908-y)*3260,2090,2408)]
      default:return [128,86]
    }
  }
}

export const credit='安達としまむら  ©Moke Yuzuhara/Hitoma Iruma 2020'
export const edition='adachi-autumn'

export function drawWrap(image,{scale=1,panel=false}={}){
  const c=document.createElement('canvas')
  c.width=autumn.width*scale;c.height=autumn.height*scale
  const ctx=c.getContext('2d')
  ctx.scale(scale,scale)
  ctx.imageSmoothingQuality='high'
  const navy='#181932',ink='#22243f',blue='#383c62',gold='#ffc56c',red='#ee4559',rose='#ff8291',milk='#fff5da'
  const grad=(x,y,u,v,...colors)=>{
    const g=ctx.createLinearGradient(x,y,u,v)
    colors.forEach((color,i)=>g.addColorStop(i/(colors.length-1),color))
    return g
  }
  const rect=(color,...box)=>{ctx.fillStyle=color;ctx.fillRect(...box)}
  const line=(color,w,d)=>{
    ctx.strokeStyle=color;ctx.lineWidth=w;ctx.stroke(new Path2D(d))
  }
  const shape=(color,d)=>{ctx.fillStyle=color;ctx.fill(new Path2D(d))}
  function label(txt,x,y,w,h,color,font='italic 1000 160px Arial, sans-serif',stroke){
    ctx.save()
    ctx.font=font
    ctx.textAlign='center'
    ctx.textBaseline='alphabetic'
    const m=ctx.measureText(txt)
    ctx.translate(x,y)
    ctx.scale(w/m.width,h/(m.actualBoundingBoxAscent+m.actualBoundingBoxDescent))
    const dy=(m.actualBoundingBoxAscent-m.actualBoundingBoxDescent)/2
    if(stroke){
      ctx.strokeStyle=stroke;ctx.lineWidth=8;ctx.lineJoin='round'
      ctx.strokeText(txt,0,dy)
    }
    ctx.fillStyle=color;ctx.fillText(txt,0,dy)
    ctx.restore()
  }
  const jp='800 152px "Yu Gothic","Noto Serif SC","Microsoft YaHei",sans-serif'
  const wordmark='italic 1000 160px "Arial Black",Arial,sans-serif'
  function tile(x,y,w,h,fn){
    ctx.save()
    ctx.beginPath();ctx.rect(x,y,w,h);ctx.clip()
    ctx.translate(x,y)
    fn()
    ctx.restore()
  }
  // Ginkgo and maple details echo the reference's fallen leaves.
  function leaf(x,y,size,theta,color,ginkgo=false){
    ctx.save();ctx.translate(x,y);ctx.rotate(theta);ctx.scale(size/100,size/100)
    if(ginkgo){
      shape(color,'M0 35Q-8 10 -50 -12Q-58 -26 -46 -27Q-47 -34 -39 -33Q-37 -45 -29 -42Q-20 -50 -12 -48L-2 -21L4 -48Q17 -52 23 -46Q32 -48 36 -39Q48 -40 48 -33Q59 -27 50 -13Q10 7 0 35')
      for(let i=-2;i<=2;i++)line('#fff8df83',1.25,'M0 31 Q'+i*4+' 1 '+i*19+' -35')
    }else{
      shape(color,'M0 -56L9 -30L18 -36L12 -5L31 -23L30 -13L51 -16L42 0L49 4L24 21L28 30L0 25L-28 30L-24 21L-49 4L-42 0L-51 -16L-30 -13L-31 -23L-12 -5L-18 -36L-9 -30Z')
      line('#ffffff70',1.7,'M0 -42V26M-37 -6L0 20L37 -6')
    }
    line(color,3,'M0 24 Q-1 43 8 56')
    ctx.restore()
  }
  function flecks(x,y,w,h,count){
    let n=239
    const rand=()=>((n=Math.imul(n,1664525)+1013904223>>>0)/4294967296)
    for(let j=0;j<count;j++){
      const a=x+rand()*w,b=y+rand()*h,r=rand()**2*5+1
      ctx.fillStyle=j%3?'#fff3bcad':'#fff9ee77'
      ctx.beginPath();ctx.ellipse(a,b,r*.72,r,1.1,0,Math.PI*2);ctx.fill()
    }
  }
  rect(navy,0,0,autumn.width,autumn.height)
  // The two flanks share a single master print. Leave its returns dark at
  // the intake and the suspension, where the body turns away from the camera.
  const center=2050-cropX,top=panelRect[1],span=3072-cropX
  tile(0,0,span,1240,()=>{
    ctx.translate(-cropX,offsetY)
    rect(navy,0,0,3072,1220)
    if(image&&!panel){
      const w=image.naturalWidth||image.width,h=image.naturalHeight||image.height
      const wide=w>h,size=wide?710/h:750*1.215/w
      const x=wide?-w/2:-w*388/750,y=wide?-h/2:-h*382/1334
      // Keep the portrait's aspect ratio. Feather only the margins of the
      // print, so neither face blends with the body colour.
      ctx.save()
      ctx.translate(2050,695)
      ctx.rotate(wide?0:.128)
      ctx.scale(size,size)
      ctx.drawImage(image,x,y)
      const soft=Math.min(w*.145,146/size)
      rect(grad(x,0,x+soft,0,navy,navy+'00'),x-2,y-2,soft+2,h+4)
      rect(grad(x+w-soft,0,x+w,0,navy+'00',navy),x+w-soft,y-2,soft+2,h+4)
      ctx.restore()
      rect(grad(0,436,0,532,navy,navy+'00'),0,436,3072,96)
      rect(grad(0,890,0,1000,navy+'00',navy),0,890,3072,111)
    }else if(!image){
      flecks(1540,457,950,500,138)
      leaf(1696,587,132,-.6,red)
      leaf(2370,762,88,.68,gold,true)
    }
    // One long lower arc carries the front wing colours under the portraits.
    // The thin gold edge and the wider red stroke converge at both ends.
    const sill='M815 676C1250 688 1398 977 1980 977C2524 977 2557 757 3060 582'
    shape(navy,sill+'V1220H815Z')
    shape(grad(1020,0,2880,0,'#ab2041',red,'#ff7484',red,'#ab2041'),
      'M825 706C1246 706 1434 994 1980 994C2508 994 2633 726 3040 636C2638 752 2554 1036 1980 1029C1390 1026 1166 745 825 706')
    line(gold,8,sill)
    shape(milk,'M1038 766C1364 870 1498 1041 1879 1049C1526 1050 1365 919 1038 766')
    shape(milk,'M2116 1042C2450 1027 2600 815 2821 754C2560 889 2458 1049 2116 1042')
    // Let the two clusters taper into the hair and the gold shoulder line.
    shape(grad(1330,749,1647,460,'#9d2348',red,rose),'M1110 830C1454 891 1450 598 1660 494C1460 634 1546 949 1110 830')
    shape(gold,'M1190 807C1436 839 1453 571 1628 494C1442 599 1469 834 1190 807')
    shape(grad(2440,889,2810,496,red,'#ab2448'),'M2324 951C2540 810 2446 573 2816 539C2531 595 2613 855 2324 951')
    shape(gold,'M2466 846C2584 741 2569 580 2840 554C2598 613 2623 734 2466 846')
    rect(navy,0,0,3072,436)
    line(gold,7,'M902 521C1243 476 1462 462 1864 462S2502 458 3004 551')
    flecks(1050,506,509,297,32);flecks(2480,501,344,312,25)
    for(const l of [[1248,607,83,-.6,gold,true],[1347,683,105,.44,red],
      [1482,550,54,-.68,milk,true],[1518,858,119,-.27,gold],[1636,905,66,.52,milk,true],
      [2464,547,78,.94,gold,true],[2433,736,87,-.41,red],[2371,914,80,.5,gold,true],
      [2633,715,95,.65,milk],[2736,641,51,-.12,gold,true]])leaf(...l)
    rect(grad(901,0,1194,0,navy,navy+'00'),0,0,1194,1220)
    rect(grad(2692,0,2888,0,navy+'00',navy),2692,0,380,1220)
    if(image&&panel)ctx.drawImage(image,...sidePanel)
    if(!image){
      label('00',2050,695,455,287,milk)
      label('安達としまむら',2050,904,430,55,gold,jp)
    }
  })
  // Use exactly the same reading direction in the studio and in the
  // exported 2:1 print. The UV of the opposite flank already runs backwards.
  tile(flank,top,flank,720,()=>{
    ctx.translate(2*center,0)
    ctx.scale(-1,1)
    ctx.drawImage(c,0,top*scale,span*scale,720*scale,0,0,span,720)
    const start=panelRect[0],end=start+panelRect[2]
    rect(grad(end,0,span,0,navy+'00',navy),end,0,flank,720)
    rect(grad(2*center-flank+48,0,start,0,navy,navy+'00'),0,0,start,720)
  })
  // Shoulder wordmark.
  tile(3072,0,1024,496,()=>{
    ctx.translate(0,-wordOffset)
    rect(navy,0,0,1024,1220)
    shape(gold,'M94 580Q472 471 884 554Q488 492 94 580')
    label('adachi',492,662,365,90,milk,wordmark)
    shape(red,'M70 876Q282 793 937 755C626 796 402 797 70 876')
    shape(gold,'M188 891Q422 813 766 810Q380 841 188 891')
    leaf(228,731,54,-.7,gold,true)
  })
  // Nose. Face the number towards the front of the car.
  tile(0,1250,1880,800,()=>{
    rect(milk,0,0,1880,800)
    for(const s of [1,-1]){
      ctx.save();ctx.translate(0,400);ctx.scale(1,s)
      // The hatch shares a stepped edge with the navy shoulder on the shell.
      shape(navy,'M0 102Q975 33 1900 151V420H0Z')
      shape(red,'M0 103Q724 0 1900 117L1800 161Q710 31 0 115Z')
      line(gold,10,'M0 141Q701 19 1900 183')
      shape(red,'M1002 155L1825 259L1347 239Z')
      ctx.restore()
    }
    leaf(287,393,108,1.01,red);leaf(359,356,47,1.35,gold,true)
    ctx.save();ctx.translate(575,400);ctx.rotate(Math.PI/2)
    label('00',0,0,117,150,navy);ctx.restore()
    label('安達としまむら',1010,398,474,51,navy,jp)
    leaf(1315,415,76,1.86,red);leaf(1378,341,51,.6,gold,true)
    label('adachi',1475,398,160,46,ink,wordmark)
  })
  tile(1900,1240,620,815,()=>{
    rect(ink,0,0,620,815)
    shape(red,'M0 576C284 558 441 427 620 253V439C453 553 179 635 0 635Z')
    shape(gold,'M4 559C291 529 454 397 620 251C495 371 309 544 4 559')
    shape(milk,'M23 664Q410 572 620 454V527Q322 641 23 664')
    line(gold,11,'M0 48L620 30')
    label('00',300,204,266,159,milk)
    label('adachi',300,332,207,45,gold,wordmark)
    leaf(198,446,103,.66,red);leaf(286,395,49,-.5,gold,true)
  })
  for(const side of [1,0,-1])tile(plateX(side),0,550*plateScaleX,385*plateScaleY,()=>{
    ctx.scale(plateScaleX,plateScaleY)
    rect(grad(30,0,90,270,blue,ink,navy),0,0,550,405)
    // The upper pinstripe follows the rise of the plate. Keep the logo below
    // the winglet and the long ribbon unbroken around the rolled edge.
    shape(red,'M30 157C211 82 264 16 470 23L470 38C300 26 210 84 30 157')
    shape(gold,'M43 161C202 95 305 27 460 47C305 36 202 99 43 161')
    shape(grad(0,310,444,230,'#ae2447',red,'#f65d6a'),'M0 251C257 195 383 248 525 82L560 133V406H0Z')
    shape(navy,'M0 262C132 242 363 333 550 182V410H0Z')
    shape(milk,'M15 265C262 258 333 326 550 161L550 211C351 314 204 270 15 265')
    shape(gold,'M6 242C143 179 355 258 495 104C364 270 146 190 6 242')
    shape(red,'M64 364Q293 349 548 244L560 405H0Z')
    line(gold,4,'M111 342Q294 332 514 243')
    if(side){
      ctx.save();ctx.translate(144,176);ctx.scale(side,1)
      label('FM',0,0,120,39,milk,wordmark)
      ctx.restore()
      leaf(258,162,54,.58,red)
      leaf(403,83,32,.94,gold,true)
    }else{
      leaf(294,95,70,.58,red)
      leaf(369,83,37,.94,gold,true)
    }
  })
  tile(3090,1245,1004,810,()=>{
    rect(navy,0,0,1004,810)
    shape(grad(325,610,963,358,'#ac2345',red),'M305 623C514 608 651 369 1004 431V520C721 426 607 684 305 688Z')
    shape(gold,'M300 593C525 579 608 350 986 405C637 379 522 599 300 593')
    shape(milk,'M335 708C636 668 773 419 1004 548C793 474 653 713 335 708')
    leaf(429,386,129,.45,red);leaf(556,438,70,1.05,gold,true)
  })
  // Rear flap reads from the chase camera, including the moving aero surface.
  tile(0,2080,1570,346,()=>{
    rect(navy,0,0,1570,346)
    line(gold,12,'M0 30H1570')
    line(red,43,'M0 307H1570')
    label('安達としまむら',740,155,778,158,milk,jp)
    for(const x of [251,1233]){
      leaf(x,159,158,x<300?-.46:.46,red)
      leaf(x+(x<300?-107:107),112,82,.32,gold,true)
    }
  })
  tile(0,2440,1600,632,()=>{
    rect(navy,0,0,1600,632)
    shape(milk,'M174 303C508 208 760 151 1241 339C750 206 497 264 174 303')
    shape(grad(216,0,1065,0,'#bd2143',red,rose),'M129 406C440 252 792 184 1328 392C843 266 582 316 320 427Z')
    shape(gold,'M367 403C625 305 821 287 1262 406C865 323 639 321 367 403')
    leaf(481,187,122,-.62,red);leaf(617,209,67,.51,gold,true)
    rect(grad(176,0,298,0,navy,navy+'00'),0,0,298,510)
    rect(grad(0,365,0,411,navy+'00',navy),0,365,1600,267)
  })
  tile(1660,2070,2430,1002,()=>{
    rect(ink,0,0,2430,1002)
    for(const s of [-1,1]){
      ctx.save();ctx.translate(1160,0);ctx.scale(s,1)
      shape(grad(0,922,810,464,'#ad2142',red,'#ff6675'),'M0 697C351 616 562 355 832 374L832 630Q393 805 0 892Z')
      shape(milk,'M0 645C340 550 558 276 846 360C567 340 377 591 0 676Z')
      shape(gold,'M0 895C364 834 510 697 839 632C565 708 400 845 0 907Z')
      shape(navy,'M202 772Q612 635 830 466V646Q572 637 202 772')
      line(gold,6,'M253 778Q597 666 831 500')
      leaf(577,322,90,.66,gold,true)
      ctx.restore()
    }
  })
  // A shared top projection for the two flicks. The gold keyline turns up
  // at the outboard edge, independent of the lettering on the vertical plate.
  tile(2530,1240,550,550,()=>{
    ctx.scale(1.25,1.25)
    rect(grad(0,0,384,395,ink,navy,'#292b53'),0,0,440,440)
    shape(grad(80,390,402,170,'#ae2143',red,rose),'M0 357C171 349 287 307 440 38V440H0Z')
    shape(milk,'M58 402Q324 369 439 178V278Q296 405 58 402')
    line(gold,7,'M9 334C243 322 298 215 420 21')
    leaf(165,171,166,.93,red)
    leaf(266,104,70,-.43,gold,true)
  })
  return c
}
