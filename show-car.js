// Offline packages keep the same asset names as the server. 在线和离线共用资源名。
const urls=new Map()
export function assetURL(key){
  if(!window.aif1Show)return './assets/'+key+(key==='chassis'||key==='chassis-low'?'.glb':'.png')
  if(!urls.has(key)){
    const data=document.getElementById('asset-'+key)
    const bytes=Uint8Array.fromBase64 ? Uint8Array.fromBase64(data.textContent) : Uint8Array.from(atob(data.textContent),c=>c.charCodeAt(0))
    const url=URL.createObjectURL(new Blob([bytes],{type:data.dataset.mime}))
    urls.set(key,url)
    data.remove()
  }
  return urls.get(key)
}
