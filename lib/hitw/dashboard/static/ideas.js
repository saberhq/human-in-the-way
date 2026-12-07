/* The Ideas tab: the idea files, as a list or as a board by status (dbview.js). An idea's status changes in its
   own file, with its dated outcome, never here. */

/* ── the adapter: the kit's ideas by status, and the links between ideas and tasks ── */
const IDEA_ORDER=['raw','testing','kept','parked','killed','merged'];
// the status pill: the kit's own colour for one of the kit's statuses, a neutral pill for any other word
const IDEA_PILL={raw:'s-raw',testing:'s-testing',kept:'s-kept',parked:'s-parked',killed:'s-killed'};
const ideaPill=st=>`<span class="pill ${ownWord(IDEA_PILL,st)}">${esc(st)}</span>`;
Kit.adapt((s,raw)=>{
  const list=((raw.ideas||{}).ideas)||[], tasks=((raw.tasks||{}).tasks)||[];
  const strs=v=>Array.isArray(v)?v.map(String):[];
  const by={}, unknown=[], counts={}, graph={};
  IDEA_ORDER.forEach(k=>{by[k]=[];counts[k]=0});
  list.forEach(i=>{
    const slug=String(i.slug||''), st=String(i.status||'');
    const row={slug,title:String(i.title||''),proposed_by:String(i.proposed_by||''),created:String(i.opened||''),
      outcome:i.latest_outcome?String(i.latest_outcome):'',outcomes:Number(i.outcomes)||0,revisit_if:i.revisit_if===true,
      path:String(i.path||''),problems:strs(i.problems)};
    if(Object.prototype.hasOwnProperty.call(by,st)){by[st].push(row);counts[st]+=1}else unknown.push(Object.assign(row,{status:st}));
    const named=tasks.filter(t=>strs(t.ideas).includes(slug)).map(t=>String(t.id));
    graph['I:'+slug]={cites:strs(i.cites).map(x=>'I:'+x).concat(strs(i.tasks)),cited_by:strs(i.cited_by).map(x=>'I:'+x).concat(named)};
  });
  s.ledger=s.ledger||{};
  s.ledger.graph=Object.assign(s.ledger.graph||{},graph);
  s.ledger.ideas={order:IDEA_ORDER,by_status:by,unknown,counts};
});

/* ── the Ideas tab ── */
function ideaRows(s){
  if(s._ideas)return s._ideas;
  const L=(s.ledger||{}).ideas;
  s._ideas=!L?[]:(L.order||[]).flatMap(st=>((L.by_status||{})[st]||[]).map(i=>Object.assign({status:st},i)))
    .concat((L.unknown||[]).map(i=>Object.assign({},i,{status:i.status||'unknown'})));
  return s._ideas;
}
const ideaOrder=s=>(((s||CURRENT).ledger||{}).ideas||{}).order||[];
const ideaGraph=(i,s)=>ownWord((s.ledger||{}).graph||{},'I:'+i.slug)||{cites:[],cited_by:[]};
// the tasks joined to an idea, either way round, newest first; `open` keeps the ones not retired
function ideaTasks(i,s,open){
  const g=ideaGraph(i,s);
  const ids=[...new Set(g.cited_by.concat(g.cites).filter(id=>id[0]==='T'))].sort((a,b)=>+b.slice(1)-+a.slice(1));
  return open?ids.filter(id=>TASKS[id]&&TASKS[id].flag!=='retired'):ids;
}
const SET_ASIDE=['killed','parked','merged'];
// the day the idea's file last changed, as the last `/api/docs` gave it; '' when unknown
const ideaEdited=i=>ymd(docChanged(i.path));
// the newer of its newest outcome and its file's last change; the day it was opened when neither is known
const ideaWhen=i=>[ideaEdited(i),i.outcome||''].sort().pop()||i.created||'';
function ideaWhenTitle(i){return [i.created?'opened '+i.created:'',i.outcome?'newest outcome '+i.outcome:'',ideaEdited(i)?'file last changed '+stamp(docChanged(i.path)):''].filter(Boolean).join('\n')}
// a file's problems, counted as a warning that opens the idea
function ideaProblems(i){const n=(i.problems||[]).length;if(!n)return '';
  const label=`${n} problem${n>1?'s':''}`;
  return IDEA_SLUG.test(i.slug)?`<a class="warn" data-peek href="${esc(Kit.href.idea(i.slug))}" title="${esc(label)} in its file">${label}</a>`:`<span class="warn">${label}</span>`}
