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
  const tracks = {shanghai:'上海', monaco:'摩纳哥', barcelona:'巴塞罗那', miami:'迈阿密',
    monza:'蒙扎', silverstone:'银石', suzuka:'铃鹿', spa:'斯帕', baku:'巴库'}
  const template = document.createElement('template')
  template.innerHTML = `
    <style>
      :host{display:block;min-width:0;container-type:inline-size;color-scheme:light dark;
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
      .rail,.matrix,.panel{margin:16px 0;padding:16px 20px;border-radius:var(--radius);
        background:var(--paper);border:1px solid var(--line)}
      .rail .head{margin:0}
      .rail-line{position:relative;margin:24px 10px 12px;height:6px;border-radius:4px;
        background:linear-gradient(to right,var(--line),var(--accent))}
      .rail-line :is(a,button){position:absolute;top:50%;transform:translate(-50%,-50%);
        width:15px;height:15px;min-height:0;padding:0;border-radius:50%;background:var(--paper);border:3px solid var(--accent)}
      .rail-line :is(a,button):is(:hover,:focus),.rail-line .mine{z-index:1;background:var(--accent);outline:3px solid var(--line)}
      .rail-label{display:flex;justify-content:space-between;gap:10px;font:13px var(--mono);color:var(--muted)}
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
      .toolbar button[aria-pressed=true]{border-color:var(--accent);color:var(--accent);background:var(--soft)}
      .stage{background:#151a20;color:#f4f5f6;padding:16px;border-radius:var(--radius);margin:20px 0}
      .stage svg{width:100%;display:block;height:clamp(210px,37cqw,390px)}
      .stage .controls,.legend{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
      .stage input{flex:1;min-width:86px;accent-color:#ff995e}
      .stage button,.stage select{background:#2c333c;color:white;border:1px solid #4e5662;border-radius:7px;
        min-height:36px;padding:5px 10px;font:14px var(--mono)}
      .stage time{font:14px var(--mono)}
      .legend{margin:12px 0 18px;gap:6px 16px;font-size:13px}
      .legend b{margin-right:5px}
      .legend button{background:transparent;min-height:30px;padding:2px 6px;
        border-color:transparent;font:inherit;color:#e9ecef}
      .legend button[aria-pressed=true]{border-color:#aab0b6;background:#2c333c}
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
        .stage .controls{gap:8px}.stage input{order:4;flex-basis:100%}
        .stage select{margin-left:auto}.toolbar .action{margin:0}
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
            <div><h3><span>01</span>排位发车</h3><p>每队单车跑一圈，按计时成绩决定发车顺序。日常天梯每场最多八队同场。</p></div>
            <div><h3><span>02</span>程序驾驶</h3><p>每 0.1 秒决定目标速度、横向位置和增压。首步可用 1000 毫秒，此后每步 10 毫秒。</p></div>
            <div><h3><span>03</span>进站策略</h3><p>多圈赛至少使用两种配方。观察胎温和磨损，提前预约换胎，未执行的罚时计入成绩。</p></div>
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
    header.append(inner)
    return header
  }

  function showStudio(section, data, state, go) {
    const head = node('div',null,'head')
    head.append(node('h1','写 Bot'),go('guide','','新手指引','text-link'))
    const code = node('textarea',null,'editor')
    code.setAttribute('aria-label','Python 车手代码')
    code.spellcheck = false
    code.value = state.draft ?? data.starter ?? [
      'import json, sys','','for line in sys.stdin:',
      '    obs = json.loads(line)','    car = obs["car"]',
      '    speed = min(obs["limits"]) * 0.85',
      '    pit = []','    if "total_laps" in obs:',
      '        speed = min(speed, car["traffic_speed"])',
      '        pit = [3 if not obs["turn"] else 2 if not car["stops"] and car["lap"] > obs["total_laps"] / 2 else 0]',
      '    print(speed, car["left"], 0, *pit, flush=True)',''
    ].join('\n')
    code.oninput = () => { state.draft = code.value }
    const actions = node('div',null,'head')
    actions.append(node('small','Python · 本页草稿，刷新前请下载'),button('下载 driver.py',() => {
      const a = node('a')
      a.href = URL.createObjectURL(new Blob([code.value],{type:'text/plain'}))
      a.download = 'driver.py'
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href),1000)
    }))
    link(actions,'去提交',data.links?.submit,'action primary')
    section.append(head,actions,code)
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
      if (name === '本地试跑') card.append(node('code','python -X utf8 tracks/race.py --track shanghai driver.py tracks/drivers/reserve.py'))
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
    const order = names.map((_, i) => i).sort((a, b) => score[b] - score[a])
    const rows = order.map(i => {
      const car = stats.cars[i]
      const dq = car.flag === 'BLACK' || car.status === 'DSQ'
      const out = car.flag === 'RETIRED' || car.retired || car.classified === false
      const raw = car.classified ? car.lap_start ?? car.finish : car.finish
      const time = car.adjusted_time ?? (Number.isFinite(raw) ? raw + (car.penalty_s || 0) : null)
      const ranked = !dq && !out && Number.isFinite(time)
      return [ranked ? order.findIndex(j => score[j] === score[i]) + 1 : '—', names[i],
        car.completed, car.stops, hasTime(car.best_lap) ? clock(car.best_lap) : null,
        ranked ? clock(time) : dq ? 'DSQ' : car.classified === false && car.finish != null ? 'NC' : 'DNF']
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
        if (team) team.history.push({id,event,car})
      }
    }
    return {data, board, teams, races, local:Array.isArray(board.standings)}
  }

  function distribution(items, go, mine) {
    const box = node('div',null,'rail')
    const head = node('div',null,'head')
    const info = node('small')
    head.append(node('h3','全景实力尺'),info)
    const rail = node('div',null,'rail-line')
    const axis = node('div',null,'rail-label')
    const scores = items.map(t => t.e.rating)
    const min = Math.floor(Math.min(...scores)/50)*50
    const max = Math.max(min+50,Math.ceil(Math.max(...scores)/50)*50)
    axis.append(node('span',min),node('span',max))
    for (const {e,id,name} of items) {
      const dot = go('bot',id,'',id === mine ? 'mine' : '')
      dot.style.left = ((e.rating-min)/(max-min)*100)+'%'
      dot.title = name + ' · ' + e.rating.toFixed(2)
      dot.setAttribute('aria-label',dot.title)
      dot.onfocus = dot.onmouseenter = () => { info.textContent = dot.title }
      rail.append(dot)
    }
    const leader = items[0]
    info.textContent = leader.name + ' · ' + leader.e.rating.toFixed(2)
    box.append(head,rail,axis)
    return box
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

  function showBoard(section, ctx, state, go, hasHeader) {
    const {board,teams,races,local,data} = ctx
    const items = [...teams.values()]
    const top = node('div')
    const nav = section.querySelector('nav')
    if (hasHeader) nav.remove()
    const links = data.links || {}
    const mine = myTeam(data,board)
    link(nav,'写 Bot',links.studio || links.submit,'action primary')
    if (mine || Object.hasOwn(data,'me')) nav.append(go('bot','me','我的 Bot','action'))
    link(nav,'讨论',links.forum)
    link(nav,'新手指引',links.guide)
    if (data.status) top.append(node('p',data.status,'note'))
    if (items.length) top.append(distribution(items,go,mine))
    matrix(top,items.slice(0,10),races,go)
    const bar = section.querySelector('.toolbar')
    bar.before(top)
    bar.hidden = false
    const input = bar.querySelector('input')
    input.value = state.query
    if (races.size) {
      input.placeholder = '搜索车队、作者或场次 ID'
      bar.append(go('races','','全部场次 · '+races.size,'action'))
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
    const more = button('加载更多',() => {state.limit += 50; draw()},'more')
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
        const title = go('bot',id,name)
        const info = [author(e),version(e) != null && 'v'+version(e),e.provisional && '定位中'].filter(Boolean).join(' · ')
        if (info) title.append(node('small',info))
        const score = node('span',e.rating.toFixed(2))
        if (Array.isArray(e.bootstrap_95)) score.append(node('small',e.bootstrap_95.join(' – ')))
        else if (Number.isFinite(e.se)) score.append(node('small','± '+e.se))
        return [e.rank,title,score,...columns.slice(3).map(([,,read,fmt]) => fmt ? fmt(read(t)) : read(t))]
      })
      const grid = table(rows,'AIF1 排位总榜',columns,result)
      if (races.has(state.query.trim())) {
        rows.prepend(go('match',state.query.trim(),'查看场次 #'+state.query.trim(),'action'))
        if (!grid) rows.querySelector('.box').remove()
      }
      if (!grid) return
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
    input.oninput = () => {state.query = input.value; state.limit = 50; draw()}
    input.onkeydown = e => {
      if (e.key === 'Enter' && !e.isComposing && races.has(input.value.trim())) rows.querySelector('.action')?.click()
    }
    draw()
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
    const box = node('div',null,'panel')
    const start = points[0], end = points.at(-1)
    const head = node('div',null,'head')
    head.append(node('h3','实力曲线'),node('small',start.rating.toFixed(2)+' → '+end.rating.toFixed(2)))
    const ratings = points.map(p => p.rating)
    const min = Math.min(...ratings)-1, max = Math.max(...ratings)+1
    const svg = document.createElementNS('http://www.w3.org/2000/svg','svg')
    svg.setAttribute('viewBox','0 0 600 80')
    svg.setAttribute('role','img')
    svg.setAttribute('aria-label','实力分随已完成场次的变化')
    const line = document.createElementNS(svg.namespaceURI,'polyline')
    line.setAttribute('fill','none')
    line.setAttribute('stroke','var(--accent)')
    line.setAttribute('stroke-width','2')
    line.setAttribute('points',points.map(p => [
      2+596*(p.games_played-start.games_played)/Math.max(1,end.games_played-start.games_played),
      4+72*(max-p.rating)/(max-min)
    ]).join(' '))
    svg.append(line)
    const axis = node('div',null,'rail-label')
    axis.append(node('span',start.games_played+' 场'),node('span',end.games_played+' 场'))
    box.append(head,svg,axis)
    parent.append(box)
  }

  function showTeam(section,ctx,go,id) {
    const team = ctx.teams.get(id)
    if (!team) throw Error('当前榜单中没有这支车队。')
    const {name,e,history,rate,poles,speed} = team
    const mine = myTeam(ctx.data,ctx.board) === id
    const box = node('div',null,'panel')
    const head = node('div',null,'head')
    head.append(node('h1',name))
    const links = ctx.data.links || {}
    if (mine) {
      if (links.studio || !links.submit) head.append(go('studio','','去写 Bot','action primary'))
      else link(head,'去写 Bot',links.submit,'action primary')
    }
    const active = version(e)
    section.append(head,node('p',[mine && '我的 Bot',e.author_nick,active != null && '出战中 v'+active,
      e.provisional && '定位中'].filter(Boolean).join(' · '),'note'),box)
    box.append(facts([['总榜名次',e.rank && '#'+e.rank],['实力分',e.rating.toFixed(2)],['参赛场次',e.races ?? e.games_played]]))
    if (ctx.local) box.append(facts([['杆位',poles],['完赛率',percent(rate)],['极速 km/h',kmh(speed)]]))
    if (e.tracks) section.append(node('p',Object.entries(e.tracks).map(([k,v]) => trackName(k)+' × '+v).join('　'),'note'))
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
    const start = Math.max(0,all.indexOf(team)-4)
    matrix(section,all.slice(start,start+9),ctx.races,go,'附近车队 · 直接交手矩阵')
    const controls = node('div',null,'toolbar')
    const content = node('section')
    const details = node('div')
    content.append(controls,details)
    section.append(content)
    let selected = active ?? numbers[0]
    let byOpponent = false
    function render() {
      const matches = history.filter(h => selected == null || h.car.version === selected).reverse()
      details.replaceChildren()
      for (const [i,btn] of [...controls.querySelectorAll('button')].entries())
        btn.setAttribute('aria-pressed',numbers[i] === selected)
      const v = versions.get(selected)
      if (v?.version_id != null)
        ratingCurve(details,(e.rating_snapshots || []).filter(p => p.version_id === v.version_id))
      if (!matches.length) {details.append(node('p','这个版本暂无关联场次。','note'));return}
      const technical = node('div',null,'panel')
      const best = new Map()
      for (const {event,car} of matches) {
        const lap = car.best_lap ?? (car.status === 'OK' && !event.laps ? car.finish : null)
        if (hasTime(lap)) best.set(event.track,Math.min(lap,best.get(event.track) ?? Infinity))
      }
      technical.append(node('h3','技术统计'),facts([
        ['正赛冠军',matches.filter(h => h.car.place === 1).length],
        ['平均进站',matches.every(h => Number.isFinite(h.car.stops)) ?
          (matches.reduce((s,h) => s+h.car.stops,0)/matches.length).toFixed(1) : '—'],
        ['杆位',matches.filter(h => h.car.grid === 1).length]
      ]))
      if (best.size) technical.append(node('p','各站最快正赛圈　'+[...best].map(([k,v]) =>
        trackName(k)+' '+clock(v)).join('　'),'note'))
      const title = node('div',null,'head')
      title.append(node('h2','参赛记录'),button(byOpponent ? '按场次' : '按对手',() => {byOpponent = !byOpponent; render()}))
      const body = node('div')
      details.append(technical,title,body)
      if (!byOpponent) {
        table(body,'参赛记录',[['名次'],['比赛'],['版本','detail'],['排位用时','optional'],['发车位','detail'],['最终成绩']],
          matches.map(({id,event,car}) => [car.place,go('match',id,raceTitle(id,event)),
            car.version,hasTime(car.qualifying) ? clock(car.qualifying) : null,car.grid,finishLabel(car)]))
        return
      }
      const groups = new Map()
      for (const m of matches) for (const other of m.event.cars) {
        const key = carId(other)
        if (key === id) continue
        if (!groups.has(key)) groups.set(key,[])
        groups.get(key).push({m,other})
      }
      for (const [key,duels] of groups) {
        const fold = node('details')
        const record = [0,0,0]
        for (const {m,other} of duels) record[comparison(m.car,other)]++
        const opponent = ctx.teams.get(key)
        fold.append(node('summary',(opponent?.name || key)+'　'+record.join(' / ')+'　胜 / 平 / 负'))
        if (opponent) fold.append(go('bot',key,'查看对手档案','text-link'))
        const list = node('div')
        fold.append(list)
        table(list,'交手记录',[['名次'],['比赛'],['对手版本'],['对手名次']],duels.map(({m,other}) =>
          [m.car.place,go('match',m.id,raceTitle(m.id,m.event)),other.version,other.place]))
        body.append(fold)
      }
    }
    if (numbers.length) controls.append(node('h2','版本历史'))
    for (const n of numbers) controls.append(button('v'+n+(n === active ? ' · 出战中' : ''),() => {selected = n; render()}))
    render()
  }

  function finishLabel(car) {
    if (car.status && car.status !== 'OK') return car.status
    const raw = car.classified ? car.lap_start ?? car.finish : car.finish
    const time = car.adjusted_time ?? (hasTime(raw) ? raw + (car.penalty_s || 0) : null)
    return hasTime(time) ? clock(time) : '—'
  }

  function raceList(section, ctx, go) {
    section.append(node('h1','全部场次'))
    const body = node('div')
    section.append(body)
    table(body,'全部场次',[['车辆'],['比赛'],['冠军'],['用时','detail']],
      [...ctx.races].reverse().map(([id,event]) => {
        const winners = event.cars.filter(c => c.place === 1)
        return [event.cars.length,go('match',id,raceTitle(id,event)),
          winners.map(c => c.team).join(' / ') || '—',winners.length ? finishLabel(winners[0]) : null]
      }))
  }

  function stage(parent, layout, replay, signal) {
    const {frames,names} = replay
    if (!layout || !Array.isArray(frames) || frames.length < 2 || !names?.length) return
    const {path,length} = layout
    const duration = frames.at(-1)[0]
    const box = node('div',null,'stage')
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
    for (const [stroke,width] of [['#788390',1.7],['#303d49',1.35]]) {
      map.append(svg('polygon',{points:path.join(' '),stroke,'stroke-width':width*r,fill:'none','stroke-linejoin':'round'}))
    }
    const legend = node('div',null,'legend')
    const dots = names.map((name,i) => {
      const color = 'hsl('+Math.round((i*137.5+21)%360)+' 90% 68%)'
      const dot = svg('g',{})
      const text = svg('text',{'text-anchor':'middle',y:r*.4,'font-size':r*1.2,'font-weight':700})
      text.textContent = i+1
      dot.append(svg('circle',{r,fill:color,stroke:'#151a20','stroke-width':r*.12}),text)
      map.append(dot)
      const label = button(name,() => {
        const clear = label.getAttribute('aria-pressed') === 'true'
        dots.forEach((marker,j) => {
          marker.setAttribute('opacity',clear || i === j ? 1 : .32)
          legend.children[j].setAttribute('aria-pressed',!clear && i === j)
        })
        map.append(dot)
      })
      label.setAttribute('aria-pressed','false')
      const number = node('b',i+1)
      number.style.color = color
      label.prepend(number)
      legend.append(label)
      return dot
    })
    const controls = node('div',null,'controls')
    const slider = node('input')
    slider.type = 'range'
    slider.setAttribute('aria-label','回放进度')
    slider.min = 0
    slider.max = duration
    slider.step = .01
    const time = node('time')
    const speed = node('select')
    speed.setAttribute('aria-label','回放倍速')
    for (const rate of [1,2,4,8,16,32]) speed.add(new Option(rate+'×',rate))
    const play = button('播放',() => {
      if (raf) return pause()
      if (now >= duration) seek(0)
      last = performance.now()
      play.textContent = '暂停'
      raf = requestAnimationFrame(tick)
    })
    controls.append(play,time,slider,speed)
    box.append(map,legend,controls)
    parent.append(box)
    let now = 0, last = 0, raf = 0
    function pause() {
      cancelAnimationFrame(raf)
      raf = 0
      play.textContent = '播放'
    }
    function tick(t) {
      seek(Math.min(duration,now+Math.max(0,t-last)*.001*Number(speed.value)))
      last = t
      if (now >= duration) pause()
      else raf = requestAnimationFrame(tick)
    }
    function seek(t) {
      now = t
      slider.value = t
      time.textContent = clock(t).slice(0,-2)+' / '+clock(duration).slice(0,-2)
      let lo = 0, hi = frames.length-1
      while (hi-lo > 1) {
        const mid = (lo+hi)>>1
        if (frames[mid][0] <= t) lo = mid
        else hi = mid
      }
      const a = frames[lo], b = frames[hi], f = (t-a[0])/(b[0]-a[0])
      // 先插值累计里程，再按圈长取模。 Interpolate unwrapped distance across the finish line.
      dots.forEach((dot,i) => {
        const s = a[i+1]+f*(b[i+1]-a[i+1])
        const u = ((s%length+length)%length)*path.length/length
        const j = Math.floor(u), from = path[j], to = path[(j+1)%path.length]
        const at = k => from[k]+(u-j)*(to[k]-from[k])
        dot.setAttribute('transform','translate('+at(0)+' '+at(1)+')')
      })
    }
    slider.oninput = () => {pause();seek(Number(slider.value))}
    signal.addEventListener('abort',pause,{once:true})
    seek(0)
  }

  function showMatch(section,ctx,go,id,signal) {
    const event = ctx.races.get(id)
    if (!event) throw Error('当前赛历中没有这场比赛。')
    const head = node('div',null,'head')
    head.append(node('h1',raceTitle(id,event)))
    link(head,'打开 3D 回放',event.replayUrl,'action primary')
    section.append(head)
    if (event.playback) stage(section,ctx.data.layouts?.[event.track],event.playback,signal)
    const body = node('div')
    section.append(node('h2','正赛成绩'),body)
    const cars = [...event.cars].sort((a,b) => (a.place || Infinity)-(b.place || Infinity))
    const headers = [['名次'],['车队'],['发车位','detail'],['排位用时','optional']]
    const multi = cars.some(c => c.stops != null)
    if (multi) headers.push(['圈数','detail'],['进站'],['最快圈','optional'])
    headers.push(['极速 km/h','optional'],['最终成绩','score'])
    table(body,'正赛成绩',headers,cars.map(car => {
      const team = ctx.teams.get(carId(car))
      const name = team ? go('bot',team.id,team.name) : node('span',car.team)
      if (car.version != null) name.append(node('small','v'+car.version))
      const row = [car.place,name,car.grid,hasTime(car.qualifying) ? clock(car.qualifying) : null]
      if (multi) row.push(car.completed,car.stops,hasTime(car.best_lap) ? clock(car.best_lap) : null)
      return [...row,kmh(car.peak_kmh),finishLabel(car)]
    }))
  }

  class ArenaPanel extends HTMLElement {
    static observedAttributes = ['view','src','item','router','shell']
    #root = this.attachShadow({mode:'open'})
    #data = {}
    #request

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
      this.#state = {query:'',limit:50,sort:-1,desc:false}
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
    #state = {query:'',limit:50,sort:-1,desc:false}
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
        const [,target,key] = hash.split('/')
        if (['rank','episode','bot','match','races','featured','studio','guide'].includes(target)) return [target,decodeURIComponent(key || '')]
      }
      const item = this.getAttribute('item') ?? (!router && ['bot','match'].includes(view) ? decodeURIComponent(hash) : '')
      return [view,item]
    }
    #go = (view,id,text,cls = 'name') => {
      const links = this.#data.links || {}
      const router = this.getAttribute('router')
      let url = address(links[view])
      if (!url && !router && rankBase && Object.hasOwn(projectFiles,view)) url = rankBase+projectFiles[view]
      if (!url && view === 'episode') url = address(script?.dataset.episodeUrl)
      if (url && id) url = url.split('#')[0]+'#'+encodeURIComponent(id)
      if (!url && router) url = '#'+router+'/'+view+(id ? '/'+encodeURIComponent(id) : '')
      if (url) {
        const a = node('a',text,cls)
        a.href = url
        return a
      }
      return button(text,() => {
        this.#local = [view,id]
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
        const [view,key] = this.#route()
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
          link(actions,data.featured ? '打开 3D 回放' : '看精选回放',links.replay,actions.childElementCount ? 'action' : 'action primary')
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
        if (view === 'featured') {
          if (!data.featured || !data.result) throw Error('暂无节目回放。')
          const race = $('#race')
          $('article').insertBefore(race,status)
          race.className = 'rank-only'
          stage(race,data.layouts?.[data.result.stats.track],data.featured,this.#screen.signal)
          showRace(race,data.result)
          return
        }
        const ctx = model(data)
        panel.hidden = false
        panel.className = 'rank-only'
        if (view === 'rank') {
          panel.querySelector('h2').replaceWith(node('h1',data.boardLabel || 'AIF1 · 排位总榜'))
          showBoard(panel,ctx,this.#state,this.#go,localHeader || hostHeader)
        } else {
          panel.replaceChildren()
          if (view === 'bot' && key === 'me') showMine(panel,ctx,this.#go)
          else if (view === 'bot') showTeam(panel,ctx,this.#go,key)
          else if (view === 'races') raceList(panel,ctx,this.#go)
          else if (view === 'studio') showStudio(panel,data,this.#state,this.#go)
          else if (view === 'guide') showGuide(panel,data,this.#go)
          else if (view === 'match') showMatch(panel,ctx,this.#go,key,this.#screen.signal)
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
