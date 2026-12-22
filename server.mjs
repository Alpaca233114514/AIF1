import {createServer} from 'node:http'
import {fileURLToPath} from 'node:url'
import {buildGarage} from './garage/pack.mjs'

export function serve(port=5173){
  let page
  return createServer(async(req,res)=>{
    if(!['GET','HEAD'].includes(req.method)||!['/','/index.html'].includes(req.url.split('?')[0])){
      res.writeHead(404).end()
      return
    }
    try{
      page??=buildGarage().then(html=>Buffer.from(html))
      const html=await page
      res.writeHead(200,{'Content-Type':'text/html; charset=utf-8','Content-Length':html.length,'Cache-Control':'no-store'})
      res.end(html)
    }catch(error){
      page=null
      console.error(error)
      res.writeHead(500,{'Content-Type':'text/plain; charset=utf-8'}).end('无法生成车库，请检查依赖和车模文件。')
    }
  }).listen(port,'127.0.0.1')
}
if(process.argv[1]===fileURLToPath(import.meta.url)){
  serve().on('listening',()=>console.log('http://127.0.0.1:5173/'))
}
