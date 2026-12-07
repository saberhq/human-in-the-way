/* One set of rows, read as a list (one line a row, the column heads sort, a click opens the row in place) or as a
   board (a column per value of the grouping field, a card per row, a click opens the row in a drawer). The view,
   the grouping, the filters, the search and the sort are kept per tab on this device. Nothing here writes. */
const DbView=(()=>{
  const h=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const NONE='—';                                   // the group a row with no value falls in
  const asList=v=>v==null||v===''?[]:Array.isArray(v)?v:[v];
  function cmp(a,b){for(let i=0;i<Math.max(a.length,b.length);i++){
    const x=a[i]??'',y=b[i]??'';if(x<y)return -1;if(x>y)return 1}return 0}

  /* one drawer for every view: a card on either board opens in it; Esc or a click away shuts it */
  let peekEl=null, peekOwner=null, peekDrawn=0;
  // how many rows the drawer has opened on, as each click began: the click that opened one is never a click away from it
  const drawnAtClick=new WeakMap();
  document.addEventListener('click',e=>{drawnAtClick.set(e,peekDrawn)},true);
  document.addEventListener('keydown',e=>{if(e.key==='Escape')closePeek()});
  document.addEventListener('click',e=>{
    if(!peekEl||peekEl.hidden)return;
    if(e.target.closest('[data-pkclose]')){closePeek();return}
    if(drawnAtClick.get(e)!==peekDrawn)return;
    // a click on another card moves the drawer to it; anything else outside shuts it, but not the header
    if(!e.target.closest('.peek,.dbcard,.tip,[data-peek],header.top'))closePeek()});
  function peekBox(){
    if(peekEl)return peekEl;
    peekEl=document.createElement('aside');peekEl.className='peek';peekEl.hidden=true;
    peekEl.setAttribute('aria-label','the row you opened');
    peekEl.innerHTML='<div class="pkh"><span class="pkt"></span><span class="spacer"></span><button class="btn" data-pkclose>close · esc</button></div><div class="pkb"></div>';
    document.body.appendChild(peekEl);
    return peekEl;
  }
  // `keep`: the same row redrawn, so the drawer stays where it was scrolled to
  function showPeek(title,body,owner,keep){
    const el=peekBox(), pkb=el.querySelector('.pkb'), top=pkb.scrollTop;peekOwner=owner||null;if(!keep)peekDrawn++;
    el.querySelector('.pkt').innerHTML=title;pkb.innerHTML=body;
    el.hidden=false;pkb.scrollTop=keep?top:0;
    // `has-peek` keeps the drawer's width free at the board's end
    document.body.classList.add('has-peek');
  }
  function closePeek(){if(!peekEl||peekEl.hidden)return;peekEl.hidden=true;document.body.classList.remove('has-peek');
    const o=peekOwner;peekOwner=null;if(o&&o.onClose)o.onClose()}

  function create(cfg){
    const D=cfg.defaults||{};
    const st={}, open=new Set();
    let S=null, root=null, peekId=null;
    function reset(){
      st.view=D.view||'list';st.group=D.group||cfg.groups[0];st.lgroup=D.lgroup||'';
      st.sort=D.sort||cfg.columns.find(c=>c.sort).key;st.dir=D.dir||'desc';st.q='';
      st.filters={};for(const f of cfg.filters)st.filters[f]=new Set((D.filters||{})[f]||[]);
      st.shut=new Set(D.shut||[]);st.fshut=false;
    }
    reset();
    try{const o=JSON.parse(localStorage.getItem(KIT_KEY+'board.db.'+cfg.key)||'null');
      if(o&&typeof o==='object'){if(o.view==='list'||o.view==='board')st.view=o.view;
        if(cfg.groups.includes(o.group))st.group=o.group;
        if(o.lgroup===''||cfg.groups.includes(o.lgroup))st.lgroup=o.lgroup;
        if(cfg.columns.some(c=>c.key===o.sort&&c.sort))st.sort=o.sort;
        if(o.dir==='asc'||o.dir==='desc')st.dir=o.dir;
        st.q=typeof o.q==='string'?o.q:'';
        // a filter set saved under an older `version` is dropped
        if((o.v||1)>=(cfg.version||1))for(const f of cfg.filters)if(o.filters&&Object.prototype.hasOwnProperty.call(o.filters,f)&&Array.isArray(o.filters[f]))
          st.filters[f]=new Set(o.filters[f].filter(x=>typeof x==='string'));
        if(Array.isArray(o.shut))st.shut=new Set(o.shut.filter(x=>typeof x==='string'));
        st.fshut=!!o.fshut}}catch(e){}
    function save(){try{localStorage.setItem(KIT_KEY+'board.db.'+cfg.key,JSON.stringify({v:cfg.version||1,view:st.view,group:st.group,lgroup:st.lgroup,
      sort:st.sort,dir:st.dir,q:st.q,filters:Object.fromEntries(cfg.filters.map(f=>[f,[...st.filters[f]]])),
      shut:[...st.shut],fshut:st.fshut}))}catch(e){}}

    const F=f=>cfg.fields[f];
    const vals=(f,r)=>{const v=asList(F(f).of(r,S)).map(String);return v.length?v:[NONE]};
    const word=(f,v)=>v===NONE?(F(f).none||'none'):(F(f).word?F(f).word(v,S):v);
    const why=(f,v)=>{const w=F(f).why;return (typeof w==='function'?w(v,S):(w||{})[v])||''};
    // the values a field takes: the field's own order first, then whatever else the rows carry
    const lst=v=>typeof v==='function'?v(S):(v||[]);
    function order(f,rows){
      const seen=new Set();rows.forEach(r=>vals(f,r).forEach(v=>seen.add(v)));
      const always=lst(F(f).always);
      const fixed=lst(F(f).order).filter(v=>seen.has(v)||always.includes(v));
      const rest=[...seen].filter(v=>!fixed.includes(v)&&v!==NONE).sort();
      return fixed.concat(rest,seen.has(NONE)&&!fixed.includes(NONE)?[NONE]:[]);
    }
    function matches(r){
      for(const f of cfg.filters){const set=st.filters[f];
        if(set.size&&!vals(f,r).some(v=>set.has(v)))return false}
      const q=st.q.trim().toLowerCase();
      if(q){const exact=cfg.exact&&cfg.exact(q,r,S);
        if(exact===false)return false;
        if(exact!==true&&!cfg.text(r,S).toLowerCase().includes(q))return false}
      return true;
    }
    function sorted(rows){
      const col=cfg.columns.find(c=>c.key===st.sort)||cfg.columns.find(c=>c.sort), d=st.dir==='desc'?-1:1;
      return rows.map(r=>[col.sort(r,S),r]).sort((a,b)=>cmp(a[0],b[0])*d).map(x=>x[1]);
    }
    const byId=id=>cfg.rows(S).find(r=>String(cfg.id(r))===String(id));

    /* the frame: drawn once, so the search field keeps its caret while the rows change */
    function frame(){
      root.innerHTML=`<div class="ph ph-db"><span class="label">${h(cfg.label)}</span>`
        +`<span class="dbviews" role="tablist">${[['list','list','one line per row · click a column to sort · click a row to open it'],
           ['board','board','one column per group · click a card to open it in a drawer']].map(([v,l,t])=>
           `<button class="lnk tg" data-dbview="${v}" title="${h(t)}">${l}</button>`).join('')}</span>`
        +`<button class="lnk tg dbft" data-dbfilt aria-expanded="true" title="show or hide the group and filter lines"></button>`
        +`<input class="tq" data-dbq placeholder="${h(cfg.placeholder||'filter')}">`
        +`<button class="chip clr" data-dbreset title="${h(cfg.resetWhy||'back to the default view')}">reset</button>`
        +`<span class="aside" data-dbaside></span></div>`
        +`<div class="tfilters" data-dbfilters></div><div class="dbbody" data-dbbody></div>`;
      root.querySelector('[data-dbq]').value=st.q;
      root.addEventListener('input',e=>{if(!e.target.matches('[data-dbq]'))return;st.q=e.target.value;save();body()});
      root.addEventListener('click',onClick);
    }
    /* the chip area: how the rows are laid out (group, and a board's sort) is a joined pick-one strip; which rows
       show is one line per field, its values as tick chips, each with how many rows it would give */
    function matchesBut(r,skip){
      for(const f of cfg.filters){if(f===skip)continue;const set=st.filters[f];
        if(set.size&&!vals(f,r).some(v=>set.has(v)))return false}
      const q=st.q.trim().toLowerCase();
      if(q){const exact=cfg.exact&&cfg.exact(q,r,S);
        if(exact===false)return false;
        if(exact!==true&&!cfg.text(r,S).toLowerCase().includes(q))return false}
      return true;
    }
    function chips(){
      const rows=cfg.rows(S);
      const seg=(attr,val,label,on,title)=>`<button class="chip sg${on?' on':''}" ${attr}="${h(val)}" aria-pressed="${on}"${title?` title="${h(title)}"`:''}>${h(label)}</button>`;
      // list: grouping is optional, and `none` is the default. board: a column needs a field.
      const g=st.view==='board'?st.group:st.lgroup;
      let html=`<span class="fk lay" title="${st.view==='board'?'the field the columns are made of':'put the rows under a heading per value'}">group by</span>`
        +`<span class="fv lay"><span class="seg" role="radiogroup">${(st.view==='list'?seg('data-dbgroup','','none',!g):'')
        +cfg.groups.map(f=>seg('data-dbgroup',f,F(f).label,g===f,F(f).title)).join('')}</span>`;
      if(st.view==='board')html+=`<span class="fk lay in" title="the order of the cards in every column; click the one that is on to flip it">sort</span>`
        +`<span class="seg" role="radiogroup">${cfg.columns.filter(c=>c.sort).map(c=>seg('data-dbsort',c.key,c.label+(st.sort===c.key?(st.dir==='desc'?' ↓':' ↑'):''),st.sort===c.key)).join('')}</span>`;
      html+='</span><span class="fbrk" aria-hidden="true"></span>';
      for(const f of cfg.filters){
        const set=st.filters[f], base=rows.filter(r=>matchesBut(r,f)), n={};
        base.forEach(r=>vals(f,r).forEach(v=>{n[v]=(n[v]||0)+1}));
        html+=`<span class="fk${set.size?' on':''}"${F(f).title?` title="${h(F(f).title)}"`:''}>${h(F(f).label)}</span><span class="fv${set.size?' has-on':''}">`
          // a row with no value has a chip only when the field has a word for that
          +order(f,rows).filter(v=>v!==NONE||F(f).none).map(v=>{const on=set.has(v), c=n[v]||0;
            const k=F(f).cls?F(f).cls(v):'';
            return `<button class="chip fc${k?' '+h(k):''}${on?' on':''}${c?'':' z'}" data-dbf="${h(f)}" data-val="${h(v)}" aria-pressed="${on}"`
              +` title="${h([why(f,v),`${c} row${c===1?'':'s'} with the other filters as they are`].filter(Boolean).join(' · '))}">`
              +`${h(word(f,v))}<span class="fn">${c}</span></button>`}).join('')
          +(set.size?`<button class="fx" data-dbfx="${h(f)}" title="show every ${h(F(f).label)} again">clear</button>`:'')+'</span>';
      }
      root.querySelector('[data-dbfilters]').innerHTML=html;
      // shut, the toggle still says how many fields filter
      const on=cfg.filters.filter(f=>st.filters[f].size).length, ft=root.querySelector('[data-dbfilt]');
      root.querySelector('[data-dbfilters]').hidden=st.fshut;
      ft.innerHTML=`filters${on?` <b>${on}</b> on`:''} ${st.fshut?'▸':'▾'}`;ft.classList.toggle('on',!!on);ft.setAttribute('aria-expanded',String(!st.fshut));
      root.querySelectorAll('[data-dbview]').forEach(b=>{b.classList.toggle('on',b.dataset.dbview===st.view);b.setAttribute('aria-pressed',b.dataset.dbview===st.view)});
    }
    const groupHead=(f,v,n,shut)=>`<span class="tg">▸</span><span class="gl"${why(f,v)?` title="${h(why(f,v))}"`:''}>${h(word(f,v))}</span><b>${n}</b>`;
    function listHtml(rows){
      const hs=c=>c.sort?`<span class="${c.cls||''}${st.sort===c.key?' on':''}" data-dbsort="${h(c.key)}" title="${h(c.title||('sort by '+c.label))}; click again to flip">${h(c.label)}${st.sort===c.key?(st.dir==='desc'?' ↓':' ↑'):''}</span>`
        :`<span class="${c.cls||''}"${c.title?` title="${h(c.title)}"`:''}>${h(c.label)}</span>`;
      const head=`<div class="row dbrow dbhead">${cfg.columns.map(hs).join('')}</div>`;
      const row=r=>{const id=String(cfg.id(r)), on=open.has(id);
        return `<div class="row dbrow ${cfg.rowClass?cfg.rowClass(r,S):''}${on?' open':''}" data-dbrow="${h(id)}"${cfg.rowTitle?` title="${h(cfg.rowTitle(r,S))}"`:''}>${cfg.cells(r,S,st)}<div class="full">${on?cfg.detail(r,S):''}</div></div>`};
      if(!rows.length)return head+`<div class="empty">${cfg.empty||'nothing matches these filters'} — <b>reset</b> clears them</div>`;
      if(!st.lgroup)return head+rows.map(row).join('');
      const f=st.lgroup;
      return head+order(f,rows).map(v=>{const sub=rows.filter(r=>vals(f,r).includes(v));if(!sub.length)return '';
        const k=f+':'+v, shut=st.shut.has(k);
        return `<div class="dbgh${shut?' shut':''}" data-dbfold="${h(k)}">${groupHead(f,v,sub.length)}</div>`+(shut?'':sub.map(row).join(''))}).join('');
    }
    function boardHtml(rows){
      const f=st.group;
      const cols=order(f,rows).map(v=>{const sub=rows.filter(r=>vals(f,r).includes(v));
        const k=f+':'+v, shut=st.shut.has(k);
        return `<section class="dbcol${shut?' shut':''}${sub.length?'':' none'}"><div class="ch" data-dbfold="${h(k)}" title="${h([why(f,v),shut?'click to open this column':'click to fold this column'].filter(Boolean).join(' · '))}">${groupHead(f,v,sub.length)}</div>`
          +(shut?'':sub.length?sub.map(r=>`<div class="dbcard ${cfg.rowClass?cfg.rowClass(r,S):''}${String(cfg.id(r))===peekId?' on':''}" data-dbrow="${h(String(cfg.id(r)))}">${cfg.card(r,S,st)}</div>`).join('')
            :'<div class="cn">nothing here</div>')+'</section>'}).join('');
      return cols?`<div class="dbboard">${cols}</div>`:`<div class="empty">${cfg.empty||'nothing matches these filters'} — <b>reset</b> clears them</div>`;
    }
    function body(){
      const all=cfg.rows(S), rows=sorted(all.filter(matches));
      const b=root.querySelector('[data-dbbody]');
      b.className='dbbody '+(st.view==='board'?'is-board':'is-list rows');
      b.innerHTML=st.view==='board'?boardHtml(rows):listHtml(rows);
      root.querySelector('[data-dbaside]').innerHTML=cfg.aside?cfg.aside(rows,all,S):`<b>${rows.length}</b> of ${all.length}`;
      if(peekId&&peekEl&&!peekEl.hidden&&peekOwner===owner){const r=byId(peekId);r?showPeek(cfg.title(r,S),cfg.detail(r,S),owner,true):closePeek()}
    }
    const owner={onClose(){peekId=null;if(root)root.querySelectorAll('.dbcard.on').forEach(c=>c.classList.remove('on'))}};
    function peek(id){
      const r=byId(id);if(!r)return false;
      peekId=String(id);showPeek(cfg.title(r,S),cfg.detail(r,S),owner);
      if(root)root.querySelectorAll('.dbcard').forEach(c=>c.classList.toggle('on',c.dataset.dbrow===peekId));
      return true;
    }
    function onClick(e){
      const t=e.target;
      const v=t.closest('[data-dbview]');
      if(v){st.view=v.dataset.dbview;closePeek();save();chips();body();return}
      if(t.closest('[data-dbfilt]')){st.fshut=!st.fshut;save();chips();return}
      if(t.closest('[data-dbreset]')){reset();open.clear();closePeek();save();root.querySelector('[data-dbq]').value='';chips();body();return}
      const g=t.closest('[data-dbgroup]');
      if(g){st.view==='board'?(st.group=g.dataset.dbgroup||st.group):(st.lgroup=g.dataset.dbgroup);save();chips();body();return}
      const so=t.closest('[data-dbsort]');
      if(so){const k=so.dataset.dbsort;
        if(st.sort===k)st.dir=st.dir==='desc'?'asc':'desc';
        else{st.sort=k;st.dir=(cfg.columns.find(c=>c.key===k)||{}).desc?'desc':'asc'}
        save();chips();body();return}
      const fx=t.closest('[data-dbfx]');
      if(fx){const k=fx.dataset.dbfx, set=st.filters[k];
        for(const val of [...set]){set.delete(val);if(cfg.onFilter)cfg.onFilter(k,val,false,st)}
        save();chips();body();return}
      const f=t.closest('[data-dbf]');
      if(f){const set=st.filters[f.dataset.dbf], val=f.dataset.val;set.has(val)?set.delete(val):set.add(val);
        if(cfg.onFilter)cfg.onFilter(f.dataset.dbf,val,set.has(val),st);
        save();chips();body();return}
      const fo=t.closest('[data-dbfold]');
      if(fo){const k=fo.dataset.dbfold;st.shut.has(k)?st.shut.delete(k):st.shut.add(k);save();body();return}
      // a field, a button, a link or a token inside a row is itself, not the row
      if(t.closest('input,textarea,button,a,.tok')||getSelection().toString())return;
      const r=t.closest('[data-dbrow]');if(!r)return;
      const id=r.dataset.dbrow;
      if(r.classList.contains('dbcard')){peekId===id&&peekEl&&!peekEl.hidden?closePeek():peek(id);return}
      if(open.has(id)){open.delete(id);r.classList.remove('open')}
      else{open.add(id);const row=byId(id);if(row)r.querySelector('.full').innerHTML=cfg.detail(row,S);r.classList.add('open')}
    }
    function render(s){
      S=s;root=root||document.getElementById(cfg.el);
      if(!root)return;
      if(!root.querySelector('[data-dbbody]'))frame();
      chips();body();
    }
    return {render,peek,state:st,reset};
  }
  return {create,showPeek,closePeek};
})();
