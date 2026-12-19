// FM · Autumn edition. Coordinates are in atlas pixels, +Z is the nose.
// Size text and numbers separately on the two sides so the lettering never mirrors.
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v))
const smooth=(a,b,x)=>{
  const t=clamp((x-a)/(b-a),0,1)
  return t*t*(3-2*t)
}
export const autumn={
  chassis:'chassis-low',
  width:4096,height:3072,
  // The current race shell comes with separate UV islands, including the
  // small folded lips. Classify entire pieces to keep lettering off the halo
  // and stripes continuous around the sidepod, even on long triangles.
  zones(mesh,islands){
    if(mesh.name!=='BODY_1')return
    const {position:p,uv}=mesh.geometry.attributes
    const find=islands(mesh.geometry),parts=new Map()
    for(let i=0;i<p.count;i++){
      const id=find(i)
      if(!parts.has(id))parts.set(id,{x:0,y:0,z:-Infinity,minZ:Infinity,zone:null})
      const piece=parts.get(id),u=uv.getX(i)*3072,v=uv.getY(i)*2048
      piece.x=Math.max(piece.x,Math.abs(p.getX(i)))
      piece.y=Math.max(piece.y,p.getY(i))
      piece.z=Math.max(piece.z,p.getZ(i))
      piece.minZ=Math.min(piece.minZ,p.getZ(i))
      if(v>260&&v<1260)piece.zone=u>1419?'side':'word'
      else if(v>1280&&u<1880)piece.zone='nose'
      else if(v>1280&&v<1900&&u>2540)piece.zone='front'
      else if(v>1280&&v<1900&&u>1900&&u<2490)piece.zone='rear'
    }
    for(const piece of parts.values()){
      const {x,y,z,minZ}=piece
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
        return [clamp(1200-z*1000,12,3050),1170-y*1000-225*crown*crown]
      }
      case 'word':return [clamp(3570+(.78-z)*s*1080,3090,4070),clamp(1132-y*1000,18,1190)]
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
      case 'front':return [clamp(2800+s*(2.226-z)*910,2550,3050),clamp(1470+(.226-y)*1390,1305,2010)]
      case 'barge':return [clamp(3590+s*(.695-z)*940,3110,4070),clamp(1310+(.54-y)*1450,1280,2020)]
      case 'plane':return [2820+x*1190,clamp(2120+(z-1.85)*990,2100,3055)]
      case 'flap':return [740-x*1370,clamp(2096+(.908-y)*3260,2090,2408)]
      default:return [128,86]
    }
  }
}

