import { readFile, writeFile, readdir, mkdir, copyFile, constants } from 'node:fs/promises'
import { join } from 'node:path'
import { teams, meow } from './liveries.js'

const output=process.argv[2] || 'AIF1-Art'
const read=path=>readFile(path,'utf8')
const write=(name,data)=>writeFile(join(output,name),data,{flag:'wx'})
const works={}
for(const list of ['selected','extra']){
  try{Object.assign(works,JSON.parse(await read('references/roster/'+list+'.json')))}
  catch(e){if(e.code!=='ENOENT')throw e}
}
const groups=['01 主力壁纸','02 扩展壁纸','03 军需官']
const cards=[]
const notes=['Formula Meow · 本地画集','角色插画由 ImageGen 生成，参考作品权利归各自作者。未确认公开分发或商业使用许可。',meow,
  '军需官为节目组原创。Meow art/ 的 MIT 许可见 meow-LICENSE.txt，旧版 Sonnet 头像另列。','']
await mkdir(output)
for(const group of groups)await mkdir(join(output,group))
const special={
  'quartermaster-alt':'军需官 · 眨眼版','quartermaster':'军需官 · 橄榄绿',
  'quartermaster-race':'军需官 · 88 号','quartermaster-race-full':'军需官 · 赛车服全身像',
  'quartermaster-race-avatar':'军需官 · 赛车服头像'
}
const extras={imagetwo:'Image Two',terra:'Terra',newbing:'New Bing',github:'GitHub',gitlab:'GitLab',
  opencode:'OpenCode',huggingface:'Hugging Face',longcat:'LongCat',minimax:'MiniMax',rwkv:'RWKV',
  novelai:'NovelAI',copilot:'Copilot',workbuddy:'WorkBuddy',zcode:'ZCode'}
async function add(key,group){
  const t=teams[key]
  const name=special[key]||t?.name||extras[key]||key[0].toUpperCase()+key.slice(1)
  const file=groups[group]+'/'+(t?t.no+' - ':'')+name+'.png'
  const path=join(output,file)
  await copyFile('assets/'+key+'.png',path,constants.COPYFILE_EXCL)
  const b=await readFile(path)
  const width=b.readUInt32BE(16),height=b.readUInt32BE(20)
  if(group!==2 && width!==2*height)throw Error('Expected panoramic art for '+key)
  cards.push({name,file,group,width,height})
  const work=works[key.replace(/-s$/,'')]
  const source=key.startsWith('quartermaster')?meow:work?
    [work.author?.name||'作者未标明',work.url,work.license?.note,work.license?.url].filter(Boolean).join(' · '):
    t?.credit||'本地旧稿，来源待核对'
  notes.push(file+' — '+source)
}
for(const key of Object.keys(teams))await add(key,0)
for(const file of (await readdir('assets')).sort()){
  const key=file.slice(0,-4)
  if(!/^[a-z-]+\.png$/.test(file)||teams[key]||/-(full|avatar)$/.test(key))continue
  await add(key,1)
}
for(const suffix of ['full','avatar'])await add('quartermaster-race-'+suffix,2)
await write('来源.txt',notes.join('\r\n'))
await write('meow-LICENSE.txt',await read('docs/meow-LICENSE.txt'))
const html=await read('gallery.html')
await write('index.html',html.replace('/*DATA*/[]',()=>JSON.stringify(cards)))
console.log(output,groups.map((g,i)=>[g,cards.filter(c=>c.group===i).length]))
