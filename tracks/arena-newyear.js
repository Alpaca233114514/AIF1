// AIF1 • Midnight Grand Prix
const {PI, sin, cos, min, max, floor, exp} = Math
const tau = PI*2
const colors = ['#ff3899','#ff9231','#ffe942','#60fff2','#6c98ff','#cd62ff']
const beatLength = 60/128
const firstBeat = .445
const fract = x=>x-floor(x)
const random = i=>fract(sin(i*34.734+14)*43758.5453)

function polygon(c,fill,...p) {
  c.fillStyle=fill
  c.beginPath()
  for (let i=0;i<p.length;i+=2) c.lineTo(p[i],p[i+1])
  c.closePath()
  c.fill()
}

function gradient(c,top,bottom,...stops) {
  const g=c.createLinearGradient(0,top,0,bottom)
  stops.forEach((color,i)=>g.addColorStop(i/(stops.length-1),color))
  return g
}

function glow(c,x,y,r,color) {
  const g=c.createRadialGradient(x,y,0,x,y,r)
  g.addColorStop(0,color)
  g.addColorStop(1,color.slice(0,7)+'00')
  c.fillStyle=g
  c.fillRect(x-r,y-r,r*2,r*2)
}

function star(c,x,y,r,color='#ffffd9') {
  const s=r*.19
  polygon(c,color,x,y-r*1.4,x+s,y-s,x+r,y,x+s,y+s,x,y+r*1.4,x-s,y+s,x-r,y,x-s,y-s)
}

const font={
  H:[17,17,17,31,17,17,17], A:[14,17,17,31,17,17,17], P:[30,17,17,30,16,16,16],
  Y:[17,17,10,4,4,4,4], N:[17,25,25,21,19,19,17], E:[31,16,16,30,16,16,31],
  W:[17,17,17,21,21,21,10], R:[30,17,17,30,20,18,17], '!':[4,4,4,4,4,0,4],
}

function pixelText(c,text,y,size,ink,border=0) {
  let x=(1-text.length*6)*size/2
  c.fillStyle=ink
  for (const ch of text) {
    font[ch]?.forEach((bits,row)=>{
      for(let j=0;j<5;j++)if(bits & (16>>j))
        c.fillRect(x+j*size-border,y+row*size-border,size+2*border+.3,size+2*border+.3)
    })
    x+=6*size
  }
}

function titleCard() {
  const canvas=document.createElement('canvas')
  canvas.width=1640
  canvas.height=660
  const c=canvas.getContext('2d')
  c.scale(2,2)
  c.translate(410,145)
  c.transform(1,0,-.21,1,0,0)
  const two='M1 51V26L27 0H134L159 25V72L136 95L51 120V130H159V170H0V103L23 81L109 56V40H50V51Z'
  const zero='M0 26L26 0H134L160 26V144L134 170H26L0 144ZM49 47V123L56 130H104L111 123V47L104 40H56Z'
  const seven='M0 0H161V39L86 170H28L103 42H0Z'
  const path=new Path2D()
  ;[two,zero,two,seven].forEach((d,i)=>path.addPath(new Path2D(d),new DOMMatrix().translate(i*175-326,0)))
  c.lineJoin='round'
  function layer(x,y,stroke,width,fill) {
    c.save()
    c.translate(x,y)
    c.strokeStyle=stroke
    c.lineWidth=width
    c.stroke(path)
    c.fillStyle=fill || stroke
    c.fill(path,'evenodd')
    c.restore()
  }
  layer(-3,17,'#16052b',24)
  layer(-4,15,'#37fff5',18)
  layer(4,14,'#f71386',17)
  for(let i=14;i>=0;i-=2)layer(0,i,'#260734',16,i>8?'#9521dc':'#ff4575')
  layer(0,0,'#fffcd9',6)
  const metal=c.createLinearGradient(0,0,0,170)
  for(const [at,col] of [[0,'#fffdef'],[.18,'#fff990'],[.44,'#ffbd26'],[.49,'#ff8410'],
    [.5,'#fffccd'],[.52,'#ffba4d'],[.66,'#ff543d'],[.92,'#ff216c'],[1,'#ff97b7']])metal.addColorStop(at,col)
  c.fillStyle=metal
  c.fill(path,'evenodd')
  c.clip(path,'evenodd')
  for (const x of [-310,-132,45,251]) {
    polygon(c,'#ffffff48',x,0,x+35,0,x-33,170,x-68,170)
    polygon(c,'#ffffff48',x+42,0,x+50,0,x-18,170,x-26,170)
  }
  return canvas
}

