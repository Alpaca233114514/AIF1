import {createServer} from 'node:http'
import {readFile} from 'node:fs/promises'
import {fileURLToPath} from 'node:url'
import {extname} from 'node:path'
import {teams} from './liveries.js'

// 源码包用车队色绘制侧箱和缩略图。 Use the team palette when local artwork is absent.
export function racingStripes({base,dark,flash,line,no,ink}){
  return `<svg xmlns="http://www.w3.org/2000/svg" width="1420" height="710" viewBox="0 0 1420 710">
    <rect width="1420" height="710" fill="${base}"/>
    <path fill="${dark}" d="M0 550L1010 80H1420V710H0Z"/>
    <path fill="${flash}" d="M0 493L950 90H1040L0 560ZM630 710L1420 195V277L830 710Z"/>
    <path fill="${line}" d="M0 467L910 90H935L0 482ZM505 710L1420 162V178L552 710Z"/>
    <text fill="${ink}" stroke="${base}" stroke-width="12" paint-order="stroke" x="706" y="510"
      text-anchor="middle" font-family="Arial,sans-serif" font-size="440" font-style="italic" font-weight="900">${no}</text>
  </svg>`
}
const types={'.html':'text/html; charset=utf-8','.js':'text/javascript','.css':'text/css','.png':'image/png','.glb':'model/gltf-binary'}
export function serve(port=5173){
  return createServer(async(req,res)=>{
    let path=new URL(req.url,'http://localhost').pathname
    if(path==='/')path='/index.html'
    if(!/^\/(index\.html|garage\.css|(?:car|viewer|show-car|paint|legacy|liveries)\.js|assets\/[a-z-]+\.(png|glb)|models\/[a-z0-9-]+\.glb|node_modules\/three\/(build|examples\/jsm)\/[a-zA-Z0-9_./-]+\.js)$/.test(path)){
      res.writeHead(404).end()
      return
    }
    try{
      const data=await readFile(new URL('.'+path,import.meta.url))
      res.writeHead(200,{'Content-Type':types[extname(path)]}).end(data)
    }catch(err){
      const key=/^\/assets\/([a-z-]+)\.png$/.exec(path)?.[1]
      if(err.code==='ENOENT' && Object.hasOwn(teams,key)){
        res.writeHead(200,{'Content-Type':'image/svg+xml'}).end(racingStripes(teams[key]))
      }else res.writeHead(404).end()
    }
  }).listen(port,'127.0.0.1')
}
if(process.argv[1]===fileURLToPath(import.meta.url)){
  serve().on('listening',()=>console.log('http://127.0.0.1:5173/'))
}
