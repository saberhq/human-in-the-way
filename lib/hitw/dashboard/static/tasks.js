/* The Tasks tab: what a task's row, card and detail hold, drawn as a list or a board by dbview.js. Nothing here
   writes: a task's priority, hold and retirement change in its own file. */

/* ── the adapter: the kit's tasks as the rows, holders and links the code below reads ── */
const TASK_ID=/^T[1-9][0-9]{0,5}$/, IDEA_SLUG=/^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const NEXT_FREE_WHY='the id a new task takes when no id or parent is given: the next after the highest one used, outside every kept range';
const DOC_PATH=/^(?!.*\.\.)[A-Za-z0-9_][A-Za-z0-9._-]*(?:\/[A-Za-z0-9_][A-Za-z0-9._-]*)*\.md$/;
// a word kept under a key, only when the key is the object's own
const ownWord=(o,k)=>Object.prototype.hasOwnProperty.call(o,k)?o[k]:'';
// a file's address in the dashboard, or '' when the path is not one the dashboard builds an address from
const docHref=p=>DOC_PATH.test(String(p||''))?Kit.href.doc(p):'';
// one task's whole answer by id, and the refresh it was asked under
const TASK_FULL={}, TASK_ASKED={};
Kit.adapt((s,raw)=>{
  const list=((raw.tasks||{}).tasks)||[], ideas=((raw.ideas||{}).ideas)||[], byIdea={};
  ideas.forEach(i=>{byIdea[String(i.slug)]=i});
  const strs=v=>Array.isArray(v)?v.map(String):[];
  // a task's plain words, from a session's card or from the task's whole answer once it was asked
  const plain={};(((raw.state||{}).sessions)||[]).forEach(x=>{if(x&&x.task&&x.task.id&&x.task.plain)plain[String(x.task.id)]=String(x.task.plain)});
  Object.keys(TASK_FULL).forEach(id=>{const f=TASK_FULL[id].task;if(f&&f.plain)plain[id]=String(f.plain)});
  const rows=list.map(t=>({
    id:String(t.id||''), text:String(t.title||''), flag:t.status==='retired'?'retired':'open',
    section:/^p[123]$/.test(t.priority||'')?t.priority:'other', hold:String(t.hold||''),
    opened:String(t.opened||''), retired:String(t.retired||''), lede:String(t.lede||''), plain:ownWord(plain,String(t.id||''))||'', file:String(t.path||''),
    type:taskType(t.type), parent:TASK_ID.test(t.parent||'')&&t.parent!==t.id?t.parent:null,
    asks:strs(t.asks), problems:strs(t.problems),
    full_refs:strs(t.ideas).map(slug=>{const i=byIdea[slug];
      return {kind:'idea',id:'I:'+slug,label:'['+slug+'.md]',path:i?String(i.path||''):null,status:i?String(i.status||''):null,ok:!!i}}),
  }));
  // the ideas whose own list of tasks names each task
  rows.forEach(r=>{r.named_by=ideas.filter(i=>strs(i.tasks).includes(r.id)).map(i=>String(i.slug||'')).filter(x=>IDEA_SLUG.test(x))});
  // each session's name and state by its short id, for the claims of a task's whole answer
  const sess=new Map();(((raw.state||{}).sessions)||[]).concat(((raw.state||{}).more_sessions)||[]).forEach(x=>{
    if(x&&typeof x.short==='string'&&!sess.has(x.short))sess.set(x.short,{name:x.name==null?null:String(x.name),state:x.state==null?'':String(x.state)})});
  const by={};
  list.forEach((t,n)=>{const claims=[];
    if(t.owner)claims.push({id:String(t.owner),name:t.owner_name==null?null:String(t.owner_name),state:t.owner_state==null?'':String(t.owner_state),claim_state:'live'});
    strs(t.co_owners).forEach(c=>claims.push({id:c,name:null,state:'',claim_state:'live'}));
    by[rows[n].id]={claims,asks:rows[n].asks.length}});
  s.task_sessions=sess;
  const graph={};rows.forEach(r=>{graph[r.id]={cites:[],cited_by:r.full_refs.map(x=>x.id)}});
  // the server's next id, from its own answer or the state's; '' when it has none
  const nx=[(raw.tasks||{}).next_task_id,(raw.state||{}).next_task_id].find(v=>v!==undefined);
  s.by_task=by;
  s.ledger=s.ledger||{};
  s.ledger.graph=Object.assign(s.ledger.graph||{},graph);
  s.ledger.idea_files=Object.fromEntries(ideas.map(i=>[String(i.slug),String(i.path||'')]));
  s.ledger.tasks={rows,open:rows.filter(r=>r.flag!=='retired').length,retired:rows.filter(r=>r.flag==='retired').length,next_free:TASK_ID.test(nx||'')?nx:''};
});

