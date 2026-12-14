import * as T from 'three'

export function paintAtlas(t, image) {
  const canvas = document.createElement('canvas')
  canvas.width=3072
  canvas.height=2048
  const ctx=canvas.getContext('2d')
  function fill(color,x=0,y=0,w=3072,h=2048) {
    ctx.fillStyle=color
    ctx.fillRect(x,y,w,h)
  }
  function stripe(color, ...coords) {
    ctx.beginPath()
    for(let i=0;i<coords.length;i+=2) ctx.lineTo(coords[i],coords[i+1])
    ctx.fillStyle=color
    ctx.fill()
  }
  function text(str,x,y,w,h,color,outline) {
    ctx.save()
    ctx.translate(x,y)
    ctx.font='900 italic 160px Arial, sans-serif'
    ctx.textAlign='center'
    ctx.textBaseline='middle'
    ctx.scale(w/ctx.measureText(str).width,h/116)
    if(outline){
      ctx.strokeStyle=outline
      ctx.lineJoin='round'
      ctx.lineWidth=9
      ctx.strokeText(str,0,6)
    }
    ctx.fillStyle=color
    ctx.fillText(str,0,6)
    ctx.restore()
  }
  fill(t.base)
  if(t.numbered)paintNumbers(t,ctx,stripe,text)
  else paintArtwork(t,image,ctx,fill,stripe,text)
  paintWings(t,ctx,fill,stripe,text)
  const map=new T.CanvasTexture(canvas)
  map.colorSpace=T.SRGBColorSpace
  map.flipY=false
  map.anisotropy=8
  return map
}

function paintNumbers(t,ctx,stripe,text){
  // Mirror the sweep, then reverse the text transform on the right flank.
  for(const side of [1,-1]){
    ctx.save()
    ctx.translate(side===1?0:3072,0)
    ctx.scale(side*.5,1)
    stripe(t.dark,0,380,1480,753,2820,333,3072,333,3072,1260,0,1260)
    stripe(t.flash,0,315,1460,698,2760,320,2960,320,1480,753,0,380)
    stripe(t.line,0,298,1455,677,2480,387,1455,693,0,308)
    stripe(t.flash,0,1030,1430,930,1820,1030,2920,542,3072,542,1840,1110,1430,965,0,1140)
    stripe(t.line,0,1010,1430,912,1815,1008,2850,550,1815,1026,1430,928)
    ctx.scale(side,1)
    text(t.label,side*490,681,Math.min(480,t.label.length*94),95,'#fff')
    text(t.no,side*2120,766,520,270,'#fff',t.dark)
    ctx.restore()
  }
}

function paintArtwork(t,image,ctx,fill,stripe,text){
  // 1 px/mm on the side elevation. 侧面投影每毫米一像素。
  stripe(t.dark,0,380,1500,740,1500,1250,0,1250)
  stripe(t.flash,0,330,1510,740,1420,745,0,372)
  stripe(t.line,0,310,1400,690,0,321)
  stripe(t.line,0,970,1600,845,1560,875,0,1120)
  stripe(t.flash,0,1130,1500,890,1420,912,0,1180)
  ctx.drawImage(image,1420,376,1420,710)
  for(const [x,y,x1,y1,w,h] of [[1419,0,1640,0,222,1200],[2841,0,2630,0,-213,1200],[0,375,0,431,3072,57],[0,1087,0,1000,3072,-89]]) {
    const fade=ctx.createLinearGradient(x,y,x1,y1)
    fade.addColorStop(0,t.base)
    fade.addColorStop(1,t.base+'00')
    fill(fade,x,y,w,h)
  }
  text(t.label,475,679,Math.min(490,t.label.length*94),99,'#fff')
}

function paintWings(t,ctx,fill,stripe,text){
  // Nose and endplate islands. 鼻锥和翼端板独立展开。
  fill(t.dark,0,1260,3072,788)
  fill(t.base,0,1280,1880,760)
  for(const sign of [-1,1]) {
    const mid=1650
    stripe(t.dark,0,mid+sign*99,1860,mid+sign*40,1860,mid+sign*210,0,mid+sign*310)
    stripe(t.flash,0,mid+sign*83,1860,mid+sign*25,1860,mid+sign*35,0,mid+sign*95)
    stripe(t.line,0,mid+sign*118,1860,mid+sign*47,1860,mid+sign*54,0,mid+sign*148)
  }
  ctx.save()
  ctx.translate(562,1650)
  ctx.rotate(-Math.PI/2)
  text(t.no,0,0,153,168,t.ink)
  ctx.restore()
  stripe(t.line,1920,1870,2500,1600,2500,1635,1920,1990)
  stripe(t.flash,1920,1840,2500,1590,1920,1853)
  text(t.no,2210,1447,270,142,'#fff')
  fill(t.base,2540,1270,530,770)
  stripe(t.dark,2540,1300,3060,1300,3060,1600,2540,1850)
  stripe(t.flash,2540,1870,3060,1615,3060,1650,2540,1910)
  fill(t.base,0,0,1870,260)
  stripe(t.line,0,11,1790,100,0,40)
  stripe(t.flash,0,230,1790,148,0,248)
  fill(t.dark,0,80,1830,92)
}