const PROPOSED_WHY={me:'the person proposed it',agent:'a session proposed it'};
function ideaCells(i,s){
  const tasks=ideaTasks(i,s,true);
  return `<span>${ideaPill(i.status)}</span>
    ${refTok('I:'+i.slug)}
    <span class="q" title="${esc(i.title)}">${ideaProblems(i)}${esc(i.title)}</span>
    <span class="sec" title="${esc(ownWord(PROPOSED_WHY,i.proposed_by))}">${esc(i.proposed_by||'—')}</span>
    <span class="tks" title="the open tasks it names, or that name it">${tasks.length?tasks.slice(0,3).map(t=>tokT(t)).join('')+(tasks.length>3?`<span class="dim">+${tasks.length-3}</span>`:''):'<span class="dim">—</span>'}</span>
    <span class="when" title="${esc(ideaWhenTitle(i))}">${ideaWhen(i)?day(ideaWhen(i)):''}</span>`;
}
function ideaDetail(i,s){
  const g=ideaGraph(i,s), tasks=ideaTasks(i,s), href=docHref(i.path);
  const refOf=id=>id[0]==='I'?Object.assign({kind:'idea',id},refMeta(id)):null;
  const row=(k,v,t)=>v?`<dt${t?` title="${esc(t)}"`:''}>${k}</dt><dd>${v}</dd>`:'';
  return `<div class="dbd"><div class="tfull">${esc(i.title||i.slug)}</div>
      <div class="tgrid">
        <div>
          <div class="th">it names</div>
          ${filesBlock([g.cites.map(refOf).filter(Boolean)],'no idea named')}
          <div class="th th2">named by</div>
          ${filesBlock([g.cited_by.map(refOf).filter(Boolean)],'no idea names it')}
        </div>
        <div>
          <div class="th">idea</div>
          <dl>
            <dt>file</dt><dd>${href?`<a class="tfile" href="${esc(href)}" title="read the idea file in the Docs tab">${esc(i.path)}</a>`:esc(i.path||'—')}</dd>
            <dt>status</dt><dd>${ideaPill(i.status)}</dd>
            ${row('proposed by',esc(i.proposed_by||''),'who wrote it down: the person, or a session')}
            <dt>tasks</dt><dd>${tasks.length?tasks.map(t=>tokT(t)).join(' '):'<span class="dim">no task names it</span>'}</dd>
            <dt>outcomes</dt><dd>${i.outcomes?`${Number(i.outcomes)}${i.outcome?` <span class="dim">· latest ${esc(i.outcome)}</span>`:''}`:'<span class="dim">none yet</span>'}</dd>
            <dt>revisit if</dt><dd>${i.revisit_if?'written':'<span class="dim">none</span>'}</dd>
            ${i.problems.length?`<dt>problems</dt><dd class="warn">${i.problems.map(p=>`<span class="sub">${esc(p)}</span>`).join('')}</dd>`:''}
            ${row('dates',esc([i.created?'opened '+i.created:'',i.outcome?'last outcome '+i.outcome:'',ideaEdited(i)?'edited '+ideaEdited(i):''].filter(Boolean).join(' · ')),'opened, from its front matter · last outcome, the newest dated entry of its outcomes · edited, the file')}
          </dl>
        </div>
      </div></div>`;
}
function ideaCard(i,s,st){
  const tasks=ideaTasks(i,s,true), g=st.group;
  return `<div class="dbc-h"><span class="grow">${refTok('I:'+i.slug)}</span>${g!=='status'?ideaPill(i.status):''}<span class="r" title="${esc(ownWord(PROPOSED_WHY,i.proposed_by))}">${g!=='proposed'&&i.proposed_by?esc(i.proposed_by):''}</span></div>
    <div class="dbc-t" title="${esc(i.title)}">${esc(i.title)}</div>
    <div class="dbc-f">${ideaProblems(i)}${tasks.length?`<span class="tks">${tasks.slice(0,3).map(t=>tokT(t)).join(' ')}</span>`:''}<span class="when" title="${esc(ideaWhenTitle(i))}">${ideaWhen(i)?day(ideaWhen(i)):''}</span></div>`;
}
const IDEAS_DB=typeof DbView==='undefined'?null:DbView.create({
  key:'ideas',el:'p-ideas',label:'Ideas',placeholder:'filter · words or a slug',
  resetWhy:'the list, every status, most recently changed first',
  rows:ideaRows,id:i=>i.slug,
  fields:{
    status:{label:'status',title:'raw · testing · kept · parked · killed · merged: the word in its file',of:i=>i.status,order:ideaOrder,always:ideaOrder,
      why:v=>ownWord({raw:'written down, not tried',testing:'being tried',kept:'it worked and is in use',parked:'set aside for now',
        killed:'tried and failed, or ruled out',merged:'folded into another idea'},v)},
    proposed:{label:'proposed by',title:'who wrote it down: the person, or a session',of:i=>i.proposed_by,why:v=>ownWord(PROPOSED_WHY,v)},
    task:{label:'task',title:'the open tasks it names, or that name it; an idea on two tasks sits in both',none:'no open task',of:(i,s)=>ideaTasks(i,s,true),
      order:s=>[...new Set(ideaRows(s).flatMap(i=>ideaTasks(i,s,true)))].sort((a,b)=>+b.slice(1)-+a.slice(1)),
      why:v=>TASKS[v]?TASKS[v].text:''},
  },
  filters:['status','proposed'],groups:['status','proposed','task'],
  version:2,defaults:{view:'list',group:'status',sort:'when',dir:'desc',shut:['status:killed','status:parked','status:merged']},
  columns:[
    {key:'status',label:'status',sort:(i,s)=>[ideaOrder(s).indexOf(i.status),i.slug]},
    {key:'idea',label:'idea',sort:i=>[i.slug]},
    {key:'claim',label:'what it claims',sort:i=>[(i.title||'').toLowerCase()]},
    {key:'proposed',label:'proposed by',sort:i=>[i.proposed_by||'~',i.slug]},
    {key:'tasks',label:'tasks',desc:true,sort:(i,s)=>{const t=ideaTasks(i,s,true);return [t.length?+t[0].slice(1):0,i.slug]}},
    {key:'when',label:'when',cls:'when',desc:true,title:'the newer of its last outcome and the file\'s last change',sort:i=>[ideaWhen(i),i.slug]},
  ],
  cells:ideaCells,detail:ideaDetail,card:ideaCard,
  title:i=>`${refTok('I:'+i.slug)}${ideaPill(i.status)}`,
  rowClass:i=>SET_ASIDE.includes(i.status)?'s-set-aside':'',rowTitle:i=>i.title||'',
  text:i=>[i.slug,i.title,i.proposed_by,i.status].filter(Boolean).join(' '),
  empty:'no idea matches these filters',
  aside:(rows,all,s)=>{const c=((s.ledger||{}).ideas||{}).counts||{};
    return `<b>${rows.length}</b> of ${all.length} ideas · ${ideaOrder(s).map(k=>`${Number(c[k])||0} ${esc(k)}`).join(' · ')}`},
});
function renderIdeas(s){if(typeof docTimes==='function')docTimes();IDEAS_DB?IDEAS_DB.render(s):(document.getElementById('p-ideas').innerHTML='<div class="empty">the list did not load</div>')}

/* ── an idea's address opens it in the drawer, over the Ideas tab ── */
openIdea=function(slug){
  const tab=document.getElementById('tab-ideas');if(tab&&tab.getAttribute('aria-selected')!=='true')tab.click();
  if(IDEAS_DB&&CURRENT){IDEAS_DB.render(CURRENT);IDEAS_DB.peek(slug)}
};