/* ── one task's whole answer, asked when its detail is first drawn and kept until the next refresh ── */
function taskFull(id){
  const have=TASK_FULL[id], gen=(CURRENT||{}).generated;
  if((!have||have.gen!==gen)&&TASK_ID.test(id)&&TASK_ASKED[id]!==gen){
    TASK_ASKED[id]=gen;
    Kit.api('/api/task?id='+id).then(a=>{TASK_FULL[id]={gen,task:(a&&a.task)||null}},()=>{TASK_FULL[id]={gen,task:null,failed:true}})
      .then(()=>{if(CURRENT&&!document.getElementById('view-tasks').hidden)renderTasks(CURRENT)});
  }
  return have||null;
}
/* ── when each listed file last changed, from `/api/docs`, asked at most once a minute while Tasks or Ideas shows ── */
const DOC_TIMES={at:-Infinity,by:new Map(),asking:false}, DOC_TIMES_MS=60e3;
function docTimes(){
  const now=Date.now();
  if(DOC_TIMES.asking||now-DOC_TIMES.at<DOC_TIMES_MS)return;
  DOC_TIMES.asking=true;DOC_TIMES.at=now;
  Kit.api('/api/docs').then(a=>{const by=new Map();
    ((a&&Array.isArray(a.folders))?a.folders:[]).forEach(f=>((f&&Array.isArray(f.files))?f.files:[]).forEach(x=>{
      if(x&&typeof x.path==='string'&&readWhen(x.changed))by.set(x.path,x.changed)}));
    DOC_TIMES.by=by},()=>{})
    .then(()=>{DOC_TIMES.asking=false;if(!CURRENT)return;
      if(!document.getElementById('view-tasks').hidden)renderTasks(CURRENT);
      if(!document.getElementById('view-ideas').hidden&&typeof renderIdeas==='function')renderIdeas(CURRENT)});
}
// a file's time of last change, as the last `/api/docs` gave it; '' when unknown
const docChanged=p=>DOC_TIMES.by.get(String(p||''))||'';
// a session, named as the Board names it when the Board is in, else by its short id
function taskWho(id,name){
  if(typeof sessWho==='function')return sessWho(id,name);
  return id?`<span data-copy="${esc(id)}"><span class="tok sess sid" data-id="${esc(id)}" title="${esc(id)} · click to copy">${esc(String(id).slice(0,8))}</span></span>`:'<span class="dim">—</span>';
}

