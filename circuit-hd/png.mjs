import {deflateSync,crc32} from 'node:zlib'

function word(n){
  const b=Buffer.alloc(4)
  b.writeUInt32BE(n)
  return b
}
function chunk(key,data){
  const body=Buffer.concat([Buffer.from(key),data])
  return Buffer.concat([word(data.length),body,word(crc32(body))])
}
export function texture(w,h,pixel,alpha=false){
  const channels=alpha?4:3,row=1+w*channels,raw=Buffer.alloc(row*h)
  for(let y=0;y<h;y++)for(let x=0;x<w;x++){
    const rgb=pixel(x,y)
    for(let c=0;c<channels;c++)raw[row*y+1+channels*x+c]=Math.min(255,Math.max(0,Math.round(rgb[c])))
  }
  const ihdr=Buffer.concat([word(w),word(h),Buffer.from([8,alpha?6:2,0,0,0])])
  return Buffer.concat([Buffer.from([137,80,78,71,13,10,26,10]),chunk('IHDR',ihdr),
    chunk('IDAT',deflateSync(raw)),chunk('IEND',Buffer.alloc(0))])
}