function flag(c,x,y,scale,beat) {
  c.save()
  c.translate(x,y)
  c.scale(scale,Math.abs(scale))
  c.rotate(-.35+sin(beat*PI)*.05)
  for (let i=0;i<8;i++) {
    const wave=n=>sin(n*.84-beat*1.5)*6
    const a=i*11, b=a+11.5
    for (let j=0;j<5;j++) {
      const k=j*10
      polygon(c,(i+j)%2?'#1b103d':i<4?'#fff3ce':'#e3bcff',
        a,k+wave(i),b,k+wave(i+1),b,k+wave(i+1)+10.5,a,k+wave(i)+10.5)
    }
  }
  c.restore()
}

// 只用整像素绘制车手和赛车。 The tiny driver can also fly solo.
function driver(c,beat) {
  const box=(x,y,w,h,color)=>{c.fillStyle=color;c.fillRect(x,y,w,h)}
  const ink='#170b2d'
  const white='#fff7d8'
  box(-2,4,4,14,ink)
  box(-2,6,4,10,white)
  for (const side of [-1,1]) {
    c.save()
    c.scale(side,1)
    box(0,4,11,13,ink);box(10,7,3,8,ink);box(0,15,9,3,ink)
    box(5,2,4,4,ink);box(7,0,4,4,ink)
    box(0,6,10,9,white);box(0,14,8,2,white);box(9,8,2,6,white)
    box(8,2,1,4,white);box(7,4,2,3,white);box(8,5,1,2,'#ff7596')
    box(0,16,8,1,'#c81979');box(8,14,2,2,'#ff91b0')
    box(6,12,3,1,'#ff6a92')
    box(0,13,1,1,ink);box(1,14,2,1,ink)
    if(beat%1<.36)box(0,14,2,2,'#f53665')
    box(0,8,11,2,ink);box(2,9,7,2,ink);box(3,11,5,1,ink)
    const shine=beat%2<1?0:2
    box(6-shine,9,2,1,'#48eafa');box(5-shine,10,2,1,'#fff')
    c.restore()
  }
}

function racer(c,beat,boost,loose) {
  const box=(x,y,w,h,col)=>{c.fillStyle=col;c.fillRect(x,y,w,h)}
  const ink='#0e0825', red='#ff243d', gold='#ffbd30', ice='#7feeff'
  c.save()
  c.translate(0,-70+Math.round(sin(beat*PI*2)*1.2))
  c.scale(1.7,1.7)
  driver(c,beat)
  c.restore()
  for (const side of [-1,1]) {
    c.save()
    c.scale(side,1)
    const rim=side<0?'#ff498b':'#32e5ff'
    // Mirrors, wishbones, rear tyres and diffuser
    box(19,-43,16,2,ink);box(27,-47,10,6,ink);box(28,-46,8,3,red)
    polygon(c,ink,0,-40,22,-40,39,-31,39,-9,14,-6,0,-8)
    polygon(c,red,0,-38,20,-38,32,-29,7,-18,0,-20)
    polygon(c,ink,10,-29,44,-23,44,-19,10,-24)
    polygon(c,ink,12,-11,40,-22,43,-18,11,-6)
    c.save()
    c.translate(46+loose*72,-17-loose*(47+18*sin(beat*PI+side*1.6)))
    c.rotate(side*tau*loose)
    c.translate(-46,17)
    box(32,-32,29,30,ink);box(35,-35,23,35,ink);box(31,-29,31,24,ink)
    box(34,-32,25,27,'#241737');box(37,-34,19,32,'#382149')
    box(40,-34,4,30,'#201838');box(51,-34,4,30,'#29173d')
    for(let j=0;j<4;j++) {
      const y=-31+floor(fract(beat*1.5+j*.25)*27)
      box(37,y,19,1,'#191230')
    }
    box(32,-28,2,18,rim);box(59,-29,2,22,rim)
    box(36,-34,20,1,'#b965b2');box(34,-7,24,4,ink)
    box(55,-30,2,19,'#8e438a')
    c.restore()
    box(0,-19,16,14,ink);box(0,-13,31,10,ink)
    box(12,-15,2,8,red);box(0,-6,30,1,'#672361')
    for(let i=5;i<31;i+=5)box(i,-10,2,8,'#39224a')
    box(4,-26,3,15,ink)
    box(0,-43,48,18,ink);box(45,-45,5,23,ink)
    box(0,-41,46,13,'#b00e46');box(0,-41,46,10,red)
    box(0,-42,46,2,'#fff7b9');box(0,-40,46,1,gold)
    box(46,-43,3,19,rim);box(47,-43,2,12,gold)
    box(0,-29,44,1,'#ff5961');box(0,-26,45,1,rim)
    box(7,-45,6,3,'#fff7d8')
    for (let i=0;i<3;i++)polygon(c,i===1?gold:'#fffbd7',25+i*5,-31,29+i*5,-39,32+i*5,-39,28+i*5,-31)
    box(0,-14,4,8,'#710b32')
    for(let y=-13;y<=-8;y+=2)box(0,y,3,1,beat%1<.45?'#fffada':'#ff4437')
    c.restore()
  }
  c.save()
  c.scale(.26,.23)
  c.translate(-113,-170)
  c.fillStyle='#fffce9'
  c.fill(new Path2D('M71 39 95 1H106L110 39H100L99 30H86L81 39ZM89 24H99L98 8Z M111 39 121 1H130L120 39ZM127 39 137 1H158L156 8H144L141 17H153L151 24H139L135 39Z M161 39 169 9 159 13 161 6Q169 4 175 0H180L170 39Z'),'evenodd')
  c.restore()
  glow(c,0,-10,10+boost*10,'#ff003abb')
  box(-3,-20,6,5,ink);box(-2,-19,4,2,boost>.5?ice:gold)
}