export const credit='安達としまむら  ©Moke Yuzuhara/Hitoma Iruma 2020'
export const edition='adachi-autumn'
// The garage uses a portrait. Meow loads only the 2:1 side panel exported by
// the garage, so other liveries keep their regular WebP asset contract.
export const panelRect=[1420,376,1420,710]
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
  tile(0,0,3072,1220,()=>{
    rect(grad(0,260,360,1150,ink,blue,navy),0,0,3072,1220)
    shape(milk,'M0 295L1155 375Q1825 338 2460 20H3072V422L1570 524L0 525Z')
    shape(red,'M0 235L1030 346Q1540 400 2510 32L1830 335L1020 426L0 339Z')
    shape(gold,'M0 357L810 430L1430 398L840 451Z')
    shape(red,'M0 695L1178 752Q1450 725 1850 391L1600 837L854 883Z')
    shape(gold,'M0 693L1216 730L1515 627L1203 760Z')
    shape(milk,'M0 774L1126 879L1482 824L1181 936L0 880Z')
    shape('#b72d52','M0 1100L1285 985L1910 679L2165 397L3072 332L3072 1220L0 1220Z')
    // Preserve the supplied portrait's aspect ratio. A small rotation aligns the
    // eyes with the shoulder of the sidepod. No regenerated or stretched faces.
    if(image&&!panel){
      ctx.save()
      ctx.translate(2050,695)
      ctx.rotate(.155)
      const w=image.naturalWidth||image.width,h=image.naturalHeight||image.height
      // Center wide AI wraps, retain the portrait crop. 横图居中，竖图沿用原构图。
      const wide=w>h
      const size=wide?710/h:750*1.235/w
      ctx.scale(size,size)
      ctx.drawImage(image,wide?-w/2:-w*388/750,wide?-h/2:-h*382/1334)
      ctx.restore()
    }else{
      rect(ink,1480,401,1140,624)
      flecks(1540,457,950,500,152)
      label('00',2050,695,455,287,milk)
      label('安達としまむら',2050,904,430,55,gold,jp)
      leaf(1783,573,161,-.6,red)
      leaf(2290,817,96,.68,gold,true)
    }
    shape(grad(0,430,0,1070,ink,navy),'M1450 0H3072V310L2550 440Q2360 390 2130 402L1832 319Q1520 425 1481 578L1620 430L1452 909L1360 920Z')
    shape(red,'M1210 971Q1410 849 1594 475Q1534 725 1413 894L1607 812L1389 1031Z')
    shape(gold,'M973 1024Q1346 991 1575 573Q1420 1012 973 1024')
    shape(navy,'M2510 192L3072 0V1220H2265Q2457 945 2461 797L2423 868L2486 426Z')
    shape(red,'M2420 996Q2465 846 2479 674L2740 431L2648 626L3072 397L3072 754L2464 1052Z')
    shape(gold,'M2415 950L2605 589L2564 780L2778 621L2677 771Z')
    shape(navy,'M0 1110L1270 984Q1394 984 1598 965T1974 996Q2355 1048 2584 793L3072 605V1220H0Z')
    line(gold,10,'M0 1088L1270 980Q1394 980 1598 961T1974 992Q2355 1044 2584 789L3072 601')
    line(rose,24,'M0 1134L1310 1014Q1497 965 1983 1026T2558 890L3072 711')
    line(milk,13,'M0 1190L1649 1015L1106 1107Z')
    flecks(930,415,600,567,66);flecks(2480,357,431,640,60)
    for(const l of [[1220,590,120,-.66,red],[1326,521,96,.92,gold,true],[1365,678,45,.3,milk],[1480,427,89,.79,gold],[1473,796,114,-.57,milk,true],[1532,894,64,1.1,red],[1589,948,108,-.85,gold],[2440,552,104,-.9,gold,true],[2471,789,119,.61,red],[2400,917,155,.7,gold,true],[2553,497,143,.12,red],[2615,770,139,1.04,milk],[2753,625,69,2.8,gold,true],[2731,491,97,.57,milk],[1072,566,60,1,gold,true]])leaf(...l)
    shape(navy,'M0 1060L1045 1001L1650 1087L1910 1074L2240 1093L3072 974V1220H0Z')
    rect(navy,0,0,3072,464)
    line(gold,8,'M0 480H1300L1540 462H2600L2940 511H3072')
    rect(grad(850,0,1180,0,navy,navy+'00'),0,0,1180,1220)
    if(panel&&image)ctx.drawImage(image,...panelRect)
  })
  // Shoulder wordmark.
  tile(3072,0,1024,1220,()=>{
    rect(navy,0,0,1024,1220)
    line(gold,7,'M120 568Q520 483 896 553')
    label('adachi',492,662,365,90,milk,wordmark)
    shape(red,'M89 873L923 756L725 801L460 807Z')
    shape(gold,'M188 883L763 812L439 867Z')
    leaf(789,617,100,.37,red);leaf(228,731,54,-.7,gold,true)
  })
  // Nose. Face the number towards the front of the car.
  tile(0,1250,1880,800,()=>{
    rect(milk,0,0,1880,800)
    for(const s of [1,-1]){
      ctx.save();ctx.translate(0,400);ctx.scale(1,s)
      shape(ink,'M0 102Q975 33 1900 151V420H0Z')
      shape(red,'M0 103Q724 0 1900 117L1800 161Q710 31 0 115Z')
      line(gold,10,'M0 141Q701 19 1900 183')
      shape(red,'M1002 155L1825 259L1347 239Z')
      ctx.restore()
    }
    leaf(287,393,108,1.01,red);leaf(359,356,47,1.35,gold,true)
    ctx.save();ctx.translate(575,400);ctx.rotate(Math.PI/2)
    label('00',0,0,132,165,navy);ctx.restore()
    label('安達としまむら',1010,398,474,51,navy,jp)
    leaf(1315,415,76,1.86,red);leaf(1378,341,51,.6,gold,true)
    label('adachi',1475,398,160,46,ink,wordmark)
  })
  tile(1900,1240,620,815,()=>{
    rect(ink,0,0,620,815)
    shape(red,'M0 824L620 250V744L0 820Z')
    shape(gold,'M0 639L620 261V304L0 749Z')
    shape(milk,'M0 764Q343 667 620 408V829H0Z')
    line(gold,11,'M0 48L620 30')
    label('00',300,204,266,159,milk)
    label('adachi',300,332,207,45,gold,wordmark)
    leaf(157,461,122,.66,red);leaf(243,397,73,-.5,gold,true)
  })
  tile(2530,1240,550,810,()=>{
    rect(ink,0,0,550,810)
    shape(red,'M0 704L550 287V700L0 812Z')
    shape(gold,'M0 780L550 482V536L0 815Z')
    label('FM',256,279,166,62,milk)
    leaf(404,231,81,.4,red)
    line(gold,11,'M0 407L550 272')
    shape(red,'M0 513L550 238V365L0 543Z')
  })
  tile(3090,1245,1004,810,()=>{
    rect(navy,0,0,1004,810)
    shape(red,'M0 693L1004 120V810H0Z')
    shape(gold,'M0 678L1004 110L907 182Z')
    shape(milk,'M0 788L1004 440V810H0Z')
    leaf(487,361,209,.8,gold);leaf(394,483,111,-.25,milk,true)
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
    rect(ink,0,0,1600,632)
    shape(milk,'M0 0H1600V138L0 460Z')
    shape(red,'M0 393L1600 58V193L0 463Z')
    line(gold,11,'M0 496L1600 216')
    leaf(605,242,137,-.58,red);leaf(906,293,103,.4,milk,true)
    leaf(762,289,65,.44,gold,true)
    rect(grad(176,0,311,0,navy,navy+'00'),0,0,311,510)
    rect(navy,0,396,1600,236)
  })
  tile(1660,2070,2430,1002,()=>{
    rect(ink,0,0,2430,1002)
    for(const s of [-1,1]){
      ctx.save();ctx.translate(1160,0);ctx.scale(s,1)
      shape(red,'M34 623L1160 92L1160 578L0 867Z')
      shape(milk,'M0 664L1160 74V212L0 695Z')
      shape(gold,'M0 912L1160 581V629L0 920Z')
      line(rose,12,'M0 743L1160 326')
      leaf(623,534,174,-.4,gold);leaf(799,428,134,1.1,milk,true)
      leaf(939,292,87,.7,red)
      ctx.restore()
    }
  })
  return c
}
