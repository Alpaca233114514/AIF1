export const $=(q,root=document)=>root.querySelector(q)
export const all=q=>[...document.querySelectorAll(q)]
export const pressed=(node,on)=>node.setAttribute('aria-pressed',String(on))
export function save(blob,name){
  const link=document.createElement('a')
  link.download=name
  const url=URL.createObjectURL(blob)
  link.href=url
  link.click()
  setTimeout(()=>URL.revokeObjectURL(url),30000)
}

export async function unpack(id){
  const node=document.getElementById(id)
  const data=Uint8Array.fromBase64?Uint8Array.fromBase64(node.textContent):
    Uint8Array.from(atob(node.textContent),c=>c.charCodeAt(0))
  node.remove()
  const stream=new Blob([data]).stream().pipeThrough(new DecompressionStream('gzip'))
  return new Response(stream).arrayBuffer()
}
let script
export async function rendererScript(){
  script??=unpack('worker').then(source=>new Blob([source],{type:'text/javascript'}))
  return script
}