function cityscape(w,h) {
  const canvas=document.createElement('canvas')
  canvas.width=Math.ceil(w)
  canvas.height=Math.ceil(h)
  const c=canvas.getContext('2d')
  const rect=(x,y,a,b,col)=>{c.fillStyle=col;c.fillRect(x,y,a,b)}
  for (let layer=0;layer<3;layer++) {
    for(let x=0,i=layer*191;x<w;i++) {
      const width=floor((layer+1.4)*(5+random(i)*12))
      const edge=Math.abs(x/w-.5)*2
      const y=floor(h-(.15+edge**1.35)*h*(.2+.7*random(i+10))*(1-layer*.14))
      const neon=colors[i%6]
      const dark=['#c02c88','#501878','#170d42'][layer]
      rect(x,y,width,h-y,dark)
      rect(x+width*.22,y-5,width*.42,5,dark)
      rect(x,y,width,2,neon)
      rect(x,y,2,h-y,neon+'80')
      if (i%3===0) {
        rect(x+width*.4,y-22,2,22,dark)
        rect(x+width*.4,y-24,2,3,'#fff693')
      }
      for(let row=y+6;row<h;row+=7)for(let n=4;n<width-3;n+=5) {
        const r=random(n+row*.13+x*.21)
        if(r>.57)rect(x+n,row,3,3,r>.9?'#ffe59d':neon+'a0')
      }
      if(i%5===0)rect(x+width-5,y,3,(h-y)*.7,'#ff38bb')
      x+=width+floor(random(i-21)*4)
    }
  }
  return canvas
}

function fireworks(c,x,y,r,t,seed,color) {
  if (t>=1) return
  c.save()
  c.translate(x,y)
  const radius=t*(2-t)*r
  c.globalAlpha=1-t**2
  glow(c,0,0,r*.85,color+'50')
  c.globalCompositeOperation='lighter'
  for(let j=0;j<52;j++) {
    const a=tau*j/52+seed
    const k=.5+.56*random(j+seed)
    const dx=cos(a)*k,dy=sin(a)*k
    const endX=dx*radius,endY=dy*radius+r*.49*t*t
    const tail=radius*(.53+t*.4)
    c.strokeStyle=j%5?color:'#fff8df'
    c.lineWidth=j%4===1?2.8:1.45
    c.beginPath()
    c.moveTo(dx*tail,dy*tail+r*.28*t*t)
    c.quadraticCurveTo(dx*(tail+radius)*.5,dy*(tail+radius)*.5+r*.33*t*t,endX,endY)
    c.stroke()
    if (j%3)star(c,endX,endY,1.7+random(j+seed)*2)
  }
  c.restore()
}

function sky(c,w,h,beat,mode,boost,city) {
  const pink=mode===0 || mode===3
  const tone=pink?'#ff197e':'#a833ff'
  c.fillStyle=gradient(c,0,h,'#090523',pink?'#270956':'#113596',pink?'#761293':'#1a80d5',tone,'#ff9b47')
  c.fillRect(-w/2,0,w,h)
  const r=min(w*.47,h*.74)
  glow(c,0,h*.66,r*1.6,'#ff2487aa')
  c.save()
  c.beginPath()
  c.arc(0,h*.78,r,0,tau)
  c.clip()
  c.fillStyle=gradient(c,h*.78-r,h,'#ffff8f','#ffa528','#ff4d32','#ff0060')
  for(let i=0;i<h;i+=18)c.fillRect(-r,i,2*r,18-10*(i/h)**2)
  c.restore()
  c.save()
  c.globalCompositeOperation='lighter'
  for(let j=0;j<26;j++) {
    const x=w*1.6*sin(j*3.72+beat*.04)
    const a=j%3===0?1:.5
    polygon(c,colors[j%6]+(j%4?'27':'65'),0,h,x-a,-1,x+a+(j%4?16:2),-1)
  }
  c.restore()
  for(let j=0;j<115;j++) {
    const x=(random(j)-.5)*w,y=random(j+101)*h
    star(c,x,y,(j%9===0?4:1.3)*(1+sin(beat*2+j)*.6))
  }
  for(let i=0;i<6;i++){
    const event=(beat+32+i*1.27)/6
    const n=floor(event)+i*19
    const x=(i%2?1:-1)*(.21+.24*random(n))*w
    fireworks(c,x,h*(.21+.5*random(n+3)),(random(n+2)*.26+.16)*h,fract(event)*1.65,n,colors[n%6])
  }
  c.drawImage(city,-w/2,h-city.height)
  glow(c,0,h,h*.55,boost>.5?'#67fbff':'#ff606e')
}

