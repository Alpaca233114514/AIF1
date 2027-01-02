/**
 * AIF1 · Arena 网页接入 / Drop-in, no build step
 *
 * 在 UTF-8 页面的正文需要显示的位置插入下面一行，按需去掉 data-src。
 * <script src="/aif1-arena.js" data-view="episode" data-src="/race.json"></script>
 * 排位页改用 data-view="rank"。档案和复盘分别用 bot、match，ID 取自地址的 # 片段。
 * 站方可在公共脚本设置 data-rank-base="/rank/aif1/" 注册项目入口。本地预览使用 data-shell="meow"。
 * 单页模式加 data-router="aif1"，或在自定义元素上加 router="aif1"。见 docs/arena-web.md。
 *
 * 已有前端也可只引入一次脚本，再在任意位置写 <aif1-arena view="rank"></aif1-arena>。
 * const panel = document.querySelector('aif1-arena')
 * panel.data = { label: '上海站', boardLabel: '赛季总榜', result, board, links: {
 *   play: '/play/', battle: '/bots/', replay: '/replay/', submit: '/submit/', rules: '/rules/', rank: '/rank/'
 * }}
 * result 取自 race.py 的 names、score、stats。board 取自 ladder board 的 JSON。
 * 也接受单独的赛果、单独的榜单，或 Arena 榜单的 entries 数组所在对象。
 * 文件应作为外部普通脚本加载，数据地址需可通过 HTTP(S) 访问。可调用 panel.reload() 刷新。
 * 自动跟随 Arena 的 --mw-* 主题变量。独立嵌入跟随系统，亦可在根元素设置 data-theme="dark" 或 "light"。
 * 用 tracks/arena_export.py 导出公开快照。登录和提交使用站方入口。
 */