/* ── the shared look of a file a row names: its token, a line of them, and the files grouped by kind ── */
function refTokOne(r,opts={}){
  if(r.kind==='text')return `<span class="txt">${opts.md?mdLite(esc(r.text)):esc(r.text)}</span>`;
  if(r.kind==='task')return tokT(r.id);
  if(r.kind==='ask')return tok(r.id,'ask');
  const href=r.ok!==false&&/^(idea|handoff|doc)$/.test(r.kind)?docHref(r.path):'';
  const t=[REF_WORD[r.kind]||r.kind,r.path||'',r.status?'status '+r.status:'',r.ok===false?'not found':'',href?'click to read':''].filter(Boolean).join(' · ');
  const tag=href?'a':'span';
  return `<${tag} class="tok ent ent-${REF_KINDS.includes(r.kind)?r.kind:'doc'}${r.ok===false?' broken':''}"${href?` href="${esc(href)}"`:''} data-id="${esc(r.id)}"${href?` data-path="${esc(r.path)}"`:''} title="${esc(t)}">${esc(r.label)}</${tag}>`;
}
const REF_KINDS=['idea','handoff','doc'], REF_WORD={idea:'idea file',handoff:'hand-off',doc:'file'};
function refsHtml(refs,opts={}){
  if(!refs||!refs.length)return '';
  const list=opts.entitiesOnly?refs.filter(r=>r.kind!=='text'):refs;
  return `<span class="refs${opts.wrap?' wrap':''}"${opts.title!=null?` title="${esc(opts.title)}"`:''}>${list.map(r=>refTokOne(r,opts)).join('')}</span>`;
}
// the files, grouped by kind, one a line
const REF_ORDER=['idea','handoff','doc'], REF_GROUP={idea:'ideas',handoff:'hand-offs',doc:'files'};
function filesBlock(lists,empty){
  const by=new Map();
  for(const refs of lists)for(const r of (refs||[])){
    if(!r||r.kind==='text'||r.kind==='task'||r.kind==='ask')continue;
    const key=r.path||r.kind+':'+r.id;
    if(!by.has(key))by.set(key,r);
  }
  if(!by.size)return `<div class="files2"><span class="empty2">${esc(empty||'nothing named')}</span></div>`;
  const groups=REF_ORDER.map(k=>[k,[...by.values()].filter(e=>e.kind===k)]).filter(g=>g[1].length);
  return `<div class="files2">${groups.map(([k,v])=>`<div class="fg"><span class="fk k-${k}">${REF_GROUP[k]}</span><div class="fl">${
    v.map(e=>`<div>${refTokOne(e)}</div>`).join('')}</div></div>`).join('')}</div>`;
}

/* ── the Tasks tab ── */
// the glyph a task's row, card and drawer lead with: open or retired
const FLAG_GLYPH={retired:'✓',open:'○'};
const CLOSED=['release'];
// who holds the task: a live claim only
function liveClaims(bt){return (bt.claims||[]).filter(c=>c.claim_state?c.claim_state==='live':!CLOSED.includes(c.state))}
const NO_BT={claims:[],asks:0};
const btOf=(t,s)=>(s.by_task||{})[t.id]||NO_BT;
function taskSection(t){return t.section||'other'}
// the hold word: what an open task waits on; no word means it can be picked up
const HOLD_WHY={workable:'no hold word: it can be picked up'};
function taskHold(t){return t.flag==='retired'?null:(t.hold||'workable')}
function holdPill(t){if(!t.hold)return '';
  return `<span class="pill hold" title="${esc(ownWord(HOLD_WHY,t.hold)||'waits on: '+t.hold)}">${esc(t.hold)}</span>`}
// when it was opened, and when it was retired
function taskDates(t){return [t.opened?`opened ${t.opened}`:'',t.retired?`retired ${t.retired}`:''].filter(Boolean).join(' · ')}
// the newest of a list of times, or ''
const newestOf=ts=>ts.filter(Boolean).reduce((a,b)=>!a||Date.parse(b)>Date.parse(a)?b:a,'');
// the newest sign of life: the task file's last change, and its newest claim once the task's whole answer was read
function taskMoved(t){const f=TASK_FULL[t.id], cl=f&&f.task&&Array.isArray(f.task.claims)?f.task.claims:null;
  return {file:docChanged(t.file),claim:cl?newestOf(cl.map(c=>c&&readWhen(c.at))):'',read:!!cl}}
function taskWhen(t){const m=taskMoved(t);return [ymd(m.file),ymd(m.claim)].sort().pop()}
function taskWhenTitle(t){const m=taskMoved(t);
  return ['the newest of:',m.file?'its file last changed '+stamp(m.file):'its file: no time of change known',
    m.claim?'its newest claim '+stamp(m.claim):m.read?'no claim':'its claims: counted once the task has been opened'].join('\n')}