function expressway(c,w,h,travel,boost) {
  c.fillStyle=gradient(c,0,h,'#ee218e','#431488','#200e49','#0e0732','#150923')
  c.fillRect(-w/2,0,w,h)
  const span=w*.5+h*.63
  for (let j=-12;j<=12;j++) {
    const x=j*span/10
    polygon(c,'#be43ff9a',0,0,x-1.6,h,x+1.6,h)
  }
  for(let j=0;j<15;j++) {
    const t=fract(j/15+travel*.12)
    c.fillStyle='#ff64fbb0'
    c.fillRect(-w/2,h*t**3,w,1+2*t)
  }
  for (const side of [-1,1]) {
    c.save()
    c.scale(side,1)
    const edge=span*.78
    const beam=side===1?'#00f8ff':'#ff1480'
    polygon(c,'#290c4c',0,0,w*.5,h*.06,w*.5,h,edge,h)
    for(let i=0;i<9;i++) {
      const y=(i+1)*h*.05
      polygon(c,i%3===0?beam+'9c':'#8041d888',0,0,w*.5,y,w*.5,y+2+i*.36)
    }
    for(let i=0;i<24;i++) {
      const d=fract(travel*.23+random(i))
      const x=d*w*.55, y=d*d*h*.38*random(30+i)
      polygon(c,colors[i%6],x,y,x+w*.08*d,y*1.14,x+w*.08*d,y*1.14+d*4)
    }
    polygon(c,beam,0,0,edge,h,edge+h*.045,h)
    polygon(c,'#fffbee',0,0,edge,h,edge+h*.012,h)
    for(let i=0;i<11;i++){
      const d=fract(i/11+travel*.128)**2
      const x=edge*d, y=h*d
      const k=(edge+h*.12)*d
      polygon(c,'#841c8b',x,y,k,y-1.7*h*d*.18,k+h*.3*d,y-h*d*.1,x+h*.05*d,y)
      polygon(c,beam,x,y-h*d*.18,x+h*.19*d,y-h*d*.08,x+h*.19*d,y-h*d*.01,x,y-h*d*.10)
      polygon(c,'#fff',x,y-h*d*.18,x+h*.19*d,y-h*d*.08,x+h*.19*d,y-h*d*.06,x,y-h*d*.16)
    }
    for(let j=0;j<17;j++) {
      const d=fract(j/17+travel*.19)
      const x=(random(j)*.57+.12)*edge
      const end=min(1,d+.035+.11*boost)
      polygon(c,colors[j%6],x*d,h*d,(x+5)*end,h*end,(x-3)*end,h*end)
    }
    c.restore()
  }
}

function wheel(c,x,y,size,angle) {
  c.save()
  c.translate(x,y)
  c.rotate(angle)
  c.scale(size,size)
  const circle=(r,col)=>{c.fillStyle=col;c.beginPath();c.arc(0,0,r,0,tau);c.fill()}
  circle(1.06,'#67fffc')
  circle(1,'#15082b')
  circle(.91,'#ff2c68')
  circle(.83,'#231241')
  circle(.59,'#05061d')
  for(let i=0;i<8;i++){
    c.rotate(tau/8)
    polygon(c,'#ada7ff',-.04,0,-.1,.57,.12,.56,.04,0)
  }
  circle(.18,'#ffb432')
  c.fillStyle='#ffdf24'
  c.font='bold .24px Arial'
  c.textAlign='center'
  c.fillText('DU',0,-.63)
  c.restore()
}

function shout(c,label,x,y,size,angle,color) {
  c.save()
  c.translate(x,y)
  c.rotate(angle)
  c.transform(1,0,-.13,1,0,0)
  c.font='1000 '+size+'px "Arial Black",Impact,"Microsoft YaHei",sans-serif'
  c.textAlign='center'
  c.textBaseline='middle'
  c.lineJoin='round'
  c.strokeStyle='#16042f'
  c.lineWidth=size*.17
  c.strokeText(label,0,size*.085)
  c.strokeText(label,0,0)
  c.fillStyle=color
  c.fillText(label,0,0)
  c.restore()
}