;(() => {
  const tag = 'aif1-arena'
  const script = document.currentScript
  const runtime = script?.src && new URL('./aif1-3d/arena-3d.js',script.src).href
  const hostedGarage = async () => import(new URL('./arena-garage.js',runtime).href)
  async function hostedViewer(options) {
    if (!runtime) throw Error('缺少 3D 资源')
    const module = await import(runtime)
    return module.createViewer(options)
  }
  const tracks = {shanghai:'上海', monaco:'摩纳哥', barcelona:'巴塞罗那', miami:'迈阿密',
    monza:'蒙扎', silverstone:'银石', suzuka:'铃鹿', spa:'斯帕', abudhabi:'阿布扎比', bahrain:'巴林', nordschleife:'纽博格林北环', baku:'巴库'}
  const template = document.createElement('template')
  template.innerHTML = `
    <style>
      :host{display:block;min-width:0;container:aif1 / inline-size;color-scheme:light dark;
        background:var(--mw-bg,light-dark(#faf8f3,#171613));
        --paper:var(--mw-surface,light-dark(#fffefa,#1f1e1a));
        --line:var(--mw-line,light-dark(#e3e2d8,#33312b));--ink:var(--mw-text,light-dark(#242621,#ece9e1));
        --muted:var(--mw-muted,light-dark(#696c62,#aaa599));--accent:var(--mw-accent,light-dark(#b5481c,#f0915f));
        --soft:var(--mw-sunken,light-dark(#f1f0e8,#272520));
        --mono:var(--mw-mono,Consolas,monospace);--radius:var(--mw-r-3,14px)}
      :host-context([data-theme=light]){color-scheme:light}
      :host-context([data-theme=dark]){color-scheme:dark}
      *{box-sizing:border-box}
      [hidden]{display:none!important}
      article{color:var(--ink);font:16px/1.6 var(--mw-font,system-ui,"Microsoft YaHei",sans-serif);
        margin:auto;max-width:var(--mw-max,1160px);overflow-wrap:anywhere;text-align:left}
      h1,h2,h3,p{margin:0}
      h1,h2{line-height:1.25;letter-spacing:-.025em}
      h1{font-size:32px}h2{font-size:23px}h3{font-size:16px}
      a,button,input{font:inherit;color:inherit}
      button,a{cursor:pointer;text-decoration:none}
      button,a.action{display:inline-flex;align-items:center;justify-content:center;min-height:40px;
        padding:8px 16px;border:1px solid var(--line);border-radius:9px;background:var(--paper);
        font-size:14px;font-weight:650}
      a.primary{background:var(--mw-accent-bg,light-dark(#c4532a,#e8754a));
        color:var(--mw-on-accent,light-dark(white,#1b120c));border-color:transparent}
      :is(button,a.action):hover{filter:brightness(.92)}
      :focus-visible{outline:3px solid var(--mw-brand,#df6636);outline-offset:2px}
      .hero{position:relative;isolation:isolate;overflow:hidden;background:#161b22;color:white;
        border-radius:var(--radius);padding:clamp(22px,4cqw,50px)}
      .hero svg{position:absolute;z-index:-2;right:-2%;top:0;height:100%;width:63%}
      .hero:before{content:"";position:absolute;inset:0;z-index:-1;
        background:linear-gradient(90deg,#131922 0%,#131922 39%,transparent 68%)}
      .kicker{color:#ffac75;font:700 13px/1.5 var(--mono);letter-spacing:.09em}
      .hero h1{font-size:clamp(32px,4.5cqw,54px);margin:12px 0}
      .hero p{max-width:46%;color:#e0e4ea;line-height:1.8}
      nav,.head{display:flex;flex-wrap:wrap;align-items:center;gap:10px}
      .hero nav{margin-top:24px}
      .hero .action,.hero button{background:#181d25dc;border-color:#ffffff52}
      .hero .primary{background:#ff9457;color:#251911;border-color:transparent}
      .facts,.rules{display:grid;grid-template-columns:repeat(3,1fr);gap:16px}
      .facts{margin:20px 0;text-align:center;gap:0}
      .facts div+div{border-left:1px solid var(--line)}
      .facts b{display:block;font:700 25px/1.3 var(--mono)}
      small,.rules p,.facts span,.note,summary{font-size:14px;color:var(--muted)}
      section{margin-top:32px;scroll-margin-top:calc(var(--mw-header-h,64px) + 16px)}
      section:first-child,.rank-only{margin-top:0}
      .head{justify-content:space-between;margin-bottom:16px}
      .rules div,.box{border:1px solid var(--line);border-radius:var(--radius);background:var(--paper)}
      .rules div{padding:18px 20px}
      .rules h3{margin-bottom:6px}
      .rules h3 span{color:var(--accent);font:700 14px var(--mono);margin-right:10px}
      .text-link{color:var(--accent);font-size:14px;font-weight:600}
      .text-link:hover{text-decoration:underline}
      .box{overflow:auto}
      table{width:100%;border-collapse:collapse;font-size:14px;white-space:nowrap}
      th,td{padding:13px 18px;text-align:right;font-variant-numeric:tabular-nums}
      th{font-weight:500;color:var(--muted);background:var(--soft)}
      td{border-top:1px solid var(--line);font-family:var(--mono)}
      tr:hover td{background:var(--mw-hover,light-dark(#f5f4ec,#2a2823))}
      th:first-child,td:first-child{width:64px;text-align:center}
      th:nth-child(2),td:nth-child(2){text-align:left;white-space:normal;min-width:120px}
      td:nth-child(2){font-family:var(--mw-font,system-ui,sans-serif);font-weight:650}
      td small{display:block;font-weight:400;font-size:12px}
      td.medal,td.score{color:var(--accent);font-weight:700}
      .toolbar{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:14px}
      input[type=search]{border:1px solid var(--line);border-radius:9px;background:var(--paper);padding:9px 12px;
        font-size:15px;width:min(100%,340px);min-height:42px}
      input::placeholder{color:var(--muted);opacity:1}
      .empty{padding:26px;text-align:center;color:var(--muted)}
      .note{margin-top:8px}
      summary{cursor:pointer;padding-block:10px}
      [role=status]:not(:empty){padding:16px 0}
      .crumbs{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:18px;align-items:center}
      .crumbs a,.crumbs button{color:var(--accent)}
      .crumbs a:hover,.plain:hover,a.name:hover{text-decoration:underline}
      .plain,.crumbs button,.sort{min-height:0;border:0;padding:0;background:none;font-size:inherit}
      .plain,.name{font-weight:650;text-align:left}
      .name:hover,.plain:hover{color:var(--accent)}
      .sort{font-weight:500;white-space:nowrap}
      th[aria-sort] .sort{color:var(--accent);font-weight:700}
      .panel{margin:16px 0;padding:16px 20px;border-radius:var(--radius);background:var(--paper);border:1px solid var(--line)}
      .matrix{padding:2px 16px}
      .matrix summary{font-weight:600;color:var(--ink)}
      .matrix .box{margin:8px 0 14px}
      .matrix :is(td,th){text-align:center;padding:8px 6px;min-width:44px;font-size:13px}
      .matrix :is(td,th):first-child{text-align:left;position:sticky;left:0;background:var(--paper);min-width:104px;padding:8px}
      .matrix :is(td,th):nth-child(2){text-align:center;min-width:44px;font:13px var(--mono);white-space:nowrap}
      .matrix .win{background:color-mix(in srgb,#20aa81 17%,var(--paper))}
      .matrix .loss{background:color-mix(in srgb,#ee744b 15%,var(--paper))}
      .panel .facts{margin:8px 0}
      .panel .facts b{font-size:clamp(16px,3cqw,24px)}
      h2+div{margin-top:14px}
      .crumbs>*+*::before{content:"/";color:var(--muted);margin-right:12px;font-weight:400}
      .toolbar .action{margin-left:auto}
      .stage .controls{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
      .stage button{font:14px var(--mono)}
      .more{display:block;margin:12px auto}
      @container (max-width:800px){
        .hero p{max-width:58%}.rules{gap:10px}.rules div{padding:14px}
        td,th{padding:12px 10px}.optional{display:none}
      }
      @container (max-width:620px){
        .hero{padding:180px 20px 22px}.hero svg{width:100%;height:210px;right:0}
        .hero:before{background:linear-gradient(0deg,#131922 calc(100% - 180px),transparent calc(100% - 100px))}
        .hero p{max-width:none;font-size:15px}.hero nav{margin-top:18px}
        .rules{grid-template-columns:1fr}.facts b{font-size:20px}.facts span{font-size:13px}
        h1{font-size:26px}h2{font-size:21px}section{margin-top:24px}
        td,th{padding:11px 7px}th:first-child,td:first-child{width:42px}
        td:nth-child(2),th:nth-child(2){min-width:72px}.detail{display:none}
        table{font-size:13px}input[type=search]{flex:1;min-width:150px;font-size:16px}
        .panel,.rail,.matrix,.stage{padding:12px}.matrix summary{padding:0}
        .matrix :is(td,th):first-child{max-width:125px;white-space:normal}
      }
      .rk-hdr{--edge:light-dark(#3a3832,#302e29);--quiet:#aaa498;--hover:#ffffff12;
        position:sticky;top:0;z-index:50;background:light-dark(#22211d,#1d1c19);color:#f3efe6;
        border-bottom:1px solid var(--edge);font:14px/1 var(--mw-font,system-ui,"Microsoft YaHei",sans-serif)}
      .rk-hdr:before{display:block;content:"";height:3px;background:linear-gradient(90deg,var(--mw-brand,#e8754a),#f5a524 70%,transparent)}
      .rk-hdr-in,.rk-hdr+article{max-width:calc(var(--mw-max-wide,1440px) + 2 * var(--mw-pad,32px));
        margin:auto;padding-inline:var(--mw-pad,32px)}
      .rk-hdr+article{padding-block:24px 48px}
      .rk-hdr-in,.rk-hdr a,.rk-hdr button,.rk-hdr summary,.rk-hdr-r{display:flex;align-items:center}
      .rk-hdr-in{min-height:58px;gap:18px}
      .rk-hdr nav{flex-wrap:nowrap}
      .rk-hdr :is(a,button,summary){color:var(--quiet);line-height:1;font-family:inherit;font-weight:600;
        font-size:14px;white-space:nowrap;min-height:0;padding:0;border:0;background:none;border-radius:8px;gap:7px}
      .rk-hdr :is(a,button,summary):hover{color:#fff;background:var(--hover);filter:none}
      .rk-hdr .rk-logo{color:inherit;gap:10px}
      .rk-hdr .rk-logo:hover{background:none}
      .rk-logo strong{display:block;line-height:1.1;font-size:18px;letter-spacing:.04em;font-weight:800}
      .rk-logo small{display:block;font:400 11px/1.1 var(--mw-font,system-ui,sans-serif);color:var(--quiet);letter-spacing:.06em;margin-top:2px}
      .rk-hdr svg{flex:none;width:16px;height:16px}
      .rk-logo svg{width:32px;height:32px}
      .rk-gsw{background:#ffffff0d;box-shadow:inset 0 0 0 1px var(--edge);padding:3px;border-radius:12px;gap:2px}
      .rk-gsw :is(a,button){padding:0 12px 0 5px;height:34px;border-radius:9px;font-weight:700}
      .rk-gsw .rk-gico{width:24px;height:24px;border-radius:50%}
      .rk-gsw :not([aria-current]):not(:hover)>.rk-gico{filter:saturate(.55) brightness(.9)}
      .rk-gsw [aria-current]{color:white;background:#ffffff21;box-shadow:inset 0 0 0 1px #ffffff1f,0 1px #0004}
      .rk-nav{gap:2px;margin-left:8px;align-self:stretch;align-items:stretch}
      .rk-nav :is(a,button){position:relative;padding:0 12px}
      .rk-nav [aria-current]{color:white}
      .rk-nav [aria-current] svg{color:#f5a524}
      .rk-nav [aria-current]:after{content:"";position:absolute;bottom:0;left:12px;right:12px;height:3px;
        border-radius:3px 3px 0 0;background:var(--mw-brand,#e8754a)}
      .rk-hdr-r{margin-left:auto;gap:6px}
      .rk-hdr-r .rk-arena{height:32px;padding:0 10px 0 6px;font-size:13px;gap:4px;font-weight:400}
      .rk-hdr-r .mw-theme{height:36px;width:36px;justify-content:center}
      .rk-me-menu{position:relative}
      .rk-me-menu>summary{list-style:none;height:38px;padding:0 8px 0 4px;gap:8px;color:#f3efe6;
        box-shadow:inset 0 0 0 1px var(--edge);border-radius:999px;font-size:13.5px}
      .rk-me-menu>summary::-webkit-details-marker{display:none}
      .rk-me-menu>summary svg{color:var(--quiet)}
      .rk-me-menu .nick{max-width:10em;overflow:hidden;text-overflow:ellipsis}
      .rk-me-menu .avatar{border-radius:50%;width:28px;height:28px;display:grid;place-items:center;
        font:700 12px var(--mono);background:#efb38c;color:#301d12;object-fit:cover}
      .rk-menu{position:absolute;right:0;top:calc(100% + 8px);background:var(--paper);border:1px solid var(--line);
        box-shadow:0 10px 25px #0002;min-width:160px;border-radius:10px;padding:5px;z-index:1}
      .rk-hdr .rk-menu :is(a,button){padding:12px;color:var(--ink);width:100%}
      .rk-hdr .rk-menu :is(a,button):hover{background:var(--soft)}
      .rk-hdr .short{display:none}
      .rk-hdr+article .crumbs{color:var(--muted);font-size:14px;gap:8px}
      .rk-hdr+article .crumbs :is(a,button){color:var(--mw-text-2,var(--muted));font-weight:400}
      .rk-hdr+article .crumbs>*+*::before{margin-right:8px;color:var(--muted)}
      .rk-hdr+article .crumbs b{color:var(--ink);font-weight:600}
      .editor{display:block;width:100%;min-height:340px;background:var(--paper);color:var(--ink);font:14px/1.65 var(--mono);
        white-space:pre;resize:vertical;border:1px solid var(--line);border-radius:12px;padding:18px}
      @container (max-width:1320px){
        .rk-hdr-in{gap:12px}.rk-nav{margin:0}.rk-nav :is(a,button){padding:0 9px}
        .rk-me-menu .nick{max-width:7em}
      }
      @container (max-width:1200px){
        .rk-arena span,.rk-logo small{display:none}.rk-nav :is(a,button){padding:0 7px;gap:5px}
        .rk-hdr-in{padding-inline:16px;gap:10px}.rk-gsw :is(a,button){padding-right:8px;gap:5px}
      }
      @container (max-width:1100px){
        .rk-me-menu .nick,.rk-nav .long{display:none}.rk-nav .short{display:inline}
      }
      @container (max-width:940px){
        .rk-hdr{position:relative}.rk-hdr-in{flex-wrap:wrap;gap:0 8px;min-height:0;padding-inline:12px}
        .rk-hdr .rk-logo{min-height:52px}.rk-logo strong{font-size:16px}.rk-logo small{display:block}
        .rk-nav{order:4;flex-basis:calc(100% + 24px);margin:0 -12px;padding-inline:6px;gap:0;border-top:1px solid var(--edge)}
        .rk-nav :is(a,button){flex:1 1 0;justify-content:center;flex-direction:column;gap:4px;height:52px;
          font-size:12px;padding:0 2px;border-radius:0}
        .rk-nav svg{width:18px;height:18px}.rk-nav [aria-current]:after{left:22%;right:22%}
        .rk-hdr+article{padding:16px 16px 40px}
      }
      @container (max-width:560px){
        .rk-logo span,.rk-hdr-r .rk-arena{display:none}.rk-gsw .rk-gico{width:22px;height:22px}
        .rk-gsw :is(a,button){height:32px;font-size:13px}.rk-hdr-r{gap:2px}
        .rk-me-menu>summary{padding:4px;height:34px}.rk-me-menu>summary svg{display:none}
      }
      @container (max-width:400px){
        .rk-hdr-in{padding-inline:8px;gap:0 4px}.rk-nav{margin:0 -8px;flex-basis:calc(100% + 16px)}
        .rk-gsw :is(a,button){padding:0 5px;gap:3px}.rk-hdr-r .mw-theme{width:30px}
        .rk-hdr+article{padding-inline:12px}
      }
      @container (max-width:355px){
        .rk-gsw :not([aria-current])>span{display:none}
      }
      /* 排位页沿用宿主的尺寸和配色。 Follow the ranking shell's scale and palette. */
      article:not(.st-app):has(#rank:not([hidden])){max-width:var(--mw-max-wide,1440px)}
      .rk-hdr+article:not(.st-app):has(#rank:not([hidden])){max-width:calc(var(--mw-max-wide,1440px) + 2 * var(--mw-pad,32px))}
      #rank{--raised:var(--mw-shadow-1,0 1px 2px #00000008);--secondary:var(--mw-text-2,light-dark(#4b4e46,#c3bfb4));
        --you:var(--mw-accent-soft,light-dark(#f6ece4,#3a261b));--ok:var(--mw-ok,light-dark(#17714e,#8fc283))}
      #rank section{margin:0}
      #rank .rk-card,#rank .box,#rank .matrix,#rank .rail{min-width:0;background:var(--paper);border:1px solid var(--line);
        border-radius:var(--radius);box-shadow:var(--raised)}
      #rank .rk-card-h,.rk-m-top,.rk-me,.rk-me-row,.rk-filters,.rk-bot-head,.st-tools,.st-meter,.st-submit,.flex{
        display:flex;align-items:center;gap:10px;flex-wrap:wrap}
      #rank .rk-card-h{padding:14px 16px 0}
      #rank :is(.rk-card,.rk-card-h) :is(h2,h3),#rank .rail h3{font-size:16px;font-weight:700}
      .rk-card-b{padding:14px 16px 16px}
      .rk-card .box{border:0!important;box-shadow:none!important}
      .sp{margin-left:auto}
      #rank .muted,.rk-card small{font-size:13px;color:var(--muted)}
      .rk-card small,.rk-card b{overflow-wrap:anywhere}
      #rank .btn{font-size:13px;min-height:34px;padding:6px 11px;gap:6px}
      #rank button.primary{background:var(--mw-accent-bg,light-dark(#c4532a,#e8754a));color:var(--mw-on-accent,light-dark(white,#1b120c));border-color:transparent}
      button:disabled{opacity:.55;cursor:default}
      .rk-seg{display:inline-flex;align-items:center;padding:3px;gap:2px;background:var(--soft);border-radius:10px;max-width:100%;overflow:auto}
      .rk-seg button{background:transparent;font-size:13px;min-height:30px;line-height:1.3;border:0;padding:6px 11px;
        white-space:nowrap;color:var(--muted);border-radius:7px}
      .rk-seg button:is([aria-selected=true],[aria-pressed=true]){background:var(--paper);box-shadow:0 1px 4px #0002;color:var(--ink)}
      .rk-av{display:inline-grid;place-items:center;flex:none;width:36px;height:36px;font:700 15px var(--mono);
        border-radius:50%;background:var(--soft);color:var(--accent);box-shadow:inset 0 0 0 1px var(--line)}
      .rk-badge{display:inline-flex;padding:2px 7px;border-radius:6px;background:var(--soft);color:var(--secondary);
        font:600 12px/1.5 var(--mw-font,system-ui,sans-serif)}
      .rk-badge.mine,.rk-me .rk-av,tr.mine .rk-av{background:var(--you);color:var(--accent)}
      .rk-bot-head .rk-av{width:72px;height:72px;font-size:28px}
      .rk-board-top{display:grid;grid-template-columns:1fr auto;align-items:end;gap:12px 24px;padding:16px 0}
      .rk-board-top .rk-latest{position:relative;display:flex;align-items:center;justify-content:space-between;
        gap:18px;padding:12px 18px;overflow:hidden;min-width:0;max-width:100%;border-radius:var(--radius);
        background:linear-gradient(110deg,#302e28,#22211d);border:1px solid #ffffff1f;color:white;text-align:left}
      .rk-latest svg{width:104px;height:66px;flex:0 1 auto;min-width:0}
      .rk-latest .rk-ribbon{stroke-width:3%}
      .rk-latest span{max-width:20em}
      .rk-latest small{display:block;font:700 13px/1.6 var(--mono);color:#ffad79;margin-bottom:4px}
      .rk-latest strong{font:700 16px/1.4 var(--mw-font,system-ui,sans-serif)}
      .rk-latest b{display:grid;place-items:center;flex:none;width:32px;height:32px;border-radius:50%;font-size:13px;
        color:#fff;background:var(--mw-accent-bg,#c4532a)}
      .rk-latest:hover{box-shadow:0 0 0 2px var(--mw-brand,#df6636)}
      @container (max-width:800px){
        .rk-board-top{grid-template-columns:minmax(0,1fr)}
        .rk-board-top .rk-latest{padding:9px 12px;justify-content:flex-start;gap:12px}
        .rk-latest b{margin-left:auto;width:28px;height:28px}.rk-latest svg{width:76px;height:50px}
        .rk-latest strong{font-size:14px}.rk-latest small{margin:0}
      }
      .rk-board-top h1{font-size:clamp(27px,3.2cqw,38px);line-height:1.15;margin:6px 0 8px;letter-spacing:-.01em;font-weight:800}
      .rk-board-top h1:has(.rk-wordmark){margin-bottom:calc(.9em + 10px)}
      .rk-wordmark{position:relative;display:block;width:4.25em}
      .rk-wordmark svg{display:block;width:100%;height:auto}
      .rk-wordmark .rk-splash{position:absolute;left:99%;top:119%;width:3.55em;overflow:visible;
        translate:-50% -50%;rotate:-20deg;fill:#ffff00;stroke:light-dark(#504900,#292400);stroke-width:.5;paint-order:stroke fill;
        filter:drop-shadow(.044em .044em #3f3f00)}
      .rk-wordmark .rk-cursor{position:absolute;left:calc(138.3% + 10px);top:calc(60% + 19px);translate:-50% -50%;width:44px;height:44px;
        font-size:inherit;padding:0;background:transparent;border:0;color:var(--ink);opacity:.54;touch-action:manipulation}
      .rk-cursor svg{width:14px;height:18px;filter:drop-shadow(1px 1px var(--paper))}
      .rk-cursor:is(:hover,:focus-visible){opacity:1;color:#ffb433}
      @media (prefers-reduced-motion:no-preference){
        .rk-splash{animation:rk-splash .5s cubic-bezier(.33,0,.67,.48) infinite alternate}
        .rk-cursor svg{animation:rk-peek .5s cubic-bezier(.33,0,.67,.48) infinite alternate}
        @keyframes rk-peek{to{translate:.15em -.05em}}
        @keyframes rk-splash{to{scale:1.09}}
      }
      .rk-lead{max-width:62ch;color:var(--secondary)}
      .rk-cap{font-size:13px;padding:6px 12px;border:1px solid var(--line);background:var(--paper);border-radius:99px;color:var(--secondary)}
      .rk-me-row{align-items:stretch;gap:12px;margin-bottom:16px}
      .rk-me{padding:14px 16px;gap:14px;flex:1;line-height:1.45;font-size:14px}
      .rk-me .rk-av{width:42px;height:42px}
      .rk-me-row>.action,.rk-me-row>button{padding-inline:24px;border-radius:var(--radius);gap:8px}
      .rk-me-row svg{width:18px}
      .rk-me small{display:block}
      #rank .rail{padding:14px 18px;margin:0}
      .rk-pano{position:relative;height:64px;margin:4px 6px 0}
      .rk-pano .axis{position:absolute;top:36px;left:0;right:0;background:var(--line);height:2px}
      .rk-pano .p{position:absolute;top:31px;width:12px;height:12px;transform:translateX(-50%);border-radius:50%;background:var(--paper);
        box-shadow:inset 0 0 0 2px var(--secondary);min-height:0;padding:0;border:0}
      .rk-pano .p.mine{background:var(--accent);box-shadow:0 0 0 4px var(--you);z-index:1}
      .rk-pano .p.official{background:#2c9a75}
      .rk-pano .p:is(:hover,:focus){z-index:2;transform:translateX(-50%) scale(1.35)}
      .rk-pano output{position:absolute;transform:translateX(-50%);font:600 12px/1.5 var(--mono);color:var(--accent);white-space:nowrap;max-width:95%;overflow:hidden;text-overflow:ellipsis}
      .rk-pano-ticks{display:flex;justify-content:space-between;font:12px var(--mono);color:var(--muted)}
      .rail .head{font-size:13px}
      #rank .matrix{padding:2px 16px;margin:16px 0 0}
      #rank .matrix summary{padding-block:10px;font-size:14px}
      .rk-filters{margin:24px 0 12px}
      .rk-filters.toolbar .action{margin:0}
      .rk-me .ico{width:20px;height:20px}
      .rk-search{position:relative;margin-left:auto;flex:0 1 300px;min-width:0}
      .rk-search input[type=search]{width:100%;min-height:38px;font-size:14px;padding:7px 10px 7px 34px}
      .rk-search svg{position:absolute;left:10px;top:11px;color:var(--muted);width:16px;height:16px}
      .rk-table th{position:sticky;top:0;z-index:1;font-size:12px;background:var(--paper);padding:10px 12px}
      .rk-table td{padding:10px 12px}
      .rk-table tr.mine td{background:var(--you)}
      .rk-table tbody tr{cursor:pointer}
      .rk-table tbody tr:hover td{background:var(--mw-hover,var(--soft))}
      .rk-table .who{display:flex;align-items:center;gap:10px}
      .rk-table .who small{margin-top:2px;font-size:12px}
      .rk-table .who b{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
      .rk-table .score{font-weight:750;color:var(--ink)}
      .rk-table .score small{font-weight:400}
      .rk-foot{margin:12px 0;color:var(--muted);font-size:13px}
      .rk-jump{position:fixed;inset:auto 18px 16px auto;z-index:7;box-shadow:0 4px 18px #0002}
      #rank .rk-bot-head{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:18px;padding:16px 0}
      .rk-bot-head h1{font-size:clamp(24px,2.6cqw,32px);line-height:1.15;margin-bottom:8px}
      .rk-bot-score{text-align:right}
      .rk-bot-score b{display:block;font:800 40px/1 var(--mono)}
      .rk-kv,.rk-grid2{display:grid;gap:8px;grid-template-columns:repeat(4,minmax(0,1fr));margin-top:12px}
      .rk-stat{background:var(--soft);border:1px solid var(--line);border-radius:12px;padding:10px 12px}
      .rk-stat b{display:block;font:700 21px/1.4 var(--mono)}
      .rk-grid2{grid-template-columns:minmax(0,1.4fr) minmax(0,1fr);gap:16px;margin-top:16px;align-items:start}
      .rk-grid2 .panel{margin:0;border:none}
      .rk-grid2 svg{width:100%;overflow:visible}
      .rk-vers,.rk-list{list-style:none;padding:0;margin:8px 0 0}
      .rk-list>li,.rk-vers>li{padding:10px 16px;border-top:1px solid var(--line);font-size:14px}
      .rk-vers>li{display:flex;align-items:center;gap:12px}
      .rk-vers>li:has([aria-pressed=true]){background:var(--you)}
      .rk-vers button{color:var(--accent)}
      #rank .rk-sheet,#rank .rk-techcard,#rank .rk-src,#rank .rk-talk{margin-top:16px}
      .rk-opp{border-top:1px solid var(--line)}
      .rk-opp summary{padding:12px 16px;color:var(--ink);font-weight:600}
      .rk-opp summary span{float:right;font:13px/1.6 var(--mono)}
      .rk-opp[open]{background:var(--soft)}
      .rk-opp .text-link{margin:0 16px}
      .rk-cells{display:grid;grid-template-columns:repeat(auto-fill,minmax(190px,1fr));gap:6px;padding:12px 16px 16px}
      .rk-cell{display:flex;align-items:center;gap:8px;padding:8px;min-width:0;background:var(--soft);border-radius:10px;
        font:13px var(--mono);box-shadow:inset 0 0 0 1px var(--line)}
      .rk-cell:hover{box-shadow:inset 0 0 0 1px var(--accent)}
      .rk-cell b{color:var(--ok)}.rk-cell small{font-size:12px}
      .rk-src summary{color:var(--ink);font-weight:600}
      .rk-src pre,.st-pane pre{white-space:pre-wrap;overflow:auto;font:13px/1.65 var(--mono)}
      @container(max-width:900px){
        .rk-board-top,.rk-grid2{grid-template-columns:1fr}.rk-cap{justify-self:start}
        .rk-table :is(th,td){padding:10px 8px}
      }
      @container(max-width:720px){
        #rank .rk-bot-head{grid-template-columns:auto 1fr;gap:10px}
        .rk-bot-score{grid-column:1/-1;display:flex;align-items:center;gap:8px;text-align:left}
        .rk-bot-score b{font-size:32px}.rk-kv{grid-template-columns:1fr 1fr}
        .rk-me-row{display:grid;grid-template-columns:1fr}.rk-me{gap:8px}
        .rk-filters{margin:16px 0 12px}.rk-search{flex:1 0 100%}
        .rk-cells{grid-template-columns:repeat(auto-fill,minmax(145px,1fr));padding:10px}
        .rk-table :is(th,td){padding:9px 5px}.rk-table .who{gap:5px}
        .rk-table .who .rk-av{width:28px;height:28px;font-size:12px}
        .rk-table .score small{white-space:normal;font-size:11px;max-width:86px}
        .rk-table .who small{font-size:11px}
        .rk-table .who b{font-size:13px}.rk-table .who>span:last-child{min-width:0}
        .rk-table .who .rk-badge{display:none}
      }
      .rk-m-top{margin:12px 0;justify-content:space-between}
      .rk-m-top h1{font-size:clamp(20px,2cqw,26px)}
      .rk-m{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:16px;align-items:start}
      .rk-m-side{display:flex;flex-direction:column;gap:12px;position:sticky;top:76px;min-width:0}
      .rk-m-side .rk-list>li{padding:8px 14px;display:flex;align-items:center;gap:10px}
      .rk-m-side .rk-list .plain,.rk-m-side .rk-list .name{font-size:14px}
      .rk-m-side .rk-list .sp,.rk-m-side code{font:13px var(--mono)}
      .rk-m-side .rk-list .place{color:var(--accent);font:700 13px var(--mono)}
      .rk-evidence,.rk-pairs,.rk-counts{padding:5px 0;font-size:13px;line-height:1.6;white-space:normal;overflow-wrap:anywhere}
      .rk-evidence summary,.rk-pairs summary,.rk-counts summary{cursor:pointer;color:var(--accent)}
      .rk-pairs select{max-width:75%}
      .rk-pairs strong,.rk-pair-list button,.rk-evidence button{display:block;text-align:left}
      .rk-pair-list,.rk-evidence{max-height:168px;overflow:auto}
      .rk-pair-list button{padding:5px 0}
      .rk-counts{width:fit-content;max-width:220px}
      .moments{max-height:220px;overflow:auto}
      .moments .plain{display:flex;justify-content:space-between;width:100%;color:var(--accent);font-size:13px}
      .rk-stepst{margin:8px 0;padding:0 6px;font-size:12px}
      .rk-stepst :is(td,th){padding:6px 5px;min-width:0!important;text-align:right!important;white-space:nowrap;font-size:12px!important}
      .rk-stepst :is(td,th):first-child{text-align:left!important;max-width:102px;overflow:hidden;text-overflow:ellipsis}
      .rk-stage{aspect-ratio:16/9;position:relative;isolation:isolate;overflow:hidden;border-radius:14px;
        background:var(--soft);color:white}
      .rk-stage[data-mode="2d"]{
        --grid:color-mix(in srgb,var(--ink) 6%,transparent);border:1px solid var(--line);
        background:linear-gradient(var(--grid) 1px,transparent 1px) center/36px 36px,
          linear-gradient(90deg,var(--grid) 1px,transparent 1px) center/36px 36px,
          radial-gradient(ellipse,var(--paper),var(--soft))}
      .rk-stage[data-mode="2d"] :is(.rk-stage-tag,time){text-shadow:none;color:var(--ink)}
      .rk-stage[data-mode="2d"] .rk-stage-tag:before{content:"";display:inline-block;vertical-align:-1px;
        width:16px;height:12px;margin-right:6px;background:repeating-conic-gradient(var(--accent) 0 25%,transparent 0 50%) 0 0/8px 8px}
      .rk-ribbon{filter:drop-shadow(0 3px 3px #44321524)}
      .rk-stage>svg>g:not(.followed)>.rk-heading{display:none}
      .rk-stage>svg>.followed circle{paint-order:stroke;stroke:white;stroke-width:5px;vector-effect:non-scaling-stroke}
      .rk-stage>svg>.followed{filter:drop-shadow(0 1px 2px #201907a8)}
      .rk-sectors{position:absolute;bottom:16px;right:16px;display:flex;gap:5px;pointer-events:none;color:var(--ink);font:700 12px var(--mono)}
      .rk-sectors span{padding:5px 6px 0;border-top:4px solid}
      .rk-stage[data-mode="3d"] .rk-sectors,.rk-stage[data-mode="3d"] g[aria-label="示范赛车线"]{display:none}
      .rk-stage[data-mode="3d"] .rk-ribbon>*{stroke:white}
      .rk-stage[data-mode="3d"]>svg>g:not(.rk-ribbon)>g{transform:scale(1.65)}
      .rk-stage[data-mode="3d"]>svg>g>.rk-heading{scale:1.65}
      .rk-stage[data-mode="3d"]>svg>.followed circle{stroke-width:2px}
      .rk-follow-tag{position:absolute;pointer-events:none;transform:translate(-50%,-100%);background:#22211ded;white-space:nowrap;
        font:700 12px var(--mw-font,system-ui,sans-serif);padding:4px 8px;border-radius:5px;border-left:4px solid var(--car-color);color:white}
      .rk-follow-tag:after{content:"";position:absolute;left:50%;top:100%;transform:translateX(-50%);border:6px solid transparent;border-top-color:var(--car-color)}
      .rk-webgl:is([data-camera="orbit"],[data-camera="free"]) canvas{cursor:grab}
      .rk-webgl:is([data-camera="orbit"],[data-camera="free"]) canvas:active{cursor:grabbing}
      @container (max-width:620px){.rk-sectors{display:none}.rk-follow-tag{font-size:10px;padding:2px 5px}}
      .rk-stage>svg{display:block;width:100%;height:100%;position:absolute;inset:0;padding:32px 20px 18px}
      .rk-stage-tag,.rk-stage time{position:absolute;top:12px;left:15px;color:#f7e9d9;font:600 13px var(--mono)}
      .rk-stage time{left:auto;right:15px;color:#fff}
      .stage{background:transparent;padding:0;color:var(--ink);margin:0;container-type:inline-size}
      .stage .controls{padding:8px 2px;gap:6px;flex-wrap:nowrap}
      .stage .controls button,.stage .controls a{padding:0 8px;border-radius:8px;min-width:32px;min-height:32px;
        color:var(--ink);background:var(--paper);font-size:13px;line-height:1;border:1px solid var(--line)}
      .stage .rk-transport>button:first-child{background:var(--mw-accent-bg,light-dark(#bd4b22,#ec8a5e));
        color:var(--mw-on-accent,light-dark(#fff,#24170e));border-color:transparent}
      .stage .controls .rk-seg{padding:0;flex:none;gap:0;overflow:hidden;border-radius:9px;border:1px solid var(--line)}
      .stage .controls .rk-seg button{border:0;border-radius:0;min-height:30px;font-weight:600}
      .stage .controls button[aria-pressed=true]{background:var(--you);color:var(--accent)}
      .rk-tl{position:relative;flex:1;min-width:64px;display:flex}
      .rk-tl input[type=range]{width:100%;min-width:0;height:32px;margin:0;cursor:pointer;
        appearance:none;background:transparent;accent-color:var(--accent)}
      .rk-tl input::-webkit-slider-runnable-track{height:5px;border-radius:5px;
        background:linear-gradient(90deg,var(--accent) var(--progress),var(--line) var(--progress))}
      .rk-tl input::-webkit-slider-thumb{appearance:none;width:14px;height:14px;border-radius:50%;
        border:2px solid var(--paper);background:var(--accent);box-shadow:0 1px 4px #0004;margin-top:-4.5px}
      .rk-tl input::-moz-range-track{background:var(--line);height:5px}
      .rk-tl input::-moz-range-progress{background:var(--accent);height:5px}
      .rk-tl i{position:absolute;bottom:0;width:2px;height:6px;background:var(--accent);pointer-events:none}
      .wr{display:inline-block;border-radius:5px;padding:2px 6px;margin-inline:5px;background:#7026c6;color:white;
        font:800 11px/1.45 var(--mono);white-space:nowrap;vertical-align:middle}
      .wr.past{background:#e8ddff;color:#562591}
      .wr-link{display:block;text-align:left;margin:6px 0;font-size:13px;white-space:normal;overflow-wrap:anywhere}
      .stage .controls .rk-tl .wr-pin{position:absolute;bottom:-7px;transform:translateX(-50%);padding:0;
        min-width:16px;min-height:16px;line-height:16px;color:#ac68ff;background:none;border:0;text-shadow:0 0 2px #310d5c;z-index:2}
      .wr-flash{position:absolute;z-index:12;top:18%;left:50%;transform:translateX(-50%);pointer-events:none;
        background:linear-gradient(110deg,#421186,#852fea);color:white;border-left:4px solid #e1b6ff;border-radius:5px;
        padding:9px 15px;max-width:90%;width:max-content;overflow-wrap:anywhere;font:700 14px/1.5 var(--mono)}
      .rk-tlab{font:12px var(--mono);min-width:62px;text-align:center}
      .rk-tower{overflow:hidden}
      .rk-tower .rk-seg{display:flex;margin:10px}
      .rk-tower .rk-seg button{flex:1}
      .rk-tower .rk-runner{display:grid;grid-template-columns:32px 4px minmax(0,1fr) auto;gap:8px;align-items:center;
        width:100%;min-height:30px;padding:0 12px;background:none;color:var(--ink);border:0;border-top:1px solid var(--line);
        border-radius:0;text-align:left;font:600 13px var(--mw-font,system-ui,sans-serif)}
      .rk-runner i{height:16px;border-radius:2px}
      .rk-runner b,.rk-runner time{font:600 12px var(--mono)}
      .rk-runner time{color:var(--secondary);font-weight:400}
      .rk-runner span{min-width:0;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
      .rk-runner:hover{background:var(--soft)}
      .rk-runner[aria-pressed=true]{color:var(--accent);background:var(--you);box-shadow:inset 3px 0 var(--accent)}
      @media(pointer:coarse){.rk-tower .rk-runner{min-height:44px}}
      .rk-pick{min-width:0;max-width:min(180px,100%);text-overflow:ellipsis}
      .rk-pick.theater-only{display:none}
      .arena-theater .rk-pick.theater-only{display:inline-block}
      .match-results{margin-top:18px}
      .match-results summary{font-weight:600;cursor:pointer}
      #rank .match-results :is(th,td){padding:10px;font-size:13px}
      .rk-report{background:var(--paper);color:var(--ink);border:1px solid var(--line);border-radius:16px;padding:20px;width:min(480px,95vw)}
      .rk-report::backdrop{background:#101116ad}.rk-report canvas{width:100%;display:block;margin:12px auto}
      @container(max-width:1000px){.rk-m{grid-template-columns:minmax(0,1fr)}.rk-m-side{position:static}}
      @container(max-width:700px){
        .stage .controls{flex-wrap:wrap}.rk-tl{flex-basis:calc(100% - 200px)}
        .rk-stage time,.rk-stage-tag{font-size:11px;top:8px}
        .rk-m-top .flex{gap:4px}
        #rank .rk-m-top .btn{padding:6px;font-size:12px}
      }
      article.st-app,.rk-hdr+article.st-app{max-width:none;padding:0}
      .rk-hdr.app .rk-hdr-in{max-width:none;padding-inline:14px;min-height:52px}
      .st-app .st-body{display:grid;grid-template-columns:minmax(400px,var(--split,44%)) 6px minmax(0,1fr);
        height:calc(100dvh - var(--studio-top,56px));min-height:560px}
      .st-col{min-width:0;min-height:0;display:flex;flex-direction:column;font-size:14px}
      .st-left,.st-tools{background:var(--paper)}
      .st-tools{padding:8px 12px;border-bottom:1px solid var(--line);gap:7px;flex-wrap:nowrap}
      .st-tools button,.st-seed button{min-height:32px;padding:4px 7px;white-space:nowrap;font-size:13px}
      .st-file{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font:13px var(--mono);color:var(--muted)}
      .st-editor{flex:1;min-height:140px;display:grid;grid-template-columns:46px minmax(0,1fr);grid-template-rows:minmax(0,1fr);background:light-dark(#fffefa,#191916);overflow:hidden}
      .st-editor .editor,.st-editor .gutter,.st-editor .syntax{display:block;width:100%;height:100%;min-height:0;padding:14px 10px;border:0;resize:none;tab-size:4;
        background:transparent;font:14px/1.6 var(--mono);outline:none;white-space:pre;border-radius:0}
      .st-editor .gutter{margin:0;text-align:right;color:var(--muted);user-select:none;overflow:hidden;border-right:1px solid var(--line)}
      .st-editor :is(.editor,.syntax){grid-area:1/2;letter-spacing:normal;font-variant-ligatures:none;overflow-wrap:normal}
      .st-editor .syntax{margin:0;overflow:hidden;pointer-events:none;user-select:none;padding-bottom:32px;padding-right:32px}
      .st-editor .editor{z-index:1;color:transparent;caret-color:var(--ink);overflow:auto}
      .st-editor .editor::selection{background:#709ce566;color:transparent}
      .syntax .kw{color:light-dark(#8a2677,#dda2ff)}.syntax .literal{color:light-dark(#08644d,#91d7a3)}
      .syntax .num{color:light-dark(#90510e,#f9b469)}.syntax .comment{color:var(--muted)}
      @media(forced-colors:active){.st-editor .syntax{display:none}.st-editor .editor{color:CanvasText}}
      .st-meter{border-block:1px solid var(--line);padding:8px 12px;color:var(--muted);font:12px var(--mono)}
      .st-meter meter{accent-color:var(--accent);height:9px;max-width:80px}
      .st-actions{padding:12px;display:grid;gap:10px;container-type:inline-size;max-height:50%;overflow:auto}
      .st-try,.st-submit{display:grid;gap:8px;grid-template-columns:1.5fr 1fr 1fr auto;align-items:end}
      .st-submit{grid-template-columns:1fr 1.4fr auto;padding-top:10px;border-top:1px dashed var(--line)}
      .st-actions :is(input,select),.st-tools select{font:inherit;min-width:0;width:100%;padding:6px 8px;background:var(--paper);color:var(--ink);border:1px solid var(--line);border-radius:8px;height:36px}
      .st-tools select{max-width:100px}
      .st-seed{display:flex;gap:2px}
      .st-actions label{min-width:0;font-size:13px;display:grid;gap:4px}
      .st-actions button{min-height:36px;font-size:13px;white-space:nowrap}
      .st-actions :is(p,small){font-size:12px;line-height:1.6;color:var(--muted)}
      .st-split{cursor:col-resize;position:relative;touch-action:none}
      .st-split:after{content:"";position:absolute;inset:0 2px;background:var(--line)}
      .st-split:is(:hover,:focus):after{background:var(--accent)}
      .st-right{padding:12px 14px 16px;overflow:auto;scrollbar-gutter:stable;display:block}
      .st-pane,.st-tabs{margin-top:10px}
      .st-pane .rk-card{padding:14px 16px}
      .st-pane a{display:block;margin-top:6px}
      .st-result:not(:empty){padding:8px 12px;background:var(--soft);border-radius:10px}
      .st-tabs .rk-seg{display:flex}
      .st-mdock,.st-mtabs{display:none}
      @container(max-width:640px){
        .st-try{grid-template-columns:1.5fr 1fr 1fr}
        .st-try>button{grid-column:1/-1}
        .st-submit{grid-template-columns:1fr 1fr}
        .st-submit>button{grid-column:1/-1}
      }
      @container aif1 (max-width:900px){
        .st-app .st-body{height:auto;min-height:0;display:block;padding-bottom:80px}
        .st-mtabs{display:flex;background:var(--paper);padding:8px 12px;border-bottom:1px solid var(--line)}
        .st-mdock{display:flex;position:fixed;bottom:0;left:0;right:0;z-index:9;gap:8px;
          padding:10px 12px calc(10px + env(safe-area-inset-bottom));background:var(--paper);border-top:1px solid var(--line)}
        .st-mdock button{flex:1}
        .st-split,.st-actions :is(.st-try,.st-submit)>button{display:none}
        .st-left .st-editor{flex:none;height:52dvh;min-height:280px}
        .st-right{overflow:visible;padding:12px}
        .st-body[data-pane=code] .st-right,.st-body:not([data-pane=code]) .st-left,
        .st-body[data-pane=stage] .st-tabs,.st-body[data-pane=diag] .st-stagewrap{display:none}
        .st-actions{max-height:none}.st-tools{gap:4px;padding:6px}
        .st-tools button{padding:4px}.st-tools select{max-width:80px}
        .st-tools .st-file{display:none}
      }
      .rk-webgl,.rk-webgl canvas{position:absolute;inset:0;width:100%;height:100%;display:block}
      .rk-webgl canvas{touch-action:none}
      .rk-webgl canvas.fm-mini{inset:46px 12px auto auto;width:min(21%,32vh);height:auto;pointer-events:none;
        filter:drop-shadow(0 1px 3px #141921)}
      .rk-stage[data-mode="3d"]:has(.fm-mini)>svg,.rk-stage[data-mode="3d"]:has(.fm-strategy) .rk-lap{display:none}
      .fm-strategy{position:absolute;top:48px;left:12px;pointer-events:none;overflow:hidden;max-width:25%;
        background:#101925da;color:#fff;border-radius:10px;text-align:right;font:600 clamp(11px,1.15cqw,15px)/1.45 system-ui}
      .fm-strategy .metric{display:flex;align-items:center;gap:6px;background:#121925;padding:7px 11px}
      .fm-strategy .metric small{font:800 10px Arial;color:#f3efe6;letter-spacing:.08em}
      .fm-strategy #startSlot{display:flex;gap:5px;align-items:center;padding-right:9px;border-right:1px solid #ffffff38;margin-right:auto}
      .fm-strategy #startGrid{font:italic 800 18px Arial;color:#ffbb90}
      .fm-strategy #lap{font:italic 900 24px Arial}
      .fm-strategy #laps{color:#cec8bb;font:italic 700 15px Arial}
      .fm-strategy #laptime{font:italic 800 26px Arial;padding:5px 12px 0}
      .fm-strategy #compound,.fm-strategy #sprintState{padding:3px 12px}
      .fm-strategy #pitinfo{padding:0 12px 8px;white-space:pre-line;color:#d5def1;font-weight:500}
      @container(max-width:820px){
        .fm-strategy{top:42px;max-width:34%;transform:scale(.82);transform-origin:top left}
        .rk-stage:has(.fm-strategy) .wr-flash{top:63%;font-size:11px;padding:4px 7px}
      }
      @container(max-width:560px){
        .fm-strategy{display:none}
        .rk-stage[data-mode="3d"]:has(.fm-strategy) .rk-lap{display:inline}
      }
      .rk-webgl .fm-gauge{display:none;position:absolute;right:16px;bottom:55px;--dial:clamp(150px,min(20cqw,29vh),280px)}
      @media(min-height:570px){
        @container (min-width:570px){
          .rk-webgl:is([data-camera="chase"],[data-camera="orbit"]) .fm-gauge{display:block}
          .rk-stage[data-mode="3d"]:has(.rk-webgl:is([data-camera="chase"],[data-camera="orbit"]) .fm-gauge)
            .rk-dash :is(.rk-kmh,.rk-kmh+span,.rk-charge){display:none}
          .rk-stage[data-mode="3d"]:has(.rk-webgl:is([data-camera="chase"],[data-camera="orbit"]) .fm-gauge)
            .rk-pos{border:none;padding:0}
        }
      }
      .rk-stage[data-mode="3d"]>svg{inset:48px 12px auto auto;width:19%;height:24%;padding:4px;pointer-events:none;
        background:#22211d99;border-radius:10px}
      .rk-dash,.rk-flag{position:absolute;display:flex;align-items:baseline;gap:6px;background:#22211de8;
        color:white;padding:5px 10px;border-radius:8px;pointer-events:none;font:600 12px var(--mono)}
      .rk-dash{left:12px;bottom:53px;align-items:center;white-space:nowrap}
      .rk-charge{display:flex;align-items:center;gap:7px;padding-left:10px;margin-left:3px;border-left:1px solid #ffffff40;line-height:1.3}
      .rk-charge i{width:32px;aspect-ratio:1;border-radius:50%;
        background:conic-gradient(var(--tone) var(--level),#ffffff38 0);
        mask:radial-gradient(circle,transparent 48%,black 51%),repeating-conic-gradient(black 0deg 15deg,transparent 15deg 18deg);
        mask-composite:intersect}
      .rk-charge strong{display:block;color:var(--tone);font:800 13px Arial}
      .rk-charge span{font:600 11px var(--mw-font,system-ui,sans-serif)}
      @container(max-width:620px){
        .rk-charge{padding-left:6px;gap:4px;margin-left:1px}
        .rk-charge i{width:18px}.rk-charge strong{font-size:11px}.rk-charge span{display:none}
      }
      .rk-stage[data-mode="2d"] .rk-dash{bottom:12px}
      .rk-kmh{font:italic 900 28px/1.12 Arial;min-width:3ch;letter-spacing:-.04em;text-align:right}
      .rk-pos{color:#ffac74;padding-left:7px;border-left:1px solid #ffffff40}
      .rk-flag{top:12px;left:50%;transform:translateX(-50%);color:#ffdf72}
      .rk-flag[data-state=green]{color:#85e5ac}.rk-flag[data-state=penalty]{color:#ffad93}.rk-flag[data-state=blue]{color:#85ceff}
      .rk-watch,.rk-quality{display:flex;gap:6px;align-items:center;flex-wrap:wrap}
      .rk-watch{padding:9px 2px 0;font-size:13px}
      .rk-watch button,.rk-watch select{color:var(--ink);background:var(--paper);border:1px solid var(--line);
        min-height:32px;border-radius:8px;font:600 13px var(--mw-font,system-ui,sans-serif);padding:4px 10px;cursor:pointer}
      .rk-selects{display:flex;align-items:center;gap:6px;min-width:0;max-width:100%;margin-left:auto;color:var(--muted)}
      .rk-watch button[aria-pressed=true]{color:var(--accent);background:var(--you);border-color:var(--accent)}
      .rk-tl i[data-kind=control]{background:#cf9c36}.rk-tl i[data-kind=penalty]{height:10px;background:#e65743}
      .rk-telemetry,.rk-stewards{margin:4px 0 8px;border:1px solid var(--line);background:var(--paper);
        border-radius:12px;color:var(--ink);font:13px/1.6 var(--mono);padding:12px;display:grid;gap:10px 18px}
      .rk-telemetry{grid-template-columns:1fr 1fr 1.2fr}
      .rk-telemetry>div{display:grid;align-content:start;gap:3px;min-width:0}
      .rk-pedal,.rk-wheels>button{display:flex;align-items:center;gap:7px;justify-content:space-between}
      .rk-wheels>button{padding:2px 5px;font:inherit;color:inherit;border:0;background:none;border-radius:5px}
      .rk-wheels>button:disabled{opacity:1;cursor:default}
      .rk-wheels>button:enabled:is(:hover,[aria-pressed=true]){color:var(--accent);background:var(--you)}
      .rk-wheels>small{grid-column:1/-1;color:var(--muted);line-height:1.4}
      .rk-pedal b{text-align:right;min-width:4ch}
      .rk-pedal i{flex:1;border-radius:4px;height:7px;background:linear-gradient(to right,#37ad76 var(--pct),var(--line) var(--pct))}
      .rk-pedal:nth-child(2) i{background:linear-gradient(to right,#e56552 var(--pct),var(--line) var(--pct))}
      .rk-stewards{display:block;max-height:180px;overflow:auto}
      .rk-stewards button{width:100%;justify-content:flex-start;display:flex;gap:12px;text-align:left;
        background:none;border:0;color:var(--ink);font-size:13px;padding:4px 6px;min-height:30px}
      .rk-stewards time{color:var(--muted)}.rk-stewards button[data-kind=penalty]{color:var(--accent)}
      .moments .plain.rk-crossing,.rk-stewards button.rk-crossing{display:block;text-align:left;white-space:normal}
      .rk-crossing span{display:block;color:var(--ink);font:13px/1.6 var(--mono)}
      .rk-m-side .moments>li:has(.rk-crossing){display:block}
      .rk-stewards button:hover{background:var(--you)}
      .arena-theater .rk-watch{flex-shrink:0}
      .arena-theater :is(.rk-telemetry,.rk-stewards){max-height:22dvh;overflow:auto;flex-shrink:0}
      @container(max-width:780px){
        .rk-telemetry{grid-template-columns:1fr 1fr}
        .rk-wheels{grid-column:1/-1;grid-template-columns:1fr 1fr;column-gap:20px!important}
      }
      @container(max-width:580px){
        .rk-watch button,.rk-watch select{font-size:12px;padding:4px 6px}
        .rk-quality span,.rk-stage[data-mode="3d"]>svg{display:none}
        .rk-dash{bottom:38px;left:7px;font-size:10px;padding:4px 6px;gap:4px}
        .rk-kmh{font-size:17px}
        .rk-flag{top:38px;left:7px;transform:none;font-size:10px;padding:3px 6px}
        .rk-stage .rk-stage-tag{max-width:44%;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;left:7px}
        .rk-stage time{right:7px}
        .rk-telemetry{font-size:12px;padding:8px;gap:8px;grid-template-columns:1fr}
        .rk-wheels{grid-template-columns:1fr}
      }
      @media(max-height:540px){
        .arena-theater{overflow-y:auto}
        .arena-theater .stage{justify-content:flex-start}
        .arena-theater .rk-stage{min-height:180px}
      }
      .rk-stage .rk-stage-tag,.rk-stage time{pointer-events:none;text-shadow:0 1px 3px #0009}
      .rk-stage[data-mode="3d"] :is(.rk-stage-tag,time){background:#22211de0;border-radius:6px;padding:5px 8px;text-shadow:none}
      .rk-stage .camera-row{position:absolute;bottom:10px;right:10px;display:flex;gap:3px;padding:3px;border-radius:9px;
        background:#22211de0;backdrop-filter:blur(8px)}
      .rk-stage .camera-row button{font:600 12px var(--mw-font,system-ui,sans-serif);min-height:28px;padding:4px 9px;color:#fff;background:none;border:0;border-radius:6px}
      .rk-stage .camera-row button[aria-pressed=true]{background:var(--mw-accent-bg,light-dark(#bd4b22,#ec8a5e));color:var(--mw-on-accent,light-dark(#fff,#24170e))}
      .rk-stage .load3d{position:absolute;bottom:14px;left:50%;transform:translateX(-50%);width:max-content;max-width:90%;
        background:#111b;color:#fff;padding:7px 12px;font-size:13px;border-radius:9px;pointer-events:none}
      .rk-stage .focus3d{position:absolute;bottom:12px;left:12px;background:#22211de0;padding:7px 10px;
        border-radius:7px;border-left:3px solid;max-width:calc(100% - 185px);white-space:nowrap;
        text-overflow:ellipsis;overflow:hidden;font:600 13px var(--mono);pointer-events:none}
      .stage .controls .rk-vmode button{min-width:36px}
      .stage .controls .rk-theater{gap:5px}
      .rk-theater svg{width:16px;height:16px}
      .arena-theater{position:fixed;inset:0;box-sizing:border-box;width:100vw;height:100dvh;
        max-width:none;max-height:none;margin:0;padding:12px clamp(12px,2vw,36px);border:0;
        background:var(--mw-bg,light-dark(#faf8f3,#171613));color:var(--ink);overscroll-behavior:contain}
      .arena-theater::backdrop{background:#101216}
      .arena-theater .stage{height:100%;display:flex;flex-direction:column;justify-content:center}
      .arena-theater .rk-stage{flex:1;min-height:120px;aspect-ratio:auto}
      .arena-theater .controls{flex-shrink:0}
      @container(max-width:820px){
        .stage .controls.rk-transport{flex-wrap:wrap}
        .stage .controls .rk-tl{flex-basis:calc(100% - 220px)}
        .rk-vmode{margin-left:auto}
      }
      @container(max-width:500px){
        .stage .controls.rk-transport{gap:4px}
        .stage .controls.rk-transport .rk-seg button{min-width:24px;padding:0 5px;font-size:12px}
        .stage .controls.rk-transport .rk-tl{flex-basis:calc(100% - 200px)}
        .rk-theater span{display:none}
        .rk-stage .focus3d{bottom:7px;left:7px;font-size:11px;padding:5px;max-width:calc(100% - 185px)}
        .rk-stage .camera-row{right:6px;bottom:6px}
        .rk-stage .camera-row button{font-size:11px;min-height:23px;padding:3px 6px}
      }
    </style>
    <article lang="zh-CN">
      <div id="episode">
        <header class="hero">
          <svg aria-hidden="true" viewBox="0 0 700 360" preserveAspectRatio="xMidYMid slice">
            <defs>
              <linearGradient id="road" x2="0" y2="1">
                <stop stop-color="#191e27"/><stop offset=".52" stop-color="#38414b"/><stop offset="1" stop-color="#181d24"/>
              </linearGradient>
              <linearGradient id="paint" x2="0" y2="1">
                <stop stop-color="#a93416"/><stop offset=".16" stop-color="#ff8841"/><stop offset=".5" stop-color="#ffb36b"/>
                <stop offset=".7" stop-color="#ff7027"/><stop offset="1" stop-color="#9c2b12"/>
              </linearGradient>
              <linearGradient id="rubber" x2="1" y2="0">
                <stop stop-color="#080a0d"/><stop offset=".35" stop-color="#30333a"/><stop offset="1" stop-color="#0b0e13"/>
              </linearGradient>
              <g id="wheel">
                <rect x="-38" y="-20" width="76" height="40" rx="9" fill="url(#rubber)" stroke="#090b0e" stroke-width="3"/>
                <path d="M-29 -19H29M-29 19H29" stroke="#f59f40" stroke-width="2"/>
              </g>
              <g id="half">
                <path d="M-144 0l-35 -70 59 63 11 -61 32 59M110 0l25 -63 46 56" fill="none" stroke="#10131a" stroke-width="8"/>
                <use href="#wheel" x="-144" y="-78"/><use href="#wheel" x="153" y="-78"/>
                <path d="M-235 0l-4 -93 39 -5 14 74 115 3 25 -35 149 3 48 21 35 2v30" fill="#0d1118"/>
                <path d="M-239 -93l7 86m6 -81 7 69m-5 -70 19 -3 3 10" stroke="#f97632" fill="none" stroke-width="5"/>
                <path d="M-215 0l5 -7 123 -10 40 -9 13 -23q27 -13 77 1l80 27 67 16v5" fill="url(#paint)"/>
                <path d="M-28 -39q31 -17 101 12l-30 1 -58 -4z" fill="#141a22"/>
                <path d="M-38 -27l-9 -28 -12 -3" fill="none" stroke="#ff8841" stroke-width="5"/>
                <path d="M199 0v-68h45V0" fill="#0c1016" stroke="#424752" stroke-width="2"/>
                <path d="M198 -68h49M234 -65V0" stroke="#ff7432" stroke-width="5"/>
              </g>
            </defs>
            <path fill="url(#road)" d="M0 0h700v360H0z"/>
            <g transform="translate(360 175) rotate(-16)">
              <path stroke="#e86436" stroke-width="32" d="M-550 -145h1100"/>
              <path stroke="#ebe7df" stroke-dasharray="58 58" stroke-width="32" d="M-550 -145h1100"/>
              <path stroke="#fff" opacity=".64" stroke-width="4" d="M-550 -122h1100M-550 135h1100"/>
              <path stroke="#fff" opacity=".18" stroke-width="2" d="M-480 -109h340M60 -112h400M-30 113h230M-380 107h270M260 49h150M300 59h150"/>
              <ellipse cy="12" rx="252" ry="76" fill="#000" opacity=".34"/>
              <use href="#half"/><use href="#half" transform="scale(1 -1)"/>
              <path d="M-65 0Q-45 -35 18 -19L112 0 18 19Q-45 35 -65 0" fill="#171b23"/>
              <circle r="15" cx="-12" fill="#dce8eb"/><path d="M-21 -10v20" stroke="#252e38" stroke-width="7"/>
              <path d="M12 -19Q-70 -24 -47 0Q-70 24 12 19M-64 0h24" fill="none" stroke="#f8833a" stroke-width="5"/>
              <text x="29" y="7" fill="white" font-family="Arial,sans-serif" font-size="20" font-weight="900" font-style="italic">AIF1</text>
            </g>
          </svg>
          <div class="kicker" id="label"></div>
          <h1>AIF1 方程式赛车</h1>
          <p>设计赛车，编写 AI 车手。从排位赛的飞驰圈到正赛的最后一次进站，每一步都由你的程序决定。</p>
          <nav aria-label="赛事入口"></nav>
        </header>
        <div class="facts">
          <div><b>8</b><span>天梯赛道</span></div><div><b>12</b><span>日常赛圈数</span></div>
          <div><b>10 ms</b><span>常规单步预算</span></div>
        </div>
        <section>
          <div class="head"><h2>规则速览</h2></div>
          <div class="rules">
            <div><h3><span>01</span>排位发车</h3><p>按排位成绩决定发车顺序。北环正赛 4 圈，巴林和其他分站 12 圈。</p></div>
            <div><h3><span>02</span>程序驾驶</h3><p>每 0.1 秒决定目标速度、横向位置和增压。首步可用 1000 毫秒，此后每步 10 毫秒。</p></div>
            <div><h3><span>03</span>进站策略</h3><p>北环短赛可零停，其余干地短赛至少使用两种配方。观察胎温和磨损，提前预约换胎，未执行的罚时计入成绩。</p></div>
          </div>
        </section>
        <section id="race" hidden><div class="head"><h2>正赛成绩</h2></div></section>
      </div>
      <section id="rank" hidden>
        <div class="head"><h2>车队总榜</h2><nav aria-label="排位入口"></nav></div>
        <div class="toolbar"><input type="search" aria-label="搜索车队、Bot 或作者" placeholder="搜索车队、Bot 或作者">
          <small aria-live="polite"></small></div>
        <div id="rows"></div>
      </section>
      <div role="status"></div>
    </article>`

  function node(name, text, cls) {
    const el = document.createElement(name)
    if (text != null) el.textContent = text
    if (cls) el.className = cls
    return el
  }

  function address(value) {
    if (typeof value !== 'string' || !value.trim()) return
    try {
      const url = new URL(value, document.baseURI)
      if (['http:', 'https:'].includes(url.protocol) ||
          (location.protocol === 'file:' && url.protocol === 'file:' && !url.host)) return url.href
    } catch { return }
  }

  function link(parent, text, path, cls = 'action') {
    const href = address(path)
    if (!href) return
    const anchor = node('a', text, cls)
    anchor.href = href
    parent.append(anchor)
  }

  const arena = 'https://arena.meowllm.top'
  const pages = [
    ['board','rank','排位总榜','总榜'], ['studio','studio','写 Bot','写 Bot'], ['me','bot','我的 Bot','我的'],
    ['forum','forum','讨论','讨论'], ['guide','guide','新手指引','指引']
  ]
  const signs = {
    expand:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
    collapse:'M9 4v5H4m16 0h-5V4m0 16v-5h5M4 15h5v5',
    search:'M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0M16 16l6 6',
    board:'M7 4h10v5a5 5 0 0 1-10 0z M7 6H3q0 6 5 6m9-6h4q0 6-5 6m-4 2v6m-5 0h10',
    studio:'m8 6-6 6 6 6m8-12 6 6-6 6',
    me:'M17 8a5 5 0 1 1-10 0 5 5 0 0 1 10 0M4 21a8 8 0 0 1 16 0',
    forum:'M6 4h12q3 0 3 3v8q0 3-3 3h-8l-5 4v-4q-2 0-2-3V7q0-3 3-3z',
    guide:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 11v5m0-9v.5',
    back:'m15 5-7 7 7 7', down:'m6 9 6 6 6-6',
    auto:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0M12 3v18',
    dark:'M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11z',
    light:'M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1',
    logo:'M6.5 11 12 7l5.5 4m-11 5L12 12l5.5 4M9 19h6',
    soccer:'M8 10l4-3 4 3-1.5 5h-5zM12 7V4M8 10 5 9m11 1 3-1m-4.5 6 2 3m-7-3-2 3',
    boomerang:'M5 7Q10 9 12 17Q14 10 19 7',
    aif1:'M5 16h14M7 13l2-5h6l2 5M5 9v3m14-3v3M6 17v1m12-1v1'
  }

  function icon(key) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg','svg')
    const add = (tag,props) => {
      const shape = document.createElementNS(svg.namespaceURI,tag)
      for (const [k,v] of Object.entries(props)) shape.setAttribute(k,v)
      svg.append(shape)
    }
    const colors = {soccer:'#207747',boomerang:'#3a2a18',aif1:'#ca4e30'}
    svg.setAttribute('viewBox','0 0 24 24')
    svg.setAttribute('aria-hidden','true')
    svg.setAttribute('class',colors[key] ? 'rk-gico' : 'ico')
    if (colors[key]) add('circle',{cx:12,cy:12,r:12,fill:colors[key]})
    if (key === 'logo') add('rect',{width:24,height:24,rx:6,fill:'var(--mw-brand,#e8754a)'})
    if (key === 'soccer') add('circle',{cx:12,cy:12,r:8,fill:'#fff'})
    if (key === 'auto') add('path',{d:'M12 3a9 9 0 0 1 0 18Z',fill:'currentColor'})
    add('path',{d:signs[key],fill:key === 'soccer' ? '#202421' : 'none',
      stroke:({soccer:'#202421',boomerang:'#f4bd60',logo:'white',aif1:'white'})[key] || 'currentColor',
      'stroke-width':key === 'soccer' ? 1.1 : key === 'boomerang' ? 3 : 2.2,
      'stroke-linecap':'round','stroke-linejoin':'round'})
    return svg
  }

  const tabFor = (view,key) => view === 'bot' ? (key === 'me' ? 'me' : '') :
    ['episode','featured'].includes(view) ? '' : ['guide','studio'].includes(view) ? view : 'board'
  const gamePath = tab => ({guide:'guide.html',studio:'studio.html',me:'bot.html#me'})[tab] || ''
  const projectFiles = {rank:'',studio:'studio.html',guide:'guide.html',bot:'bot.html',match:'m.html'}
  const rankBase = address(script?.dataset.rankBase)?.replace(/\/?$/,'/')

  function gameLink(slug,text,url) {
    const a = node('a')
    a.dataset.game = slug
    a.href = url
    a.title = text
    a.setAttribute('aria-label',text)
    a.append(icon(slug),node('span',text))
    return a
  }

  // 在站方生成的项目切换器上增补入口，保留原账号与主题节点。 Extend the host switcher in place.
  function registerGame(rank,episode) {
    const sync = () => {
      const header = document.getElementById('rk-hdr')
      const games = header?.querySelector('.rk-gsw')
      if (games) {
        const selected = header.querySelector('[data-nav][aria-current]')?.dataset.nav
        const own = location.href.split(/[?#]/)[0].startsWith(rank)
        let item = games.querySelector('[data-game="aif1"]')
        if (!item) {
          item = gameLink('aif1','AIF1',rank)
          games.append(item)
        }
        if (!document.getElementById('aif1-switch-fit')) {
          const fit = node('style',`
            @media(max-width:1340px){
              #rk-hdr .rk-hdr-in{gap:0 9px}#rk-hdr .rk-nav{margin-left:0}
              #rk-hdr .rk-nav a{padding-inline:8px}#rk-hdr .rk-gsw a{padding-right:8px}
            }
            @media(min-width:901px) and (max-width:1170px){
              #rk-hdr .rk-nav .l,#rk-hdr .rk-me-menu .n{display:none}
              #rk-hdr .rk-nav .s{display:inline}
              #rk-hdr .rk-hdr-in{padding-inline:12px}
            }
            @media(max-width:610px){
              #rk-hdr .rk-logo .t,#rk-hdr .rk-arena,#rk-hdr .rk-me-menu .n{display:none}
              #rk-hdr .rk-hdr-in{gap:0 4px}#rk-hdr .rk-gsw a{padding-inline:4px;gap:4px}
            }
            @media(max-width:425px){#rk-hdr .rk-gsw a:not([aria-current]) span{display:none}}
          `)
          fit.id = 'aif1-switch-fit'
          document.head.append(fit)
        }
        item.href = own ? rank : rank+gamePath(selected)
        if (own) {
          for (const other of games.querySelectorAll('[data-game][aria-current]')) {
            if (other !== item) other.removeAttribute('aria-current')
          }
          item.setAttribute('aria-current','true')
          const file = location.pathname.split('/').pop()
          const active = file === 'bot.html' ? (location.hash === '#me' ? 'me' : '') :
            file === 'studio.html' ? 'studio' : file === 'guide.html' ? 'guide' : 'board'
          for (const a of header.querySelectorAll('.rk-nav [data-nav]')) {
            const tab = a.dataset.nav
            if (['board','studio','guide','me'].includes(tab)) a.href = rank+gamePath(tab)
            if (tab === active) a.setAttribute('aria-current','page')
            else a.removeAttribute('aria-current')
          }
        }
      }
      const nav = document.querySelector('.mw-header .mw-nav')
      if (nav && address(episode) && !nav.querySelector('[data-game="aif1"]')) {
        const a = node('a','AIF1')
        a.dataset.game = 'aif1'
        a.href = address(episode)
        if (a.pathname === location.pathname) a.setAttribute('aria-current','page')
        nav.append(a)
      }
    }
    sync()
    const observer = new MutationObserver(changes => {
      if (changes.some(c => c.target.closest?.('#rk-hdr,.mw-header') ||
          [...c.addedNodes].some(n => n.matches?.('#rk-hdr,.mw-header') || n.querySelector?.('#rk-hdr,.mw-header')))) sync()
    })
    observer.observe(document.documentElement,{childList:true,subtree:true})
    window.addEventListener('hashchange',sync)
  }

  function rankHeader(view,key,data,go,signal) {
    const links = data.links || {}
    const active = tabFor(view,key)
    const header = node('header',null,'rk-hdr')
    const inner = node('div',null,'rk-hdr-in')
    const logo = node('a',null,'rk-logo')
    logo.href = address(links.hall) || arena+'/rank/'
    const title = node('span')
    title.append(node('strong','排位赛'),node('small','AI 算法对抗大赛'))
    logo.append(icon('logo'),title)
    const games = node('nav',null,'rk-gsw')
    games.setAttribute('aria-label','切换游戏')
    for (const [slug,name] of [['soccer','足球'],['boomerang','回旋镖']]) {
      games.append(gameLink(slug,name,arena+'/rank/'+slug+'/'+gamePath(active)))
    }
    const current = go('rank','','','game')
    current.append(icon('aif1'),node('span','AIF1'))
    current.dataset.game = 'aif1'
    current.setAttribute('aria-current','true')
    games.append(current)
    const nav = node('nav',null,'rk-nav')
    nav.setAttribute('aria-label','排位赛')
    for (const [tab,target,label,short] of pages) {
      const el = target === 'forum' ? node('a') : go(target,tab === 'me' ? 'me' : '','','nav-link')
      if (target === 'forum') el.href = address(links.forum) || arena+'/rank/forum/'
      el.dataset.nav = tab
      el.setAttribute('aria-label',label)
      el.append(icon(tab),node('span',label,'long'),node('span',short,'short'))
      if (tab === active) el.setAttribute('aria-current','page')
      nav.append(el)
    }
    const right = node('div',null,'rk-hdr-r')
    const back = go('episode','','','rk-arena')
    back.setAttribute('aria-label','节目网站')
    back.append(icon('back'),node('span','节目网站'))
    const theme = button('',() => {
      const root = document.documentElement
      root.dataset.theme = ({dark:'light',light:'auto'})[root.dataset.theme] || 'dark'
      updateTheme()
    },'mw-theme')
    function updateTheme() {
      const value = document.documentElement.dataset.theme
      theme.title = '切换主题 · '+(value === 'dark' ? '深色' : value === 'light' ? '浅色' : '跟随系统')
      theme.setAttribute('aria-label',theme.title)
      theme.replaceChildren(icon(['light','dark'].includes(value) ? value : 'auto'))
    }
    updateTheme()
    right.append(back,theme)
    const name = data.me?.user?.nick || data.me?.user?.name || myTeam(data,data.board || data)
    if (name) {
      const account = node('details',null,'rk-me-menu')
      const trigger = node('summary')
      trigger.setAttribute('aria-label','账号菜单 · '+name)
      const face = node('span',name.slice(0,1).toUpperCase(),'avatar')
      trigger.append(face,node('span',name,'nick'),icon('down'))
      const menu = node('div',null,'rk-menu')
      menu.append(go('bot','me','我的 Bot','nav-link'),go('studio','','写 Bot','nav-link'))
      link(menu,'账号设置',links.account,'nav-link')
      account.append(trigger,menu)
      right.append(account)
      document.addEventListener('click',e => {
        if (!e.composedPath().includes(trigger)) account.open = false
      },{signal})
      account.onkeydown = e => {
        if (e.key === 'Escape') { account.open = false; trigger.focus() }
      }
    } else {
      const login = go('bot','me','登录','nav-link')
      if (address(links.login)) login.href = address(links.login)
      right.append(login)
    }
    inner.append(logo,games,nav,right)
    if (view === 'studio') header.classList.add('app')
    header.append(inner)
    return header
  }

  function colorCode(target,source,lang) {
    const fragment = document.createDocumentFragment()
    const tokens = /"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|#.*|\/\/.*|\b(?:as|def|class|int|double|bool|string|auto|using|const|namespace|void|for|in|if|not|else|while|import|return|break|continue|from|print|and|or)\b|\b\d+(?:\.\d+)?/g
    let offset = 0
    for (const {0:value,index} of source.matchAll(tokens)) {
      fragment.append(source.slice(offset,index))
      const cls = /^["']/.test(value) ? 'literal' : /^\d/.test(value) ? 'num' :
        value.startsWith(lang==='cpp'?'//':'#') ? 'comment' : 'kw'
      fragment.append(node('span',value,cls))
      offset=index+value.length
    }
    fragment.append(source.slice(offset)+'\n')
    target.replaceChildren(fragment)
  }

  const setupKey=(id,v)=>'aif1.setup.'+JSON.stringify([id,v])
  function readSetup(id,v) {
    try {return JSON.parse(localStorage.getItem(setupKey(id,v)))} catch {return null}
  }

  function showStudio(section,ctx,state,go,signal,services) {
    const {data,races,teams} = ctx
    const myId = myTeam(data,ctx.board)
    const me = teams.get(myId)
    const localDesign = services.local && me ? readSetup(myId,version(me.e)) : null
    const key = 'aif1.studio.'+(data.me?.user?.id ?? (myId || 'guest'))
    const params = new URLSearchParams(location.hash.slice(1))
    const repeat = state.rematch || params.get('rematch')
    const previous = races.get(repeat)
    delete state.rematch
    const python = data.starter ?? [
      'import json, sys','','for line in sys.stdin:',
      '    obs = json.loads(line)','    car = obs["car"]',
      '    speed = min(obs["limits"]) * 0.85',
      '    pit = []','    if "total_laps" in obs:',
      '        speed = min(speed, car["traffic_speed"])',
      '        stop = car["lap"] > obs["total_laps"] / 2',
      '        order = 2 if stop and not car["stops"] else 0',
      '        pit = [order if obs["turn"] else 3]',
      '    left = car["left"]','    lane = car.get("pit", {})',
      '    if "merge" in lane:',
      '        left = lane["target_left"] * (1 if lane["blocked"] else 1-lane["merge"])',
      '    elif (lane.get("mandatory") or lane.get("requested")) and 0 < lane["entry_distance"] < 280:',
      '        if not lane.get("blocked") and lane["entry_distance"] < 120: left = lane["guide"][2][1]',
      '        speed = min(speed, ((lane["speed_limit"]-.3)**2 + 28*obs["brake_grip"]*max(0,lane["entry_distance"]-6))**.5)',
      '    print(speed, left, 0, *pit, flush=True)',''
    ].join('\n')
    const templates = {python,...data.templates}
    let saved = {}
    try { saved = JSON.parse(localStorage.getItem(key)) || {} } catch {}
    const form = state.form ??= {drafts:{},lang:'python',...saved}
    if (!Object.hasOwn(templates,form.lang)) form.lang='python'
    if (!form.drafts || typeof form.drafts !== 'object') form.drafts={}
    const body = node('div',null,'st-body')
    const left = node('section',null,'st-col st-left')
    const right = node('section',null,'st-col st-right')
    const split = node('div',null,'st-split')
    split.tabIndex=0
    split.setAttribute('role','separator')
    split.setAttribute('aria-orientation','vertical')
    split.setAttribute('aria-label','调整编辑器宽度')
    const resize = pct => {
      form.split = Math.min(62,Math.max(30,pct))
      body.style.setProperty('--split',form.split+'%')
      split.setAttribute('aria-valuenow',Math.round(form.split))
    }
    resize(Number(form.split)||44)
    split.onpointerdown = e => split.setPointerCapture(e.pointerId)
    split.onpointermove = e => {
      if (split.hasPointerCapture(e.pointerId)) resize(100*(e.clientX-body.getBoundingClientRect().left)/body.clientWidth)
    }
    split.onpointerup = () => persist()
    split.onkeydown = e => {
      if (['ArrowLeft','ArrowRight'].includes(e.key)) {
        e.preventDefault()
        resize(form.split+(e.key==='ArrowLeft'?-2:2))
        persist()
      }
    }
    function select(title,options,initial) {
      const el = node('select')
      el.setAttribute('aria-label',title)
      for (const [value,label] of options) el.add(new Option(label,value))
      if (options.some(([v])=>v===initial)) el.value = initial
      return el
    }
    function input(title,value,limit) {
      const el = node('input')
      el.setAttribute('aria-label',title)
      el.placeholder = title
      el.maxLength = limit
      el.value = value || ''
      return el
    }
    const langs = select('语言',Object.keys(templates).map(k=>[k,k==='python'?'Python':k==='cpp'?'C++':k]),form.lang)
    const filename = node('span',null,'st-file')
    const code = node('textarea',null,'editor')
    code.setAttribute('aria-label','车手代码')
    code.spellcheck=false
    code.wrap='off'
    const gutter = node('pre',null,'gutter')
    gutter.setAttribute('aria-hidden','true')
    const syntax = node('pre',null,'syntax')
    syntax.setAttribute('aria-hidden','true')
    code.onscroll = () => {
      gutter.scrollTop=syntax.scrollTop=code.scrollTop
      syntax.scrollLeft=code.scrollLeft
    }
    const count = node('span')
    const meter = node('meter')
    meter.max = data.sourceLimit || 1
    meter.hidden = !data.sourceLimit
    const draft = node('span',null,'sp')
    function persist() {
      try {localStorage.setItem(key,JSON.stringify(form));draft.textContent='本机草稿已保存'}
      catch {draft.textContent='草稿仅保留在当前页面'}
    }
    function refresh() {
      const size = Array.from(code.value).length
      count.textContent = size+' 字符'+(data.sourceLimit?' / '+data.sourceLimit:'')
      meter.value = size
      gutter.textContent = code.value.split('\n').map((_,i)=>i+1).join('\n')
      colorCode(syntax,code.value,form.lang)
      code.onscroll()
    }
    code.oninput = () => {form.drafts[form.lang]=code.value;refresh();persist()}
    function loadCode() {
      code.value = form.drafts[form.lang] ?? templates[form.lang]
      filename.textContent = form.lang==='cpp' ? 'driver.cpp' : 'driver.py'
      refresh()
    }
    langs.onchange = () => {form.lang=langs.value;loadCode();persist()}
    loadCode()
    const open = node('input')
    open.type='file'
    open.accept='.py,.cpp,.cc,.cxx,.txt'
    open.hidden=true
    open.onchange = async () => {
      const file = open.files[0]
      if (!file) return
      const text = await file.text()
      open.value=''
      if (code.value !== templates[form.lang] && !window.confirm('用选中的文件替换当前草稿？')) return
      if (/\.(cpp|cc|cxx)$/i.test(file.name) && templates.cpp) langs.value='cpp'
      if (/\.py$/i.test(file.name)) langs.value='python'
      langs.onchange()
      code.value=text
      code.oninput()
    }
    const save = () => download(filename.textContent,new Blob([code.value],{type:'text/plain'}))
    const tools = wrap('div','st-tools',langs,filename,node('span',null,'sp'),
      button('打开',()=>open.click()),button('下载',save),button('模板',()=>{
        if (code.value !== templates[form.lang] && window.confirm('用起始模板替换当前草稿？')) {
          code.value=templates[form.lang];code.oninput()
        }
      }),open)
    const stagewrap = node('div',null,'st-stagewrap')
    const result = node('div',null,'st-result')
    result.setAttribute('aria-live','polite')
    const pane = node('div',null,'st-pane')
    let control,playback,diag = '',stderr = ''
    function show(event,layout,caption) {
      playback?.abort()
      playback = new AbortController()
      stagewrap.replaceChildren()
      control = event?.playback && stage(stagewrap,layout,event.playback,playback.signal,caption,event.playback.moments,ctx.viewer,event.track,ctx.fleet(event))
      if (!control) stagewrap.append(wrap('div','rk-stage',node('span','试跑后在此查看回放','rk-stage-tag')))
    }
    signal.addEventListener('abort',()=>playback?.abort(),{once:true})
    const recent = [...races].reverse()
    const demo = previous || recent.find(([,e])=>e.playback)?.[1]
    const opponents = [...teams.values()].filter(t=>t.id!==myId)
    const defaultOpp = previous?.cars.find(c=>carId(c)!==myId)
    const opp = select('试跑对手',[['','自动匹配'],...opponents.map(t=>[t.id,t.name])],defaultOpp ? carId(defaultOpp) : form.opponent)
    const track = select('赛道',Object.entries(data.tracks || tracks).filter(([id])=>id!=='baku'),previous?.track || form.track || demo?.track)
    const seed = input('随机',String(previous?.playback?.seed ?? form.seed ?? ''),12)
    seed.inputMode='numeric'
    const dice = button('⚄',()=>{seed.value=Math.floor(Math.random()*2147483647);seed.oninput()})
    dice.title='随机种子'
    const name = input('Bot 名字',form.name ?? teams.get(myId)?.name,40)
    const note = input('版本备注（可选）',form.note,120)
    for (const [k,field] of Object.entries({opponent:opp,track,seed,name,note})) {
      field.oninput = () => { form[k]=field.value;persist() }
    }
    show(demo,data.layouts?.[demo?.track],'存档回放 · '+trackName(demo?.track || ''))
    let tab = 'diag'
    function diagnostics(next) {
      tab=next
      const content = node('div',null,'rk-card')
      pane.replaceChildren(content)
      if (tab==='matches') {
        if (!recent.length) content.append(node('p','暂无最近对局。'))
        for (const [id,race] of recent.slice(0,20)) content.append(go('match',id,raceTitle(id,race),'text-link'))
      } else if (tab==='api') {
        content.append(node('b','本地试跑'),node('pre','python -X utf8 tracks/race.py --mode short --track '+track.value+' '+filename.textContent+' tracks/drivers/reserve.py'))
        link(content,'管理 API Token',data.links?.tokens,'text-link')
        content.append(go('guide','','新手指引','text-link'))
      } else if (tab==='log') {
        content.append(node('pre',stderr || '暂无私密 stderr。'))
        if (stderr) content.append(copyButton('复制日志',stderr))
      } else {
        content.append(node('b','编译与体检'),node('pre',diag || (previous ? '已带入对局 #'+repeat+' 的试跑条件。' :
          services.local ? '本机裁判 · 单车排位 + 8 车短赛。Ctrl + Enter 试跑，编辑后的代码请在本机终端审核。' :
          services.run ? '按 Ctrl + Enter 试跑当前代码。' : '离线回放。运行 AIF1-Arena.cmd 可连接本机裁判。')))
      }
    }
    const tabs = segments('诊断内容',[['diag','编译与体检'],['log','私密 stderr'],['matches','最近对局'],['api','API Token & CLI']],tab,diagnostics)
    diagnostics(tab)
    const mobile = segments('工作区',[['code','代码'],['stage','舞台'],['diag','诊断']],'code',next=>{
      body.dataset.pane=next
      if (next!=='stage') control?.pause()
    })
    body.dataset.pane='code'
    function switchPane(next) {
      tabs.firstChild.click()
      if (mobile.getClientRects().length) mobile.children[next==='stage'?1:2].click()
    }
    const runBtn = button('试跑一局',()=>request('run'))
    const submitBtn = button('提交排位',()=>request('submit'),'primary')
    runBtn.title='Ctrl + Enter'
    submitBtn.title='Ctrl + Shift + Enter'
    const dock = wrap('div','st-mdock',button('试跑一局',()=>runBtn.click()),button('提交排位',()=>submitBtn.click(),'primary'))
    async function request(action) {
      if (runBtn.disabled) return
      stderr=''
      const submit = action==='submit'
      if (!code.value.trim() || (data.sourceLimit && Array.from(code.value).length>data.sourceLimit)) {
        diag='请检查代码是否为空或超过字符上限。';switchPane('diag');return
      }
      if (!submit && seed.value && !/^\d+$/.test(seed.value)) {diag='种子需要填写非负整数。';switchPane('diag');return}
      if (data.me===null || typeof services[action]!=='function') {
        diag=data.me===null?'请先登录。':submit?'当前未连接排位提交服务，代码未发送。':'未连接试跑服务。离线包请运行 AIF1-Arena.cmd 打开本机裁判。'
        switchPane('diag')
        link(pane.firstChild,'去登录',data.me===null && data.links?.login,'text-link')
        if (submit) link(pane.firstChild,'前往提交页',data.links?.submit,'text-link')
        return
      }
      if (submit && !name.value.trim()) {diag='请填写 Bot 名字。';switchPane('diag');return}
      if (submit && !window.confirm('将当前代码提交到排位赛？')) return
      const payload = {source:code.value,language:form.lang,name:name.value,note:note.value,
        opponent:opp.value,track:track.value,seed:seed.value ? Number(seed.value) : null}
      if (!submit && previous) payload.rematch=repeat
      if (!submit && localDesign) payload.design=localDesign
      runBtn.disabled=submitBtn.disabled=true
      diag=submit?'正在提交…':services.local?'本机裁判正在运行排位与短赛，修改过的代码请先在终端审核。':'正在试跑…'
      result.textContent=diag
      if (services.local && !submit) runBtn.textContent='裁判运行中…'
      control?.pause()
      tabs.firstChild.click()
      try {
        const response=await services[action](payload,{signal})
        if (signal.aborted) return
        diag=response.message || (submit?'站方已返回提交结果。':'试跑结束。')
        stderr=response.stderr || ''
        result.textContent=diag
        if (!submit) {
          show(response.event,response.layout || data.layouts?.[payload.track],'试跑 · '+trackName(payload.track))
          if (!control) diag+=' 未收到可播放的轨迹。'
        }
        switchPane(!submit && control?'stage':'diag')
      } catch (err) {
        if (!signal.aborted) {diag=err.message;result.textContent=diag;switchPane('diag')}
      } finally {runBtn.disabled=submitBtn.disabled=false;runBtn.textContent='试跑一局'}
    }
    code.onkeydown = e => {
      if ((e.ctrlKey || e.metaKey) && e.key==='Enter') {e.preventDefault();request(e.shiftKey?'submit':'run')}
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase()==='s') {e.preventDefault();save()}
      if (e.key==='Tab' && !e.shiftKey) {e.preventDefault();code.setRangeText('    ',code.selectionStart,code.selectionEnd,'end');code.oninput()}
    }
    const actions = wrap('div','st-actions',
      wrap('div','st-row st-try',wrap('label','','试跑对手',opp),wrap('label','','赛道',track),
        wrap('label','','种子',wrap('span','st-seed',seed,dice)),runBtn),
      wrap('div','st-submit',name,note,submitBtn))
    if (data.me===null) {
      const login=wrap('div','flex',node('b','试跑和提交需要登录'))
      link(login,'登录',data.links?.login,'action btn primary')
      actions.prepend(login)
    }
    if (localDesign) actions.append(node('small','本机试跑 · 使用已保存的赛车设定 '+localDesign.car_name))
    actions.append(node('small',services.submit?'通过体检后，站方会更新出战版本。':'本机草稿 · 尚未连接站方提交服务'))
    left.append(tools,wrap('div','st-editor',gutter,syntax,code),wrap('div','st-meter',count,meter,draft),actions)
    right.append(stagewrap,result,wrap('div','st-tabs',tabs,pane))
    body.append(left,split,right)
    section.append(wrap('div','st-mtabs',mobile),body,dock)
  }

  function showGuide(section,data,go) {
    const head = node('div',null,'head')
    head.append(node('h1','新手指引'),go('studio','','写 Bot','action primary'))
    section.append(head)
    for (const [name,copy] of [
      ['编写车手','程序逐行读取 JSON 观测。单圈赛输出目标速度、左偏距离和增压开关，多圈赛再加一列轮胎指令。每次输出后立即刷新。'],
      ['本地试跑','下载 driver.py 放到 AIF1 仓库根目录，在终端执行下面的命令。'],
      ['查看成绩','从排位总榜打开车队档案，选择参赛记录查看单局成绩和轨迹。点击回放下方的车手名可以单独突出显示。']
    ]) {
      const card = node('div',null,'panel')
      card.append(node('h3',name),node('p',copy))
      if (name === '本地试跑') card.append(node('code','python -X utf8 tracks/race.py --mode short --track shanghai driver.py tracks/drivers/reserve.py'))
      section.append(card)
    }
    link(section,'选手协议 ↗',data.links?.rules || 'https://github.com/Alpaca233114514/AIF1/blob/main/tracks/PROTOCOL.md','text-link')
  }

  function table(parent, label, headers, rows) {
    const box = node('div', null, 'box')
    parent.replaceChildren(box)
    if (!rows.length) {
      box.append(node('div', '暂无匹配记录', 'empty'))
      return
    }
    const grid = node('table')
    grid.setAttribute('aria-label', label)
    const head = grid.createTHead().insertRow()
    for (const [title, cls] of headers) head.append(node('th', title, cls))
    const body = grid.createTBody()
    for (const values of rows) {
      const tr = body.insertRow()
      values.forEach((value, i) => {
        const td = tr.insertCell()
        td.className = headers[i][1] || ''
        if (i === 0 && value > 0 && value <= 3) td.classList.add('medal')
        if (value instanceof HTMLElement) td.append(value)
        else td.textContent = value ?? '—'
      })
    }
    box.append(grid)
    return grid
  }

  function clock(seconds) {
    const ms = Math.round(seconds * 1000)
    return Math.floor(ms / 60000) + ':' + (ms % 60000 / 1000).toFixed(3).padStart(6, '0')
  }

  function showRace(section, result) {
    const {names, score, stats} = result
    if (!Array.isArray(names) || !Array.isArray(score) || names.length !== score.length ||
        !Array.isArray(stats?.cars) || stats.cars.length !== names.length || !score.every(Number.isFinite))
      throw Error('赛果需要一一对应的 names、score 和 stats.cars。')
    const title = [trackName(stats.track), stats.winner_laps && stats.winner_laps + ' 圈', '正赛成绩']
      .filter(Boolean).join(' · ')
    section.querySelector('h2').textContent = title
    // 以裁判得分为准，保留同分并列。 Keep referee order and ties.
    const results = names.map((name, i) => {
      const car = stats.cars[i]
      const dq = car.flag === 'BLACK' || car.status === 'DSQ'
      const out = car.flag === 'RETIRED' || car.retired || car.status === 'DNF' || car.classified === false
      const raw = car.classified ? car.lap_start ?? car.finish : car.finish
      const time = car.adjusted_time ?? (Number.isFinite(raw) ? raw + (car.penalty_s || 0) + (car.finish_adjustment_s || 0) : null)
      const ranked = !dq && !out && Number.isFinite(time)
      return {score:score[i], ranked, cells:[name,
        car.completed, car.stops, hasTime(car.best_lap) ? clock(car.best_lap) : null,
        ranked ? clock(time) : dq ? 'DSQ' : car.classified === false && car.finish != null ? 'NC' : 'DNF']}
    })
    results.sort((a,b) => Number(b.ranked)-Number(a.ranked) || b.score-a.score)
    const rows = results.map(r => {
      const place = r.ranked ? results.findIndex(other => other.score === r.score) + 1 : '—'
      return [place, ...r.cells]
    })
    const content = node('div')
    table(content, title, [['名次'], ['车手'], ['圈数','detail'], ['进站'], ['最快圈','optional'], ['最终成绩','score']], rows)
    section.append(content)
    section.hidden = false
  }

  const idOf = entry => String(entry.bot_id ?? entry.team ?? entry.name)
  const labelOf = entry => entry.team ?? entry.name
  const trackName = id => Object.hasOwn(tracks, id) ? tracks[id] : id
  const percent = n => Number.isFinite(n) ? (100*n).toFixed(1)+'%' : '—'
  const kmh = speed => Number.isFinite(speed) ? speed.toFixed(1) : '—'
  const version = entry => entry.version ?? entry.version_no
  const hasTime = n => Number.isFinite(n) && n >= 0
  const isCurrent = (entry, car) => entry && (version(entry) == null || version(entry) === car.version)
  const carId = car => String(car.bot_id ?? car.team)

  function button(text, fn, cls) {
    const btn = node('button', text, cls)
    btn.type = 'button'
    btn.onclick = fn
    return btn
  }

  function facts(pairs) {
    const list = node('div', null, 'facts')
    for (const [key,value] of pairs) {
      const item = node('div')
      item.append(node('b', value ?? '—'), node('span', key))
      list.append(item)
    }
    return list
  }

  function wrBadge(current,count=1) {
    const tag=node('span',(current?'WR':'曾创 WR')+(count>1?' × '+count:''),current?'wr':'wr past')
    tag.title=current?'当前世界纪录':'历史世界纪录'
    return tag
  }
  function wrLabel(replay,r) {
    const gain=r.gain ? '  −'+r.gain.toFixed(r.gain<.001?6:3)+'s' : ''
    const type=r.kind==='race' ? r.lap+' 圈总用时' : '单圈 · 第 '+r.lap+' 圈'
    return replay.names[r.seat]+' · '+type+' · '+clock(r.elapsed)+gain
  }
  const wrSeek = r => Math.max(0,r.kind==='race' ? r.time-10 : r.start-3)
  function wrLink(go,id,event,r) {
    const link=go('match',id,wrLabel(event.playback,r)+(r.kind==='race'?'  ▶ 看冲线':'  ▶ 观看纪录圈'),'wr-link',event.records.indexOf(r))
    link.prepend(wrBadge(r.current))
    return link
  }
  function driverRecords(event,car) {
    return (event.records || []).filter(r=>event.playback?.names?.[r.seat]===car.team)
  }
  function markDriver(el,records) {
    if (records.length) el.append(wrBadge(records.some(r=>r.current)))
  }
  function model(data) {
    const board = data.board ?? data
    const entries = board.standings ?? board.entries ?? []
    const events = data.events ?? board.events ?? []
    if (!Array.isArray(entries) || !Array.isArray(events)) throw Error('榜单和赛历需要使用数组。')
    const teams = new Map()
    const races = new Map()
    const poles = new Map(board.poles || [])
    const peak = new Map(board.peak_kmh || [])
    const rates = new Map((board.reliability || []).map(r => [r.team,r.rate]))
    for (const e of entries) {
      if (typeof labelOf(e) !== 'string' || !Number.isFinite(e.rating)) throw Error('每行需要车队名或 Bot 名及数值 rating。')
      const id = idOf(e)
      if (!id || teams.has(id)) throw Error('车队 ID 缺失或重复。')
      teams.set(id, {e, id, name:labelOf(e), poles:poles.get(e.team), speed:peak.get(e.team),
        rate:rates.get(e.team), history:[]})
    }
    for (const event of events) {
      const id = String(event.id ?? event.match_id ?? '')
      if (!id || races.has(id) || !Array.isArray(event.cars)) throw Error('每场比赛需要唯一 ID 和车辆列表。')
      races.set(id, event)
      for (const car of event.cars) {
        const team = teams.get(carId(car))
        if (team) {
          team.history.push({id,event,car})
          for (const r of driverRecords(event,car)) (team.records ??= []).push({id,event,car,r})
          const replay = event.playback
          const seat = replay?.names?.indexOf(car.team)
          const timing = replay?.timings?.[seat]
          if (timing && isCurrent(team.e,car)) {
            if (Number.isFinite(timing.p99_ms)) team.peakP99 = Math.max(team.peakP99 ?? 0,timing.p99_ms)
            if (Number.isFinite(timing.max_ms)) team.peakStep = Math.max(team.peakStep ?? 0,timing.max_ms)
          }
        }
      }
    }
    return {data, board, teams, races, local:Array.isArray(board.standings)}
  }

  function wrap(tag,cls,...children) {
    const el = node(tag,null,cls)
    el.append(...children)
    return el
  }

  function card(title,extra,cls='') {
    const head = wrap('div','rk-card-h',node('h2',title))
    if (extra) { extra.classList.add('sp'); head.append(extra) }
    return wrap('section','rk-card '+cls,head)
  }

  function badge(text,mine=false) {return node('span',text,'rk-badge'+(mine?' mine':''))}
  function avatar(name) {
    return node('span',name.split(/[-_ ]+/).map(s=>s[0]).join('').slice(0,2).toUpperCase(),'rk-av')
  }

  function segments(title,options,selected,onChange) {
    const row = node('div',null,'rk-seg')
    row.setAttribute('aria-label',title)
    row.setAttribute('role','group')
    for (const [key,label] of options) {
      const btn = button(label,() => {
        for (const other of row.children) other.setAttribute('aria-pressed',String(btn === other))
        onChange(key)
      })
      btn.setAttribute('aria-pressed',String(key === selected))
      row.append(btn)
    }
    return row
  }

  function distribution(items,go,mine) {
    const box = node('div',null,'rail rk-card rk-panorama')
    const legend = wrap('small','flex',node('span','○ 玩家'),node('span','● 我','text-link'))
    if (items.some(t => t.e.is_official)) legend.prepend(node('span','● 官方 AI'))
    const rail = node('div',null,'rk-pano')
    const tip = node('output')
    rail.append(node('div',null,'axis'),tip)
    const values = items.map(t => t.e.rating)
    const step = Math.max(50,Math.ceil((Math.max(...values)-Math.min(...values))/300)*50)
    const low = Math.floor(Math.min(...values)/step)*step
    const high = Math.max(low+step,Math.ceil(Math.max(...values)/step)*step)
    let focus
    for (const {e,id,name} of items) {
      const dot = go('bot',id,'','p'+(id === mine ? ' mine' : e.is_official ? ' official' : ''))
      const pct = (e.rating-low)/(high-low)*100
      dot.style.left = pct+'%'
      dot.title = name+' · '+e.rating.toFixed(2)
      dot.setAttribute('aria-label',dot.title)
      dot.onfocus = dot.onmouseenter = () => {
        tip.textContent = dot.title
        tip.style.left = 'clamp(min(110px,50%), '+pct+'%, max(50%,100% - 110px))'
      }
      if (id === mine || !focus) focus = dot
      rail.append(dot)
    }
    focus?.onfocus()
    const axis = node('div',null,'rk-pano-ticks')
    for (let i=low;i<=high;i+=step) axis.append(node('span',i))
    box.append(wrap('div','head',node('h3','全景实力尺'),legend),rail,axis)
    return box
  }

  function meRow(ctx,go,mine) {
    const {data,teams} = ctx
    const row = node('div',null,'rk-me-row')
    const info = node('div',null,'rk-me rk-card')
    const team = teams.get(mine)
    if (team) {
      const {e,name} = team
      info.append(avatar(name),wrap('div','',node('b',name),node('small',
        ['第 '+(e.rank ?? '—')+' 名',version(e)!=null && 'v'+version(e),(e.races ?? e.games_played ?? 0)+' 场'].filter(Boolean).join(' · '))),
        node('strong',e.rating.toFixed(2)+' 分'),go('bot','me','我的 Bot','action btn sp'))
    } else {
      info.append(icon('me'),node('b',data.me ? '还没有提交过 Bot' : '登录后查看自己的排位进度'))
      link(info,'登录',data.links?.login,'action btn sp')
    }
    const write = go('studio','','去写 Bot','action primary')
    write.prepend(icon('studio'))
    row.append(info,write)
    return row
  }

  function comparison(a,b) {
    const diff = (a.place || Infinity) - (b.place || Infinity)
    return diff < 0 ? 0 : diff > 0 ? 2 : 1
  }

  function matrix(parent, teams, races, go, title) {
    if (teams.length < 2 || !races.size) return
    const details = node('details',null,'matrix')
    details.append(node('summary',title || '前 '+teams.length+' 名 · 直接交手矩阵'))
    details.ontoggle = () => {
      if (!details.open || details.childElementCount > 1) return
      const ids = new Map(teams.map((t,i) => [t.id,i]))
      const counts = teams.map(() => teams.map(() => [0,0,0]))
      // 仅比较现役版本，未获名次按天梯规则排在最后。 Compare current versions, unplaced last.
      for (const race of races.values()) {
        const group = race.cars.filter(c => isCurrent(teams[ids.get(carId(c))]?.e,c))
        for (const a of group) for (const b of group) {
          if (a === b) continue
          counts[ids.get(carId(a))][ids.get(carId(b))][comparison(a,b)]++
        }
      }
      const box = node('div')
      details.append(node('p','按行看胜 / 平 / 负，仅统计载入赛历中的现役版本。','note'),box)
      const grid = table(box,'直接交手矩阵',[['车队'],...teams.map((_,i) => ['#'+(i+1)])],
        teams.map(({id,name},i) => [go('bot',id,(i+1)+' '+name),...counts[i].map(([w,d,l],j) =>
          i === j ? '·' : w+d+l ? [w,d,l].join('/') : '—')]))
      counts.forEach((row,i) => row.forEach(([w,,l],j) => {
        const cell = grid.rows[i+1].cells[j+1]
        cell.className = w > l ? 'win' : w < l ? 'loss' : ''
        cell.title = teams[i].name+' / '+teams[j].name
      }))
    }
    parent.append(details)
  }

  // The board thumbnail and the player use the same circuit and sector boundaries.
  function circuitMap(layout) {
    const {path,length}=layout
    const svg = (tag, attrs) => {
      const el = document.createElementNS('http://www.w3.org/2000/svg',tag)
      for (const [k,v] of Object.entries(attrs)) el.setAttribute(k,v)
      return el
    }
    const xs = path.map(p => p[0]), ys = path.map(p => p[1])
    const x = Math.min(...xs), y = Math.min(...ys)
    const w = Math.max(...xs)-x, h = Math.max(...ys)-y
    const r = Math.max(w,h)/56
    const map = svg('svg',{viewBox:[x-3*r,y-3*r,w+6*r,h+6*r].join(' '),role:'img','aria-label':'正赛轨迹回放'})
    const ribbon=svg('g',{fill:'none','stroke-linejoin':'round','stroke-width':1.32*r,class:'rk-ribbon'})
    const sectorKey=node('div',null,'rk-sectors')
    const sectorColors=['#e05430','#3174c4','#e7a022']
    const sectors=layout.sectors
    if (sectors?.length===3 && sectors.every(v=>Number.isFinite(v)&&v>0)) {
      let start=0,distance=0
      sectors.forEach((len,i)=>{
        distance+=len
        const end=i===2?path.length:Math.min(path.length,Math.round(distance*path.length/length))
        const points=path.slice(start,end)
        points.push(path[end%path.length])
        start=end
        ribbon.append(svg('polyline',{points:points.join(' '),stroke:sectorColors[i]}))
        const key=node('span','S'+(i+1)+' · '+(len/1000).toFixed(3)+' km')
        key.style.borderColor=sectorColors[i]
        sectorKey.append(key)
      })
    } else {
      ribbon.append(svg('polygon',{points:path.join(' '),stroke:'#63758a'}))
    }
    map.append(ribbon)
    return {map,sectorKey,r,svg}
  }

  function latestReplay(ctx,go) {
    let latest
    for(const [id,event] of ctx.races) {
      const layout=ctx.data.layouts?.[event.track]
      if(event.playback && layout?.path?.length>2) latest={id,event,layout}
    }
    if(!latest)return
    const {id,event,layout}=latest, {map}=circuitMap(layout)
    map.setAttribute('aria-hidden','true')
    const link=go('match',id,'','rk-latest')
    const title=[trackName(event.track)+'站',event.laps && event.laps+' 圈',event.cars.length+' 车'].filter(Boolean).join(' · ')
    link.append(map,wrap('span','',node('small','最近回放   #'+id),node('strong',title)),node('b','▶'))
    if (event.records?.length) link.querySelector('small').append(wrBadge(event.records.some(r=>r.current)))
    return link
  }

  function showBoard(section, ctx, state, go, signal) {
    const {board,teams,races,local,data} = ctx
    const items = [...teams.values()]
    const top = node('div')
    const head = section.querySelector('.head')
    head.className = 'rk-board-top'
    const h1 = head.querySelector('h1')
    h1.className = 'rk-h1'
    if (h1.textContent === 'AIF1 · 12 车天梯') {
      h1.setAttribute('aria-label','AIF1 · Happy New Year!')
      const mark = node('span',null,'rk-wordmark')
      mark.innerHTML = `<svg viewBox="0 0 180 39" role="img" aria-label="AIF1">
        <path fill="#ffb433" d="M0 36 15 4H40L25 36ZM31 36 46 4H61L46 36Z"/>
        <path fill="currentColor" fill-rule="evenodd" d="M71 39 95 1H106L110 39H100L99 30H86L81 39ZM89 24H99L98 8Z
          M111 39 121 1H130L120 39ZM127 39 137 1H158L156 8H144L141 17H153L151 24H139L135 39Z
          M161 39 169 9 159 13 161 6Q169 4 175 0H180L170 39Z"/>
      </svg>
      <svg class="rk-splash" viewBox="0 0 81 9" role="img" aria-label="Happy New Year!">
        <path fill-rule="evenodd" d="M0 0h1v3h3V0h1v7H4V4H1v3H0Z
          M7 2h3v1h1v4H7V6H6V5h1V4h3V3H7ZM7 5v1h3V5Z
          M12 2h4v1h1v3h-1v1h-3v2h-1ZM13 3v3h3V3Z
          M18 2h4v1h1v3h-1v1h-3v2h-1ZM19 3v3h3V3Z
          M24 2h1v4h3V2h1v6h-1v1h-4V8h4V7h-3V6h-1Z
          M34 0h1v1h1v2h1v1h1V0h1v7h-1V6h-1V4h-1V3h-1v4h-1Z
          M41 2h3v1h1v2h-4v1h4v1h-4V6h-1V3h1ZM41 3v1h3V3Z
          M46 2h1v4h1V4h1v2h1V2h1v4h-1v1h-1V6h-1v1h-1V6h-1Z
          M56 0h1v2h1v1h1V2h1V0h1v2h-1v1h-1v4h-1V3h-1V2h-1Z
          M63 2h3v1h1v2h-4v1h4v1h-4V6h-1V3h1ZM63 3v1h3V3Z
          M69 2h3v1h1v4h-4V6h-1V5h1V4h3V3h-3ZM69 5v1h3V5Z
          M74 2h1v1h1v1h-1v3h-1ZM76 2h2v1h-2Z
          M80 0h1v5h-1ZM80 6h1v1h-1Z"/>
      </svg>`
      if (runtime || section.getRootNode().host.loadNewYear) {
        const cursor = button(null,ctx.newYear,'rk-cursor')
        cursor.setAttribute('aria-label','打开新年彩蛋，有音乐和动效')
        cursor.setAttribute('aria-haspopup','dialog')
        cursor.innerHTML = `<svg viewBox="0 0 14 18" aria-hidden="true">
          <path fill="currentColor" d="M1 0 12 11H7.2l2.2 5.31-2.8 1.16-2.2-5.31L1 15.56Z"/>
        </svg>`
        mark.append(cursor)
      }
      h1.replaceChildren(mark)
    }
    head.replaceChildren(wrap('div','',h1,node('p',data.lead || '选择车队，查看车手版本、交手记录和比赛回放。','rk-lead')))
    if (data.status) head.firstChild.append(node('span',data.status,'rk-cap'))
    const last=latestReplay(ctx,go)
    if(last)head.append(last)
    const mine = myTeam(data,board)
    top.append(meRow(ctx,go,mine))
    if (items.length) top.append(distribution(items,go,mine))
    matrix(top,items.slice(0,10),races,go)
    const bar = section.querySelector('.toolbar')
    bar.before(top)
    bar.hidden = false
    const input = bar.querySelector('input')
    bar.classList.add('rk-filters')
    input.value = state.query
    const search = wrap('label','rk-search',icon('search'),input)
    bar.append(search)
    if (races.size) {
      input.placeholder = '搜索车队、作者或场次 ID'
      bar.prepend(go('races','','全部场次 · '+races.size,'action'))
    }
    const rows = section.querySelector('#rows')
    const columns = [
      ['名次','',t => t.e.rank],
      [local ? '车队' : 'Bot / 作者','',t => t.name],
      ['实力分','score',t => t.e.rating],
      ['场次','',t => t.e.races ?? t.e.games_played]
    ]
    if (local) {
      if (board.poles) columns.push(['杆位','detail',t => t.poles])
      if (board.reliability) columns.push(['完赛率','detail',t => t.rate,percent])
      if (board.peak_kmh) columns.push(['极速 km/h','optional',t => t.speed,kmh])
      columns.push(['赛道','optional',t => t.e.tracks && Object.keys(t.e.tracks).length])
    }
    const reported = items.some(t=>Number.isFinite(t.e.p99_step_ms))
    const timingColumn = reported || items.some(t=>t.peakP99 != null)
    if (timingColumn) {
      columns.push([reported?'p99 单步':'单场最高 p99','optional',
        t=>reported?t.e.p99_step_ms:t.peakP99, n=>Number.isFinite(n) ? n.toFixed(2)+' ms' : '—'])
    }
    const more = button('加载更多',() => {state.limit += 200; draw()},'more')
    rows.after(more)
    const author = e => [e.author_nick,e.github_login].filter(Boolean).join(' · ')
    function draw() {
      const term = state.query.trim().toLowerCase()
      const hits = items.filter(({name,e,id}) => [name,author(e),id].some(v => v.toLowerCase().includes(term)))
      const index = state.sort
      if (columns[index]) {
        const read = columns[index][2]
        hits.sort((a,b) => {
          const x = read(a), y = read(b)
          if (x == null || y == null) return Number(x == null)-Number(y == null)
          return (state.desc ? -1 : 1)*(typeof x === 'string' ? x.localeCompare(y) : x-y)
        })
      }
      bar.querySelector('small').textContent = hits.length+' / '+items.length+(local?' 支车队':' 个 Bot')
      more.hidden = hits.length <= state.limit
      const result = hits.slice(0,state.limit).map(t => {
        const {e,name,id} = t
        const title = go('bot',id,'','name who')
        const who = wrap('span','',node('b',name))
        if (id === mine) who.firstChild.append(badge('我',true))
        else if (e.is_official) who.firstChild.append(badge('官方 AI'))
        const held=t.records?.filter(item=>item.r.current)
        if (held?.length) {
          const tag=wrBadge(true,held.length)
          tag.title=held.map(({event,r})=>trackName(event.track)+' · '+wrLabel(event.playback,r)).join('\n')
          who.firstChild.append(tag)
        }
        title.append(avatar(name),who)
        const info = [author(e),version(e) != null && 'v'+version(e),e.provisional && '定位中'].filter(Boolean).join(' · ')
        if (info) who.append(node('small',info))
        const score = node('span',e.rating.toFixed(2))
        if (Array.isArray(e.bootstrap_95)) score.append(node('small',e.bootstrap_95.join(' – ')))
        else if (Number.isFinite(e.se)) score.append(node('small','± '+(1.96*e.se).toFixed(1)))
        const row = [e.rank,title,score,...columns.slice(3).map(([,,read,fmt]) => fmt ? fmt(read(t)) : read(t))]
        const max = e.max_step_ms ?? t.peakStep
        if (timingColumn && Number.isFinite(max))
          row[row.length-1] = wrap('span','',row.at(-1),node('small','最慢 '+max.toFixed(2)+' ms'))
        return row
      })
      const grid = table(rows,'AIF1 排位总榜',columns,result)
      if (races.has(state.query.trim())) {
        rows.prepend(go('match',state.query.trim(),'查看场次 #'+state.query.trim(),'action'))
        if (!grid) rows.querySelector('.box').remove()
      }
      if (!grid) return
      grid.classList.add('rk-table')
      for (const [i,tr] of Array.from(grid.tBodies[0].rows).entries()) {
        const target = tr.querySelector('.who')
        tr.classList.toggle('mine',hits[i].id === mine)
        tr.onclick = ev => { if (!ev.target.closest('a,button') && !window.getSelection()?.toString()) target.click() }
        tr.tabIndex = 0
        tr.onkeydown = ev => { if (ev.key === 'Enter' && ev.target === tr) target.click() }
      }
      for (const [i,th] of Array.from(grid.rows[0].cells).entries()) {
        const active = i === index
        if (active) th.setAttribute('aria-sort',state.desc ? 'descending' : 'ascending')
        th.replaceChildren(button(columns[i][0]+(active ? state.desc?' ↓':' ↑' : ''),() => {
          state.desc = active ? !state.desc : i > 1
          state.sort = i
          draw()
          rows.querySelectorAll('th button')[i].focus({preventScroll:true})
        },'sort'))
      }
    }
    input.oninput = () => {state.query = input.value; state.limit = 200; draw()}
    input.onkeydown = e => {
      if (e.key === 'Enter' && !e.isComposing && races.has(input.value.trim())) rows.querySelector('.action')?.click()
    }
    draw()
    if (teams.has(mine)) {
      const jump = button('回到我这行',() => {
        state.query = input.value = ''
        state.limit = items.length
        draw()
        rows.querySelector('tr.mine')?.scrollIntoView({block:'center'})
      },'rk-jump')
      jump.hidden = true
      const observer = new IntersectionObserver(() => {
        const me = rows.querySelector('tr.mine')
        jump.hidden = !me || me.getBoundingClientRect().bottom > 60
      },{rootMargin:'-60px 0px 0px 0px'})
      const watch = () => {
        observer.disconnect()
        jump.hidden = true
        const tr = rows.querySelector('tr.mine')
        if (tr) observer.observe(tr)
      }
      const changes = new MutationObserver(watch)
      changes.observe(rows,{childList:true})
      signal.addEventListener('abort',() => {changes.disconnect();observer.disconnect()},{once:true})
      section.append(jump)
      watch()
    }
    if (board.has_more) section.append(node('p','当前为部分榜单，排名、搜索和统计限于已载入的数据。','note'))
    if (local) {
      const details = node('details')
      details.append(node('summary','实力分如何计算？'),node('p',
        '初始分为 1500。同场名次拆成两两比较，再按赛道类型等权计算。分数下方显示按赛道重抽的 95% 区间。','note'))
      section.append(details)
    }
  }

  function raceTitle(id, event) {
    return ['#'+id,trackName(event.track),event.laps && event.laps+' 圈'].filter(Boolean).join(' · ')
  }

  function myTeam(data,board) {
    if (Object.hasOwn(data,'me')) return String(data.me?.bot?.id ?? '')
    return String(data.myId ?? board.my_entry?.bot_id ?? '')
  }

  function showMine(section,ctx,go) {
    const {data,board} = ctx
    const id = myTeam(data,board)
    if (id && ctx.teams.has(id)) return showTeam(section,ctx,go,id)
    const links = data.links || {}
    const card = node('div',null,'panel')
    section.append(node('h1','我的 Bot'),card)
    if (data.me === null) {
      card.append(node('p','登录后查看你的车队、版本和参赛记录。'))
      link(card,'登录',links.login,'action primary')
    } else if (data.me && !id) {
      card.append(node('p','还没有提交过 Bot。'))
      if (links.studio || !links.submit) card.append(go('studio','','去写 Bot','action primary'))
      else link(card,'去写 Bot',links.submit,'action primary')
    } else {
      card.append(node('p',id ? '这支车队不在当前榜单中。' : '当前快照没有关联个人账号。'))
    }
  }

  function ratingCurve(parent, series) {
    const points = series.filter(p => Number.isFinite(p.rating) && Number.isFinite(p.games_played))
      .sort((a,b) => a.games_played-b.games_played)
    if (points.length < 2) return
    const start = points[0], end = points.at(-1)
    const tip = node('small',null,'sp')
    const svg = document.createElementNS('http://www.w3.org/2000/svg','svg')
    svg.setAttribute('viewBox','0 0 580 176')
    svg.setAttribute('role','img')
    svg.setAttribute('aria-label','实力分随已完成场次的变化')
    const x = p => 56+504*(p.games_played-start.games_played)/Math.max(1,end.games_played-start.games_played)
    const interval = p => Array.isArray(p.ci95) && p.ci95.length===2 && p.ci95.every(Number.isFinite) ? p.ci95 : [p.rating,p.rating]
    const values = points.flatMap(p=>[p.rating,...interval(p)])
    const lo = Math.floor((Math.min(...values)-1)/50)*50
    const hi = Math.ceil((Math.max(...values)+1)/50)*50
    const y = n => 145-130*(n-lo)/(hi-lo)
    function shape(tag,attrs) {
      const el = document.createElementNS(svg.namespaceURI,tag)
      for (const [k,v] of Object.entries(attrs)) el.setAttribute(k,v)
      svg.append(el)
      return el
    }
    for(let i=0;i<=4;i++) {
      const n=lo+(hi-lo)*i/4
      shape('line',{x1:52,x2:566,y1:y(n),y2:y(n),stroke:'var(--line)'})
      shape('text',{x:4,y:y(n)+4,fill:'var(--muted)','font-size':12}).textContent=Math.round(n)
    }
    const edge = (p,i)=>[x(p),y(interval(p)[i])]
    const band = points.map(p=>edge(p,0)).concat([...points].reverse().map(p=>edge(p,1)))
    shape('polygon',{points:band.join(' '),fill:'var(--accent)',opacity:.13})
    shape('polyline',{points:points.map(p=>[x(p),y(p.rating)]).join(' '),fill:'none',stroke:'var(--accent)','stroke-width':2})
    for(const p of [start,end]) shape('text',{x:x(p),y:168,'text-anchor':'middle',fill:'var(--muted)','font-size':12}).textContent=p.games_played+' 场'
    const hover=shape('circle',{r:4,fill:'var(--accent)'})
    function show(p) {
      tip.textContent=p.games_played+' 场 · '+p.rating.toFixed(2)+(p.ci95?' · 95% 区间 '+interval(p).join(' – '):'')
      hover.setAttribute('cx',x(p))
      hover.setAttribute('cy',y(p.rating))
    }
    svg.onpointermove = ev=>{
      const at=(ev.clientX-svg.getBoundingClientRect().left)*580/svg.clientWidth
      show(points.reduce((a,b)=>Math.abs(x(a)-at)<Math.abs(x(b)-at)?a:b))
    }
    svg.onpointerleave=()=>show(end)
    show(end)
    parent.append(wrap('div','rk-card-h',node('h2','实力曲线'),tip),wrap('div','rk-card-b',svg))
  }

  function showTeam(section,ctx,go,id) {
    const team = ctx.teams.get(id)
    if (!team) throw Error('当前榜单中没有这支车队。')
    const {name,e,history,rate,poles,speed} = team
    const mine = myTeam(ctx.data,ctx.board) === id
    const links = ctx.data.links || {}
    const active = version(e)
    const meta = wrap('div','flex',badge(e.is_official?'官方 AI':'玩家'))
    if (mine) meta.append(badge('我的 Bot',true))
    if (e.author_nick) meta.append(node('small','作者 '+e.author_nick))
    const discipline=e.discipline ?? (mine?ctx.board.my_entry?.discipline:null)
    if (active != null) meta.append(node('small',(discipline?.suspended?'暂停匹配 v':'出战中 v')+active))
    if (e.provisional) meta.append(badge('定位中'))
    const score = wrap('div','rk-bot-score',node('b',e.rating.toFixed(2)),
      node('small',['实力分',e.bootstrap_95?.join(' – ') || (Number.isFinite(e.se) && '± '+(1.96*e.se).toFixed(1))].filter(Boolean).join(' · ')))
    section.append(wrap('section','rk-bot-head',avatar(name),wrap('div','',node('h1',name),meta),score))
    if (discipline && (mine || discipline.suspended)) {
      const d=discipline
      const report=card(d.suspended?'已暂停天梯匹配':'天梯参赛状态')
      const body=node('div',null,'rk-card-b')
      const unit=d.count_unit==='race'?'场':'次'
      body.append(node('p',`最近 ${d.window} 场内已结算 ${d.races} 场 · 违规 ${d.violations} ${unit} · 有责碰撞 ${d.collisions} ${unit}`))
      if(d.suspended)body.append(node('strong',d.triggers.join('、')),node('p',d.notice))
      const reasons={rear_end:'追尾',unsafe_merge:'危险切线碰撞',collision_loss:'碰撞致损',repeat_contact:'重复碰撞',
        late_chop:'突然封线',brake_check:'危险制动',second_block:'二次防守',weaving:'反复封堵',no_space:'未留空间',
        braking_move:'制动后封线',unsafe_block:'危险阻挡',yellow_pass:'黄旗超车',vsc_pass:'VSC 超车',
        yellow_speed:'黄旗下未减速',vsc_delta:'VSC 超速',blue_flag:'蓝旗阻挡',no_return:'未归还位置',squeeze:'挤压对手',
        slow_driving:'危险慢驶',pit_speed:'维修区超速',unsafe_pit_crossing:'危险跨线',abandoned_entry:'违规放弃进站',
        pit_line:'维修区压线',track_limits:'超出赛道限制'}
      for(const item of d.incidents){
        const label=`#${item.race} · ${trackName(item.track)} · ${item.seconds.toFixed(1)} 秒 · ${reasons[item.reason]??item.reason}${item.collision?'（有责碰撞）':''}`
        const race=ctx.races.get(String(item.race))
        const seat=race?.cars.find(c=>carId(c)===id)?.grid-1
        const at=seat>=0&&Number.isInteger(item.turn)?`incident-${item.turn}-${seat}`:null
        const link=race?go('match',String(item.race),label,'text-link',at):node('span',label)
        body.append(wrap('div','',link))
      }
      report.append(body)
      section.append(report)
    }
    if (team.records?.length) {
      const records=card('世界纪录')
      const body=node('div',null,'rk-card-b')
      for (const {event,id,car,r} of [...team.records].reverse()) {
        const link=wrLink(go,id,event,r)
        link.prepend(trackName(event.track)+' · #'+id+(car.version!=null?' · v'+car.version:''))
        body.append(link)
      }
      records.append(body)
      section.append(records)
    }
    const garage = node('section',null,'rk-card rk-garage')
    if (mine) section.append(garage)
    const versions = new Map((e.versions || []).map(v => [v.version_no,v]))
    for (const n of [active,...history.map(h => h.car.version)]) {
      if (n != null && !versions.has(n)) versions.set(n,{version_no:n})
    }
    const numbers = [...versions.keys()].sort((a,b) => b-a)
    const latest = versions.get(numbers[0])
    if (mine && latest && latest.version_no !== active) {
      const progress = node('div',null,'panel')
      const labels = {queued:'排队中',compiling:'编译中',testing:'测试中',failed:'未通过',cancelled:'已取消'}
      progress.append(node('h3','最新提交 v'+latest.version_no),node('p',
        [Object.hasOwn(labels,latest.state) ? labels[latest.state] : latest.state,
          Number.isInteger(latest.queue_ahead) && '前面还有 '+latest.queue_ahead+' 个任务',
          latest.eta_sec > 0 && '预计 '+Math.ceil(latest.eta_sec/60)+' 分钟'].filter(Boolean).join(' · '),'note'))
      section.append(progress)
    }
    const all = [...ctx.teams.values()]
    const start = Math.max(0,Math.min(all.length-9,all.indexOf(team)-4))
    section.append(distribution(all.slice(start,start+9),go,id))
    const kv = node('div',null,'rk-kv')
    for (const [title,value] of [['总榜名次',e.rank && '#'+e.rank],['计分场次',e.races ?? e.games_played],
      ['完赛率',percent(rate)],['极速 km/h',kmh(speed)]]) {
      kv.append(wrap('div','rk-stat',node('b',value ?? '—'),node('small',title)))
    }
    section.append(kv)
    const technical = node('section',null,'rk-card rk-techcard')
    section.append(technical)
    matrix(section,all.slice(start,start+9),ctx.races,go,'附近车队 · 直接交手矩阵')
    const sheet = node('section',null,'rk-card rk-sheet')
    const curve = node('section',null,'rk-card')
    const versionsCard = card('版本历史',mine ? go('studio','','去 Studio 改','action btn') : null)
    const list = node('ul',null,'rk-vers')
    versionsCard.append(list)
    section.append(sheet,wrap('div','rk-grid2',curve,versionsCard))
    const src = node('section',null,'rk-card rk-src')
    section.append(src)
    const talk = card('讨论',null,'rk-talk')
    const discussion = node('div',null,'rk-card-b')
    link(discussion,'前往讨论区 ↗',links.forum || arena+'/rank/forum/','text-link')
    talk.append(discussion)
    section.append(talk)
    let selected = active ?? numbers[0], byOpponent = history.length>60, oldOpponents = false
    function render() {
      const matches = history.filter(h => selected == null || h.car.version === selected).reverse()
      const label = selected == null ? '' : 'v'+selected+' · '
      const v = versions.get(selected)
      if (mine) {
        const race = matches.find(m=>m.event.playback?.names?.includes(m.car.team))
        const replay = race?.event.playback
        const seat = replay?.names.indexOf(race.car.team)
        const design = v?.design ?? (selected===active ? e.design : null) ?? replay?.designs?.[seat]
        const slot = node('div','正在载入赛车设定…','rk-card-b')
        garage.replaceChildren(slot)
        ctx.garage().then(module=>{
          if (!slot.isConnected) return
          module.drawGarage(slot,{id,design,version:selected,signal:ctx.signal,saveLivery:ctx.saveLivery,livery:replay?.liveries?.[seat] ?? e.livery,
            saved:readSetup(id,selected),saveSetup:car=>localStorage.setItem(setupKey(id,selected),JSON.stringify(car))})
        }).catch(()=>{slot.textContent='赛车设定加载失败，请检查车库资源。'})
      }
      curve.replaceChildren()
      if (v?.version_id != null) ratingCurve(curve,(e.rating_snapshots || []).filter(p => p.version_id === v.version_id))
      if (!curve.childElementCount) curve.append(wrap('div','rk-card-h',node('h2',label+'实力曲线')),
        node('div','暂无这一版的实力曲线记录。','empty'))
      list.replaceChildren()
      for (const n of numbers) {
        const info = versions.get(n)
        const pick = button('v'+n,() => { selected = n;oldOpponents = false;render() },'plain')
        pick.setAttribute('aria-pressed',String(n === selected))
        const li = wrap('li','',pick,badge(n === active ? '出战中' : info.state || '历史版'),
          node('small',info.note || ''),node('span',(info.games_played ?? history.filter(h=>h.car.version===n).length)+' 场','sp'))
        if (Number.isFinite(info.rating)) li.append(node('b',info.rating.toFixed(2)))
        if (mine && n!==active && info.version_id && ['active','superseded'].includes(info.state) && ctx.restore) {
          const restore = button('换回',async () => {
            if (!confirm('将 v'+n+' 重新设为出战版本？')) return
            restore.disabled = true
            try {await ctx.restore(id,info.version_id)}
            catch (error) {restore.disabled=false;restore.title=error.message;restore.textContent='换回失败，重试'}
          },'btn')
          li.append(restore)
        }
        li.onclick = ev => { if (!ev.target.closest('button')) pick.click() }
        list.append(li)
      }
      src.replaceChildren()
      if ((mine || e.is_official) && typeof v?.source === 'string') {
        const fold = wrap('details','rk-card-b',node('summary',label+'源码'),copyButton('复制源码',v.source),node('pre',v.source))
        src.append(fold)
      } else src.append(node('div',mine ? '此版本未提供源码。' : '玩家源码仅作者可见。','rk-card-b muted'))
      const best = new Map()
      for (const {event,car} of matches) {
        const lap = car.best_lap ?? (car.status === 'OK' && !event.laps ? car.finish : null)
        if (hasTime(lap)) best.set(event.track,Math.min(lap,best.get(event.track) ?? Infinity))
      }
      const stats = node('div',null,'rk-card-b')
      stats.append(facts([['正赛冠军',matches.filter(h=>h.car.place === 1).length],
        ['平均进站',matches.length && matches.every(h=>Number.isFinite(h.car.stops)) ?
          (matches.reduce((s,h)=>s+h.car.stops,0)/matches.length).toFixed(1) : '—'],
        ['杆位',matches.length ? matches.filter(h=>h.car.grid===1).length : selected===active ? poles : null]]))
      if (best.size) stats.append(node('p','各站最快正赛圈　'+[...best].map(([k,t])=>trackName(k)+' '+clock(t)).join('　'),'note'))
      technical.replaceChildren(wrap('div','rk-card-h',node('h2','技术统计'),node('small',label+matches.length+' 场记录','sp')),stats)
      const toggle = segments('查看对局',[['opp','按对手'],['time','按时间']],byOpponent?'opp':'time',choice=>{
        byOpponent=choice==='opp';render()
      })
      toggle.classList.add('sp')
      sheet.replaceChildren(wrap('div','rk-card-h',node('h2',label+'对局'),toggle))
      if (!matches.length) {sheet.append(node('div','这个版本暂无关联场次。','empty'));return}
      function chip(m,other) {
        const target = go('match',m.id,'','rk-cell')
        target.title = raceTitle(m.id,m.event)
        target.append(node('b',m.car.place ? 'P'+m.car.place : m.car.status || '—'),
          node('span','#'+m.id+' '+trackName(m.event.track)),node('small',other ?
            'v'+(other.version ?? '—')+' · '+['胜','平','负'][comparison(m.car,other)] : finishLabel(m.car),'sp'))
        return target
      }
      if (!byOpponent) {
        sheet.append(wrap('div','rk-cells',...matches.map(m=>chip(m))))
        return
      }
      const groups = new Map()
      if (selected===active) {
        const scope = segments('对手版本',[['current','直接交手（计分）'],['past','对旧版本（不计分）']],
          oldOpponents?'past':'current',choice=>{oldOpponents=choice==='past';render()})
        sheet.append(wrap('div','rk-card-b',scope))
      }
      for (const m of matches) for (const other of m.event.cars) {
        const key = carId(other)
        if (key===id || (selected===active && Boolean(isCurrent(ctx.teams.get(key)?.e,other)) === oldOpponents)) continue
        if (!groups.has(key)) groups.set(key,[])
        groups.get(key).push({m,other})
      }
      if (!groups.size) sheet.append(node('div','暂无该范围的交手记录。','empty'))
      for (const [key,duels] of groups) {
        const fold = node('details',null,'rk-opp')
        const record = [0,0,0]
        for (const {m,other} of duels) record[comparison(m.car,other)]++
        const opponent = ctx.teams.get(key)
        const summary = node('summary',opponent?.name || key)
        summary.append(node('span',record.join(' / ')+' 胜 / 平 / 负'))
        fold.append(summary)
        if (opponent) fold.append(go('bot',key,'查看对手档案','text-link'))
        fold.append(wrap('div','rk-cells',...duels.map(({m,other})=>chip(m,other))))
        sheet.append(fold)
      }
    }
    render()
  }

  function finishLabel(car) {
    if (car.status && car.status !== 'OK') return car.status
    const raw = car.classified ? car.lap_start ?? car.finish : car.finish
    const time = car.adjusted_time ?? (hasTime(raw) ? raw + (car.penalty_s || 0) + (car.finish_adjustment_s || 0) : null)
    return hasTime(time) ? clock(time) : '—'
  }

  function raceList(section, ctx, go) {
    section.append(node('h1','全部场次'))
    const body = node('div')
    section.append(body)
    table(body,'全部场次',[['车辆'],['比赛'],['冠军'],['用时','detail']],
      [...ctx.races].reverse().map(([id,event]) => {
        const winners = event.cars.filter(c => c.place === 1)
        const race=wrap('div','',go('match',id,raceTitle(id,event)))
        for (const kind of ['lap','race']) {
          const r=event.records?.findLast(item=>item.kind===kind)
          if (r) race.append(wrLink(go,id,event,r))
        }
        return [event.cars.length,race,
          winners.map(c => c.team).join(' / ') || '—',winners.length ? finishLabel(winners[0]) : null]
      }))
  }

  function theaterMode(box,controls,signal) {
    const dialog = node('dialog',null,'arena-theater')
    dialog.setAttribute('aria-label','剧场模式')
    const expand = button('',()=>{
      if (dialog.open) {dialog.close();return}
      // 原舞台进入顶层，保留同一个 WebGL 上下文和时钟。 Move the same stage into the top layer.
      dialog.append(box)
      dialog.showModal()
      update()
    },'rk-theater')
    function update() {
      const label = dialog.open ? '收起剧场' : '剧场模式'
      expand.setAttribute('aria-label',label)
      expand.title = label+(dialog.open?' (Esc)':'')
      expand.replaceChildren(icon(dialog.open?'collapse':'expand'),node('span',dialog.open?'收起':'剧场'))
    }
    dialog.onclose=()=>{
      if (signal.aborted) return
      dialog.before(box)
      update()
      expand.focus({preventScroll:true})
    }
    signal.addEventListener('abort',()=>{if(dialog.open)dialog.close()},{once:true})
    controls.append(expand)
    box.after(dialog)
    update()
  }

  function replayOrder(replay,at,get) {
    const frame=replay.frames[at]
    const out=j=>Number(['BLACK','RETIRED'].includes(get('flag',j)))
    // 实时顺序不含罚时。 Penalties only affect classified results.
    const finish=j=>get('finish',j)??Infinity
    function compare(j,k) {
      const laps=get('completed',j),other=get('completed',k)
      const status=out(j)-out(k)
      if (status) return status
      if (laps!=null && other!=null) {
        if (laps!==other) return other-laps
        // 同圈仍在跑的车已过该圈终点，收旗滑行不算里程。 Ignore cooldown distance after the flag.
        const stopped=Number(get('finish',j)!=null)-Number(get('finish',k)!=null)
        if (stopped) return stopped
      }
      return finish(j)-finish(k)||frame[k+1]-frame[j+1]||j-k
    }
    return replay.names.map((_,j)=>j).sort(compare)
  }

  function momentSeek(m) {
    return Number.isFinite(m.crossTime) ? Math.max(0,m.crossTime-2) : m.time
  }

  function momentButton(m,jump,cls) {
    const btn=button(m.label,()=>jump(momentSeek(m),m.seat),cls)
    if (Number.isFinite(m.crossTime)) {
      const lines=['越线 '+clock(m.crossTime)]
      if ('entryTime' in m) lines.push('受保护车确认进站 '+(m.entryTime==null?'时间不详':clock(m.entryTime)))
      lines.push('开罚 '+clock(m.time))
      btn.classList.add('rk-crossing')
      for (const line of lines) btn.append(node('span',line))
    } else if (cls) btn.append(node('span',clock(m.time),'sp'))
    else btn.prepend(node('time',clock(m.time)))
    return btn
  }

  function writeText(el,text) {
    if(el.textContent!==text)el.textContent=text
  }

  function replayHUD(replay,layout,surface,tools,box,jump) {
    const read = key => {try {return localStorage.getItem('rk_aif1_'+key)} catch {}}
    const save = (key,value) => {try {localStorage.setItem('rk_aif1_'+key,value)} catch {}}
    const quality=node('select')
    quality.setAttribute('aria-label','画质')
    for (const [value,label] of [['uhd','UHD'],['hd','HD'],['standard','标准']]) quality.add(new Option(label,value))
    const savedQuality=read('quality')
    quality.value=['hd','standard'].includes(savedQuality)?savedQuality:'uhd'
    quality.onchange=()=>{save('quality',quality.value);hud.refresh()}
    const panel=node('div',null,'rk-telemetry')
    const incidents=node('div',null,'rk-stewards')
    const decisions=replay.moments?.filter(m=>m.kind) || []
    const count=decisions.filter(m=>m.kind==='penalty').length
    for (const m of decisions) {
      const btn=momentButton(m,jump)
      btn.dataset.kind=m.kind
      incidents.append(btn)
    }
    if (!decisions.length) incidents.append(node('span',replay.rules?'本场暂无裁定或旗语变化':'本场未附裁判记录'))
    const flag=node('span',null,'rk-flag')
    const pace=node('b',null,'rk-kmh')
    const lap=node('span',null,'rk-lap')
    const pos=node('span',null,'rk-pos')
    const level=node('strong'),flow=node('span')
    const charge=wrap('div','rk-charge',node('i'),wrap('div','',level,flow))
    charge.hidden=true
    const dashboard=wrap('div','rk-dash',pace,node('span','km/h'),pos,lap,charge)
    surface.append(dashboard,flag)
    const throttle=node('b'),brake=node('b')
    function pedal(name,value) {return wrap('div','rk-pedal',node('span',name),node('i'),value)}
    const power=node('span'),steer=node('span'),offset=node('span'),force=node('span')
    const ers=node('span',null,'rk-ers')
    const air=node('span'),stint=node('span'),times=node('span'),reasons=node('span')
    const wheelHint=node('small')
    const wheels=['左前','右前','左后','右后'].map((name,j)=>{
      const row=button('',()=>hud.inspect(j))
      row.append(node('span',name),node('b'))
      return row
    })
    panel.append(wrap('div','rk-inputs',pedal('油门',throttle),pedal('刹车',brake),power,ers,force,air),
      wrap('div','rk-physics',stint,times,steer,offset,reasons),wrap('div','rk-wheels',wheelHint,...wheels))
    function toggle(text,on,update) {
      const btn=button(text,()=>{on=!on;btn.setAttribute('aria-pressed',on);update(on)})
      btn.setAttribute('aria-pressed',on)
      tools.append(btn)
      return btn
    }
    const hud={quality,line:read('line')!=='off',wheel:-1,refresh:()=>{}}
    const line=toggle('赛车线',hud.line,on=>{hud.line=on;save('line',on?'on':'off');hud.refresh()})
    line.title='动态赛车线 · 绿加速 / 黄收油 / 红制动'
    line.hidden=!layout.guide?.length
    panel.hidden=incidents.hidden=true
    toggle('遥测',false,on=>{panel.hidden=!on;hud.wheel=-1;hud.refresh()})
    toggle('裁判'+(count?' · '+count:''),false,on=>{incidents.hidden=!on})
    tools.append(wrap('label','rk-quality',node('span','画质'),quality))
    box.append(panel,incidents)
    const keys=Object.fromEntries((replay.poseKeys||[]).map((key,i)=>[key,i]))
    const tyres={SOFT:'软胎',MEDIUM:'中胎',HARD:'硬胎',INTER:'半雨胎',WET:'全雨胎'}
    const labels={YELLOW:'黄旗',DOUBLE_YELLOW:'双黄旗',VSC:'虚拟安全车',VSC_ENDING:'VSC 即将结束',
      GREEN:'绿旗',BLACK:'黑旗',BLACK_WHITE:'黑白旗',RETIRED:'退赛',CHEQUERED:'冲线'}
    const causes={wall:'护栏碰撞',contact:'碰撞',slip:'侧滑',traction_recovery:'恢复抓地',pit_brake:'维修区制动',track_limits:'赛道界限'}
    hud.update=({lo,hi,f},i)=>{
      const at=f>=1?hi:lo
      const {frames,poses,names}=replay
      const a=frames[lo],b=frames[hi],t=a[0]+(b[0]-a[0])*f
      const get=(key,j=i,index=at)=>poses?.[index]?.[j]?.[keys[key]]
      const mix=(key,fallback=0)=>{
        const start=get(key,i,lo),end=get(key,i,hi)
        return Number.isFinite(start)&&Number.isFinite(end)?start+f*(end-start):fallback
      }
      const v=mix('v',(b[i+1]-a[i+1])/(b[0]-a[0]))
      hud.guideSpeed=v
      writeText(pace,String(Math.max(0,Math.round(v*3.6))))
      if (hud.tower) hud.tower.update(get,at,i,t,pos)
      else if (['BLACK','RETIRED'].includes(get('flag'))) writeText(pos,'—')
      else if (at===frames.length-1 && replay.score) {
        writeText(pos,'P'+(1+replay.score.filter((score,j)=>score>replay.score[i]&&!['BLACK','RETIRED'].includes(get('flag',j))).length))
      } else writeText(pos,'P'+(replayOrder(replay,at,get).indexOf(i)+1))
      const draw=get('deployment_kw'),regen=get('regen_kw'),energy=get('energy_kj')
      const state=get('overtake')?'超车释放':regen>2?'制动回收':draw>1?'电力增压':get('straight')?'直道减阻':'常规'
      const pct=energy>=800?100:Math.min(99,Math.max(0,Math.round(energy/8)))
      const hideCharge=!Number.isFinite(energy)
      if(charge.hidden!==hideCharge)charge.hidden=hideCharge
      if(!charge.hidden){
        charge.style.setProperty('--level',pct+'%')
        charge.style.setProperty('--tone',get('overtake')?'#ffce69':regen>2?'#6ff5ff':draw>1?'#ffce69':'#b6e6ff')
        writeText(level,'ERS '+pct+'%')
        writeText(flow,state)
      }
      writeText(lap,Math.min(get('lap')||1,replay.laps||1)+' / '+(replay.laps||1)+' 圈')
      const global=replay.flags?.[at]
      const local=get('race_flag')
      const lane=get('lane')
      const ruling=get('flag')
      const penalty=(get('penalty_s')||0)+(get('finish_adjustment_s')||0)
      const blue=get('blue_for')
      const status=[labels[ruling],global?.startsWith('VSC')?labels[global]:
        local&&local!=='GREEN'?labels[local]:blue!=null?'蓝旗':ruling?null:labels[local||global],
        ({IN:'进站',SERVICE:'维修中',OUT:'出站'})[lane],penalty?'+'+penalty+'s':''].filter(Boolean)
      if(get('reason')==='slow_driving')status.push('持续慢驶')
      if(get('reason')==='race_time_limit')status.push('比赛时间到')
      for(const order of replay.giveBack?.[at]||[]){
        status.push(names[order.seat]+' → '+names[order.other]+' 还位 '+(order.ticks_left/10).toFixed(1)+' s')
      }
      for(const ticket of get('pending_penalties')||[]){
        if(ticket.type==='TIME')continue
        const type=ticket.type==='DRIVE_THROUGH'?'DT':'SG'
        status.push(type+' #'+ticket.id+' · '+(ticket.status==='SERVING'?'服罚中':'可过线 '+ticket.crossings_remaining+' 次'))
      }
      const delta=get('vsc_delta')
      if (delta!=null && global?.startsWith('VSC')) status.push('Δ '+(delta>=0?'+':'')+delta.toFixed(2)+'s')
      const hideFlag=status.length===0
      if(flag.hidden!==hideFlag)flag.hidden=hideFlag
      writeText(flag,status.join(' · '))
      const tone=penalty||ruling==='BLACK'?'penalty':status[0]==='绿旗'?'green':status[0]==='蓝旗'?'blue':'warn'
      if(flag.dataset.state!==tone)flag.dataset.state=tone
      if (panel.hidden) return
      const trace=replay.telemetry?.[at]?.[i]||[]
      const [gas,stop,newtons,loads,life,temp,why,kerb]=trace
      for (const [el,val] of [[throttle,gas],[brake,stop]]) {
        const pct=Number.isFinite(val)?Math.round(val*100)+'%':'—'
        el.textContent=pct
        el.parentNode.style.setProperty('--pct',pct==='—'?'0%':pct)
      }
      power.textContent=charge.hidden?'':level.textContent+' · '+Math.round(energy)+' kJ · '+state
      ers.textContent=[Number.isFinite(trace[11])?'电机 '+Math.round(trace[11]):'',
        Number.isFinite(draw)?'放电 '+Math.round(draw):'',Number.isFinite(regen)?'回收 '+Math.round(regen):'']
        .filter(Boolean).map(s=>s+' kW').join(' · ')
      force.textContent=Number.isFinite(newtons)?'制动力 '+(newtons/1000).toFixed(1)+' kN':''
      const down=get('aero_front')+get('aero_rear')
      air.textContent=Number.isFinite(down)?'下压力 '+Math.round(down)+' N'+
        (Number.isFinite(trace[8])?' · 阻力 '+Math.round(trace[8])+' N':'')+
        (trace[9]?' · 尾流 '+Math.round(trace[9]*100)+'%':'')+(trace[10]?' · 后车减阻':''):''
      const compound=get('compound')
      stint.textContent=compound?(tyres[compound]||compound)+' · 胎龄 '+get('age')+' 圈 · 进站 '+get('stops')+' 次':''
      times.textContent=get('lap_start')==null?'':'本圈 '+clock(Math.max(0,(get('finish')??t)-get('lap_start')))+(get('best_lap')?' · 最快 '+clock(get('best_lap')):'')
      steer.textContent=get('steer')==null?'':'前轮 '+(mix('steer')*180/Math.PI).toFixed(1)+'° · 横向 '+(mix('ay')/9.81).toFixed(2)+' g'
      offset.textContent=get('left')==null?'':'走线 '+(mix('left')<0?'右':'左')+Math.abs(mix('left')).toFixed(2)+' m'
      reasons.textContent=[...(why||[]).map(k=>causes[k]),kerb?'压路肩':''].filter(Boolean).join(' · ')
      const packed=get('life_u8')
      wheelHint.hidden=!hud.inspect
      if(hud.wheel>=0&&get('part_damage')?.[hud.wheel+2]>=1)hud.wheel=-1
      if(hud.inspect){
        const summary=[]
        if(hud.wheel>=0){
          for(const [key,label] of [['graining','起粒'],['blistering','起泡'],['flat_spot','平斑'],['wheel_water','积水']]){
            const value=get(key+'_u8')>>>(8*hud.wheel)&255
            if(value)summary.push(label+' '+(value===1?'<1':Math.round(value*100/255))+'%')
          }
        }
        const hint=hud.wheel<0?'点按车轮查看胎面':(summary.join(' · ')||'胎面特写')+' · 再按返回'
        if(wheelHint.textContent!==hint)wheelHint.textContent=hint
      }
      wheels.forEach((row,j)=>{
        const pct=life?.[j]??(packed==null?null:Math.round((packed>>>(j*8)&255)*100/255))
        row.disabled=!hud.inspect||get('part_damage')?.[j+2]>=1
        row.title=row.disabled?'':'查看胎面 · 再按返回'
        row.setAttribute('aria-pressed',String(hud.wheel===j&&!row.disabled))
        row.lastChild.textContent=[loads?.[j]!=null?(loads[j]/1000).toFixed(2)+' kN':'',
          temp?.[j]!=null?temp[j]+'°C':'',pct!=null?'余 '+pct+'%':''].filter(Boolean).join(' · ')||'—'
      })
    }
    return hud
  }

  function sceneSwitch({surface,controls,viewer,replay,trackId,signal,colors,hud,guide,fleet}) {
    const host = node('div',null,'rk-webgl')
    host.dataset.camera='chase'
    const driver = node('span',null,'focus3d')
    const status = node('span',null,'load3d')
    status.setAttribute('role','status')
    let camera='chase', focus=0, scene, frame, pending=false, requested='2d'
    const cameras = segments('3D 镜头',[['chase','跟车'],['orbit','环绕'],['free','自由'],['air','航拍']],camera,value=>{
      hud.wheel=-1
      camera=value
      host.dataset.camera=value
      draw()
    })
    cameras.className='camera-row'
    cameras.children[2].title='跟随车手，保持观察方向 · 拖动环绕 · 滚轮缩放 · 双击复位'
    surface.prepend(host)
    surface.append(cameras,driver,status)
    const modes = segments('画面',[['2d','2D'],['3d','3D']],'2d',switchTo)
    modes.classList.add('rk-vmode')
    controls.append(modes)
    function display(next) {
      surface.dataset.mode=next
      hud.wheel=-1
      hud.inspect=next==='3d'?j=>{
        if(camera!=='chase')cameras.firstChild.click()
        hud.wheel=hud.wheel===j?-1:j
        draw()
      }:null
      hud.quality.parentNode.hidden=next!=='3d'
      host.hidden=cameras.hidden=driver.hidden=next!=='3d'
      for (const [i,btn] of [...modes.children].entries()) btn.setAttribute('aria-pressed',String(i===Number(next==='3d')))
      status.hidden=true
      if (next==='2d') scene?.hide()
      draw()
    }
    function failed() {
      if (signal.aborted) return
      scene?.dispose()
      scene=null
      requested='2d'
      display('2d')
      status.textContent='3D 加载失败，已保留 2D 回放。点击 3D 重试。'
      status.hidden=false
    }
    function draw() {
      if (frame) hud.update(frame,focus)
      if (!scene || !frame || host.hidden) return
      frame.wheel=hud.wheel
      try {scene.render(frame,focus,camera,hud.quality.value,hud.line)} catch(error) {console.warn('AIF1 3D',error);failed()}
    }
    function follow(index) {
      focus=index
      driver.textContent=(focus+1)+' · '+replay.names[focus]
      driver.style.borderColor=colors[focus]
      draw()
    }
    async function switchTo(next) {
      requested=next
      try {localStorage.setItem('rk_aif1_view',next)} catch {}
      if (next==='2d'||scene) return display(next)
      status.textContent='正在载入 3D 赛道…'
      status.hidden=false
      if (pending) return
      pending=true
      try {
        const liveries = await fleet
        if (signal.aborted) return
        driver.style.borderColor=colors[focus]
        const loaded = await viewer({host,trackId,replay,colors,liveries,signal,guide,onError:failed})
        if (signal.aborted) {loaded.dispose();return}
        scene=loaded
        if (requested==='3d') display('3d')
      } catch(error) {
        if (!signal.aborted && requested==='3d') {console.warn('AIF1 3D',error);failed()}
      } finally {pending=false}
    }
    signal.addEventListener('abort',()=>scene?.dispose(),{once:true})
    display('2d')
    follow(0)
    let preference
    try {preference=localStorage.getItem('rk_aif1_view')} catch {}
    if (viewer && preference!=='2d' && (replay.track || preference==='3d')) modes.lastChild.click()
    return {follow,draw,paint(lo,hi,f,rate){frame={lo,hi,f,rate};draw()},
      due:t=>host.hidden||!scene?.due||scene.due(t),
      resetClock:()=>scene?.resetClock?.(),
      orbiting:()=>!host.hidden && (camera==='orbit'||camera==='free')}
  }

  async function unpackRace(replay,signal) {
    let compressed
    if (replay.packed) {
      const bytes=Uint8Array.fromBase64 ? Uint8Array.fromBase64(replay.packed) :
        Uint8Array.from(atob(replay.packed),ch=>ch.charCodeAt(0))
      compressed=new Blob([bytes]).stream()
    } else {
      if (!/^race-\d+\.gz$/.test(replay.archive)) throw Error('无效场次')
      const response=await fetch(new URL(replay.archive,location.href),{signal})
      if (!response.ok) throw Error('回放加载失败')
      compressed=response.body
    }
    const stream=compressed.pipeThrough(new DecompressionStream('gzip'))
    const raw=await new Response(stream).text()
    signal.throwIfAborted()
    return {...replay,archive:null,packed:null,...JSON.parse(raw)}
  }

  const impactBasis = {
    following:'同线持续追近',lead_crossing:'前车移入后车路线',earlier_impact:'此前已有第三车撞击',
    prior:'沿用初判',multiple:'多车连续接触',secondary:'后续或非正向接触',interference:'轨迹受干扰或记录不足',
    oblique:'未满足正向追尾条件',traffic:'附近有其他车辆',sustained_braking:'持续重刹',unbraked:'未充分减速',
    slow_approach:'低速跟车',uncertain_path:'路径证据不足',crossing:'轨迹交叉',converging:'同向过弯，后车收近'
  }
  function impactText(r) {
    const basis=impactBasis[r.basis]
    const speed=Number.isFinite(r.normal_mps)?' · 法向接近速度 '+r.normal_mps.toFixed(3)+' m/s':''
    return (basis?basis+'（'+r.basis+'）':r.basis || '接触已记录')+speed
  }

  function contactDetails(m,replay,details){
    if(!m.parts?.length)return
    const parts={front_wing:'前翼',rear_wing:'后翼',FL:'左前轮',FR:'右前轮',RL:'左后轮',RR:'右后轮',body:'车身'}
    const a=Math.min(m.seat,m.other),b=Math.max(m.seat,m.other)
    details.append(node('div','接触 #'+m.contactId+' · '+replay.names[a]+' / '+replay.names[b]))
    for(const [x,y,speed] of m.parts){
      details.append(node('div',(parts[x] || x)+' / '+(parts[y] || y)+' · 法向 '+speed.toFixed(3)+' m/s'))
    }
  }

  function momentRow(m,player,replay) {
    const dt=replay.dt || .1
    const btn=momentButton(m,player.jump,'plain')
    const row=wrap('li','',btn)
    if(m.ticket!=null && m.phase)btn.prepend(node('small','罚单 #'+m.ticket+' '))
    if((!m.impact && !m.parts && m.ticket==null) || m.phase)return row
    const summary=[m.reviewId && '复核 #'+m.reviewId,m.ticket!=null && '罚单 #'+m.ticket].filter(Boolean)
    const details=wrap('details','rk-evidence',node('summary',summary.join(' · ') || '复核依据'))
    if(m.impact)details.append(node('div',impactText(m.impact)))
    contactDetails(m,replay,details)
    const service=m.service || []
    for(const [phase,tick] of service){
      const label=(phase==='SERVING'?'开始服罚':'服罚完成')+' '+clock(tick*dt)
      details.append(button(label,()=>player.jump(tick*dt,m.seat),'plain'))
    }
    if(m.penaltyType==='TIME'){
      const start=service.find(([phase])=>phase==='SERVING')?.[1]
      const end=service.find(([phase])=>phase==='SERVED')?.[1]
      const done=start!=null && end>=start
      const status=done?'已执行 '+Number(((end-start)*dt).toFixed(3))+' 秒 · 剩余 0 秒':
        end!=null || m.ticketStatus==='SERVED'?'已服完':
        m.ticketStatus==='PENDING'?'终场保留罚时 '+m.seconds+' 秒':
        m.ticketStatus==='UNSERVED'?'未服完':'无完整进站服罚记录'
      details.append(node('div','应罚 '+m.seconds+' 秒 · '+status))
    }
    row.append(details)
    return row
  }

  function technicalRows(host,replay,player){
    if(!replay?.impactReviews?.length)return
    const group=wrap('details','rk-evidence',node('summary','单独记录的接触复核 · '+replay.impactReviews.length))
    for(const r of replay.impactReviews){
      const time=r.turn*replay.dt
      const who=[r.seat,r.other].map(i=>replay.names[i]).filter(Boolean).join(' / ')
      group.append(button(clock(time)+' · '+who+' · '+impactText(r),()=>player.jump(time,r.seat),'plain'))
      contactDetails(r,replay,group)
    }
    host.append(group)
  }

  const pairLabels=['正常避让','仅防碰撞，仍须避让','允许通行','仅防碰撞，仍须避让']
  const pairReasons=['保护解除','近距离套圈保护','蓝旗通行许可','非绿旗或 VSC 限制']
  function pairPanel(host,replay,jump) {
    if(replay.names.length<2)return ()=>{}
    const summary=node('summary','双车通行')
    const panel=wrap('details','rk-pairs',summary)
    host.append(panel)
    if(!Array.isArray(replay.pairChanges)){
      summary.textContent='双车通行 · 未记录'
      panel.append(node('span','本场没有逐步通行记录。'))
      return ()=>{}
    }
    const choose=node('select')
    choose.setAttribute('aria-label','对照车辆')
    const status=node('strong'),history=node('div',null,'rk-pair-list')
    const dt=replay.dt || .1
    panel.append(node('span','跟随车与 '),choose,status,history)
    let focus=-1,other=-1,rows=[],now=0,last=-1
    function update(seat,time) {
      now=time
      if(!panel.open)return
      if(focus!==seat){
        focus=seat
        choose.replaceChildren()
        replay.names.forEach((name,i)=>{if(i!==seat)choose.add(new Option((i+1)+' · '+name,i))})
        const first=replay.pairChanges.find(([,a,b])=>a===seat || b===seat)
        if(other===seat || other<0)other=first?(first[1]===seat?first[2]:first[1]):Number(choose.value)
        choose.value=String(other)
        rows=replay.pairChanges.filter(([,a,b])=>a===Math.min(seat,other) && b===Math.max(seat,other))
        history.replaceChildren()
        for(const [tick,,,code] of rows){
          history.append(button('第 '+tick+' 步 · '+clock(tick*dt)+' · '+pairLabels[code]+'（'+pairReasons[code]+'）',
            ()=>jump(tick*dt,seat),'plain'))
        }
        if(!rows.length)history.append(node('span','本场两车间没有通行状态变化。'))
        last=-1
      }
      const tick=Math.floor(time/dt+1e-7)
      const code=rows.findLast(([turn])=>turn<=tick)?.[3] ?? 0
      if(code!==last){status.textContent=pairLabels[code];last=code}
    }
    let current=0
    choose.onchange=()=>{other=Number(choose.value);focus=-1;update(current,now)}
    panel.ontoggle=()=>update(current,now)
    return (seat,time)=>{current=seat;update(seat,time)}
  }
  // Offline qualifying embeds these same player functions. 离线排位共用播放时钟与帧定位。
  function replayClock(t,last,lag,now,duration,rate) {
      // 偶发长帧最多缓冲 120 ms，随后逐步追平。 Spread a hitch over later frames without accumulating drift.
      const dt=Math.max(0,t-last)
      const buffered=Math.min(120,Math.max(0,lag+dt-Math.min(50,dt*1.1)))
      const next=Math.min(duration,now+(dt+lag-buffered)*.001*rate)
      return {next,buffered}
  }
  function replayInterval(frames,t) {
      let lo = 0, hi = frames.length-1
      while (hi-lo > 1) {
        const mid = (lo+hi)>>1
        if (frames[mid][0] <= t) lo = mid
        else hi = mid
      }
      const a = frames[lo], b = frames[hi], f = (t-a[0])/(b[0]-a[0])
      return {lo,hi,f}
  }
  // End shared replay functions

  function stage(parent, layout, replay, signal, title = "AIF1", moments = [], viewer, trackId, fleet, tower) {
    if (replay.packed || replay.archive) {
      const loading=node('div','正在载入赛事回放…','rk-card empty')
      parent.append(loading)
      let current,queued
      unpackRace(replay,signal).then(data=>{
        if (signal.aborted) return
        const slot=node('div')
        current=stage(slot,layout,data,signal,title,moments,viewer,trackId,fleet,tower)
        if (!current) throw Error('无有效轨迹')
        loading.replaceWith(...slot.childNodes)
        if (queued) current.jump(...queued)
      }).catch(()=>{
        if (signal.aborted) return
        loading.textContent='载入失败，请检查回放数据。'
        tower?.fallback()
      })
      return {jump(...args){if (current) current.jump(...args);else queued=args},pause(){current?.pause()}}
    }
    const {frames,names} = replay
    const records=moments.filter(m=>m.wr).sort((a,b)=>a.time-b.time)
    if (!layout || !Array.isArray(frames) || frames.length < 2 || !names?.length) return
    const {path,length} = layout
    const lateral=replay.poseKeys?.indexOf('left')??-1
    const keys=Object.fromEntries((replay.poseKeys||[]).map((key,i)=>[key,i]))
    const duration = frames.at(-1)[0]
    const box = node('div',null,'stage')
    const {map,sectorKey,r,svg}=circuitMap(layout)
    const line=svg('g',{'aria-label':'示范赛车线'})
    const geometry=replay.pitLane?.geometry
    const strokes=['#36ff9b','#ffda36','#ff4335'].map(stroke=>{
      const part=svg('path',{fill:'none',stroke,'stroke-width':r*.24,'stroke-linecap':'round'})
      line.append(part)
      return part
    })
    let pitVisible,segments2d,lastSpeed
    function guideSegments(usePit){
      const points=layout.guide.map(([offset,phase,limit],i)=>{
        if(usePit){
          const s=i*length/layout.guide.length
          const row=geometry.ribbon[Math.round((s>length/2?s-length:s)-geometry.notice)]
          if(row){
            offset+=(row[0]-offset)*row[1]
            if(row[1]>.02){phase=row[2];limit=null}
          }
        }
        const u=i*path.length/layout.guide.length,j=Math.floor(u)
        const [x,z]=path[j],[nx,nz]=path[(j+1)%path.length]
        const dx=nx-x,dz=nz-z,scale=offset/(Math.hypot(dx,dz)||1)
        const p=(x+(u-j)*dx+dz*scale).toFixed(1)+' '+(z+(u-j)*dz-dx*scale).toFixed(1)
        return {p,phase,limit}
      })
      return points.map(({p,phase,limit},i)=>({d:'M'+points.at(i-1).p+'L'+p,phase,limit}))
    }
    function drawGuide(usePit,speed){
      if(!hud.line||!layout.guide||surface.dataset.mode==='3d')return
      if(pitVisible!==usePit){
        segments2d=guideSegments(usePit)
        pitVisible=usePit
      }else if(lastSpeed===speed)return
      lastSpeed=speed
      let changed=false
      for(const part of segments2d){
        const limit=part.limit
        const tone=limit&&Number.isFinite(speed)?(speed>limit+1?2:speed>=limit-3?1:0):part.phase
        if(part.tone!==tone){part.tone=tone;changed=true}
      }
      if(!changed)return
      const phases=['','','']
      for(const part of segments2d)phases[part.tone]+=part.d
      strokes.forEach((part,i)=>part.setAttribute('d',phases[i]))
    }
    map.append(line)
    const picker=node('select',null,tower?'rk-pick theater-only':'rk-pick')
    picker.setAttribute('aria-label','跟随车手')
    picker.onchange=()=>follow(picker.selectedIndex)
    const colors = []
    const dots = names.map((name,i) => {
      const color = 'hsl('+Math.round((i*137.5+21)%360)+',90%,62%)'
      colors.push(color)
      const dot = svg('g',{})
      const text = svg('text',{'text-anchor':'middle',y:r*.4,'font-size':r*1.2,'font-weight':700})
      text.textContent = i+1
      const marker=svg('g',{})
      marker.append(svg('circle',{r,fill:color,stroke:'#151a20','stroke-width':r*.12}),text)
      const arrow=svg('path',{class:'rk-heading',d:'M '+1.15*r+' '+(-.57*r)+' L '+2.3*r+' 0 L '+1.15*r+' '+.57*r+' Z',
        fill:'#fff',stroke:'#25231f','stroke-width':.14*r,'stroke-linejoin':'round'})
      dot.append(marker,arrow)
      dot.classList.toggle('followed',i===0)
      map.append(dot)
      picker.add(new Option((i+1)+' · '+name,i))
      return dot
    })
    function follow(i) {
      if (!dots[i]) return
      picker.selectedIndex=i
      updatePair(i,now)
      dots.forEach((marker,j) => {
        marker.classList.toggle('followed',j===i)
        marker.setAttribute('opacity',i===j ? 1 : .66)
      })
      map.append(dots[i])
      view.follow(i)
    }
    const controls = node('div',null,'controls rk-transport')
    const track = node('div',null,'rk-tl')
    const step = node('span',null,'rk-tlab')
    const slider = node('input')
    slider.type = 'range'
    slider.setAttribute('aria-label','回放进度')
    slider.min = 0
    slider.max = duration
    slider.step = .01
    const time = node('time')
    let rate = 1
    const speed = segments('倍速',[.5,1,2,4,8,16].map(n=>[n,n+'×']),1,n=>{rate=n})
    const play = button('▶',() => {
      if (raf) {pause();return seek(now)}
      if (now >= duration) seek(0)
      last = performance.now()
      lag = 0
      view.resetClock()
      play.textContent = 'Ⅱ'
      play.setAttribute('aria-label','暂停')
      raf = requestAnimationFrame(tick)
    })
    const jump = (t,seat) => {
      pause()
      if (seat!=null) follow(seat)
      seek(Math.min(duration,Math.max(0,t)))
    }
    const move = direction => {
      const frame = direction > 0 ? frames.find(f=>f[0]>now+.00001) : frames.findLast(f=>f[0]<now-.00001)
      jump(frame ? frame[0] : direction > 0 ? duration : 0)
    }
    const prev = button('◀Ⅰ',()=>move(-1)), next = button('Ⅰ▶',()=>move(1))
    for (const [btn,label] of [[play,'播放'],[prev,'后退一步'],[next,'前进一步']]) {
      btn.title = label
      btn.setAttribute('aria-label',label)
    }
    track.append(slider)
    for (const m of moments) {
      const marker = m.wr ? button('◆',()=>jump(wrSeek(m),m.seat),'wr-pin') : node('i')
      if (m.wr) marker.title = m.label
      marker.style.left = (100*m.time/duration)+'%'
      if (m.kind) marker.dataset.kind=m.kind
      track.append(marker)
    }
    controls.append(play,prev,next,track,step,speed)
    const surface = wrap('div','rk-stage',map,node('span',title,'rk-stage-tag'),time)
    surface.append(sectorKey)
    if(layout.id==='nordschleife'||trackId==='nordschleife'){
      const credit=node('a','© OpenStreetMap contributors')
      credit.href='https://www.openstreetmap.org/copyright'
      credit.target='_blank'
      credit.rel='noopener'
      credit.style.cssText='position:absolute;bottom:8px;left:10px;font:12px sans-serif;padding:3px 6px;background:#fffde9df;color:#25352b;border-radius:3px'
      surface.append(credit)
    }
    const flash=node('div',null,'wr-flash')
    flash.hidden=true
    surface.append(flash)
    map.append(dots[0])
    const tools=node('div',null,'rk-watch')
    box.append(surface,tools,controls)
    const updatePair=pairPanel(box,replay,jump)
    const hud=replayHUD(replay,layout,surface,tools,box,jump)
    tools.append(wrap('div','rk-selects',hud.quality.parentNode,picker))
    hud.tower=tower?.mount(replay,follow,colors)
    const view = sceneSwitch({surface,controls,viewer,replay,trackId:replay.track || layout.id || trackId,
      signal,colors,hud,guide:layout.guide,fleet})
    fleet.then(liveries=>{
      if (signal.aborted) return
      for (const [i,t] of liveries.entries()) {
        const marker = dots[i].querySelector('circle')
        marker.setAttribute('fill',t.base)
        marker.setAttribute('stroke',t.flash)
        dots[i].querySelector('text').setAttribute('fill',t.ink)
        colors[i] = t.flash
        hud.tower?.livery(i,t)
      }
    })
    const update=hud.update
    hud.update=(frame,focus)=>{
      const phase=replay.poses?.[frame.f>=1?frame.hi:frame.lo]?.[focus]?.[keys.pit_phase]
      update.call(hud,frame,focus)
      if(surface.dataset.mode!=='3d'||!surface.querySelector('.fm-mini'))drawDots(frame)
      frame.guideSpeed=hud.guideSpeed
      drawGuide(Boolean(geometry?.ribbon&&['CLEARED','COMMITTED','INBOUND','BOX','OUTBOUND','HOLD','EXIT_LANE','MERGING'].includes(phase)),frame.guideSpeed)
    }
    hud.refresh=()=>{line.style.display=hud.line?'':'none';view.draw()}
    hud.refresh()
    surface.onclick = e => {
      if (!e.target.closest('button') && !view.orbiting()) play.click()
    }
    box.tabIndex = 0
    window.addEventListener('keydown',ev=>{
      if (ev.defaultPrevented || ev.altKey || ev.ctrlKey || ev.metaKey || !box.getClientRects().length) return
      const el = ev.composedPath()[0]
      if (box.getRootNode().querySelector('dialog[open]:not(.arena-theater)') || el.isContentEditable) return
      if (!box.contains(el) && el.matches?.('textarea,input,select,button,a,summary')) return
      if (el.matches?.('select') || ev.code==='Space' && el.matches?.('button,a')) return
      if (ev.code==='Space') play.click()
      else if (ev.key==='ArrowRight' || ev.key==='ArrowLeft') move(ev.key==='ArrowRight'?1:-1)
      else return
      ev.preventDefault()
    },{signal})
    parent.append(box)
    theaterMode(box,controls,signal)
    let now = 0, last = 0, raf = 0, lag = 0
    const endTime=' / '+clock(duration).slice(0,-2)
    function pause() {
      cancelAnimationFrame(raf)
      raf = 0
      play.textContent = '▶'
      play.setAttribute('aria-label','播放')
    }
    function tick(t) {
      if (!view.due(t)) {raf=requestAnimationFrame(tick);return}
      const {next,buffered}=replayClock(t,last,lag,now,duration,rate)
      lag=buffered
      if(next>=duration)pause()
      seek(next)
      last = Math.max(last,t)
      if(raf)raf=requestAnimationFrame(tick)
    }
    function seek(t) {
      if (records.length) {
        const r=records.findLast(m=>m.time<=t && t<m.time+5)
        flash.hidden=!r
        if (r && flash.textContent!==r.label) flash.textContent=r.label
      }
      now = t
      updatePair(picker.selectedIndex,t)
      writeText(step,'第 '+Math.round(t/(replay.dt || .1))+' 步')
      slider.value = t
      slider.style.setProperty('--progress',(duration?t/duration*100:0)+'%')
      writeText(time,clock(t).slice(0,-2)+endTime)
      const {lo,hi,f}=replayInterval(frames,t)
      view.paint(lo,hi,f,raf?rate:0)
    }
    function drawDots({lo,hi,f}){
      const a=frames[lo],b=frames[hi]
      // 先插值累计里程，再按圈长取模。 Interpolate unwrapped distance across the finish line.
      dots.forEach((dot,i) => {
        const snap=replay.poses?.[f>=1?hi:lo]?.[i]
        const ghost=snap?.[keys.ghost] || snap?.[keys.finish]!=null ||
          ['CHEQUERED','RETIRED','BLACK'].includes(snap?.[keys.flag]) ||
          ['IN','SERVICE','OUT'].includes(snap?.[keys.lane])
        dot.firstChild.setAttribute('opacity',ghost ? .45 : 1)
        const s = a[i+1]+f*(b[i+1]-a[i+1])
        const u = ((s%length+length)%length)*path.length/length
        const j = Math.floor(u), from = path[j], to = path[(j+1)%path.length]
        const at = k => from[k]+(u-j)*(to[k]-from[k])
        const left=replay.poses?.[lo]?.[i]?.[lateral]??0
        const nextLeft=replay.poses?.[hi]?.[i]?.[lateral]??left
        const dx=to[0]-from[0],dz=to[1]-from[1]
        if(dot.classList.contains('followed'))dot.lastChild.setAttribute('transform','rotate('+Math.atan2(dz,dx)*180/Math.PI+')')
        const scale=(left+(nextLeft-left)*f)/(Math.hypot(dx,dz)||1)
        dot.setAttribute('transform','translate('+(at(0)+dz*scale)+' '+(at(1)-dx*scale)+')')
      })
    }
    slider.oninput = () => {pause();seek(Number(slider.value))}
    signal.addEventListener('abort',pause,{once:true})
    seek(0)
    const seat=names.indexOf(replay.focus)
    if (seat>=0) follow(seat)
    return {jump,pause}
  }

  function copyButton(label,value) {
    const btn = button(label,async () => {
      try { await navigator.clipboard.writeText(value);btn.textContent = '已复制' }
      catch { window.prompt('请手动复制',value) }
      setTimeout(()=>{btn.textContent=label},1500)
    },'btn')
    return btn
  }

  function download(name,blob) {
    const a = node('a')
    a.download = name
    a.href = URL.createObjectURL(blob)
    a.click()
    setTimeout(()=>URL.revokeObjectURL(a.href),1000)
  }

  // 白名单只含对手赛中也看得到的状态，另加车身朝向和可见车损。 New pose fields stay private until listed here.
  const SHARED = ['left','v','lateral_v','ax','ay','yaw','straight','lane','ghost','flag','finish','reason','lap',
    'completed','lap_start','best_lap','last_lap','compound','age','stops','penalty_s','finish_adjustment_s','race_flag',
    'blue_for','part_damage','fragments']

  // 转成离线观赛页可导入的 AIF1/1。 Setup, pedals, tyres, energy and wheel loads are left out.
  async function shareReplay(replay,layout) {
    const dt=replay.dt || .1
    const short=/-short\d*$/.test(replay.rules || '')
    const columns=(replay.poseKeys || []).map((key,i)=>[key,i]).filter(([key])=>SHARED.includes(key))
    const header={format:'AIF1/1',track:replay.track,length:layout.length,sectors:layout.sectors,dt,physics:replay.physics,
      rules:replay.rules,laps:replay.laps,redacted:1}
    if (replay.laps>1) header.mode=short?'short':'gp'
    if (replay.pitLane) header.pit_lane=replay.pitLane
    if (replay.surface) header.surface={version:replay.surface.version,weather:replay.surface.weather}
    const row = (frame,i) => {
      const flag=replay.flags?.[i] || 'GREEN'
      const out={turn:Math.round(frame[0]/dt),control:{flag,vsc:flag.startsWith('VSC')},cars:frame.slice(1).map((s,seat)=>{
        const car={s}, pose=replay.poses?.[i]?.[seat]
        for (const [key,k] of columns) if (pose?.[k]!=null) car[key]=pose[k]
        return car
      })}
      if (replay.surface?.rain) out.surface={raining:replay.surface.rain[i]}
      return out
    }
    // 分块压缩，长距离比赛不拼成一个超长字符串。 Stream rows instead of building one huge string.
    const zip=new CompressionStream('gzip'), writer=zip.writable.getWriter(), encoder=new TextEncoder()
    const blob=new Response(zip.readable).blob()
    const write = text => writer.write(encoder.encode(text))
    await write(JSON.stringify({header,names:replay.names,stride:1,result:{names:replay.names,score:replay.score}}).slice(0,-1)+',"frames":[')
    for (let i=0;i<replay.frames.length;i+=128)
      await write((i?',':'')+replay.frames.slice(i,i+128).map((f,j)=>JSON.stringify(row(f,i+j))).join(','))
    await write(']}')
    await writer.close()
    return blob
  }

  function shareButton(id,replay,layout,signal) {
    const btn=button('导出回放',async()=>{
      btn.disabled=true
      btn.textContent='导出中…'
      try {
        const full=replay.packed || replay.archive ? await unpackRace(replay,signal) : replay
        download('AIF1-'+String(id).replace(/[^\w-]+/g,'-')+'.json.gz',await shareReplay(full,layout))
        btn.textContent='导出回放'
      } catch {
        btn.textContent='导出失败，点此重试'
      }
      btn.disabled=false
    },'btn')
    btn.title='用离线观赛页打开。不含调校、踏板、轮胎和电量数据。'
    return btn
  }

  function report(section,id,event,cars) {
    const dialog = node('dialog',null,'rk-report')
    const canvas = node('canvas')
    canvas.width = 1000
    canvas.height = 300+cars.length*86
    const g = canvas.getContext('2d')
    g.fillStyle = '#1d1c19'
    g.fillRect(0,0,canvas.width,canvas.height)
    function draw(text,x,y,color,size,width=850) {
      g.fillStyle = color
      g.font = 'bold '+size+'px system-ui'
      g.fillText(text,x,y,width)
    }
    draw('AIF1   /   排位赛',58,80,'#f0915f',38)
    draw(raceTitle(id,event),58,160,'#fffefa',50)
    cars.forEach((car,i) => {
      const y=248+i*86
      draw(car.place?'P'+car.place:'—',58,y,'#f0915f',32)
      draw(car.team,166,y,'#fffefa',34,490)
      draw(finishLabel(car),690,y,'#ece9e1',34,260)
    })
    draw('AI 算法对抗大赛     ·     AIF1',58,canvas.height-42,'#aaa498',24)
    dialog.append(node('h2','导出战报图'),canvas,wrap('div','flex',button('关闭',()=>dialog.close()),
      button('下载 PNG',()=>canvas.toBlob(blob=>{if (blob) download('AIF1-'+id+'.png',blob)}),'primary')))
    section.append(dialog)
    dialog.onclose=()=>dialog.remove()
    dialog.showModal()
  }

  function timingTower(summary,event,cars,ctx) {
    return {fallback(){summary.hidden=false},mount(replay,follow,colors) {
      const {names}=replay
      const panel=node('section',null,'rk-card rk-tower')
      const list=node('div')
      let live=true,lastFrame=-1,lastFocus=-1,frame
      const tabs=segments('榜单模式',[['live','实时排名'],['final','最终成绩']],'live',mode=>{
        live=mode==='live'
        render()
      })
      panel.append(tabs,list)
      summary.replaceWith(panel)
      const rows=cars.map(c=>{
        const seat=names.indexOf(c.team)
        const name=ctx.teams.get(carId(c))?.name || c.team
        const row=button('',()=>follow(seat),'rk-runner')
        row.disabled=seat<0
        row.title=seat<0?name:'跟随 '+name
        row.dataset.seat=seat
        const pos=node('b'),stripe=node('i'),label=node('span',name),value=node('time')
        stripe.style.background=colors[seat] || 'var(--line)'
        const records=driverRecords(event,c)
        markDriver(label,records)
        const lost=(cars[0]?.completed??0)-c.completed
        const result=lost>0&&c.classified?'+'+lost+' 圈':finishLabel(c)
        row.append(pos,stripe,label,value)
        return {row,seat,pos,stripe,value,records,tag:label.querySelector('.wr'),result,place:c.place}
      })
      // 跟车绑定发车席位，排名变化只移动行。 Keep the camera bound to the seat across overtakes.
      const grid=names.map((_,i)=>rows.find(r=>r.seat===i))
      const absent=rows.filter(r=>r.seat<0)
      function render() {
        if (!frame) return
        const {get,focus,t,hudPos,at}=frame
        const order=live ? replayOrder(replay,at,get) : null
        const sorted=live ? [...order.map(i=>grid[i]).filter(Boolean),...absent] : rows
        sorted.forEach(({row,seat,pos,value,records,tag,result,place},index)=>{
          const flag=get('flag',seat)
          const out=flag==='BLACK'?'黑旗':flag==='RETIRED'?'退赛':null
          const rank=live ? (seat<0 || out ? null : index+1) : place
          const p=rank?'P'+rank:'—'
          const lane=get('lane',seat)
          const lap=get('lap',seat) || 1
          const status=out || (get('finish',seat)!=null?'冲线':
            ({IN:'进站',SERVICE:'维修中',OUT:'出站'})[lane] || '第 '+lap+' 圈')
          const text=live && seat>=0 ? status : result
          if (pos.textContent!==p) pos.textContent=p
          if (seat===focus && hudPos.textContent!==p) hudPos.textContent=p
          if (value.textContent!==text) value.textContent=text
          if (tag) tag.hidden=live && !records.some(r=>r.time<=t)
          if (row.getAttribute('aria-pressed')!==String(seat===focus)) row.setAttribute('aria-pressed',seat===focus)
          if (list.children[index]!==row) list.insertBefore(row,list.children[index] || null)
        })
      }
      return {
        update(get,at,focus,t,hudPos) {
          // 过线时间可落在两个采样帧之间。 A seek can cross a record within one frame.
          const changed=lastFocus!==focus || (live && (at!==lastFrame ||
            event.records?.some(r=>(r.time<=t)!==(r.time<=frame.t))))
          frame={get,at,focus,t,hudPos}
          lastFrame=at
          lastFocus=focus
          if (changed) render()
        },
        livery(i,l) {
          if (!grid[i]) return
          grid[i].row.dataset.livery=l.key
          grid[i].stripe.style.background='linear-gradient('+l.base+' 65%,'+l.flash+' 65%)'
        }
      }
    }}
  }

  function showMatch(section,ctx,go,id,signal,state,recordIndex) {
    const event = ctx.races.get(id)
    if (!event) throw Error('当前赛历中没有这场比赛。')
    const cars = [...event.cars].sort((a,b) => (a.place || Infinity)-(b.place || Infinity))
    const actions = wrap('div','flex',copyButton('复制对局号',id),copyButton('复制链接',location.href),
      button('导出战报图',()=>report(section,id,event,cars),'btn primary'))
    section.append(wrap('div','rk-m-top',node('h1',raceTitle(id,event)),actions))
    const left = node('div',null,'stagecol')
    const side = node('aside',null,'rk-m-side')
    section.append(wrap('div','rk-m',left,side))
    const own = event.cars.find(c=>carId(c)===myTeam(ctx.data,ctx.board))
    const replay = own && event.playback?.track && !event.playback.focus ?
      {...event.playback,focus:own.team} : event.playback
    const layout = ctx.data.layouts?.[event.track]
    if (layout && replay?.track && window.CompressionStream) actions.append(shareButton(id,replay,layout,signal))
    const moments = [{time:0,label:'发车'},...(replay?.moments || [])]
    for (const r of event.records || []) moments.push({...r,wr:true,label:'世界纪录 · '+wrLabel(replay,r)})
    const duration = replay?.duration || replay?.frames?.at(-1)?.[0] || 0
    for (const c of cars) if (c.place === 1 && hasTime(c.finish)) {
      moments.push({time:Math.min(duration,c.finish),label:c.team+' · 冠军冲线'})
    }
    const summary = card('最终成绩',node('small',trackName(event.track)+' · '+cars.length+' 车'))
    summary.hidden=Boolean(replay?.packed || replay?.archive)
    const list = node('ul',null,'rk-list')
    for (const c of cars) {
      const team = ctx.teams.get(carId(c))
      const driver = team ? go('bot',team.id,team.name) : node('span',c.team)
      markDriver(driver,driverRecords(event,c))
      const lost=(cars[0]?.completed??0)-c.completed
      list.append(wrap('li','',node('b',c.place?'P'+c.place:'—','place'),driver,
        node('span',lost>0&&c.classified?'+'+lost+' 圈':finishLabel(c),'sp')))
    }
    summary.append(node('div',[duration && clock(duration),event.laps && event.laps+' 圈',
      replay?.physics,replay?.seed != null && '种子 '+replay.seed].filter(Boolean).join(' · '),'rk-card-b muted'),list)
    side.append(summary)
    const player = replay && stage(left,layout,replay,signal,trackName(event.track),moments,ctx.viewer,event.track,ctx.fleet(event),
      timingTower(summary,event,cars,ctx))
    const incident=/^incident-(\d+)-(\d+)$/.exec(recordIndex)
    if (player && incident && +incident[2]<replay.names.length) {
      const turn=+incident[1], seat=+incident[2]
      const matches=moments.filter(m=>m.kind==='penalty' && m.turn===turn && m.seat===seat)
      player.jump(matches.length===1?momentSeek(matches[0]):turn/10,seat)
    }
    if (player && event.records?.length) {
      const selected=event.records[recordIndex]
      if (selected) player.jump(wrSeek(selected),selected.seat)
      const records=card('世界纪录',node('small','点击回看'))
      const body=node('div',null,'rk-card-b')
      for (const r of event.records) {
        const btn=button(wrLabel(replay,r)+'  ▶',()=>player.jump(wrSeek(r),r.seat),'plain wr-link')
        btn.prepend(wrBadge(r.current))
        body.append(btn)
      }
      records.append(body)
      left.append(records)
    }
    if (!player) {
      left.append(node('div','此场暂未提供轨迹回放。','rk-card empty'))
    }
    const timings = card('各席步时',node('small','单步上限 10 ms'))
    const stats = replay?.timings || []
    if (stats.length) {
      const body = node('div')
      const ms = v => Number.isFinite(v)? v.toFixed(2) : '—'
      const grid = table(body,'各席步时',[['车手'],['平均'],['p99'],['最慢'],['故障']],
        stats.map((b,i)=>[replay.names[i],ms(b.avg_ms),ms(b.p99_ms),ms(b.max_ms),b.faults_count]))
      grid.className='rk-stepst'
      timings.append(body)
    } else timings.append(node('div','本场未记录单步耗时。','rk-card-b muted'))
    side.append(timings)
    if (player) {
      const highlights = card('关键时刻',node('small','点一下跳过去'))
      const items = node('ul',null,'rk-list moments')
      for (const m of moments.sort((a,b)=>a.time-b.time)) {
        items.append(momentRow(m,player,replay))
      }
      highlights.append(items)
      technicalRows(highlights,replay,player)
      side.append(highlights)
    }
    const mine = myTeam(ctx.data,ctx.board)
    if (cars.some(c=>carId(c)===mine)) {
      const rematch = go('studio','','带到 Studio 重打','action')
      if (rematch.href && !rematch.hash.includes('/studio'))
        rematch.hash='rematch='+encodeURIComponent(id)
      rematch.addEventListener('click',()=>{ state.rematch=id },{capture:true})
      side.append(rematch)
    }
    side.append(node('small','对局号 '+id+' · AIF1/1'))
    const body = node('div')
    const details=wrap('details','match-results',node('summary','完整成绩与技术统计'),body)
    details.open=!player
    left.append(details)
    const headers = [['名次'],['车队'],['发车位','detail'],['排位用时','optional']]
    const multi = cars.some(c => c.stops != null)
    if (multi) headers.push(['圈数','detail'],['进站'],['最快圈','optional'],['剩余罚时'])
    headers.push(['极速 km/h','optional'],['最终成绩','score'])
    table(body,'正赛成绩',headers,cars.map(car => {
      const team = ctx.teams.get(carId(car))
      const name = team ? go('bot',team.id,team.name) : node('span',car.team)
      markDriver(name,driverRecords(event,car))
      if (car.version != null) name.append(node('small','v'+car.version))
      const row = [car.place,name,car.grid,hasTime(car.qualifying) ? clock(car.qualifying) : null]
      if (multi) row.push(car.completed,car.stops,hasTime(car.best_lap) ? clock(car.best_lap) : null,
        (car.penalty_s||car.finish_adjustment_s)?'+'+((car.penalty_s||0)+(car.finish_adjustment_s||0))+'s':'—')
      return [...row,kmh(car.peak_kmh),finishLabel(car)]
    }))
  }

  class ArenaPanel extends HTMLElement {
    static observedAttributes = ['view','src','item','router','shell']
    #root = this.attachShadow({mode:'open'})
    #data = {}
    #request
    #party

    #openNewYear = async () => {
      if (this.#party) return
      // 独立于榜单重绘，保留实时更新。 Keep playing across score refreshes.
      const party = this.#party = new AbortController()
      const {signal} = party
      const layer = node('div')
      const root = layer.attachShadow({mode:'open'})
      const dialog = node('dialog',null,'ny-show')
      dialog.setAttribute('aria-label','AIF1 · 新年快乐 2027')
      const exit = button('×',()=>party.abort())
      exit.setAttribute('aria-label','关闭彩蛋')
      root.append(node('style',`
        dialog{position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;
          margin:0;padding:0;border:0;overflow:hidden;background:#10052b;color:#fff;overscroll-behavior:contain}
        dialog::backdrop{background:#10052b}
        dialog>button:only-child{position:absolute;right:14px;top:14px;background:none;border:0;color:white;font-size:32px;cursor:pointer}
      `),dialog)
      dialog.append(exit)
      document.body.append(layer)
      dialog.oncancel = dialog.onclose = () => party.abort()
      const audio = new Audio()
      let synth
      signal.addEventListener('abort',()=>{
        audio.pause()
        audio.removeAttribute('src')
        audio.load()
        synth?.close()
        dialog.close()
        layer.remove()
        this.#party = null
        this.#root.querySelector('.rk-cursor')?.focus({preventScroll:true})
      },{once:true})
      window.addEventListener('pagehide',()=>party.abort(),{signal})
      dialog.showModal()
      try {
        // 在点击事件内解锁声音。 Mobile browsers require user activation before the import.
        const song = this.newYearAudio || script?.dataset.newYearAudio
        if (song) {
          audio.src = song
          audio.loop = true
          audio.volume = .55
          if (!matchMedia('(prefers-reduced-motion: reduce)').matches) audio.play().catch(()=>{})
        }
        if (window.AudioContext) {
          try { synth = new AudioContext() } catch {}
        }
        const show = await (this.loadNewYear?.() ?? import(new URL('./arena-newyear.js',runtime).href))
        if (!signal.aborted) show.start(dialog,party,audio,synth)
      } catch {
        if (signal.aborted) return
        party.abort()
        this.#root.querySelector('[role=status]').textContent = '新年彩蛋载入失败，请稍后重试。'
      }
    }

    connectedCallback() {
      window.addEventListener('hashchange',this.#hash)
      // 支持脚本晚于宿主数据加载。 Upgrade properties assigned before registration.
      if (Object.hasOwn(this, 'data')) {
        const value = this.data
        delete this.data
        this.data = value
      } else if (this.hasAttribute('src')) this.reload()
      else this.#render()
    }
    disconnectedCallback() {
      this.#party?.abort()
      window.removeEventListener('hashchange',this.#hash)
      this.#request?.abort()
      this.#screen?.abort()
    }
    attributeChangedCallback(name, old, value) {
      if (!this.isConnected || !this.#root.firstChild || value === old) return
      this.#local = null
      if (name === 'src') this.reload()
      else this.#render()
    }
    set data(value) {
      this.#request?.abort()
      if (value?.featuredId!=null && !value.featured) {
        value={...value,featured:value.events?.find(e=>e.id===value.featuredId)?.playback}
      }
      this.#state = {query:'',limit:200,sort:-1,desc:false}
      this.#data = value
      if (this.isConnected) this.#render()
    }
    get data() { return this.#data }
    async reload() {
      this.#request?.abort()
      const src = this.getAttribute('src')
      if (!src) { this.data = {}; return }
      const request = this.#request = new AbortController()
      this.#data = {}
      this.#render('正在载入赛事数据…')
      try {
        const url = address(src)
        if (!url) throw Error()
        const res = await fetch(url, {signal:request.signal})
        if (!res.ok) throw Error()
        const value = await res.json()
        if (!request.signal.aborted) this.data = value
      } catch {
        if (request.signal.aborted) return
        this.#render('赛事数据加载失败，请检查数据地址。 ')
        const retry = node('button', '重试')
        retry.type = 'button'
        retry.onclick = () => this.reload()
        this.#root.querySelector('[role=status]').append(retry)
      }
    }
    #state = {query:'',limit:200,sort:-1,desc:false}
    #local
    #screen
    #hash = () => {
      if (!this.hasAttribute('router') && !['bot','match'].includes(this.getAttribute('view'))) return
      this.#local = null
      this.#render()
    }
    #route() {
      if (this.#local) return this.#local
      const view = this.getAttribute('view') || 'episode'
      const router = this.getAttribute('router')
      const hash = location.hash.slice(1)
      if (router && hash.startsWith(router+'/')) {
        const [,target,key,wr] = hash.split('/')
        if (['rank','episode','bot','match','races','featured','studio','guide'].includes(target)) return [target,decodeURIComponent(key || ''),wr]
      }
      const parts=view==='match' ? hash.split(/\/(?:wr-(?=\d+$)|(?=incident-\d+-\d+$))/) : [hash]
      const item = this.getAttribute('item') ?? (!router && ['bot','match'].includes(view) ? decodeURIComponent(parts[0]) : '')
      return [view,item,parts[1]]
    }
    #go = (view,id,text,cls = 'name',wr) => {
      const links = this.#data.links || {}
      const router = this.getAttribute('router')
      let url = address(links[view])
      if (!url && !router && rankBase && Object.hasOwn(projectFiles,view)) url = rankBase+projectFiles[view]
      if (!url && view === 'episode') url = address(script?.dataset.episodeUrl)
      if (url && id) url = url.split('#')[0]+'#'+encodeURIComponent(id)
      if (!url && router) url = '#'+router+'/'+view+(id ? '/'+encodeURIComponent(id) : '')
      if (url) {
        const a = node('a',text,cls)
        const direct=String(wr).startsWith('incident-') || (router && url.startsWith('#'+router+'/'))
        a.href = wr==null ? url : url+(direct?'/':'/wr-')+wr
        return a
      }
      return button(text,() => {
        this.#local = [view,id,wr]
        this.#render()
        this.scrollIntoView({block:'start'})
      },cls === 'name' ? 'plain' : cls)
    }
    #render(message = '') {
      this.#screen?.abort()
      this.#screen = new AbortController()
      const $ = selector => this.#root.querySelector(selector)
      this.#root.replaceChildren(template.content.cloneNode(true))
      const status = $('[role=status]')
      status.textContent = message
      const episode = $('#episode'), panel = $('#rank')
      episode.hidden = true
      try {
        const data = this.#data
        if (!data || typeof data !== 'object' || Array.isArray(data)) throw Error('请提供赛事 JSON 对象。')
        const links = data.links || {}
        const [view,key,wr] = this.#route()
        if (view !== 'rank') this.#party?.abort()
        const hostHeader = rankBase || document.querySelector('#rk-hdr,.mw-header')
        const localHeader = !hostHeader && this.getAttribute('shell') === 'meow'
        if (localHeader) $('article').before(rankHeader(view,key,data,this.#go,this.#screen.signal))
        if (message) return
        const nav = node('nav',null,'crumbs')
        nav.setAttribute('aria-label','比赛导航')
        $('article').prepend(nav)
        const hasBoard = data.board || data.standings || data.entries
        if (view === 'episode') {
          nav.hidden = true
          episode.hidden = false
          $('#label').textContent = data.label || 'AI 算法对抗赛  /  AIF1'
          const actions = $('.hero nav')
          link(actions,'人机对战',links.play,'action primary')
          link(actions,'Bot 对战',links.battle)
          const replayClass = actions.childElementCount ? 'action' : 'action primary'
          if (data.featured) actions.append(this.#go('featured','','看赛道回放',replayClass))
          if (!data.featured) link(actions,'看精选回放',links.replay,replayClass)
          if (hasBoard || rankBase || address(links.rank)) actions.append(this.#go('rank','','排位总榜','action'))
          link(actions,'提交 Bot',links.submit)
          link($('.rules').previousElementSibling,'完整规则 ↗',links.rules,'text-link')
          actions.hidden = !actions.childElementCount
          const result = data.result ?? (data.stats ? data : null)
          if (result) showRace($('#race'),result)
          return
        }
        if (localHeader || hostHeader) {
          link(nav,'排位赛',links.hall || (rankBase ? new URL('/rank/',rankBase).href : arena+'/rank/'),'name')
          if (view !== 'rank') nav.append(this.#go('rank','','AIF1 总榜'))
          const titles = {rank:'AIF1 总榜',bot:key === 'me' ? '我的 Bot' : '车队档案',
            races:'全部场次',match:'单局复盘',featured:'节目回放',studio:'写 Bot',guide:'新手指引'}
          if (view === 'match') nav.append(this.#go('races','','全部场次'))
          if (view === 'featured') nav.append(this.#go('episode','','节目首页'))
          nav.append(node('b',titles[view]))
        } else {
          if (data.result || address(links.episode) || this.getAttribute('view') === 'episode')
            nav.append(this.#go('episode','','节目首页'))
          if (view !== 'rank' && (hasBoard || address(links.rank))) nav.append(this.#go('rank','','排位总榜'))
          if (view === 'match') nav.append(this.#go('races','','全部场次'))
        }
        nav.hidden = !nav.childElementCount
        const garage = this.loadGarage || hostedGarage
        const fleet = event => garage().then(module=>{
          const entries = data.board?.standings ?? data.board?.entries ?? data.standings ?? data.entries ?? []
          const byId = new Map(entries.map(e=>[idOf(e),e]))
          const mine = myTeam(data,data.board ?? data)
          return event.playback.names.map((name,i)=>{
            const car = event.cars?.find(c=>c.team===name)
            const id = car ? carId(car) : name
            return module.livery(id,event.playback.liveries?.[i] ?? byId.get(id)?.livery,id===mine)
          })
        }).catch(()=>[])
        if (view === 'featured') {
          if (!data.featured || !data.result) throw Error('暂无节目回放。')
          const race = $('#race')
          $('article').insertBefore(race,status)
          race.className = 'rank-only'
          const event = data.events?.find(e=>e.playback===data.featured) ?? {playback:data.featured,cars:data.result.stats.cars}
          stage(race,data.layouts?.[data.result.stats.track],data.featured,this.#screen.signal,trackName(data.result.stats.track),data.featured.moments,this.viewer3D || hostedViewer,data.result.stats.track,fleet(event))
          showRace(race,data.result)
          return
        }
        const ctx = model(data)
        ctx.garage = garage
        ctx.signal = this.#screen.signal
        ctx.saveLivery = this.services?.saveLivery?.bind(this.services)
        ctx.fleet = fleet
        ctx.viewer = this.viewer3D || hostedViewer
        if (this.services?.restore) {
          const {signal} = this.#screen
          ctx.restore = async (botId,versionId) => {
            const snapshot = await this.services.restore({botId,versionId},{signal})
            if (!snapshot || typeof snapshot!=='object') throw Error('未返回新的榜单数据')
            if (!signal.aborted) this.data = snapshot
          }
        }
        panel.hidden = false
        panel.className = 'rank-only'
        if (view === 'rank') {
          ctx.newYear = this.#openNewYear
          panel.querySelector('h2').replaceWith(node('h1',data.boardLabel || 'AIF1 · 排位总榜'))
          showBoard(panel,ctx,this.#state,this.#go,this.#screen.signal)
        } else {
          panel.replaceChildren()
          if (view === 'bot' && key === 'me') showMine(panel,ctx,this.#go)
          else if (view === 'bot') showTeam(panel,ctx,this.#go,key)
          else if (view === 'races') raceList(panel,ctx,this.#go)
          else if (view === 'studio') {
            nav.hidden = true
            $('article').classList.add('st-app')
            showStudio(panel,ctx,this.#state,this.#go,this.#screen.signal,this.services || {})
          }
          else if (view === 'guide') showGuide(panel,data,this.#go)
          else if (view === 'match') showMatch(panel,ctx,this.#go,key,this.#screen.signal,this.#state,wr)
          else throw Error('未知的赛事页面。')
        }
      } catch (e) {
        status.textContent = e.message
      }
    }
  }

  if (!customElements.get(tag)) customElements.define(tag, ArenaPanel)
  if (rankBase) registerGame(rankBase,script.dataset.episodeUrl)
  if (script?.hasAttribute('data-view')) {
    const panel = document.createElement(tag)
    panel.setAttribute('view', script.dataset.view)
    if (script.dataset.shell) panel.setAttribute('shell',script.dataset.shell)
    if (script.dataset.router) panel.setAttribute('router',script.dataset.router)
    if (script.dataset.item) panel.setAttribute('item',script.dataset.item)
    if (script.dataset.src) panel.setAttribute('src', script.dataset.src)
    script.before(panel)
  }
})()