// the claims of a task's whole answer: one a session, the newest first, each with whether it still holds the task and
// since when
function taskClaims(t,s,full){
  const live=new Set(liveClaims(btOf(t,s)).map(c=>c.id)), last=new Map(), who=s.task_sessions||new Map();
  full.claims.forEach(c=>{if(c&&typeof c.session==='string'&&c.session&&readWhen(c.at))last.set(c.session,c)});
  return [...last.values()].sort((a,b)=>Date.parse(b.at)-Date.parse(a.at)).map(c=>{const w=who.get(c.session)||{};
    return {id:c.session,name:w.name==null?null:w.name,state:w.state||'',since:c.at,
      claim_state:c.event==='release'?'closed':live.has(c.session)?'live':'orphaned'}});
}
// a holder as the detail lists it: the session, its state, the claim's state when it no longer holds it, and since when
function claimLine(c){
  const m=[[c.state,c.claim_state&&c.claim_state!=='live'?c.claim_state:''].filter(Boolean).join(' · '),c.since?'since '+stamp(c.since):''].filter(Boolean).join(' ');
  return `<span class="sub">${taskWho(c.id,c.name)}${m?` <span class="dim">· ${esc(m)}</span>`:''}</span>`;
}
// an idea's id (`I:slug`) -> the label, path and status its token carries
function refMeta(id){
  const slug=id.slice(2), st=ownWord(IDEA_STATUS,slug)||null;
  return {label:'['+slug+'.md]',path:ownWord(((CURRENT||{}).ledger||{}).idea_files||{},slug)||null,status:st,ok:st!==null};
}
// a task's or an idea's id in the shape of its kind
function refTok(id){
  if(id[0]==='T')return tokT(id);
  return refTokOne(Object.assign({kind:'idea',id},refMeta(id)));
}
/* A task's status, for the board's columns: `in flight` (a live session holds it), `on hold` (it carries a hold
   word and nobody holds it), `open` (neither), `retired`. */
const TASK_STATUS=['in flight','open','on hold','retired'];
const TASK_STATUS_WHY={'in flight':'a live session holds it',
  open:'nobody holds it and no hold word keeps it back: it can be picked up',
  'on hold':'it carries a hold word and nobody holds it',
  retired:'retired in its file'};
function taskStatus(t,s){
  if(t.flag==='retired')return 'retired';
  const bt=btOf(t,s);
  if(liveClaims(bt).length)return 'in flight';
  return t.hold?'on hold':'open';
}
const taskN=t=>+t.id.slice(1);
function taskCnt(t,s){
  const bt=btOf(t,s);
  return [bt.asks?`<b>${Number(bt.asks)}</b> question${bt.asks>1?'s':''}`:''].filter(Boolean).join(' · ');
}
// the idea files the task names, each once
function taskEnts(t){const seen=new Set();return (t.full_refs||[]).filter(r=>r.kind!=='text'&&r.kind!=='task'&&r.kind!=='ask'&&!seen.has(r.id)&&seen.add(r.id))}
// a priority as the chip the list, the cards and the filter lines share
const PRI_WHY={p1:'p1 · first',p2:'p2 · next',p3:'p3 · later',other:'no priority'};
const priPill=t=>{const p=taskSection(t);return /^p[123]$/.test(p)?`<span class="pri ${esc(p)}" title="${esc(PRI_WHY[p])}, from the task file">${esc(p)}</span>`
  :`<span class="dim" title="${esc(PRI_WHY[p]||p)}">—</span>`};