function rainbow(c,x,y,width,height,beat) {
  for(let j=0;j<6;j++) {
    const k=x+width*(j/6-.5), d=sin(beat*3)*height*.19
    polygon(c,colors[j],k,y,k+width*.18,y,k*1.65+d+width*.3,y+height,k*1.65+d,y+height)
  }
}

function tunnel(c,w,h,beat,phase) {
  const side=min(w,h)
  c.save()
  c.translate(0,h*.5)
  c.fillStyle='#250844'
  c.fillRect(-w/2,-h/2,w,h)
  const turn=sin(beat*.43)*.7
  for(let i=0;i<32;i++) {
    const a=tau*i/32+turn
    const r=max(w,h)
    polygon(c,colors[i%6]+(i%2?'66':'23'),0,0,r*cos(a),r*sin(a),r*cos(a+.195),r*sin(a+.195))
  }
  for(let j=0;j<5;j++) {
    const t=fract(j/5+beat*.12)
    const r=side*(.12+t*t*1.06)
    c.lineWidth=side*.03*t
    c.strokeStyle=colors[j]+'bc'
    c.setLineDash([r*PI/24,r*PI/24])
    c.beginPath();c.arc(0,0,r,turn,turn+tau);c.stroke()
    c.setLineDash([])
    for(let i=0;i<12;i++) {
      const a=tau*i/12+turn+r*.001
      const x=cos(a)*r,y=sin(a)*r
      if(Math.abs(x)>w/2+r*.22 || Math.abs(y)>h/2+r*.22)continue
      if(i%2===1)wheel(c,x,y,r*.135,a+beat*1.9)
      else {
        c.save()
        c.translate(x,y)
        c.rotate(a+PI/2)
        c.scale(r*.016,r*.016)
        c.translate(0,-9)
        driver(c,beat+i)
        c.restore()
      }
    }
  }
  glow(c,0,0,side*.4,'#fa0799')
  const pulse=exp(-fract(beat)*4)
  const k=side*(.016+.004*pulse)
  c.save()
  c.rotate(sin(beat*PI)*.2)
  c.scale(k,k)
  c.translate(0,-9)
  driver(c,beat)
  for(const dir of [-1,1]) {
    const end=sin(beat*2)*50
    polygon(c,'#58ffea80',dir*5,9,dir*120,end+8,dir*120,end-8)
    polygon(c,'#fffdcb',dir*5,9,dir*120,end+2,dir*120,end-2)
  }
  c.restore()
  const chant=phase<40?['DU','DU','DU','DU','喵','喵','喵','喵！']:['新','年','快','乐','全','速','前','进！']
  shout(c,chant[floor(phase)%8],0,side*.22,side*(.19+pulse*.05),-.12,'#fff725')
  c.restore()
}

function chaos(c,w,h,beat,phase,boost) {
  const side=min(w,h)
  const chorus=phase>=16 && phase<24
  const zoomies=phase>=56
  if (chorus || zoomies || boost>.25) {
    for(let i=0;i<(boost>.5 ? 12:4);i++) {
      const dir=i%2===0?-1:1
      const t=fract(beat*.19+random(i))
      const x=dir*(.14+t*.42)*w,y=(.5+sin(i*5+beat*1.3)*.24)*h
      if (i%3===0)wheel(c,x,y,side*(.02+.08*t),dir*beat*3)
      else {
        c.save()
        c.translate(x,y)
        c.rotate(sin(beat*2+i)*.55)
        const s=side*(.001+t*.006)
        c.scale(s,s)
        rainbow(c,0,9,19,70,beat)
        driver(c,beat+i)
        c.restore()
      }
    }
  }
  const hit=phase%8
  if ((chorus || zoomies || boost>.25) && hit<4) {
    for(let i=0;i<4;i++) {
      const age=hit-i
      if(age<0)continue
      const sign=i%2?1:-1
      const scale=1+exp(-age*5)*.55
      shout(c,'DU',sign*w*(i<2 ? .32:.35),h*(i<2 ? .43:.61),side*.142*scale,sign*.23,colors[i+1])
    }
  }
  if(phase>=11 && phase<16) {
    const size=side*.018
    for(let i=0;i<5;i++) {
      const x=(i-2)*size*3.2,y=h*.51
      wheel(c,x,y,size*1.12,0)
      c.fillStyle=phase>=11+i?'#ff1539':'#361134'
      c.beginPath();c.arc(x,y,size*.86,0,tau);c.fill()
      if(phase>=11+i)glow(c,x,y,size*2,'#ff5036d0')
    }
  }
  if (phase>=24 && phase<32 || phase>=48 && phase<56) {
    const d=min(1,hit*3,(8-hit)*3)
    const txt=phase<32?['BOX BOX!','轮胎先走了！']:['赛会决定','全员罚时 2027 秒']
    shout(c,txt[hit<3?0:1],0,h*.526,side*(hit<3 ? .076:.062)*d,-.06,'#f5ff30')
  }
}

