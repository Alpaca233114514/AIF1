import { legacy } from './legacy.js'

export const meow='角色形象设计参考：小叶子XIYZ（B 站）；美术和制作：喵了个猫了个咪了个猫。新形象参考自小叶子XIYZ 的设计，由节目组制作。https://github.com/chen-006/meow-ai-arena'
const fish='ZipZipPipe · 蓝色大肥鱼.com · https://space.bilibili.com/4168597'
const mimo='MiMo · @甶丶 · 蓝色大肥鱼.com · CC BY-NC-SA 4.0 · https://creativecommons.org/licenses/by-nc-sa/4.0/'
const sonnet='Meow · ctf/renderer/assets/avatars/Sonnet.png · https://github.com/chen-006/meow-ai-arena · legacy avatar outside MIT'

function wrap(no,label,name,palette,credit=fish){
  const [base,dark,flash,line,ink='#ffffff']=palette.split(' ').map(c=>'#'+c)
  return {no,label,name,base,dark,flash,line,ink,credit}
}

export const personal={
  'irreel':{...wrap('45','LE FANTASQUE','Irréel','ff7410 101015 fff3d8 8e1018 101015','renellis-dev'),layout:'fantasque',variant:'b'},
  adachi:{...wrap('00','adachi','安达与岛村','22243f 181932 ee4559 ffc56c fff5da','soyo174'),blend:true,layout:'autumn'},
  yakumo:{...wrap('08','YAKUMO','Yakumo','6649ce 281957 c75ae2 8acbff ffffff','Subitto'),layout:'s01',model:'assets/08/s01.glb'},
  saigyouji:{...wrap('09','SAIGYOUJI','Saigyouji','417cdb 15254a 60acff b5ddff e0efff','Subitto'),layout:'s01',model:'assets/09/s01.glb'},
  duet:{...wrap('52','NIGHTFALL','Nightfall','39214e 180f2b e72656 ffbe71 ffefdc','@wenhe-p'),layout:'lc26',model:'models/52-duet.glb'},
  wink:{...wrap('53','SAKURA','Sakura','ffdedf 520f32 c80c45 35adac fff7f7','@wenhe-p'),layout:'lc26',model:'models/53-wink.glb'},
  lindverne:{...wrap('66','LINDVERNE','Lindverne','282638 17162a e12668 617ce5 e3bd73','@yumegrid'),layout:'lc26',model:'models/66-lindverne.glb'},
  geminitwins:{...wrap('27','GeminiTwins','GeminiTwins','fff7fd 141b45 fa3e86 239dfc 141b45','@sumimumu'),layout:'lc26',model:'models/27-geminitwins.glb'},
  bokuyaba:{...wrap('71','BOKUYABA','我心里危险的东西','312c46 191828 aa98c7 e5d9e9','Alpaca233114514'),blend:true},
  'bloom-into-you':{...wrap('72','BLOOM','终将成为你','45665e 253936 a9c7b2 f1b4ae','Alpaca233114514'),blend:true},
  botan:{...wrap('73','BOTAN','上伊那牡丹','914e62 592e43 e998a6 f5d0a3','Alpaca233114514'),blend:true},
  '404':{...wrap('75','404','404','49695f 0c202c 87efb0 ff906d','Alpaca233114514 · Codex'),decal:true},
  saki:{...wrap('74','SAKI','绫濑沙季','443845 211c26 eec59e d5b7e1','Alpaca233114514'),blend:true}
}

export const teams={
  gemini:{...legacy.gemini,name:'Gemini',credit:fish},
  gpt:{...legacy.gpt,name:'Astra · 白龙',credit:fish},
  claude:{...legacy.claude,name:'Claude',credit:fish},
  astra:wrap('16','ASTRA','Astra · 绿白','e2fff2 004937 13b983 ffd076 005745',meow),
  sol:wrap('26','SOL','Sol','16ad65 004630 f3ce30 f6ffdf',meow),
  fable:wrap('13','FABLE','Fable','7a1531 340b22 f3aa3b ffebca',meow),
  opus:wrap('23','OPUS','Opus','ac3b17 482018 d9973e fdf0c9',meow),
  sonnet:wrap('33','SONNET','Sonnet','ffab67 311c18 f2551a fff3dd 32170b',sonnet),
  'gemini-s':wrap('14','GEMINI S','Gemini · 小','9355eb 211657 f88dfe 76e6ff'),
  deepseek:wrap('01','DEEPSEEK','DeepSeek','124ec4 081e62 10caff e9faff'),
  'deepseek-s':wrap('11','DEEPSEEK S','DeepSeek · 小','8feaf5 003f9d 07a8f7 f4ffff 0e3077'),
  glm:wrap('02','GLM','GLM','222334 11101d 967add eae9ff'),
  'glm-s':wrap('12','GLM S','GLM · 小','dcdffd 29243c 6c57be 9fe5ff 29243c'),
  grok:wrap('05','GROK','Grok','251924 150f18 f5c65c a30f37'),
  'grok-s':wrap('15','GROK S','Grok · 小','c7184c 24111d ffdf82 ff9daf'),
  kimi:wrap('07','KIMI','Kimi','141c55 090f31 b2acff d6e9ff'),
  'kimi-s':wrap('17','KIMI S','Kimi · 小','cdc6ff 231f66 669ffc ffffff 1d1949'),
  mimo:wrap('08','MIMO','MiMo','ff6310 231e1e ffb030 ffffff 201918',mimo),
  'mimo-s':wrap('18','MIMO S','MiMo · 小','fff7ec 312836 ff660c ffcf50 3a1f11',mimo),
  qwen:wrap('09','QWEN','千问','48398e 201c52 d6ac60 d4ddff'),
  'qwen-s':wrap('19','QWEN S','千问 · 小','dcc4fc 422476 ffcd6e fbf2ff 35195d'),
  ernie:wrap('10','ERNIE','文心','1744bb 0a1f65 42cbd7 f7cd74',meow),
  'ernie-s':wrap('20','ERNIE S','文心 · 小','eafaff 103896 17bfff 617bfc 143589',meow),
  doubao:wrap('21','DOUBAO','豆包','6937c0 23125e 00caff e7abff'),
  'quartermaster-race':wrap('88','FM','军需官','faf4e7 064333 cd1829 e1af41 202129',meow)
}
