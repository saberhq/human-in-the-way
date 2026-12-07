/* The Docs view's reader: three columns (files | the text | contents) and an address that keeps the place:
   `#docs=<path>&h=<id>` opens a file at a heading, `&s=<words>` at the first heading those words name. The host
   passes list(), doc(path), search(words), citedBy(ref), refHtml(id) and title(), and calls activate() when the
   view is shown and refresh() to read again. Every control attribute is `data-dv*`, so no click reaches the
   dashboard's own handlers. */
const DocView=(()=>{
  const LS_GROUPS='docs.groups', LS_RECENT='docs.recent', LS_PIN='docs.pinned',
        LS_RAILS='docs.rails', LS_POS='docs.pos';
  // what the landing page says you can press; every one of them is wired below or in the dashboard
  const HOME_KEYS=[
    ['/ /','the look-up bar first; a second / from the empty bar is the file filter — by name, and three letters or more also search inside the files'],
    ['Enter · Esc','open the first file the filter matches · clear the filter'],
    ['[ ] F','fold the file list, fold the contents, full screen'],
    ['click','a file name on another tab opens it in a panel over the dashboard; ⌘-click opens it here, in a new tab'],
    ['#docs=…','the address names the file and the section you are on, so a reload or the back button returns to them while the dashboard runs'],
    ['B D T I','the dashboard\'s tabs — D is this one'],
  ];
  // the filter's first line when the dashboard cannot search inside the files
  const HOME_KEY_NAMES=['/ /','the look-up bar first; a second / from the empty bar is the file filter, by name and title'];
  const FILTER_TEXT='filter, or search the text  ( / )', FILTER_NAMES='filter by name  ( / )';
  // under the hits when the search stopped early or listed fewer files than hold the words
  const MORE_HITS='More files may hold these words than are listed here.';
  const FILTER_LABEL='filter files and search their text', FILTER_LABEL_NAMES='filter files by name';
  // the hover of a heading's own link, which a click copies
  const HL_TITLE='link to this section';
  const S={root:null,o:{},list:null,doc:null,loading:null,pendingAt:null,spyIds:[],cur:null,pin:null,
           filter:'',raf:0,words:[],hits:null,qseq:0,timer:0,byPath:{}};
  const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const q=sel=>S.root.querySelector(sel);
  const store={
    // a stored value of another shape than the default reads as the default
    get(k,d){try{const v=localStorage.getItem(KIT_KEY+k);if(v==null)return d;const o=JSON.parse(v);
      return Array.isArray(d)?(Array.isArray(o)?o:d):d&&typeof d==='object'?(o&&typeof o==='object'&&!Array.isArray(o)?o:d):o}catch(e){return d}},
    set(k,v){try{localStorage.setItem(KIT_KEY+k,JSON.stringify(v))}catch(e){}}};
  // a stored or served path is looked up among an object's own keys only
  const own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k)?o[k]:undefined;
  const strings=k=>store.get(k,[]).filter(x=>typeof x==='string');
  const clip=(s,n)=>s.length>n?s.slice(0,n-1).trimEnd()+'…':s;
  /* ── a file's name, in the look-up bar's colour for its kind. A name that is only a number is read with its title
        beside it. ── */
  const NUMBERED=new Set(['task']);
  const ENT_KIND={task:'task',handoff:'handoff',idea:'idea',reading:'reading',doc:'doc'};
  const entOf=e=>e.ent||ENT_KIND[e.kind]||'doc';
  const labelOf=e=>e.label||(e.kind==='idea'?'['+e.stem+'.md]':String(e.path||'').split('/').pop());
  // a dated stem keeps its date, a step quieter, so the words after it are what the eye finds
  const nameInner=l=>{const m=/^(\d{4}-\d{2}-\d{2}[-_])(.+)$/.exec(l);
    return m?`<span class="dd">${esc(m[1])}</span>${esc(m[2])}`:esc(l)};
  const nameTok=e=>`<span class="dv-nm k-${esc(entOf(e))}">${nameInner(labelOf(e))}</span>`;
  const numbered=e=>NUMBERED.has(entOf(e));
  // `2026-03-12`, the day in the browser's own time zone
  const zoneDay=ms=>{const o={};new Intl.DateTimeFormat('en-US',{timeZone:BOARD_TZ,year:'numeric',month:'2-digit',
    day:'2-digit'}).formatToParts(new Date(ms)).forEach(p=>{o[p.type]=p.value});return `${o.year}-${o.month}-${o.day}`};
  const ago=sec=>{const s=Date.now()/1e3-sec, d=s/86400;
    return s<3600?Math.max(1,Math.round(s/60))+' min ago':d<1?Math.round(s/3600)+'h ago':d<2?'yesterday'
      :d<14?Math.floor(d)+'d ago':zoneDay(sec*1e3)};
  const remember=path=>{const r=strings(LS_RECENT).filter(x=>x!==path);r.unshift(path);store.set(LS_RECENT,r.slice(0,12))};
  /* where you were in a file: the last section the contents lit, per file and per browser, so the landing page's
     "continue reading" opens there */
  // each kept place is an object whose section is a string and whose time, in seconds, falls between 0 and a day from
  // now; anything else is dropped, and the heading's text loses the marks that reorder text
  const positions=()=>{const p=store.get(LS_POS,{}), out=Object.create(null), late=Date.now()/1e3+86400;
    Object.keys(p).forEach(k=>{const x=p[k];if(!x||typeof x!=='object')return;
      out[k]={h:typeof x.h==='string'?x.h:null,t:typeof x.t==='string'?unbidi(x.t):'',
        ts:Number.isFinite(x.ts)&&x.ts>=0&&x.ts<=late?x.ts:0}});
    return out};
  function notePos(path,patch){
    const p=positions();p[path]=Object.assign({},p[path],patch,{ts:Date.now()/1e3});
    const keep=Object.entries(p).sort((a,b)=>(b[1].ts||0)-(a[1].ts||0)).slice(0,60);
    store.set(LS_POS,Object.fromEntries(keep));
  }
  // a file read in the panel over the dashboard is a read too: it leads "continue reading"
  function noteRead(path){if(path){remember(path);notePos(path,{})}}
  // pinned files: the landing page's and the rail's first section, in the order they were pinned, per browser
  const pins=()=>strings(LS_PIN);
  const pinned=path=>pins().includes(path);
  function togglePin(path){
    const r=pins(), i=r.indexOf(path);
    if(i<0)r.push(path);else r.splice(i,1);
    store.set(LS_PIN,r);
    if(S.list)renderList();
    if(S.doc)markPin(); else q('.dv-sheet').innerHTML=homeHtml();
  }

  /* ── icons: a 16px line drawing each; what a button does is its title ── */
  const ICO=inner=>`<svg viewBox="0 0 16 16" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${inner}</svg>`;
  const FRAME='<rect x="1.75" y="2.75" width="12.5" height="10.5" rx="2.25"/>';
  const STAR='M8 2.3l1.7 3.5 3.85.55-2.8 2.7.67 3.83L8 11.07l-3.42 1.81.67-3.83-2.8-2.7 3.85-.55z';
  const ICON={files:ICO(`<path class="pn" d="M2.4 3.4h3.5v9.2H2.4z" fill="currentColor" stroke="none"/>${FRAME}<path d="M6 2.9v10.2"/>`),
              side:ICO(`<path class="pn" d="M10.1 3.4h3.5v9.2h-3.5z" fill="currentColor" stroke="none"/>${FRAME}<path d="M10 2.9v10.2"/>`),
              full:ICO('<path d="M2.75 6V3.75a1 1 0 0 1 1-1H6M10 2.75h2.25a1 1 0 0 1 1 1V6M13.25 10v2.25a1 1 0 0 1-1 1H10M6 13.25H3.75a1 1 0 0 1-1-1V10"/>'),
              star:ICO(`<path d="${STAR}"/>`), starOn:ICO(`<path d="${STAR}" fill="currentColor"/>`),
              copy:ICO('<rect x="5.5" y="5.5" width="7.75" height="7.75" rx="1.5"/><path d="M10.25 5.5V3.75a1 1 0 0 0-1-1h-5.5a1 1 0 0 0-1 1v5.5a1 1 0 0 0 1 1H5.5"/>'),
              top:ICO('<path d="M8 13.25V3.5M4 7.25L8 3.25l4 4"/><path d="M3.5 1.9h9"/>'),
              close:ICO('<path d="M4.25 4.25l7.5 7.5M11.75 4.25l-7.5 7.5"/>'),
              home:ICO('<path d="M2.75 7.25L8 2.75l5.25 4.5"/><path d="M4.25 6.25v6.75h7.5V6.25"/>')};
  const PIN_ON='unpin — it leaves the landing page and the top of the list', PIN_OFF='pin it to the landing page and the top of the list';
  const pinBtn=(path,cls='dv-pin')=>`<button class="${cls}${pinned(path)?' on':''}" type="button" data-dvpin="${esc(path)}"`
    +` title="${pinned(path)?PIN_ON:PIN_OFF}"`
    +` aria-label="pin" aria-pressed="${pinned(path)}">${pinned(path)?ICON.starOn:ICON.star}</button>`;
  function markPin(){
    const on=pinned(S.doc.path);
    S.root.querySelectorAll('.dv-tools [data-dvpin]').forEach(b=>{b.classList.toggle('on',on);b.title=on?PIN_ON:PIN_OFF;
      b.setAttribute('aria-pressed',String(on));b.innerHTML=on?ICON.starOn:ICON.star});
  }

  function href(path,h,s){
    let x='#docs='+encodeURIComponent(path).replace(/%2F/g,'/');
    if(h)x+='&h='+encodeURIComponent(h);else if(s)x+='&s='+encodeURIComponent(s);
    return x;
  }
  function parseHash(h){
    const m=/^#docs=([^&]*)(?:&([hs])=(.*))?$/.exec(h==null?location.hash:h);
    if(!m)return null;
    const dec=x=>{try{return decodeURIComponent(x)}catch(e){return x}};
    return {path:dec(m[1]),h:m[2]==='h'?dec(m[3]):null,s:m[2]==='s'?dec(m[3]):null};
  }
  // full screen scrolls the reader itself, not the window: the spy, the keys and every jump read the one that moves
  const isFull=()=>!!S.root&&document.fullscreenElement===S.root;
  const visible=()=>!!S.root&&(S.root.offsetParent!==null||isFull());
  const sy=()=>isFull()?S.root.scrollTop:scrollY;
  const scrollToY=(y,smooth)=>(isFull()?S.root:window).scrollTo({top:y,behavior:smooth?'smooth':'auto'});

  /* ── focus: either rail folds away, and the whole reader goes full screen; kept per browser ── */
  const rails=()=>{const r=store.get(LS_RAILS,{});return {files:r.files!==false,side:r.side!==false}};
  // which groups of the file list are open: true or false per group key, nothing else; the first group is open
  // unless it was shut
  const groupsOpen=()=>{const o=store.get(LS_GROUPS,{core:true}), out=Object.create(null);
    Object.keys(o).forEach(k=>{if(typeof o[k]==='boolean')out[k]=o[k]});
    if(typeof out.core!=='boolean')out.core=true;return out};
  function applyRails(){
    const r=rails(), dv=q('.dv');
    if(!dv)return;
    dv.classList.toggle('dv-no-files',!r.files&&!!S.o.list);
    dv.classList.toggle('dv-no-side',!r.side);
    S.root.querySelectorAll('[data-dvrail]').forEach(b=>{
      const on=r[b.dataset.dvrail]!==false;
      b.classList.toggle('on',on);b.setAttribute('aria-pressed',String(on));
      b.title=(on?'hide the ':'show the ')+(b.dataset.dvrail==='files'?'file list':'contents')+
              `  ( ${b.dataset.dvrail==='files'?'[':']'} )`;
    });
  }
  function toggleRail(which){
    const r=rails();r[which]=!(r[which]!==false);store.set(LS_RAILS,r);applyRails();spy();
  }
  function onFull(){
    S.root.classList.toggle('dv-fs',isFull());
    S.root.querySelectorAll('[data-dvfull]').forEach(b=>b.setAttribute('aria-pressed',String(isFull())));
    spy();
  }
  function toggleFull(){            // the promise as well as the event: either can be the one that arrives
    if(isFull()){if(document.exitFullscreen)document.exitFullscreen().then(onFull,()=>{})}
    else if(S.root.requestFullscreen)S.root.requestFullscreen().then(onFull,()=>{});
  }
  const viewBtns=()=>(S.o.list?`<button class="dv-vb" type="button" data-dvrail="files" aria-label="file list">${ICON.files}</button>`:'')
    +`<button class="dv-vb" type="button" data-dvrail="side" aria-label="contents">${ICON.side}</button>`
    +`<button class="dv-vb" type="button" data-dvfull title="full screen  ( F )" aria-label="full screen" aria-pressed="${isFull()}">${ICON.full}</button>`;
  // how far down the reading area starts under the dashboard's sticky header, read off the rail's own `top`
  function topInset(){
    const rail=S.root&&S.root.querySelector('.dv-rail');
    const v=rail?parseFloat(getComputedStyle(rail).top):0;
    return Number.isFinite(v)?v:0;
  }

  function mount(root,opts={}){
    S.root=root; S.o=opts;
    root.innerHTML=`<div class="dv${opts.list?'':' no-files'}">
  <aside class="dv-files"><div class="dv-rail">
    <input class="dv-filter" type="search" placeholder="${FILTER_TEXT}" aria-label="${FILTER_LABEL}" autocomplete="off">
    <div class="dv-railtools"><button class="dv-lnd" type="button" data-dvhome title="the landing page">${ICON.home}<span>landing page</span></button><button class="dv-foldall" type="button" data-dvfold></button></div>
    <nav class="dv-groups"></nav><nav class="dv-hits"></nav></div></aside>
  <article class="dv-main"><div class="dv-sheet"><div class="dv-empty">pick a file on the left</div></div></article>
  <aside class="dv-side"><div class="dv-rail">
    <div class="dv-sidefile"><div class="dv-rail-h">Contents<span class="c"></span></div><nav class="dv-toc"></nav>
    <div class="dv-cites"></div></div><div class="dv-sidehome"></div></div></aside>
</div>`;
    const f=q('.dv-filter');
    f.addEventListener('input',()=>{S.filter=f.value;renderList();askSearch(f.value)});
    f.addEventListener('keydown',e=>{
      if(e.key==='Escape'){f.value='';S.filter='';S.words=[];S.hits=null;renderList();renderHits();f.blur()}
      if(e.key==='Enter'){const a=q('.dv-groups .dv-g .dv-f')||q('.dv-groups .dv-f');if(a)a.click()}
    });
    root.addEventListener('click',onClick);
    applyRails();
    document.addEventListener('fullscreenchange',onFull);
    const onScroll=()=>{if(!S.raf)S.raf=requestAnimationFrame(()=>{S.raf=0;spy()})};
    addEventListener('scroll',onScroll,{passive:true});
    root.addEventListener('scroll',onScroll,{passive:true});           // full screen scrolls the reader itself
    addEventListener('resize',()=>{if(!S.raf)S.raf=requestAnimationFrame(()=>{S.raf=0;spy()})},{passive:true});
    addEventListener('hashchange',()=>{const p=parseHash();if(p&&visible())open(p.path,{h:p.h,s:p.s})});
    document.addEventListener('keydown',onKey);
  }
  // the dashboard cannot search inside the files: the box filters names only and says so
  function noSearch(){
    if(!S.o.search)return;
    S.o.search=null;S.hits=null;S.words=[];
    if(!S.root)return;
    const f=q('.dv-filter');if(f){f.setAttribute('placeholder',FILTER_NAMES);f.setAttribute('aria-label',FILTER_LABEL_NAMES)}
    renderHits();
    if(!S.doc&&S.root.querySelector('.dv-home'))q('.dv-sidehome').innerHTML=indexHtml();
  }

  /* ── the file list: shelves of groups, each row the file's name -- and its title, when the name is a number.
        The title of every row is still what the filter reads, and its hover. ── */
  function fileHtml(e){
    const t=numbered(e)?`<span class="t">${esc(e.title)}</span>`:'';
    return `<div class="dv-frow"><a class="dv-f" href="${esc(href(e.path))}" data-path="${esc(e.path)}" title="${esc(e.title)}&#10;${esc(e.path)}">`
      +`${nameTok(e)}${t}</a>${pinBtn(e.path)}</div>`;
  }
  const subHtml=(w,c)=>`<div class="dv-sub"><span class="w">${esc(w)}</span>${c==null?'':`<span class="c">${c}</span>`}</div>`;
  /* what you pinned and what you read last sit above the shelves, so getting back is one click */
  function startHtml(){
    const by=S.byPath, pin=pins().map(p=>own(by,p)).filter(Boolean);
    const rec=strings(LS_RECENT).map(p=>own(by,p)).filter(e=>e&&!pinned(e.path)).slice(0,5);
    if(!pin.length&&!rec.length)return '';
    return `<div class="dv-shelf">Start</div><div class="dv-start">`
      +(pin.length?subHtml('pinned',pin.length)+pin.map(fileHtml).join(''):'')
      +(rec.length?subHtml('last read')+rec.map(fileHtml).join(''):'')+`</div>`;
  }
  function groupHtml(g,f,open){
    const ents=f?g.entries.filter(e=>[e.title,e.stem,e.label||'',e.num||'',e.path,e.status||'',e.priority||'',e.sub||'']
      .join(' ').toLowerCase().includes(f)):g.entries;
    const unl=(g.unlinked||[]).filter(u=>!f||u.name.toLowerCase().includes(f)), count=g.entries.length+(g.unlinked||[]).length;
    if(f&&!ents.length&&!unl.length)return '';
    const per={};ents.forEach(e=>{per[e.sub]=(per[e.sub]||0)+1});
    const many=Object.keys(per).length>1||(ents[0]&&ents[0].sub&&ents[0].sub!=='about');
    let body='',last;
    for(const e of ents){
      if(many&&e.sub!==last){last=e.sub;if(last!=null)body+=subHtml(last,per[last])}
      body+=fileHtml(e);
    }
    // a file whose name cannot be linked, as plain text, and what the folder's answer says of it
    body+=unl.map(u=>`<div class="dv-frow dv-unl" title="${esc(u.note)}"><span class="dv-nm k-doc">${esc(u.name)}</span><span class="t">${esc(u.note)}</span></div>`).join('')
      +(g.notes||[]).map(n=>`<div class="dv-none dv-gnote">${esc(n)}</div>`).join('');
    const isOpen=f||own(open,g.key)===true||(S.doc&&ents.some(e=>e.path===S.doc.path));
    return `<details class="dv-g" data-key="${esc(g.key)}"${isOpen?' open':''}><summary>`
      +`<span class="gl">${esc(g.label)}</span><span class="c">${f?ents.length+unl.length+' / ':''}${count}</span></summary>`
      +`<div class="dv-gb">${body}</div></details>`;
  }
  function renderList(){
    const nav=q('.dv-groups');
    if(!S.list){nav.innerHTML='<div class="dv-none">loading…</div>';return}
    const f=S.filter.trim().toLowerCase(), open=groupsOpen();
    const byKey=Object.fromEntries(S.list.groups.map(g=>[g.key,g]));
    const shelves=(S.list.shelves&&S.list.shelves.length)?S.list.shelves:[{key:'all',label:'Files',groups:S.list.groups.map(g=>g.key)}];
    const placed=new Set(shelves.flatMap(s=>s.groups));
    const loose=S.list.groups.filter(g=>!placed.has(g.key)).map(g=>g.key);
    let html=f?'':startHtml();
    for(const sh of loose.length?shelves.concat([{key:'more',label:'More',groups:loose}]):shelves){
      const parts=sh.groups.map(k=>byKey[k]).filter(Boolean).map(g=>groupHtml(g,f,open)).filter(Boolean);
      if(parts.length)html+=`<div class="dv-shelf">${esc(sh.label)}</div>`+parts.join('');
    }
    nav.innerHTML=html||'<div class="dv-none">no file name matches</div>';
    nav.querySelectorAll('details').forEach(d=>d.addEventListener('toggle',()=>{
      if(S.filter)return;
      const o=groupsOpen();o[d.dataset.key]=d.open;store.set(LS_GROUPS,o);
      renderFoldAll();
    }));
    markActive(false);
    renderFoldAll();
  }
  /* one control for every group */
  function renderFoldAll(){
    const b=q('.dv-foldall');
    if(!b)return;
    const open=[...S.root.querySelectorAll('.dv-groups details')].filter(d=>d.open).length;
    b.textContent=S.list?(open?'collapse all':'expand all'):'';
    b.dataset.open=String(open);
  }
  function foldAll(){
    const shut=(q('.dv-foldall').dataset.open||'0')!=='0';
    const keep=groupsOpen();
    S.root.querySelectorAll('.dv-groups details').forEach(d=>{d.open=!shut;keep[d.dataset.key]=!shut});
    store.set(LS_GROUPS,keep);
    renderFoldAll();
  }

  /* ── the words inside the files: the file list can only see names ── */
  function askSearch(input){
    clearTimeout(S.timer);
    const text=(input||'').trim();
    if(!S.o.search||text.length<3){S.hits=null;S.words=[];renderHits();return}
    const seq=++S.qseq;
    S.timer=setTimeout(async()=>{
      q('.dv-hits').innerHTML='<div class="dv-busy">searching…</div>';
      let r;
      try{r=await S.o.search(text)}catch(e){r=null}
      if(seq!==S.qseq)return;                                  // a later keystroke won
      if(!S.o.search||r===null){S.hits=null;S.words=[];renderHits();return}     // not searched: names only
      S.hits=r||{hits:[]};S.words=(r&&r.words)||[];
      renderHits();
      if(S.doc)markHits();
    },250);
  }
  function rx(){
    if(!S.words.length)return null;
    return new RegExp('('+S.words.map(w=>w.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')).join('|')+')','gi');
  }
  function renderHits(){
    const el=q('.dv-hits');
    if(!S.hits){el.innerHTML='';return}
    const r=S.hits;
    if(r.failed){el.innerHTML=`<div class="dv-shelf">In the text</div><div class="dv-none">${esc(r.failed)}</div>`;return}
    if(!r.hits||!r.hits.length){el.innerHTML=`<div class="dv-shelf">In the text<span class="c">0</span></div>`+(r.more===true?moreHits(r):'<div class="dv-none">no file has all those words</div>');return}
    // one line per file, opening where its first match sits
    el.innerHTML=`<div class="dv-shelf">In the text<span class="c">${Number(r.files)||0}</span></div>`
      +r.hits.map(h=>{const first=(h.snips||[])[0]||{}, e=own(S.byPath,h.path)||{path:h.path,kind:h.kind,title:h.title,stem:h.path.split('/').pop().replace(/\.(md|json)$/,'')};
        return `<a class="dv-hit dv-f${S.doc&&S.doc.path===h.path?' on':''}" href="${esc(href(h.path,first.h))}" data-path="${esc(h.path)}" title="${esc(e.title||h.title)}&#10;${esc(h.path)} · ${Number(h.n)} line${h.n>1?'s':''}">`
          +`${nameTok(e)}${numbered(e)?`<span class="t">${esc(e.title||h.title)}</span>`:''}<span class="n">${Number(h.n)}</span></a>`}).join('')
      +moreHits(r);
  }
  const moreHits=r=>r.more===true?`<div class="dv-none dv-gnote dv-hits-more">${MORE_HITS}</div>`:'';
  function markHits(){
    const x=rx(), root=q('.dv-prose');
    if(!x||!root)return;
    const walk=document.createTreeWalker(root,NodeFilter.SHOW_TEXT), todo=[];
    while(walk.nextNode()){
      const t=walk.currentNode;
      if(!t.nodeValue.trim()||(t.parentElement&&t.parentElement.closest('mark')))continue;
      x.lastIndex=0;
      if(x.test(t.nodeValue)&&todo.push(t)>300)break;
    }
    todo.forEach(t=>{
      const span=document.createElement('span');
      span.innerHTML=t.nodeValue.split(x).map((p,i)=>i%2?`<mark class="dv-found">${esc(p)}</mark>`:esc(p)).join('');
      if(t.parentNode)t.parentNode.replaceChild(span,t);
    });
  }

  function markActive(scroll){
    if(!S.root)return;
    S.root.querySelectorAll('.dv-f.on').forEach(a=>a.classList.remove('on'));
    if(!S.doc)return;
    const all=[...S.root.querySelectorAll(`.dv-f[data-path="${CSS.escape(S.doc.path)}"]`)];
    if(!all.length)return;
    all.forEach(a=>a.classList.add('on'));
    const a=all.find(x=>x.closest('.dv-g'))||all[0];
    const g=a.closest('details');if(g&&!g.open)g.open=true;
    if(scroll){const rail=a.closest('.dv-rail'),r=a.getBoundingClientRect(),b=rail.getBoundingClientRect();
      if(r.top<b.top||r.bottom>b.bottom)rail.scrollTop+=r.top-b.top-b.height/3}
  }

  /* ── the landing page, a front page: a masthead and the day; then where you left off, opening at the section you
        were in; what you pinned; and the week's changes, a short column per folder. The index of what is here and
        the keys sit in the right rail. Every number is read off the file list the rail already has. ── */
  function homeLine(e,o={}){
    const p=o.pos?own(positions(),e.path):null;
    const at=p&&p.h?`<span class="at">§ ${esc(clip(p.t||'',60))}</span>`:'';
    const when=o.when?`<span class="w">${esc(ago(o.when))}</span>`:'';
    return `<div class="dv-hrow"><a class="dv-hf" href="${esc(href(e.path,p&&p.h))}" data-path="${esc(e.path)}" title="${esc(e.path)}">`
      +`${nameTok(e)}${when}<span class="t">${esc(clip(e.title,140))}</span>${at}</a>`
      +(o.pin?pinBtn(e.path):'')+`</div>`;
  }
  function homeHtml(){
    const L=S.list;
    if(!L)return '<div class="dv-empty">loading…</div>';
    const all=L.groups.flatMap(g=>g.entries), by=S.byPath, now=Date.now()/1e3, pos=positions();
    const dated=all.some(e=>e.mtime);
    const week=all.filter(e=>now-e.mtime<7*86400);
    const recent=strings(LS_RECENT).map(p=>own(by,p)).filter(Boolean).slice(0,6);
    const pin=pins().map(p=>own(by,p)).filter(Boolean);
    const day=new Intl.DateTimeFormat('en-GB',{timeZone:BOARD_TZ,weekday:'long',day:'numeric',month:'long',year:'numeric'}).format(new Date());
    const sec=(h,c,body,cls='')=>`<section class="dv-hs ${cls}"><h2 class="dv-kick">${h}${c==null?'':`<span class="c">${c}</span>`}</h2>${body}</section>`;
    // the lead: the file read last, opening where you were; the rest of the reading list under it
    const where=p=>`<span class="dv-lead-s">${p.h?'at § '+esc(clip(p.t||'',90)):'from the top'}<span class="go">continue →</span></span>`;
    let lead;
    if(recent.length){
      const e=recent[0], p=own(pos,e.path)||{};
      lead=sec('Continue reading',null,
        `<a class="dv-lead" href="${esc(href(e.path,p.h))}" data-path="${esc(e.path)}" title="${esc(e.path)}">`
        +`<span class="dv-lead-k">${nameTok(e)}<span class="w">${p.ts?'read '+esc(ago(p.ts)):''}</span></span>`
        +`<span class="dv-lead-t">${esc(clip(e.title,160))}</span>${where(p)}</a>`
        +(recent.length>1?`<div class="dv-more">${recent.slice(1).map(x=>homeLine(x,{pos:true})).join('')}</div>`:''),'dv-hs-lead');
    }else{
      const core=(L.groups.find(g=>g.key==='core')||{entries:[]}).entries.slice(0,5);
      lead=sec('Start here',null,core.map(x=>homeLine(x)).join(''),'dv-hs-lead');
    }
    // the week, one short column per folder, in the rail's order
    const cols=L.groups.map(g=>({g,ents:g.entries.filter(e=>now-e.mtime<7*86400).sort((a,b)=>b.mtime-a.mtime)}))
      .filter(x=>x.ents.length).slice(0,6);
    const weekHtml=cols.length?`<div class="dv-week">${cols.map(({g,ents})=>
      `<div class="dv-wk"><div class="dv-wk-h"><a href="#docs=" data-group="${esc(g.key)}" title="open ${esc(g.label)} in the list">${esc(g.label)}</a><span class="c">${ents.length}</span></div>`
      +ents.slice(0,3).map(e=>homeLine(e,{when:e.mtime})).join('')
      +(ents.length>3?`<a class="dv-wk-more" href="#docs=" data-group="${esc(g.key)}">+ ${ents.length-3} more</a>`:'')+`</div>`).join('')}</div>`
      :'<div class="dv-none">nothing changed in the last seven days</div>';
    return `<header class="dv-mast"><div class="dv-mast-row"><span class="dv-date">${esc(day)}</span>`
      +`<span class="dv-mast-c">${all.length.toLocaleString()} files${dated?` · ${week.length} changed this week`:''}</span>`
      +`<span class="dv-view">${viewBtns()}</span></div>`
      +`<h1 class="dv-mast-t">${esc((S.o.title&&S.o.title())||'The files')}</h1></header>`
      +`<div class="dv-home">${lead}`
      +sec('Pinned',pin.length||null,pin.length?`<div class="dv-pins">${pin.map(e=>homeLine(e,{pin:true,pos:true})).join('')}</div>`
        :`<div class="dv-none">nothing pinned yet — open a file and press its star</div>`)
      +(dated?sec('This week',week.length,weekHtml):'')
      +`<div class="dv-narrow">${indexHtml()}</div>`+`</div>`;
  }
  /* the right rail on the landing page: what is here, shelf by shelf, and the keys */
  function indexHtml(){
    const L=S.list;if(!L)return '';
    const byKey=Object.fromEntries(L.groups.map(g=>[g.key,g])), total=L.groups.reduce((n,g)=>n+g.entries.length,0);
    const ideas=L.ideas||[], per={};
    ideas.forEach(e=>{per[e.status||'no status']=(per[e.status||'no status']||0)+1});
    const statuses=(L.status_order||[]).filter(x=>per[x]);
    const shelves=(L.shelves&&L.shelves.length)?L.shelves:[{label:'Files',groups:L.groups.map(g=>g.key)}];
    const keys=S.o.search?HOME_KEYS:[HOME_KEY_NAMES].concat(HOME_KEYS.slice(1));
    return `<div class="dv-rail-h">In the files<span class="c">${total.toLocaleString()}</span></div><div class="dv-index">`
      +shelves.map(s=>{const gs=s.groups.map(k=>byKey[k]).filter(Boolean);
        return gs.length?`<div class="dv-ix-s">${esc(s.label)}</div>`+gs.map(g=>
          `<a class="dv-ix" href="#docs=" data-group="${esc(g.key)}" title="open ${esc(g.label)} in the list"><span>${esc(g.label)}</span><b>${g.entries.length}</b></a>`).join(''):''}).join('')
      +`</div>`
      +(statuses.length?`<div class="dv-rail-h">Ideas by status</div><div class="dv-substats">${statuses.map(x=>`<span><b>${per[x]}</b> ${esc(x)}</span>`).join('')}</div>`:'')
      +`<div class="dv-rail-h">Getting around</div><dl class="dv-keys">`+keys.map(([k,w])=>`<dt>${esc(k)}</dt><dd>${esc(w)}</dd>`).join('')+`</dl>`;
  }
  function home(){
    S.doc=null;S.cur=null;S.pin=null;S.spyIds=[];
    q('.dv').classList.add('dv-at-home');
    S.root.classList.remove('dv-stuck');
    q('.dv-sheet').innerHTML=homeHtml();
    q('.dv-sidehome').innerHTML=indexHtml();
    applyRails();
    S.root.querySelectorAll('.dv-toc').forEach(n=>n.innerHTML='');
    q('.dv-side .c').textContent='';q('.dv-cites').innerHTML='';
    markActive(false);
    const p=parseHash();
    if(p&&p.path)try{history.replaceState(null,'','#docs=')}catch(e){}
    // closing a file lands at the head of the view, never where the file was scrolled to
    if(visible()){const top=isFull()?0:Math.max(0,S.root.getBoundingClientRect().top+scrollY-12-topInset());
      if(sy()>top)scrollToY(top)}
  }

  /* ── one file: a sticky bar (its name, its path, every control on one line), then the chips, the title and the
        dates ── */
  function pathHtml(p){
    p=unbidi(p);
    const i=p.lastIndexOf('/');
    return i<0?`<b>${esc(p)}</b>`:`${esc(p.slice(0,i+1))}<b>${esc(p.slice(i+1))}</b>`;
  }
  function headHtml(d){
    const ent=d.ent||ENT_KIND[d.kind]||'doc', full=d.path;
    const e={label:d.label||labelOf(d),ent,path:d.path,kind:d.kind,stem:String(d.path).split('/').pop()};
    const tools=(S.o.list?pinBtn(d.path,'dv-vb dv-pinb'):'')
      +`<button class="dv-vb dv-topb" type="button" data-dvtop title="back to the top of the file" aria-label="back to top">${ICON.top}</button>`
      +`<i class="dv-sep" aria-hidden="true"></i>${viewBtns()}`
      +(S.o.list?`<i class="dv-sep" aria-hidden="true"></i><button class="dv-vb" type="button" data-dvhome title="close the file and go back to the landing page" aria-label="close">${ICON.close}</button>`:'');
    const bar=`<div class="dv-bar"><div class="dv-bl">${nameTok(e)}`
      +`<span class="dv-crumb"><span class="dv-path">${pathHtml(full)}</span>`
      +`<button class="dv-cp" type="button" data-dvcopy="${esc(full)}" title="copy the path" aria-label="copy the path">${ICON.copy}</button></span>`
      +`<span class="dv-cur"><span class="dv-cur-t">${esc(d.title)}</span><span class="dv-cur-s"></span></span></div>`
      +`<div class="dv-tools">${tools}</div></div>`;
    const chips=[`<span class="dv-chip kind k-${esc(ent)}">${esc(d.kind_word||d.kind)}${d.num&&!numbered(e)?' '+esc(d.num):''}</span>`];
    if(d.status)chips.push(`<span class="dv-chip st s-${esc(d.status)}">${esc(d.status)}</span>`);
    const bare=new Set(['type','priority','hold']);
    (d.chips||[]).forEach(c=>chips.push(`<span class="dv-chip ${esc(c.cls||'')}" title="${esc(c.key)}${c.note?' — '+esc(c.note):''}">`
      +(bare.has(c.key)?'':`<i>${esc(c.key)}</i>`)+`${esc(c.text)}</span>`));
    const dates=(d.dates||[]).map(x=>`<span><i>${esc(x.key)}</i> ${esc(x.value)}</span>`);
    if(d.edited)dates.push(`<span><i>edited</i> ${esc(d.edited)}</span>`);
    if(Number.isInteger(d.lines))dates.push(`<span>${Number(d.lines).toLocaleString()} line${d.lines===1?'':'s'}</span>`);
    return bar+`<header class="dv-head"><div class="dv-chips">${chips.join('')}</div>`
      +`<h1 class="dv-title${d.title.length>80?' long':''}">${esc(d.title)}</h1>`
      +`<div class="dv-dates">${dates.join('')}</div></header>`;
  }
  function tocHtml(d){
    if(!d.toc.length)return '<div class="dv-none">no headings</div>';
    return d.toc.map(t=>`<a class="dv-t d${Number(t.depth)||0}${t.kind==='date'?' date':''}" href="${esc(href(d.path,t.id))}" data-id="${esc(t.id)}" title="${esc((t.date?t.date+' — ':'')+t.text)}">`
      +`${t.kind==='date'?`<span class="dd">${esc(t.date.slice(5))}</span>`:''}${esc(t.text)}</a>`).join('');
  }
  function citesHtml(d){
    if(!S.o.citedBy||!S.list)return '';
    const me=own(S.byPath,d.path);
    if(!me||!me.ref)return '';
    const ids=S.o.citedBy(me.ref)||[];
    if(!ids.length)return '';
    const byRef=Object.fromEntries(S.list.groups.flatMap(g=>g.entries).filter(e=>e.ref).map(e=>[e.ref,e]));
    const one=id=>{const e=byRef[id];
      if(e)return `<a class="dv-cite" href="${esc(href(e.path))}" data-path="${esc(e.path)}" title="${esc(e.title)}">${nameTok(e)}</a>`;
      return (S.o.refHtml&&S.o.refHtml(id))||`<span class="tok">${esc(id)}</span>`};
    return `<div class="dv-rail-h">Cited by<span class="c">${ids.length}</span></div><div class="row">${ids.map(one).join('')}</div>`;
  }
  function show(d,at){
    S.doc=d; S.cur=null; S.pin=null;
    q('.dv').classList.remove('dv-at-home');
    q('.dv-sheet').innerHTML=headHtml(d)+(d.error?`<div class="dv-err">${esc(d.error)}</div>`:'')
      +`<details class="dv-fold"><summary>Contents · ${d.toc.length}</summary><nav class="dv-toc"></nav></details>`
      +`<div class="dv-prose"></div>`
      +`<div class="dv-end"><a href="#" data-dvtop>↑ back to top</a>${S.o.list?'<a href="#docs=" data-dvhome>← landing page</a>':''}</div>`;
    App.reader(q('.dv-prose'),d.src.html,{path:d.path});
    S.root.querySelectorAll('.dv-prose a.d-self').forEach(a=>a.setAttribute('title',HL_TITLE));
    const toc=tocHtml(d);
    S.root.querySelectorAll('.dv-toc').forEach(n=>n.innerHTML=toc);
    q('.dv-side .c').textContent=d.toc.length?String(d.toc.length):'';
    q('.dv-cites').innerHTML=citesHtml(d);
    S.spyIds=d.toc.map(t=>t.id);
    markActive(true);
    if(S.words.length)markHits();
    if(S.hits)renderHits();
    applyRails();
    if(S.o.onRender)try{S.o.onRender(S.root,d)}catch(e){}
    if(at)jump(at);
    spy();
  }
  function showError(path,msg){
    S.doc=null;
    q('.dv').classList.remove('dv-at-home');
    q('.dv-sheet').innerHTML=`<div class="dv-empty">${esc(msg||'could not open')} — <code>${esc(path)}</code></div>`;
    S.root.querySelectorAll('.dv-toc').forEach(n=>n.innerHTML='');
    q('.dv-cites').innerHTML='';q('.dv-side .c').textContent='';
    markActive(false);
  }
  async function open(path,at={}){
    if(!path){home();return}
    if(S.doc&&S.doc.path===path){jump(at);return}
    if(S.loading===path){S.pendingAt=at;return}
    if(!S.o.doc)return;
    S.loading=path;S.pendingAt=at;
    let d;
    try{d=await S.o.doc(path)}catch(e){d={error:'could not load'}}
    if(S.loading!==path)return;                          // a later click won
    S.loading=null;
    if(!d||!d.src){showError(path,d&&d.error);return}
    show(d,S.pendingAt||{});
    remember(path);
    notePos(path,{});
    if(S.list){renderList();markActive(true)}            // the rail's "last read" moves
    const p=parseHash();
    if(!p||p.path!==path)try{history.replaceState(null,'',href(path,at.h,at.s))}catch(e){}
  }
  function findSection(s){
    const norm=x=>String(x).toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
    const want=norm(s), toc=S.doc.toc;
    if(!want)return null;
    const hit=toc.find(t=>norm(t.text)===want)||toc.find(t=>t.kind==='date'&&t.date===String(s).trim())
      ||toc.find(t=>norm((t.date||'')+' '+t.text).startsWith(want))||toc.find(t=>norm(t.text).startsWith(want))
      ||toc.find(t=>norm(t.text).includes(want));
    return hit?hit.id:null;
  }
  function jump(at){
    const id=(at&&at.h&&S.spyIds.includes(at.h)?at.h:null)||(at&&at.s&&S.doc?findSection(at.s):null);
    const el=id&&S.root.querySelector('#'+CSS.escape(id));
    if(!el){
      S.pin=null;
      const top=isFull()?0:S.root.getBoundingClientRect().top+scrollY-12-topInset();
      if(sy()>top)scrollToY(top);
      return;
    }
    el.scrollIntoView({block:'start'});
    el.classList.remove('dv-flash');void el.offsetWidth;el.classList.add('dv-flash');
    // The last sections of a file cannot scroll to the top, so the page stops short and the
    // contents would light the section above. The entry you clicked stays lit until you scroll.
    S.pin={id,y:sy()};S.cur=null;spy();
    // the fonts arriving after the jump re-wrap the lines above it: land again unless the reader has scrolled since
    if(document.fonts&&document.fonts.status!=='loaded'){
      const y=sy();
      document.fonts.ready.then(()=>{if(Math.abs(sy()-y)<2){el.scrollIntoView({block:'start'});if(S.pin&&S.pin.id===id)S.pin.y=sy()}});
    }
  }
  function toTop(){
    S.pin=null;
    const top=isFull()?0:Math.max(0,S.root.getBoundingClientRect().top+scrollY-12-topInset());
    scrollToY(top,true);
    if(S.doc&&parseHash())try{history.replaceState(null,'',href(S.doc.path))}catch(x){}
  }

  /* ── the contents follow the reading, and the bar takes the title once it has scrolled away ── */
  function spy(){
    if(!visible())return;
    S.root.style.setProperty('--dv-top',topInset()+'px');   // scroll-margin for every jump target
    if(!S.doc){S.root.classList.remove('dv-stuck');return}
    const bar=q('.dv-bar'), title=q('.dv-head .dv-title');
    S.root.classList.toggle('dv-stuck',!!(bar&&title&&title.getBoundingClientRect().bottom<bar.getBoundingClientRect().bottom));
    let cur=null;
    if(S.pin&&Math.abs(sy()-S.pin.y)<4)cur=S.pin.id;
    else{
      S.pin=null;
      // at the foot of the page nothing more can reach the top: the last heading in view is current
      const vh=innerHeight, line=topInset()+96;
      const foot=sy()+vh>=(isFull()?S.root.scrollHeight:document.documentElement.scrollHeight)-4;
      for(const id of S.spyIds){
        const el=document.getElementById(id);
        if(!el)continue;
        const top=el.getBoundingClientRect().top;
        if(top<=line||(foot&&top<vh-48))cur=id;else break;
      }
    }
    if(cur===S.cur)return;
    S.cur=cur;
    S.root.querySelectorAll('.dv-t.on').forEach(a=>a.classList.remove('on'));
    const t=cur&&S.doc.toc.find(x=>x.id===cur), cs=q('.dv-cur-s');
    if(cs)cs.textContent=t?'§ '+(t.date?t.date.slice(5)+' ':'')+t.text:'';
    if(!cur)return;
    notePos(S.doc.path,{h:cur,t:(t&&t.text)||''});
    S.root.querySelectorAll(`.dv-t[data-id="${CSS.escape(cur)}"]`).forEach(a=>{
      a.classList.add('on');
      const rail=a.closest('.dv-rail')||a.closest('.dv-toc');if(!rail)return;
      const r=a.getBoundingClientRect(),b=rail.getBoundingClientRect();
      if(b.height&&(r.top<b.top+24||r.bottom>b.bottom-24))rail.scrollTop+=r.top-b.top-b.height/3;
    });
  }

  function onClick(e){
    if(e.target.closest('[data-dvtop]')){e.preventDefault();toTop();return}
    if(e.target.closest('[data-dvfold]')){e.preventDefault();foldAll();return}
    if(e.target.closest('[data-dvhome]')){e.preventDefault();home();return}
    const rb=e.target.closest('[data-dvrail]');
    if(rb){e.preventDefault();toggleRail(rb.dataset.dvrail);return}
    if(e.target.closest('[data-dvfull]')){e.preventDefault();toggleFull();return}
    const cp=e.target.closest('[data-dvcopy]');
    if(cp){e.preventDefault();
      try{navigator.clipboard.writeText(cp.dataset.dvcopy)}catch(x){}
      cp.classList.add('done');setTimeout(()=>cp.classList.remove('done'),1200);return}
    const pb=e.target.closest('[data-dvpin]');
    if(pb){e.preventDefault();e.stopPropagation();togglePin(pb.dataset.dvpin);return}
    const g=e.target.closest('[data-group]');
    if(g){e.preventDefault();
      if(!rails().files)toggleRail('files');
      const d=S.root.querySelector(`.dv-groups details[data-key="${CSS.escape(g.dataset.group)}"]`);
      if(d){d.open=true;const rail=d.closest('.dv-rail');
        if(rail)rail.scrollTop+=d.getBoundingClientRect().top-rail.getBoundingClientRect().top-8}
      return}
    // a heading's own link copies the address of its section, and the address moves there
    const hl=e.target.closest('.dv-prose a.d-self');
    if(hl&&S.doc&&!(e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)){
      const hd=hl.closest('h1,h2,h3,h4,h5,h6'), id=hd&&hd.getAttribute('id');
      if(!id||!/^[a-z0-9][a-z0-9-]{0,199}$/.test(id))return;
      e.preventDefault();
      const h=href(S.doc.path,id);
      try{navigator.clipboard.writeText(location.href.split('#')[0]+h)}catch(x){}
      try{history.replaceState(null,'',h)}catch(x){}
      jump({h:id});return}
    const a=e.target.closest('a[href^="#docs="]');
    if(!a||e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;       // ⌘-click: the browser's new tab
    const h=a.getAttribute('href');
    // the address already names this place (you jumped here, then scrolled away): no hashchange fires, so go by hand
    if(h===location.hash){e.preventDefault();const p=parseHash(h);if(p)open(p.path,{h:p.h,s:p.s})}
  }
  function onKey(e){
    if(e.metaKey||e.ctrlKey||e.altKey||!visible())return;
    const t=e.target;
    if(t&&(t.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName||'')))return;
    // `[` and `]` fold the rail on that side, `F` goes full screen; `/` belongs to the look-up bar
    if(e.key==='['){e.preventDefault();toggleRail('files');return}
    if(e.key===']'){e.preventDefault();toggleRail('side');return}
    if(e.key==='f'||e.key==='F'){e.preventDefault();toggleFull();return}
  }

  /* ── the host's hooks ── */
  function setList(L){
    S.list=L||{groups:[]};
    S.byPath=Object.create(null);S.list.groups.forEach(g=>g.entries.forEach(e=>{S.byPath[e.path]=e}));
  }
  async function activate(){
    if(S.o.list&&!S.list){
      renderList();
      try{setList(await S.o.list())}catch(e){setList({groups:[]})}
      renderList();
      if(S.doc)q('.dv-cites').innerHTML=citesHtml(S.doc);
    }
    applyRails();
    const p=parseHash();
    if(p&&p.path)return open(p.path,{h:p.h,s:p.s});
    home();          // no file in the address means the landing page, even if one was open when you left the tab
  }
  async function refresh(){
    if(!S.o.list||!S.list)return;
    let changed=false;
    try{const L=await S.o.list();if(L!==S.list){setList(L);renderList();changed=true}}catch(e){}
    if(!S.doc){if(changed&&S.root.querySelector('.dv-home')){q('.dv-sheet').innerHTML=homeHtml();q('.dv-sidehome').innerHTML=indexHtml()}return}
    if(!S.o.doc)return;
    let d;
    try{d=await S.o.doc(S.doc.path)}catch(e){return}
    if(!d||!d.src||d.sig===S.doc.sig)return;
    const y=sy();show(d,null);scrollToY(y);
  }
  return {mount,activate,open,refresh,href,parseHash,noteRead,noSearch};
})();