function scene(canvas) {
  const c=canvas.getContext('2d',{alpha:false})
  const card=titleCard()
  let w,h,horizon,city
  function resize() {
    const width=canvas.clientWidth, height=canvas.clientHeight
    const ratio=min(devicePixelRatio,Math.sqrt(1650000/max(1,width*height)))
    canvas.width=Math.round(width*ratio)
    canvas.height=Math.round(height*ratio)
    const unit=min(max(1,canvas.width)/480,max(1,canvas.height)/720)
    w=canvas.width/unit
    h=canvas.height/unit
    horizon=h*.56
    c.setTransform(unit,0,0,unit,canvas.width/2,0)
    city=cityscape(w,horizon*.59)
  }
  function race(phase,beat,travel,boost,steer,size) {
    const kick=exp(-fract(beat)*5)
    const drop=exp(-Math.abs(phase-16)*1.7)
    const mobile=w<h
    sky(c,w,horizon,beat,floor(phase/16),boost,city)
    c.save()
    c.translate(0,horizon)
    expressway(c,w,h-horizon,travel,boost)
    c.restore()
    for(const dir of [-1,1]) {
      const x=dir*w*.28, y=horizon*.85
      glow(c,x,y,size*.17,dir<0?'#ff209977':'#00dbff77')
    }
    c.save()
    c.translate(0,h*(mobile ? .326:.304))
    c.rotate(-.067+sin(beat*.8)*.013)
    const scale=size/680*(1+.028*kick+drop*.05+.025*boost)
    c.scale(scale,scale)
    for(const dir of [-1,1])flag(c,dir*(mobile?281:255),-66,dir*(mobile?1.18:1.74),beat)
    c.drawImage(card,-410,-230,820,330)
    pixelText(c,'HAPPY NEW YEAR!',-153,6.1,'#300d46',2.2)
    for(const [y,col] of [[-145,'#220931'],[-150,'#ec2e93'],[-154,'#fffec5']])
      pixelText(c,'HAPPY NEW YEAR!',y,6.1,col)
    for(const [x,y] of [[-283,-74],[-57,64],[79,-69],[332,-44]]) {
      const r=19+10*sin(x+beat*2)
      glow(c,x,y,r*1.6,'#ffff73cc')
      star(c,x,y,r)
    }
    c.restore()
    const s=min(w*.72,h*.545)/124
    const x=steer*min(w*.115,h*.21)+sin(beat*.86)*s*2
    const y=h*.868+s*(1.5*kick-6*boost-3*drop)
    c.save()
    c.translate(x,y)
    c.scale(s,s)
    c.fillStyle='#0a032ad5'
    c.beginPath();c.ellipse(0,0,65,6,0,0,tau);c.fill()
    for(const d of [-1,1]) {
      const length=(h-y)/s+15
      const color=d<0?'#ff008c':'#11e4ff'
      polygon(c,color+'bf',d*47,-6,d*59,-6,d*98,length,d*64,length)
      polygon(c,'#fff',d*51,-3,d*54,-3,d*85,length,d*77,length)
      glow(c,d*49,0,26,color+'ac')
      if(phase>=16 || boost>.1)rainbow(c,d*25,-5,20,length,beat)
    }
    c.rotate(steer*.052+sin(beat*PI)*.016)
    const loose=phase>=27 && phase<32?min(1,(phase-27)*1.8):0
    racer(c,beat,boost,loose)
    c.restore()
    chaos(c,w,h,beat,phase,boost)
    const attack=phase-(phase<32?19:59)
    if(attack>0 && attack<4 || boost>.5) {
      const p=boost>.5?max(0,sin(beat*PI))**3:sin(attack*PI/4)**3
      const k=1+p*(mobile?1.7:2.1)
      c.save()
      c.translate(x,h*.68-p*h*.13)
      c.rotate(sin(beat*PI)*.19)
      c.scale(s*1.7*k,s*1.7*k)
      c.translate(0,-9)
      driver(c,beat)
      c.restore()
    }
  }
  function draw(beat,travel,boost,steer,bursts) {
    const phase=beat%64
    const size=min(w*.84,h*.96)
    if(phase>=32 && phase<48)tunnel(c,w,h,beat,phase)
    else race(phase,beat,travel,boost,steer,size)
    for(const b of bursts) {
      const t=b.age
      const bx=(b.x-.5)*w,by=b.y*h
      fireworks(c,bx,by,size*.36,t,b.id,colors[b.id%6])
      c.save()
      c.globalAlpha=1-t*t
      shout(c,'DU!',bx,by-t*h*.21,size*(.08+.13*t),.36*sin(b.id+4*t),'#fcff1a')
      c.restore()
    }
  }
  return {draw,resize}
}