const taskIdeas=t=>taskEnts(t).filter(r=>r.kind==='idea');
// what the list prints after the headline: the task file's first paragraph, its Markdown marks dropped
const taskLede=t=>(t.lede||'').replace(/[`*]|\[\[|\]\]/g,'');
// a file's problems, counted as a warning that opens the task
function taskProblems(t){const n=(t.problems||[]).length;if(!n)return '';
  const label=`${n} problem${n>1?'s':''}`;
  return TASK_ID.test(t.id)?`<a class="warn" data-peek href="${esc(Kit.href.task(t.id))}" title="${esc(label)} in its file">${label}</a>`:`<span class="warn">${label}</span>`}
// the task it sits under, as a link that opens that task
const PARENT_WHY='the task it sits under', PARENT_NONE='no task by this id';
function taskParent(t){if(!t.parent)return '';const d=TASKS[t.parent];
  return `<a class="tpar" data-peek href="${esc(Kit.href.task(t.parent))}" title="${esc([PARENT_WHY+': '+t.parent,d?d.text:PARENT_NONE,'click to open it'].join(' · '))}">↳ ${esc(t.parent)}</a>`}
// the tasks that sit under it
const taskChildren=(t,s)=>s.ledger.tasks.rows.filter(r=>r.parent===t.id).map(r=>r.id);
function taskCells(t,s){
  const ideas=taskIdeas(t), st=taskStatus(t,s);
  return `<span class="g" title="${esc(t.flag)}">${ownWord(FLAG_GLYPH,t.flag)}</span>
    ${tokT(t.id)}
    <span>${priPill(t)}</span>
    <span class="type">${typePill(t)}</span>
    <span class="tst${st==='in flight'?' fl':''}" title="${esc(TASK_STATUS_WHY[st])}">${esc(st)}</span>
    <span class="q" title="${esc(t.text)}">${taskParent(t)}${taskProblems(t)}${esc(t.text)}${taskLede(t)?`<span class="ld">${esc(taskLede(t))}</span>`:''}</span>
    <span class="hold">${t.hold?`<span class="pill hold" title="${esc(ownWord(HOLD_WHY,t.hold)||'waits on: '+t.hold)}">${esc(t.hold)}</span>`:'<span class="dim">—</span>'}</span>
    <span class="ideas" title="the idea files that name the task">${ideas.length?refsHtml(ideas.slice(0,1))+(ideas.length>1?`<span class="dim">+${ideas.length-1}</span>`:''):'<span class="dim">—</span>'}</span>
    <span class="when" title="${esc(taskDates(t)||'no date in its file')}">${t.opened?day(t.opened):''}</span>
    <span class="when" title="${esc(taskWhenTitle(t))}">${taskWhen(t)?day(taskWhen(t)):''}</span>`;
}
// the opened task: its plain words, then its files on the left and what the records know on the right
function taskDetail(t,s){
  const bt=btOf(t,s), got=taskFull(t.id), full=got&&got.task;
  const asks=full?(full.asks||[]).filter(a=>a&&a.open):[];
  const hand=full?(full.handoffs||[]).map(x=>({kind:'handoff',id:'H:'+x.path,label:String(x.path||'').split('/').pop(),path:x.path,ok:true})):[];
  const words=full?(full.plain||full.lede||t.lede):t.lede;
  const fc=full&&Array.isArray(full.claims)?taskClaims(t,s,full):[], claims=fc.length?fc:bt.claims;
  const href=docHref(t.file);
  return `<div class="dbd"><div class="tfull">${words?linkIds(esc(words)):`<span class="dim">${got?'its file has no plain words':'reading the task file…'}</span>`}</div>
      <div class="tgrid">
        <div>
          <div class="th">files</div>
          ${filesBlock([taskIdeas(t),hand],'no idea or hand-off names it')}
        </div>
        <div>
          <div class="th">records</div>
          <dl>
            ${t.file?`<dt>file</dt><dd>${href?`<a class="tfile" href="${esc(href)}" title="read the task file in the Docs tab">${esc(t.file)}</a>`:esc(t.file)}</dd>`:''}
            <dt>status</dt><dd title="${esc(TASK_STATUS_WHY[taskStatus(t,s)])}">${esc(taskStatus(t,s))} <span class="dim">· ${esc(t.flag)} · ${esc(taskSection(t))}</span></dd>
            ${t.type?`<dt>type</dt><dd>${typePill(t)}</dd>`:''}
            ${t.parent?`<dt>parent</dt><dd>${tokT(t.parent)}</dd>`:''}
            ${taskChildren(t,s).length?`<dt>children</dt><dd>${taskChildren(t,s).map(tokT).join(' ')}</dd>`:''}
            <dt>owner</dt><dd>${claims.length?claims.map(claimLine).join(''):'<span class="dim">nobody holds it</span>'}</dd>
            <dt>questions</dt><dd>${full?asks.length?asks.map(a=>`<span class="sub">${tok(a.id,'ask')} <span class="dim">· ${esc(a.type)}${a.answered===true?' · answered, not yet closed':''} ·</span> ${esc(a.question)}</span>`).join(''):'<span class="dim">none open</span>'
              :t.asks.length?t.asks.map(a=>tok(a,'ask')).join(' '):'<span class="dim">none open</span>'}</dd>
            <dt>named by</dt><dd>${t.named_by.length?t.named_by.map(slug=>refTok('I:'+slug)).join(' '):'<span class="dim">nothing</span>'}</dd>
            ${t.hold?`<dt>hold</dt><dd>${holdPill(t)}<span class="dim">${esc(ownWord(HOLD_WHY,t.hold))}</span></dd>`:''}
            ${t.problems.length?`<dt>problems</dt><dd class="warn">${t.problems.map(p=>`<span class="sub">${esc(p)}</span>`).join('')}</dd>`:''}
            <dt>history</dt><dd>${esc(taskDates(t))||'<span class="dim">—</span>'}</dd>
          </dl>
        </div>
      </div></div>`;
}
// a card on the board: the id and its status; what it is; its ideas, its questions, when it was opened. The field
// the columns are made of is left off the card.
function taskCard(t,s,st){
  const g=st.group, ideas=taskIdeas(t), cnt=taskCnt(t,s);
  return `<div class="dbc-h"><span class="g" title="${esc(t.flag)}">${ownWord(FLAG_GLYPH,t.flag)}</span>${tokT(t.id)}${taskParent(t)}${t.type&&g!=='type'?typePill(t):''}${g!=='status'&&t.flag!=='retired'?`<span title="${esc(TASK_STATUS_WHY[taskStatus(t,s)])}">${esc(taskStatus(t,s))}</span>`:''}<span class="r">${g!=='priority'?priPill(t):''}</span></div>
    <div class="dbc-t" title="${esc(t.text)}">${g!=='hold'?holdPill(t):''}${esc(t.text)}</div>
    <div class="dbc-f">${taskProblems(t)}${ideas.length?`<span class="ideas">${refsHtml(ideas.slice(0,2))}</span>`:''}${cnt?`<span>${cnt}</span>`:''}<span class="when" title="${esc(taskWhenTitle(t))}">${taskWhen(t)?day(taskWhen(t)):''}</span></div>`;
}
// the id a new task takes when none is chosen, as the server gives it
function taskNextFree(s){const t=s.ledger.tasks;if(!t.next_free)return '';
  return ` · <span title="${esc(NEXT_FREE_WHY)}">next free <b>${esc(t.next_free)}</b></span>`}
const TASKS_DB=typeof DbView==='undefined'?null:DbView.create({
  key:'tasks',el:'p-tasks',label:'Tasks',placeholder:'filter · words or a T-id',
  resetWhy:'the list, no filter on, newest id first',
  rows:s=>s.ledger.tasks.rows,id:t=>t.id,
  fields:{
    status:{label:'status',title:'in flight · open · on hold · retired: read off its owner and its hold word',of:taskStatus,order:TASK_STATUS,always:['in flight','open','on hold'],why:TASK_STATUS_WHY},
    flag:{label:'state',of:t=>t.flag,order:['open','retired'],
      why:{open:'open in its file',retired:'retired in its file'}},
    type:{label:'type',title:'the kind of work, from the task file: one of the project\'s task types',none:'no type',
      of:t=>t.type,order:s=>s.task_types||[],always:s=>s.task_types||[],cls:typeCls,
      why:v=>!TYPE_OK.test(v)||TASK_TYPES.includes(v)?'':'not one of the project\'s task types'},
    hold:{label:'hold',of:taskHold,order:['workable'],always:['workable'],why:v=>ownWord(HOLD_WHY,v)},
    priority:{label:'priority',of:taskSection,order:['p1','p2','p3','other'],
      why:{p1:'p1 · first',p2:'p2 · next',p3:'p3 · later'}},
    claim:{label:'claim',of:(t,s)=>[liveClaims(btOf(t,s)).length?'claimed':'unclaimed'],
      order:['claimed','unclaimed'],why:{claimed:'a session holds it',unclaimed:'nobody holds it'}},
    owner:{label:'owner',title:'the session holding it',none:'nobody',
      of:(t,s)=>liveClaims(btOf(t,s)).map(c=>(c.id||'').slice(0,8))},
  },
  filters:['flag','type','hold','priority','claim'],groups:['status','priority','type','hold','owner'],
  // no filter on by default: every task, retired ones too, newest id first
  version:3,defaults:{view:'list',group:'status',sort:'id',dir:'desc'},
  columns:[
    {key:'flag',label:''},
    {key:'id',label:'id',desc:true,sort:t=>[taskN(t)]},
    {key:'priority',label:'pri',title:'its priority, from the task file: p1 first · p2 next · p3 later',sort:t=>[taskSection(t),taskN(t)]},
    {key:'type',label:'type',title:'the kind of work, from the task file',sort:t=>[t.type||'~',taskN(t)]},
    {key:'status',label:'status',title:'in flight · open · on hold · retired: read off its owner and its hold word',sort:(t,s)=>[TASK_STATUS.indexOf(taskStatus(t,s)),taskN(t)]},
    {key:'task',label:'task',sort:t=>[(t.text||'').toLowerCase(),taskN(t)]},
    {key:'hold',label:'hold',title:'the word that says what it waits on',sort:t=>[t.hold||'~',taskN(t)]},
    {key:'ideas',label:'ideas',title:'the idea files that name the task',desc:true,sort:t=>[taskIdeas(t).length,taskN(t)]},
    {key:'opened',label:'opened',cls:'when',desc:true,title:'when the task was opened',sort:t=>[t.opened||'',taskN(t)]},
    {key:'when',label:'moved',cls:'when',desc:true,title:'the newest of its file\'s last change and its newest claim',sort:t=>[taskWhen(t),taskN(t)]},
  ],
  cells:taskCells,detail:taskDetail,card:taskCard,
  title:(t,s)=>`<span class="g" title="${esc(t.flag)}">${ownWord(FLAG_GLYPH,t.flag)}</span>${tokT(t.id)}${taskParent(t)}${t.type?typePill(t):''}<span class="meta">${esc(taskStatus(t,s))} · ${esc(taskSection(t))}</span>`,
  rowClass:t=>'f-'+(t.flag==='retired'?'retired':'open'),rowTitle:t=>t.text,
  text:t=>[t.id,t.text,t.lede,t.type,t.parent].filter(Boolean).join(' '),
  // a T-id finds that task and the tasks under it
  exact:(q,t)=>/^t\d+$/.test(q)?t.id.toLowerCase()===q||(t.parent||'').toLowerCase()===q:undefined,
  empty:'no task matches these filters',
  aside:(rows,all,s)=>`<b>${rows.length}</b> of ${all.length} ids · ${Number(s.ledger.tasks.open)} open · ${Number(s.ledger.tasks.retired)} retired${taskNextFree(s)}`,
});
function renderTasks(s){docTimes();TASKS_DB?TASKS_DB.render(s):(document.getElementById('p-tasks').innerHTML='<div class="empty">the list did not load</div>')}

/* ── a task's address opens it in the drawer, over the Tasks tab ── */
openTask=function(id){
  const tab=document.getElementById('tab-tasks');if(tab&&tab.getAttribute('aria-selected')!=='true')tab.click();
  if(TASKS_DB&&CURRENT){TASKS_DB.render(CURRENT);TASKS_DB.peek(id)}
};
