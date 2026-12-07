/* The look-up bar: an id in, what it is out. After a pause (or on paste, or Enter) the typed text is covered by its
   answer, one line; a click on the bar opens the whole answer under it, and any id inside it is a new look-up. The
   answers are found in the browser, from what the dashboard already holds and two more reads asked once. */
const LK={q:'',res:null,open:false,seq:0,timer:0,enter:false,keep:false};
const LK_KIND={task:'task',ask:'question',session:'session',idea:'idea',handoff:'hand-off',reading:'note',doc:'file'};
const lkBar=document.getElementById('lk'),lkIn=document.getElementById('lk-in'),lkRes=document.getElementById('lk-res'),lkPop=document.getElementById('lk-pop');
/* The answer is drawn with the dashboard's own pieces: a task is `tokT`, a question `tok(…,'ask')`, a session its id,
   an idea `[slug.md]` in its colour, and a word that is a state or a kind of question is the pill it is elsewhere. A
   token with something to look up carries `data-lkgo`; a click on it looks that id up. */
const LK_ENT={idea:'idea',handoff:'handoff',reading:'reading',doc:'doc'};
const LK_TOKS=new Set(['task','ask','sid','idea','handoff','reading','doc','session']);
const lkGoWrap=(html,go)=>go?`<span class="lk-go" data-lkgo="${esc(go)}" title="look up ${esc(go)}">${html}</span>`:html;
function lkTok(kind,id,o={}){
  const go=o.go===undefined?id:o.go;
  let h;
  if(kind==='task')h=tokT(id);
  else if(kind==='ask')h=tok(id,'ask');
  else if(kind==='sid'||kind==='session')h=o.name&&typeof sessWho==='function'?sessWho(id,o.name):`<span class="sid">${esc(id)}</span>`;
  else if(LK_ENT[kind])h=`<span class="tok ent ent-${LK_ENT[kind]}" data-id="${esc(id)}">${esc(kind==='idea'?`[${id}.md]`:(o.show||id))}</span>`;
  else h=esc(id);
  return lkGoWrap(h,go);
}
// a word: a state, a kind of question, an idea's status, or a plain pill
const LK_ATYPE=['decision','review','fyi'], LK_STATE=['running','waiting','returned','idle','gone','unreported','archived'];
function lkWord(t,v){
  v=String(v);
  if(t==='block')return `<span class="pill block">${esc(v)}</span>`;
  if(t==='atype')return `<span class="pill${LK_ATYPE.includes(v)?' type-'+v:''}">${esc(v)}</span>`;
  if(t==='istatus')return ideaPill(v);
  if(t==='state')return `<span class="st${LK_STATE.includes(v)?' '+v:''}">${esc(v)}</span>`;
  if(t==='pill')return `<span class="pill">${esc(v)}</span>`;
  return esc(v);
}
const lkSeg=g=>{
  const vals=Array.isArray(g.v)?g.v:[g.v];
  const body=g.t&&LK_TOKS.has(g.t)?vals.map(v=>lkTok(g.t,v,{name:g.name,show:g.name,go:g.t==='sid'?g.go:undefined})).join(' ')
    :g.t?vals.map(v=>lkWord(g.t,v)).join(' '):esc(vals.join(' '));
  return `<span class="lk-s">${g.k?`<i>${esc(g.k)}</i> `:''}${body}</span>`;
};
// a fact in the open answer: [key, value, kind?, name?]; a list of ids is one token each
const lkFact=([k,v,t,x])=>{
  const vals=t&&LK_TOKS.has(t)&&t!=='sid'?String(v).split(/,\s*/):[v];
  const body=t&&LK_TOKS.has(t)?(t==='sid'?lkTok('sid',v,{name:x,go:null}):vals.map(q=>lkTok(t,q)).join(' '))
    :t?lkWord(t,v):esc(v);
  return `<dt>${esc(k)}</dt><dd>${body}</dd>`;
};
const lkItem=it=>{
  const sub=it.sub?`<span>${esc(it.sub)}</span>`:'';
  if(it.open)return `<a class="lk-it" href="${esc(it.open)}" title="open it"><span class="tok ent ent-doc">${esc(it.label)}</span>${sub}</a>`;
  if(it.kind&&LK_TOKS.has(it.kind))return `<div class="lk-it">${lkTok(it.kind==='session'?'sid':it.kind,it.label,{go:it.go||null,show:it.show})}${sub}</div>`;
  const href=it.doc?docHref(it.doc):'';
  if(href)return `<a class="lk-it" href="${esc(href)}" title="read ${esc(it.doc)} in the Docs tab"><span class="tok ent ent-doc">${esc(it.label)}</span>${sub}</a>`;
  return `<div class="lk-it" data-copy="${esc(it.label)}" title="click to copy"><span class="tok ent ent-doc">${esc(it.label)}</span>${sub}</div>`;
};
function lkPopHtml(){
  const r=LK.res;if(!r)return '';
  if(r.ok){
    const facts=r.facts.map(lkFact).join('');
    const groups=r.groups.map(g=>`<div class="lk-g"><div class="lk-gh">${esc(g.label)}</div>${g.items.map(lkItem).join('')}</div>`).join('');
    return `<div class="lk-ph"><span class="lk-k">${esc(LK_KIND[r.kind]||r.kind)}</span><b class="lk-id">${lkTok(r.kind==='session'?'sid':r.kind,r.id,{go:null,show:r.id})}</b><span class="lk-pt">${esc(r.title||'')}</span></div>`
      +(r.lede?`<p class="lk-lede">${esc(r.lede)}</p>`:'')
      +`<div class="lk-cols"><dl>${facts}</dl><div>${groups||'<span class="dim">nothing else is tied to it</span>'}</div></div>`;
  }
  const c=r.candidates||[];
  if(r.error)return `<div class="lk-msg">${esc(r.error)}</div>`;
  if(c.length)return `<div class="lk-msg">${r.ambiguous?'More than one thing answers to':'No exact match for'} “${esc(r.q)}” — ${r.ambiguous?'pick one:':'the closest names:'}</div><div class="lk-g">${c.map(lkItem).join('')}</div>`;
  return `<div class="lk-msg">Nothing is called “${esc(r.q)}”. What it takes:</div><dl>${Object.entries(r.formats||{}).map(([k,v])=>`<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join('')}</dl>`;
}
function lkDraw(){
  const r=LK.res,ok=!!(r&&r.ok),has=!!lkIn.value;
  const none=!!(r&&!ok&&!(r.candidates||[]).length&&!r.error);
  lkBar.classList.toggle('has-text',has);lkBar.classList.toggle('has-res',ok);lkBar.classList.toggle('has-none',none);
  lkRes.innerHTML=ok?`<span class="lk-k">${esc(LK_KIND[r.kind]||r.kind)}</span><b class="lk-id">${lkTok(r.kind==='session'?'sid':r.kind,r.id,{go:null,show:r.id})}</b><span class="lk-t">${esc(r.title||'')}</span>${r.line.map(lkSeg).join('')}`
    :(r&&!(r.candidates||[]).length&&!r.error?`<span class="lk-none">nothing is called “${esc(r.q)}” — Enter lists what it takes</span>`:'');
  lkBar.title=ok?`${r.id} · ${r.title||''}`:'';
  const show=LK.open&&r&&(ok||(r.candidates||[]).length||LK.enterShown||r.error);
  lkPop.hidden=!show;if(show)lkPop.innerHTML=lkPopHtml();
  document.getElementById('lk-chev').textContent=LK.open?'▴':'▾';
}

/* ── the answers, found in the browser: the tasks, ideas and sessions the dashboard holds, and the questions and
      files it asks for once, the first time the bar is used ── */
const LK_FORMATS={task:'T12',question:'A7',session:'0f3a9c21 (or its first four characters or more, or its name)',
  idea:'idea-slug (or [[idea-slug]])','hand-off':'t12-first-pass (or its whole file name)',
  'reading note':'2026-03-03-heat-review (a note\'s name in the reading folder)',file:'docs/notes.md (a file in a listed folder)'};
const LK_CHARS=240;
const LK_SID=/^[0-9a-z]{8}(?:[0-9a-z]{4})?$/;
let LK_MORE=null, LK_MORE_AT='';
// one more read for a session's or a task's answer, kept until the copy above is read again
const LK_EXTRA=new Map();
// what the state says of the questions: when it has moved since the copy was read, the copy is asked again
function lkMoved(){const st=(Kit.raw||{}).state||{}, l=k=>Array.isArray(st[k])?st[k]:[];
  return JSON.stringify([l('needs_you').concat(l('notes'),l('deferred')).map(a=>a&&[a.id,a.answered,Array.isArray(a.answers)?a.answers.length:0,a.deferred_until]),st.closed])}
function lkMore(){
  const at=lkMoved();
  if(LK_MORE&&at!==LK_MORE_AT)LK_MORE=null;
  if(!LK_MORE)LK_EXTRA.clear(),LK_MORE_AT=at,LK_MORE=Promise.all([Kit.api('/api/asks').catch(()=>null),Kit.api('/api/docs').catch(()=>null)]).then(([a,d])=>{
    if(!a||!d)LK_MORE=null;
    return {asks:(a&&Array.isArray(a.asks))?a.asks:[],folders:(d&&Array.isArray(d.folders))?d.folders:[]}});
  return LK_MORE;
}
const lkCut=(s,n=LK_CHARS)=>{s=String(s??'').replace(/\s+/g,' ').trim();return s.length<=n?s:s.slice(0,n-1).trimEnd()+'…'};
const lkStr=v=>Array.isArray(v)?v.map(String):[];
// what the dashboard holds, gathered once per look-up
function lkData(more){
  const raw=Kit.raw||{}, st=raw.state||{};
  const asks=new Map();
  // the copy first, then the live state over it: what the server says now wins
  more.asks.concat(st.needs_you||[],st.notes||[],st.deferred||[]).forEach(a=>{if(a&&a.id)asks.set(String(a.id),Object.assign({},asks.get(String(a.id)),a))});
  const files=[];more.folders.forEach(f=>(f&&Array.isArray(f.files)?f.files:[]).forEach(x=>{if(x&&x.path)files.push(x)}));
  const reading=(((raw.ideas||{}).reading)||[]).filter(n=>n&&typeof n.path==='string'&&/\.md$/.test(n.path))
    .map(n=>Object.assign({stem:n.path.split('/').pop().replace(/\.md$/,'')},n));
  return {tasks:((raw.tasks||{}).tasks)||[],ideas:((raw.ideas||{}).ideas)||[],sessions:(st.sessions||[]).concat(st.more_sessions||[]),
    asks,files,handoffs:files.filter(x=>x.kind==='handoff').map(x=>Object.assign({stem:String(x.path).split('/').pop().replace(/\.md$/,'')},x)),
    reading,naming:new Map(),claims:new Map()};
}
const lkSeg2=(v,k,t,o={})=>Object.assign({v,k,t},o);
const lkHandoffsOf=(D,tid)=>D.handoffs.filter(h=>new RegExp('(^|-)'+tid.toLowerCase()+'(-|$)').test(h.stem));
function lkAnswer(kind,id,title,line,facts,groups,lede){
  return {ok:true,kind,id,title,line:line.filter(x=>x.v!=null&&x.v!==''&&!(Array.isArray(x.v)&&!x.v.length)),
    facts:facts.filter(f=>f[1]!=null&&f[1]!==''&&!(Array.isArray(f[1])&&!f[1].length)),lede:lede||'',groups:groups.filter(g=>g.items.length)};
}
function lkFindTask(D,tid){
  const t=D.tasks.find(x=>String(x.id)===tid);if(!t)return null;
  const asks=lkStr(t.asks), ideas=lkStr(t.ideas), hs=lkHandoffsOf(D,tid);
  const own=t.owner?String(t.owner):'', word=t.status==='retired'?'retired':'open';
  const parent=TASK_ID.test(t.parent||'')&&t.parent!==tid?String(t.parent):'';
  const kids=D.tasks.filter(x=>x&&x.parent===tid&&TASK_ID.test(String(x.id||''))).map(x=>String(x.id));
  return lkAnswer('task',tid,lkCut(t.title,220),
    [lkSeg2(t.priority,null,'pill'),lkSeg2(word,null,'pill'),own?lkSeg2(own,'owner','sid',{name:t.owner_name,go:own}):{},
     lkSeg2(asks.slice(0,3),'questions','ask'),lkSeg2(ideas[0],'idea','idea'),lkSeg2(hs[0]&&hs[0].stem,'hand-off','handoff')],
    [['type',taskType(t.type)||''],['priority',t.priority,'pill'],['state',word,'pill'],['hold',t.hold,'pill'],['opened',t.opened],['retired',t.retired],
     ['parent',parent,'task'],['children',kids.join(', '),'task'],
     ['owner',own,'sid',t.owner_name],['questions',asks.join(', '),'ask'],['ideas',ideas.join(', '),'idea']],
    [{label:'questions open on it',items:asks.slice(0,6).map(a=>({label:a,sub:lkCut((D.asks.get(a)||{}).question,110),go:a,kind:'ask'}))},
     {label:'sessions',items:lkHolders(D,tid).slice(0,6)},
     {label:'ideas',items:ideas.slice(0,6).map(s=>({label:s,sub:lkCut((D.ideas.find(i=>String(i.slug)===s)||{}).title,110),go:s,kind:'idea'}))},
     {label:'hand-offs',items:hs.slice(0,4).map(h=>({label:h.stem,sub:h.label,go:h.stem,kind:'handoff'}))},
     {label:'tasks around it',items:(parent?[parent]:[]).concat(kids).map(c=>({label:c,go:c,kind:'task'}))},
     {label:'open',items:TASK_ID.test(tid)?[{label:tid,sub:'in the Tasks tab',open:Kit.href.task(tid),kind:'task'}]:[]},
     {label:'files',items:t.path?[{label:String(t.path),doc:String(t.path)}]:[]}],
    lkCut(t.lede));
}
// the sessions that claimed a task, newest first, each once: its name and state when the dashboard holds it
function lkHolders(D,tid){
  const last=new Map();
  (D.claims.get(tid)||[]).forEach(c=>{if(c&&typeof c.session==='string'&&LK_SID.test(c.session)&&readWhen(c.at))last.set(c.session,c)});
  return [...last.values()].sort((a,b)=>Date.parse(b.at)-Date.parse(a.at)).map(c=>{
    const x=D.sessions.find(y=>String(y.short||'')===c.session);
    return {label:c.session,sub:x?[x.name&&unbidi(x.name),x.state].filter(Boolean).join(' · '):'',go:x?c.session:null,kind:'session'}});
}
// a question with answers that is not answered: why it is still open
const LK_TO_READ='open: its answers are material to read, not a reason to act';
// who gave a question's newest answer, in the kit's words
function lkAnsweredBy(a){
  if(a.foreign===true)return 'not written by the dashboard on this machine';
  if(a.by==='human')return 'the person, on the dashboard';
  return a.relayed?'the person, relayed by a session':'a session';
}
function lkFindAsk(D,aid){
  const a=D.asks.get(aid);if(!a)return null;
  const sid=a.session?String(a.session):'', ans=Array.isArray(a.answers)?a.answers:[], last=ans[ans.length-1];
  const word=a.closed?'closed':a.answered===true?'answered, not yet closed':a.blocking===true?'blocking':'open';
  const toRead=!a.closed&&a.answered!==true&&ans.length?LK_TO_READ:'';
  return lkAnswer('ask',aid,lkCut(a.question,220),
    [lkSeg2(a.type,null,'atype'),lkSeg2(word,null,word==='blocking'?'block':'pill'),lkSeg2(a.task,'task','task'),
     sid?lkSeg2(sid,'from','sid',{name:a.session_name,go:sid}):{}],
    [['type',a.type,'atype'],['state',word,word==='blocking'?'block':'pill'],['from',sid,'sid',a.session_name],['task',a.task,'task'],
     ['opened',a.opened?stamp(a.opened):''],['closed',a.closed&&a.closed.at?stamp(a.closed.at):''],
     ['recommendation',lkCut(a.rec,320)],['answer',last?lkCut(last.text,320):''],['answered by',last?lkAnsweredBy(last):''],['why open',toRead]],
    [{label:'around it',items:(a.task?[{label:String(a.task),go:String(a.task),kind:'task'}]:[]).concat(sid?[{label:sid,sub:a.session_name||'',go:sid,kind:'session'}]:[])},
     {label:'open',items:/^A[1-9][0-9]{0,5}$/.test(aid)?[{label:aid,sub:'on the Board',open:Kit.href.ask(aid),kind:'ask'}]:[]}]);
}
function lkFindSession(D,q){
  const ql=q.toLowerCase();
  let hit=D.sessions.filter(x=>String(x.short||'').toLowerCase()===ql);
  if(!hit.length)hit=/^[0-9a-f]{4,8}$/.test(ql)?D.sessions.filter(x=>String(x.short||'').toLowerCase().startsWith(ql)):[];
  if(!hit.length)hit=D.sessions.filter(x=>x.name&&String(x.name).toLowerCase()===ql);
  if(!hit.length)return null;
  if(hit.length>1)return hit.slice(0,8).map(x=>({label:String(x.short),sub:[x.name&&unbidi(x.name),x.state].filter(Boolean).join(' · '),go:String(x.short),kind:'session'}));
  const x=hit[0], sid=String(x.short||''), task=x.task&&x.task.id?String(x.task.id):'', asks=(x.asks||[]).map(a=>String(a.id));
  const ptr=x.pointer&&!x.pointer.broken?String(x.pointer.text||''):'', hp=x.helpers||{};
  // the tasks it holds, and the one of its last report
  const tids=[...new Set([task].concat(D.tasks.filter(t=>t&&(String(t.owner||'')===sid||lkStr(t.co_owners).includes(sid))).map(t=>String(t.id))).filter(Boolean))];
  // what the reading of Claude Code's files gives, when it is on
  const name=x.name?unbidi(x.name):'', title=readLine(x.title,160), model=readLine(x.model,60);
  const tk=x.tokens&&typeof x.tokens==='object'?x.tokens:{}, ctx=readCount(tk.context), kids=Array.isArray(x.children)?x.children.length:0;
  const started=readWhen(x.started), last=readWhen(x.last_active), hos=(D.naming.get(sid)||[]).slice(0,4);
  const helpers=hp.running||hp.done?`${Number(hp.running)||0} running · ${Number(hp.done)||0} done`:kids?`${kids} helper${kids===1?'':'s'}`:'';
  return lkAnswer('session',sid,title||name,
    [title?lkSeg2(name):{},lkSeg2(x.state,null,'state'),lkSeg2(tids.slice(0,3),'tasks','task'),lkSeg2(asks.slice(0,3),'questions','ask'),
     lkSeg2(ctx?`${Math.round(ctx/1000)}k ctx`:'')],
    [['session id',sid,'sid',name],['name',name],['title',title],['state',x.state,'state'],['since',x.since?stamp(x.since):''],['tasks',tids.join(', '),'task'],
     ['started',started?stamp(started):''],['last active',last?stamp(last):''],['context',ctx?`${Math.round(ctx/1000)}k tokens`:''],['model',model],
     ['questions',asks.join(', '),'ask'],['pointer',ptr],['helpers',helpers],
     ['archived',x.archived===true?'yes':'']],
    [{label:'tasks',items:tids.slice(0,6).map(t=>({label:t,sub:lkCut((D.tasks.find(y=>String(y.id)===t)||{}).title,110),go:t,kind:'task'}))},
     {label:'questions',items:asks.slice(0,6).map(a=>({label:a,sub:lkCut((D.asks.get(a)||{}).question,110),go:a,kind:'ask'}))},
     {label:'hand-offs naming it',items:hos.map(h=>({label:h.stem,sub:lkCut(h.title,110),go:h.stem,kind:'handoff'}))},
     {label:'files',items:ptr?[{label:ptr,doc:ptr}]:[]},
     {label:'open',items:LK_SID.test(sid)?[{label:sid,sub:'its card on the Board',open:'#board='+sid,kind:'session'}]:[]}]);
}
function lkFindIdea(D,slug){
  const i=D.ideas.find(x=>String(x.slug)===slug);if(!i)return null;
  const tasks=lkStr(i.tasks).concat(D.tasks.filter(t=>lkStr(t.ideas).includes(slug)).map(t=>String(t.id)));
  const ts=[...new Set(tasks)], around=[...new Set(lkStr(i.cites).concat(lkStr(i.cited_by)))].filter(x=>x!==slug);
  return lkAnswer('idea',slug,lkCut(i.title,160),
    [lkSeg2(i.status,null,'istatus'),lkSeg2(ts.slice(0,3),'tasks','task'),lkSeg2(i.latest_outcome,'last outcome')],
    [['status',i.status,'istatus'],['proposed by',i.proposed_by],['opened',i.opened],['last outcome',i.latest_outcome],
     ['outcomes',String(Number(i.outcomes)||0)],['revisit if',i.revisit_if===true?'written':''],['tasks',ts.join(', '),'task'],['file',i.path]],
    [{label:'tasks',items:ts.slice(0,8).map(t=>({label:t,sub:lkCut((D.tasks.find(x=>String(x.id)===t)||{}).title,110),go:t,kind:'task'}))},
     {label:'ideas around it',items:around.slice(0,8).map(s=>({label:s,sub:lkCut((D.ideas.find(x=>String(x.slug)===s)||{}).title,110),go:s,kind:'idea'}))},
     {label:'open',items:IDEA_SLUG.test(slug)?[{label:slug,sub:'in the Ideas tab',open:Kit.href.idea(slug),kind:'idea'}]:[]},
     {label:'files',items:i.path?[{label:String(i.path),doc:String(i.path)}]:[]}]);
}
function lkFindHandoff(D,h){
  const m=/(?:^|-)t([1-9][0-9]{0,5})(?:-|$)/.exec(h.stem), tid=m?'T'+m[1]:'', d=/^\d{4}-\d{2}-\d{2}/.exec(h.stem);
  return lkAnswer('handoff',h.stem,lkCut(h.label,160),
    [lkSeg2(d?d[0]:'','written'),lkSeg2(tid,'task','task')],
    [['written',d?d[0]:''],['task',tid,'task'],['file',h.path]],
    [{label:'tasks it names',items:tid?[{label:tid,go:tid,kind:'task'}]:[]},
     {label:'files',items:[{label:String(h.path),doc:String(h.path)}]}]);
}
function lkFindReading(D,n){
  const path=String(n.path), d=path.split('/').slice(0,-1).join('/');
  return lkAnswer('reading',n.stem,lkCut(n.title,160),[lkSeg2(d)],[['kind',d],['file',path]],[{label:'files',items:[{label:path,doc:path}]}]);
}
function lkFindDoc(D,f){
  const path=String(f.path);
  return lkAnswer('doc',path,lkCut(f.label,160),[lkSeg2(path.split('/')[0],'in')],
    [['folder',path.split('/').slice(0,-1).join('/')],['kind',f.kind],['file',path]],
    [{label:'files',items:[{label:path,doc:path}]}]);
}
// names that contain what was typed, best first, for a half-typed id or a typo
function lkCandidates(D,q){
  const ql=q.toLowerCase();if(ql.length<2)return [];
  const out=[];
  D.ideas.forEach(i=>{const s=String(i.slug);if(s.startsWith(ql))out.push([0,{label:s,sub:lkCut(i.title,110),go:s,kind:'idea'}]);
    else if(s.includes(ql))out.push([2,{label:s,sub:lkCut(i.title,110),go:s,kind:'idea'}])});
  D.handoffs.forEach(h=>{if(h.stem.includes(ql))out.push([1,{label:h.stem,sub:h.label,go:h.stem,kind:'handoff'}])});
  D.tasks.forEach(t=>{if(ql.length>=3&&String(t.title||'').toLowerCase().includes(ql))out.push([3,{label:String(t.id),sub:lkCut(t.title,110),go:String(t.id),kind:'task'}])});
  D.sessions.forEach(x=>{if(x.name&&String(x.name).toLowerCase().includes(ql))out.push([3,{label:String(x.short),sub:[unbidi(x.name),x.state].filter(Boolean).join(' · '),go:String(x.short),kind:'session'}])});
  D.reading.forEach(n=>{if(n.stem.includes(ql))out.push([4,{label:n.stem,sub:n.path.split('/').slice(0,-1).join('/'),go:n.stem,kind:'reading'}])});
  D.files.forEach(f=>{if(f.kind!=='handoff'&&f.kind!=='reading'&&String(f.path).toLowerCase().includes(ql))out.push([4,{label:String(f.path),sub:lkCut(f.label,110),doc:String(f.path)}])});
  const seen=new Set(), res=[];
  out.sort((a,b)=>a[0]-b[0]||(a[1].label<b[1].label?-1:a[1].label>b[1].label?1:0)).forEach(([,it])=>{if(!seen.has(it.label)){seen.add(it.label);res.push(it)}});
  return res.slice(0,8);
}
// what was typed, as an id: quotes, brackets, trailing marks, a folder and `.md` come off
function lkNormalize(q){
  let s=String(q||'').trim().replace(/^[`'"]+|[`'"]+$/g,'').trim().replace(/^\[\[|\]\]$/g,'').trim().replace(/[.,;:)]+$/,'');
  if(s.includes('/'))s=s.split('/').pop();
  if(/\.md$/i.test(s))s=s.slice(0,-3);
  return s.trim();
}
function lkResolveOne(D,q){
  const raw=String(q||'').trim(), s=lkNormalize(raw);
  const none={ok:false,q:raw,candidates:[],formats:LK_FORMATS};
  if(!s)return none;
  const path=raw.replace(/^\.\//,'').replace(/#.*$/,''), file=D.files.find(f=>String(f.path)===path);
  const note=file&&file.kind==='reading'?D.reading.find(n=>n.path===file.path):null;
  if(file&&path.includes('/'))return file.kind==='handoff'?lkFindHandoff(D,D.handoffs.find(h=>h.path===file.path)):note?lkFindReading(D,note):lkFindDoc(D,file);
  let m, res=null;
  if((m=/^T0*([1-9][0-9]{0,5})$/i.exec(s)))res=lkFindTask(D,'T'+m[1]);
  else if((m=/^A0*([1-9][0-9]{0,5})$/i.exec(s)))res=lkFindAsk(D,'A'+m[1]);
  if(!res){const slug=s.toLowerCase(), h=D.handoffs.find(x=>x.stem===slug), n=D.reading.find(x=>x.stem===slug);
    if(D.ideas.some(i=>String(i.slug)===slug))res=lkFindIdea(D,slug);
    else if(h)res=lkFindHandoff(D,h);
    else if(n)res=lkFindReading(D,n)}
  if(!res){const r=lkFindSession(D,s);
    if(Array.isArray(r))return {ok:false,q:raw,ambiguous:true,candidates:r};
    res=r}
  if(!res){
    const cands=lkCandidates(D,s), ql=s.toLowerCase();
    const exact=cands.filter(c=>c.label.startsWith(ql)||c.label.endsWith(ql));
    if(exact.length===1&&ql.length>=4&&(exact[0].kind==='idea'||exact[0].kind==='handoff'))return lkResolveOne(D,exact[0].label);
    return {ok:false,q:raw,candidates:cands,formats:LK_FORMATS};
  }
  res.q=raw;return res;
}
// One more read for an answer, once a look-up: the hand-offs that name a session (the server's search for its id), and
// the claims of a task (its whole answer, or the copy the Tasks tab holds). False when the answer needs none.
async function lkExtra(D,r){
  const key=r.kind+':'+r.id;
  if(!(r.kind==='session'&&LK_SID.test(r.id))&&!(r.kind==='task'&&TASK_ID.test(r.id)))return false;
  if(!LK_EXTRA.has(key))LK_EXTRA.set(key,r.kind==='session'
    ?Kit.api('/api/docsearch?q='+encodeURIComponent(r.id)).then(a=>(a&&Array.isArray(a.hits)?a.hits:[])
      .filter(h=>h&&h.kind==='handoff'&&typeof h.path==='string'&&/\.md$/.test(h.path))
      .map(h=>({stem:h.path.split('/').pop().replace(/\.md$/,''),title:h.title})),()=>{LK_EXTRA.delete(key);return []})
    :(()=>{const f=typeof TASK_FULL==='undefined'?null:ownWord(TASK_FULL,r.id);
      if(f&&f.task&&f.gen===(CURRENT||{}).generated&&Array.isArray(f.task.claims))return Promise.resolve(f.task.claims);
      return Kit.api('/api/task?id='+r.id).then(a=>a&&a.task&&Array.isArray(a.task.claims)?a.task.claims:[],()=>{LK_EXTRA.delete(key);return []})})());
  const got=await LK_EXTRA.get(key);
  (r.kind==='session'?D.naming:D.claims).set(r.id,got);
  return true;
}
// a paste often carries more than one id: when the whole text names nothing, its pieces are tried in order
async function lkResolve(q){
  const D=lkData(await lkMore());
  let r=lkResolveOne(D,q);
  if(!r.ok){
    const pieces=String(q||'').trim().split(/\s*[·•|,;]\s*|\s+/).filter(Boolean);
    if(pieces.length>1)for(const p of pieces){
      const hit=lkResolveOne(D,p);
      if(hit.ok&&(hit.kind==='task'||hit.kind==='ask'||hit.kind==='session'||p.toLowerCase()===String(hit.id).toLowerCase())){hit.q=String(q||'').trim();r=hit;break}
    }
  }
  if(r.ok&&await lkExtra(D,r)){const again=r.kind==='task'?lkFindTask(D,r.id):lkFindSession(D,r.id);
    if(again&&!Array.isArray(again)){again.q=r.q;r=again}}
  return r;
}

async function lkAsk(q){
  const n=++LK.seq;let r;
  try{r=await lkResolve(q)}
  catch(e){r={ok:false,q,candidates:[],error:'the dashboard did not answer'}}
  if(n!==LK.seq)return;                       // typed on since: this answer is for a text that is gone
  LK.res=r;LK.enterShown=LK.enter&&!r.ok;
  LK.open=r.ok?LK.keep:((r.candidates||[]).length>0||LK.enter);
  LK.enter=false;LK.keep=false;lkDraw();
}
function lkSchedule(now){
  clearTimeout(LK.timer);++LK.seq;LK.res=null;LK.open=false;LK.enterShown=false;
  const q=lkIn.value.trim();LK.q=q;lkDraw();
  if(q)LK.timer=setTimeout(()=>lkAsk(q),now?0:380);
}
function lkGo(id){lkIn.value=id;clearTimeout(LK.timer);LK.keep=LK.open;lkAsk(id)}      // the answer opens as the last one was
lkIn.addEventListener('input',()=>lkSchedule(false));
lkIn.addEventListener('paste',()=>setTimeout(()=>lkSchedule(true),0));
lkIn.addEventListener('keydown',e=>{
  if(e.key==='Enter'){e.preventDefault();
    if(LK.res&&LK.res.ok){LK.open=!LK.open;lkDraw()}else{LK.enter=true;lkSchedule(true)}}
  else if(e.key==='Escape'){e.stopPropagation();
    if(LK.open){LK.open=false;lkDraw()}else if(lkIn.value){lkIn.value='';lkSchedule(true)}else lkIn.blur()}
});
lkBar.addEventListener('click',e=>{
  const go=e.target.closest('[data-lkgo]');if(go)return;
  if(e.target.closest('.lk-it,.lkpop'))return;
  if(e.target.closest('#lk-x')){lkIn.value='';lkSchedule(true);lkIn.focus();return}
  lkIn.focus();
  if(LK.res&&LK.res.ok){LK.open=!LK.open;lkDraw()}
});
document.getElementById('lk').closest('.lkrow').addEventListener('click',e=>{
  const go=e.target.closest('[data-lkgo]');if(go){e.preventDefault();e.stopPropagation();lkGo(go.dataset.lkgo);return}
  if(e.target.closest('a[href^="#/"]')){LK.open=false;lkDraw()}
  // a session's card on the Board, opened in place
  const b=e.target.closest('a[href^="#board="]');
  if(b&&!e.metaKey&&!e.ctrlKey&&!e.shiftKey){e.preventDefault();LK.open=false;lkDraw();lkOpenCard(b.getAttribute('href').slice(7))}
});
function lkOpenCard(sid){
  if(!LK_SID.test(sid))return;
  const t=document.getElementById('tab-board');if(t.getAttribute('aria-selected')!=='true')t.click();
  if(typeof selectSession==='function'&&CURRENT&&sessById(CURRENT,sid))selectSession(sid);
}
document.addEventListener('click',e=>{if(LK.open&&!e.target.closest('.lkrow')){LK.open=false;lkDraw()}});
/* `/` goes to the look-up bar, from anywhere. On the Docs tab a second `/`, pressed in the empty bar, goes on to that
   tab's own filter; a `/` typed into a bar that has text is a character. */
document.addEventListener('keydown',e=>{
  if(e.key!=='/'||e.metaKey||e.ctrlKey||e.altKey)return;
  const el=e.target;
  if(el===lkIn){
    const f=!document.getElementById('view-docs').hidden&&document.querySelector('#view-docs .dv-filter');
    if(!lkIn.value&&f){e.preventDefault();lkIn.blur();f.focus()}
    return;
  }
  if(el&&(el.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName||'')))return;
  e.preventDefault();lkIn.focus();lkIn.select();
});