// 用共振峰模拟「嘟」和猫叫。 Bend the harmonics from horn to meow.
function band(context) {
  const master=context.createGain()
  master.gain.value=.28
  master.connect(context.destination)
  function note(frequency,length,level,type='triangle',end=frequency,filter=0) {
    const now=context.currentTime
    const wave=context.createOscillator(), amp=context.createGain()
    wave.type=type
    wave.frequency.setValueAtTime(frequency,now)
    wave.frequency.exponentialRampToValueAtTime(end,now+length*.8)
    amp.gain.setValueAtTime(0,now)
    amp.gain.linearRampToValueAtTime(level,now+.012)
    amp.gain.exponentialRampToValueAtTime(.001,now+length)
    if(filter) {
      const vowel=context.createBiquadFilter()
      vowel.type='lowpass'
      vowel.Q.value=5
      vowel.frequency.setValueAtTime(filter*2,now)
      vowel.frequency.exponentialRampToValueAtTime(filter,now+.046)
      wave.connect(vowel).connect(amp)
    } else wave.connect(amp)
    amp.connect(master)
    wave.start()
    wave.stop(now+length)
  }
  function du(index) {
    const f=[196,233,294,196,392,349,294,466][index%8]
    note(f*1.14,.27,.68,'sawtooth',f*.91,f*1.51)
    note(f,.25,.81,'sine',f*.93)
    note(890,.04,.25,'square',200)
  }
  function step(n,boost,backing) {
    const pos=n%128
    if (backing) {
      const root=[65.41,51.91,77.78,58.27][floor(pos/8)%4]
      if (n%2===0)note(151,.29,1.2,'sine',37)
      else note(root,.27,.5,'sawtooth',root,170)
      note(root*[4,6,8,12,9,8,6,8][pos%8],.2,.27)
    }
    const chant=pos>=32 && pos<48 || pos>=64 && pos<80 || pos>=112
    if (boost || chant && pos%2===0) {
      if (boost || pos%16<8)du(floor(pos/2))
      else note(575+pos%8*40,.42,.53,'sawtooth',243,855)
    }
  }
  return {du,step}
}

