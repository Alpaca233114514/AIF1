// 与 GLB 共用纹理采样，在浏览器直接交给 GPU。 Share GLB pixel generators without PNG encoding.
export function texture(width,height,pixel,alpha=false) {
  const data=new Uint8ClampedArray(width*height*4)
  for(let y=0,i=0;y<height;y++)for(let x=0;x<width;x++) {
    const p=pixel(x,y)
    data[i++]=Math.round(p[0])
    data[i++]=Math.round(p[1])
    data[i++]=Math.round(p[2])
    data[i++]=alpha?Math.round(p[3]):255
  }
  return {data:new Uint8Array(data.buffer),width,height}
}