export function start(dialog,party,audio,synth) {
  const {signal}=party
  dialog.innerHTML=`
    <style>
      *{box-sizing:border-box}
      canvas{width:100%;height:100%;display:block;touch-action:none;cursor:crosshair}
      nav{position:absolute;top:max(12px,env(safe-area-inset-top));right:max(14px,env(safe-area-inset-right));display:flex;gap:6px}
      button{padding:0;border:0;display:grid;place-items:center;cursor:pointer}
      nav button{background:#130930bd;color:#fff7e2;width:42px;height:42px;border:2px solid #c8bbff80;
        box-shadow:0 3px #381656;border-radius:8px}
      nav button:hover{color:#fff835;background:#4c1462}
      button:focus-visible{outline:3px solid #5bfaff;outline-offset:2px}
      svg{width:21px;height:21px;fill:currentColor}
      .brand{position:absolute;top:max(22px,calc(env(safe-area-inset-top) + 10px));left:max(20px,env(safe-area-inset-left));
        font:italic 1000 23px/1 Arial,sans-serif;letter-spacing:-1px;color:#fff3d0;text-shadow:2px 2px #da1682}
      .brand::before{content:'';display:inline-block;width:29px;height:17px;transform:skew(-25deg);margin-right:7px;
        background:linear-gradient(90deg,#ffca29 55%,transparent 55% 68%,#ffca29 68%)}
      .boost{position:absolute;left:50%;bottom:max(4%,env(safe-area-inset-bottom));translate:-50% 0;
        background:#14072ee0;color:#fff778;border:2px solid #fffda4;box-shadow:3px 3px 0 #fa1878,-2px -2px 0 #39fffa;
        border-radius:2px;min-width:154px;padding:0 15px;height:40px;white-space:nowrap;touch-action:none;user-select:none;
        font:italic 900 16px/1.1 "Microsoft YaHei",system-ui,sans-serif;letter-spacing:2px;transform:skew(-9deg)}
      .boost:active,.boost[aria-pressed=true]{background:#fff642;color:#1c0839}
      @media(max-height:500px){.boost{left:auto;right:12px;translate:none;min-width:120px;letter-spacing:0;font-size:14px}}
    </style>
    <canvas role="img" aria-label="新年快乐！2027，墨镜猫开着赛车穿过霓虹烟花。"></canvas>
    <span class="brand">AIF1</span>
    <nav>
      <button></button><button></button><button></button>
    </nav>
    <button class="boost">» 按住暴走 «</button>`
  const canvas=dialog.querySelector('canvas')
  const [volume,pause,exit,turbo]=dialog.querySelectorAll('button')
  const art=scene(canvas)
  const music=synth && band(synth)
  const reduce=matchMedia('(prefers-reduced-motion: reduce)')
  const icons={
    sound:'M2 9H7L13 4V20L7 15H2Z M15 8H18V16H15Z M20 5H22V19H20Z',
    mute:'M2 9H7L13 4V20L7 15H2Z M15 8H18V10H20V8H23V11H21V13H23V16H20V14H18V16H15V13H17V11H15Z',
    pause:'M5 4H10V20H5Z M14 4H19V20H14Z',play:'M6 3L21 12L6 21Z',
    exit:'M4 6L6 4L12 10L18 4L20 6L14 12L20 18L18 20L12 14L6 20L4 18L10 12Z'
  }
  function icon(button,key,title) {
    button.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+icons[key]+'"/></svg>'
    button.setAttribute('aria-label',title)
    button.title=title
  }
  let paused=reduce.matches, muted=false, backing=!audio.src || Boolean(audio.error)
  let held=false, target=0, steer=0, boost=0, travel=0, seconds=0, lastStep=-1
  let last=performance.now(), frame, id=0
  const bursts=[]
  function draw(now) {
    const dt=min(.08,max(0,(now-last)/1000))
    last=now
    if(!paused && !document.hidden) {
      seconds=backing || audio.paused ? seconds+dt:audio.currentTime
      const step=floor((seconds-firstBeat)/beatLength*2)
      if(step>=0 && step!==lastStep && !muted)music?.step(step,held,backing)
      lastStep=step
      boost+=(Number(held)-boost)*(1-exp(-dt*7))
      steer+=(target-steer)*(1-exp(-dt*6))
      travel+=dt*(step<32 ? .72:2.1)*(1+boost*2.75)
      for(const b of bursts)b.age+=dt
      while(bursts[0]?.age>=1)bursts.shift()
      frame=requestAnimationFrame(draw)
    }
    art.draw(max(0,(seconds-firstBeat)/beatLength),travel,boost,steer,bursts)
  }
  function resize() {
    art.resize()
    cancelAnimationFrame(frame)
    draw(performance.now())
  }
  function soundButton() {
    icon(volume,muted?'mute':'sound',muted?'开启声音':'静音')
  }
  function update() {
    const stopped=paused || document.hidden
    if(stopped) {
      held=false
      turbo.setAttribute('aria-pressed','false')
      audio.pause()
      synth?.suspend().catch(()=>{})
    } else {
      if(!backing && audio.paused)audio.play().catch(()=>{
        if(!signal.aborted && !paused && !document.hidden) {
          if(audio.error)backing=true
          else {muted=true;soundButton()}
        }
      })
      if(!muted)synth?.resume().catch(()=>{})
    }
    audio.muted=muted
    if(muted)synth?.suspend().catch(()=>{})
    soundButton()
    icon(pause,paused?'play':'pause',paused?'继续播放':'暂停')
    last=performance.now()
    cancelAnimationFrame(frame)
    if(!stopped)frame=requestAnimationFrame(draw)
  }
  audio.onerror=()=>{backing=true}
  pause.onclick=()=>{paused=!paused;update()}
  volume.onclick=()=>{muted=!muted;update()}
  icon(exit,'exit','关闭彩蛋')
  exit.onclick=()=>party.abort()
  exit.focus({preventScroll:true})
  function press(x=.5,y=.55) {
    if(paused)return
    held=true
    turbo.setAttribute('aria-pressed','true')
    bursts.push({x,y,id:id++,age:0})
    if(bursts.length>6)bursts.shift()
    if(!muted)music?.du(id-1)
  }
  function release() {
    held=false
    target=0
    turbo.setAttribute('aria-pressed','false')
  }
  for(const el of [canvas,turbo]) {
    el.onpointerdown=e=>{
      if(!e.isPrimary || e.button!==0)return
      el.setPointerCapture(e.pointerId)
      const x=e.clientX/canvas.clientWidth
      if(el===canvas) {target=x*2-1;press(x,e.clientY/canvas.clientHeight)}
      else press()
    }
    el.onlostpointercapture=release
    el.oncontextmenu=e=>e.preventDefault()
  }
  canvas.onpointermove=e=>{if(held)target=e.clientX/canvas.clientWidth*2-1}
  turbo.onkeydown=e=>{
    if(e.key===' ' || e.key==='Enter') {
      e.preventDefault()
      if(!e.repeat)press()
    }
  }
  turbo.onkeyup=turbo.onblur=release
  dialog.onwheel=e=>e.preventDefault()
  document.addEventListener('visibilitychange',update,{signal})
  reduce.addEventListener('change',()=>{if(reduce.matches){paused=true;update()}},{signal})
  window.addEventListener('resize',resize,{signal})
  signal.addEventListener('abort',()=>{cancelAnimationFrame(frame);audio.onerror=null},{once:true})
  resize()
  update()
}
