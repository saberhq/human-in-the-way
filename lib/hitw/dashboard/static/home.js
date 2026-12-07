/* The Board: the strip of tasks in flight, the rail of session cards, the questions that need you, the flags, and one
   session's pane. */

/* ── the adapter: the kit's answers under the names the Board's code reads ── */
const SID_OK=/^[0-9a-z]{8}(?:[0-9a-z]{4})?$/, AID_OK=/^A[1-9][0-9]{0,5}$/, TID_OK=/^T[1-9][0-9]{0,5}$/,
      SLUG_OK=/^[a-z0-9][a-z0-9-]{0,99}$/;
// where an answer goes when the question's session has ended, as the server's `route` says it
const ROUTE_HOME={owner:'holder','next-pick-up':'waiting','session-closed':'closed'};
// in place of who gave an answer that neither this machine's dashboard nor its tool wrote
const FOREIGN='not written by the dashboard on this machine';
// why a question with answers, none of them one to act on, is still open
const TO_READ='open: its answers are material to read, not a reason to act';
// the closed questions, asked when a fold that shows them is opened
let CLOSED_ROWS=null;
function homeAsk(q){
  return {id:q.id,type:q.type,blocking:q.blocking===true,question:q.question,recommendation:q.rec,tid:q.task,
    task_title:q.task_title,from_id:q.session,from:q.session_name==null?q.session_name:unbidi(q.session_name),opened:q.opened,answered:q.answered===true,
    answers:Array.isArray(q.answers)?q.answers:[],route:q.route,goes_to:q.goes_to,deferred_until:q.deferred_until,
    home:q.asker_gone===true?{kind:ROUTE_HOME[q.route]||'closed',session_id:q.goes_to}:null};
}
function closedRow(q){
  const last=(Array.isArray(q.answers)?q.answers:[]).slice(-1)[0];
  return {id:q.id,type:q.type,tid:q.task,question:q.question,
    answer:last?(last.foreign===true?FOREIGN+': ':'')+String(last.text??''):null,closed:(q.closed||{}).at,
    session_id:SID_OK.test(q.session||'')?q.session:'',from:q.session_name?unbidi(q.session_name):q.session,
    names:q.session_name?[unbidi(q.session_name)]:[],label:q.session_name?unbidi(q.session_name):''};
}
Kit.adapt((s,raw)=>{
  const st=raw.state||{}, list=k=>Array.isArray(st[k])?st[k]:[];
  const cards=list('sessions').map(c=>[c,true]).concat(list('more_sessions').map(c=>[c,false])).filter(([c])=>SID_OK.test(c.short||''));
  const byShort=Object.fromEntries(cards.map(([c])=>[c.short,c]));
  // the tasks in flight, grouped by the session that holds or names each; a task nobody is on sits under no session
  const groups=new Map(), group=sid=>{if(!groups.has(sid))groups.set(sid,{session_id:sid,
    session_name:sid&&byShort[sid]&&byShort[sid].name?unbidi(byShort[sid].name):null,parked:!!(sid&&byShort[sid]&&byShort[sid].archived),tasks:[]});
    return groups.get(sid)};
  const held={};
  list('in_flight').forEach(f=>{
    const holders=[f.owner].concat(f.co_owners||[]).filter(x=>SID_OK.test(x||'')), named=(f.named_by||[]).filter(x=>SID_OK.test(x||''));
    holders.forEach(sid=>{group(sid).tasks.push({tid:f.id,claim:'live'});(held[sid]=held[sid]||[]).push(f.id)});
    named.forEach(sid=>group(sid).tasks.push({tid:f.id,claim:'named'}));
    if(!holders.length&&!named.length)group('').tasks.push({tid:f.id,claim:'none'});
  });
  s.in_flight=[...groups.values()];
  s.reads=!!(st.choices&&st.choices['reads.claude_code']===true);
  // the rail reads newest activity first; a session that has ended is inactive at once
  s.sessions=cards.map(([c,inView])=>{
    const sid=c.short, t=c.task&&typeof c.task==='object'?c.task:null, tid=t?t.id:null;
    const mine=(held[sid]||[]).slice();if(t&&t.held===true&&!mine.includes(tid))mine.unshift(tid);
    return {session_id:sid,nickname:c.name?unbidi(c.name):null,state:c.unreported===true&&c.state!=='gone'?'unreported':c.state,
      said:c.said,since:c.since,last_active:c.last,archived:c.archived===true,inactive:(!inView||c.state==='gone')&&c.archived!==true,
      empty:c.empty===true,quiet:c.quiet===true,overdue:c.overdue===true,refused:c.refused||null,expect_by:c.expect_by,
      waiting_on:c.waiting_on,background:Number(c.background)||0,helpers:c.helpers||{},pointer:c.pointer||null,
      tid,tids:tid?[tid]:[],claimed_tids:mine,reading:s.reads,
      on_task:t?{id:tid,text:t.title||'',plain:t.plain||'',lede:t.lede||''}:null,...readOf(c,s.reads)};
  }).map((x,i)=>[x,i]).sort((a,b)=>(+parseTs(lastAt(b[0]))||0)-(+parseTs(lastAt(a[0]))||0)||a[1]-b[1]).map(([x])=>x);
  s.asks=list('needs_you').concat(list('notes')).filter(q=>AID_OK.test(q.id||'')).map(homeAsk);
  s.asks_deferred=list('deferred').filter(q=>AID_OK.test(q.id||'')).map(homeAsk);
  const types={};list('in_flight').forEach(f=>{if(taskType(f.type))types[f.id]=f.type});
  s.in_flight.forEach(g=>g.tasks.forEach(t=>Object.assign(t,flightLine(g,t,s,types))));
  s.archive=CLOSED_ROWS||[];
  s.closed_total=Number.isInteger(st.closed)&&st.closed>=0?st.closed:null;
  s.flags=homeFlags(s,raw);
  // every task by id, for the tokens' titles, until a view with the whole task list provides its own
  if(!s.ledger||!s.ledger.tasks){
    const plain={};cards.forEach(([c])=>{if(c.task&&c.task.plain)plain[c.task.id]=c.task.plain});
    s.ledger=Object.assign({},s.ledger,{tasks:{rows:((raw.tasks||{}).tasks||[]).map(t=>({id:t.id,text:t.title,flag:t.status,
      section:t.priority,plain:plain[t.id]||'',lede:t.lede||'',type:taskType(t.type)}))}});
  }
});
/* What the dashboard's server read of a session's own Claude Code records, when the person lets it: its title and
   model as one line each, its token counts, its first and last turn, one row per helper; nothing while the choice is
   off. Every string is text from outside the kit, cleaned here and escaped where it is drawn. */
const READ_KEYS=['title','model','tokens','started','last_active','children'], READ_LINE=120;
function readOf(c,reads){
  if(!reads||!READ_KEYS.some(k=>c[k]!==undefined&&c[k]!==null))return {read:false};
  const t=c.tokens&&typeof c.tokens==='object'?c.tokens:null, ctx=t?readCount(t.context):null, total=t?readCount(t.total):null;
  return {read:true,title:readLine(c.title,READ_LINE)||null,model:readLine(c.model,READ_LINE)||null,
    tokens:ctx!=null||total!=null?{context:ctx,total,subagents:readCount(t.subagents)||0,window:readCount(t.window)||null,
      used_pct:readPct(t.used_pct),hot:t.hot===true}:null,
    started:readWhen(c.started),spoke:readWhen(c.last_active),
    children:(Array.isArray(c.children)?c.children:[]).filter(k=>k&&typeof k==='object'&&readLine(k.id,64)).map(helperOf)};
}
// a session's newest activity: the kit's last record of it, or its record's last turn where that was read and is newer
function lastAt(x){const a=x.last_active, b=x.read?x.spoke:null;return b&&+parseTs(b)>(+parseTs(a)||0)?b:(a||b||null)}
const HELPER_END=['finished','failed','stopped'];
function helperOf(k){
  return {id:readLine(k.id,64),depth:1,via:'subagent',agent_type:readLine(k.agent_type,60)||null,state:k.state==='running'?'running':'returned',
    end:HELPER_END.includes(k.end)?k.end:null,opened:readWhen(k.opened),stopped:readWhen(k.stopped),model:readLine(k.model,READ_LINE)||null,
    tokens:readCount(k.tokens),tool_uses:readCount(k.tool_uses),failed:readCount(k.failed),duration_ms:readCount(k.duration_ms)};
}
/* A line of a session's in-flight table: the open questions on the task as what blocks it; the session's helpers under
   the task it is on, one row each where its records were read, counted from the kit's own helper records where not;
   the newest of these and of the session's last record as its last activity. */
function flightLine(g,t,s,types){
  const x=g.session_id?(s.sessions||[]).find(x=>x.session_id===g.session_id):null;
  const asks=(s.asks||[]).filter(a=>a.tid===t.tid&&a.type!=='fyi');
  const own=x?(g.tasks.some(o=>o.tid===x.tid)?x.tid:((g.tasks.find(o=>o.claim==='live')||g.tasks[0]||{}).tid)):null;
  const mine=!!x&&own===t.tid, kids=mine&&x.read?x.children||[]:[], h=mine?x.helpers||{}:{};
  const run=mine?(x.read?kids.filter(k=>k.state==='running').length:Number(h.running)||0):0;
  const done=mine?(x.read?kids.length-run:Number(h.done)||0):0;
  const items=kids.map(k=>({via:'subagent',agent_type:k.agent_type,state:k.state,end:k.end,what:k.id,
    duration_ms:k.duration_ms,tokens:k.tokens,when:k.stopped||k.opened}));
  const last=[x&&x.last_active].concat(asks.map(a=>a.opened),items.map(i=>i.when)).filter(v=>parseTs(v))
    .sort((a,b)=>parseTs(a)-parseTs(b)).pop()||null;
  return {type:types[t.tid]||null,blockers:asks.map(a=>({kind:'ask',id:a.id,text:a.question||''})),blocked:asks.some(a=>a.blocking),
    running:{subagents:run},finished:done,items,last};
}
// The files answer (`/api/session/files`): each file's path as text, its kind from a fixed list, its counts as numbers,
// and its place in Docs only when the Docs view lists that very path.
const FILE_KINDS=['handoff','idea','task','reading','doc','code','data','file'];
const FILE_DOC=/^[A-Za-z0-9_][\w .\/-]*$/;
const docOk=p=>typeof p==='string'&&p.length<=1024&&FILE_DOC.test(p)&&!/(^|\/)\.\.?(\/|$)/.test(p);
function fileOf(f){
  const path=readLine(f.path,1024);
  return {path,kind:FILE_KINDS.includes(f.kind)?f.kind:'file',doc:docOk(f.doc)&&f.doc===f.path?f.doc:null,
    reads:readCount(f.reads)||0,covered:readCount(f.covered),total:readCount(f.total),img:f.img===true,
    edits:readCount(f.edits)||0,writes:readCount(f.writes)||0,plus:readCount(f.plus)||0,minus:readCount(f.minus)||0,
    shell:readCount(f.shell)||0,last:readWhen(f.last)};
}
// The log answer (`/api/session/log`): the entries of the kinds the log draws, their words cleaned, each call's file
// named as the files answer names it. `prev` is the log already drawn, when this page is the one before it.
const LOG_KINDS=['prompt','prose','tools','compact','child'], LOG_TEXT=20000;
function callOf(c,byPath){
  const path=readLine(c.path,1024), f=path?byPath.get(path):null;
  const out={name:readLine(c.name,80)||'tool',note:readLine(c.note,READ_LINE),cmd:readLine(c.cmd,400),agent:readLine(c.agent,60)};
  if(path)Object.assign(out,{path,kind:f?f.kind:'file',doc:f?f.doc:null});
  ['lines','start','total','plus','minus'].forEach(k=>{const v=readCount(c[k]);if(v!=null)out[k]=v});
  ['img','created','error','interrupted','bg'].forEach(k=>{if(c[k]===true)out[k]=true});
  return out;
}
function entryOf(e,sid,byPath){
  const kind=e.kind, base={t:readWhen(e.t),kind,sid,more:e.more===true};
  if(kind==='prompt'||kind==='prose')return Object.assign(base,{text:readText(e.text,LOG_TEXT)});
  if(kind==='compact')return Object.assign(base,{text:readText(e.text,60000),trigger:e.trigger==='manual'||e.trigger==='auto'?e.trigger:null,
    pre:readCount(e.pre),post:readCount(e.post)});
  if(kind==='tools'){const calls=(Array.isArray(e.calls)?e.calls:[]).filter(c=>c&&typeof c==='object').map(c=>callOf(c,byPath));
    return Object.assign(base,{n:Math.max(readCount(e.n)||0,calls.length),calls})}
  const id=readLine(e.id,64);
  return Object.assign(base,{id,via:'subagent',agent:readLine(e.agent,60),what:readLine(e.what,READ_LINE)||id,
    n:readCount(e.n)||0,failed:readCount(e.failed)||0,state:e.state==='running'?'running':'returned',
    end:HELPER_END.includes(e.end)?e.end:null,calls:[]});
}
function logOf(sid,lg,fl,prev){
  const files=prev?prev.files:(Array.isArray((fl||{}).files)?fl.files:[]).filter(f=>f&&typeof f==='object'&&readLine(f.path,1024)).map(fileOf);
  const byPath=new Map(files.map(f=>[f.path,f]));
  const page=(Array.isArray((lg||{}).entries)?lg.entries:[]).filter(e=>e&&typeof e==='object'&&LOG_KINDS.includes(e.kind)&&(e.kind!=='child'||readLine(e.id,64)))
    .map(e=>entryOf(e,sid,byPath));
  const before=Number.isInteger(lg.before)&&lg.before>0?lg.before:null;
  // `total` counts the log up to this page's end, so what lies before the page is the total less the page
  const earlier=Number.isInteger(lg.total)&&lg.total>=page.length?lg.total-page.length:null;
  return {sid,as_of:readWhen(lg.as_of),entries:prev?page.concat(prev.entries):page,more:lg.more===true&&before!=null,before,earlier,
    paged:!!prev,files,files_more:prev?prev.files_more:!!(fl&&fl.more===true),where:prev?prev.where:whereOf(lg.where)};
}
// `where`: the session's newest "Where we are", its words cleaned and capped, with the time of its reply
const WHERE_TEXT=4000;
function whereOf(w){const text=w&&typeof w==='object'?readText(w.text,WHERE_TEXT).trim():'';
  return text?{text,ts:readWhen(w.ts)}:null}

// The kit's own checks as flags: the installed kit beside the project, file problems, refused or missing reports,
// late sessions, the records' state.
const FLAG_VERSION=/^(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})$/;
function kitFlags(k){
  const out=[], v=FLAG_VERSION.test(k.version||'')?k.version:'', pv=FLAG_VERSION.test(k.project_version||'')?k.project_version:'';
  const how=`${Kit.handle()||'the tool'} --version shows how to update the plugin, in your own terminal`;
  if(k.behind===true&&v&&pv)out.push({checker:'kit',text:`this project was set up with the kit's ${esc(pv)}, older than the installed ${esc(v)}: /setup in a session shows what it would bring up to date, and changes nothing before your yes`});
  if(k.ahead===true&&v&&pv)out.push({checker:'kit',text:`this project was set up with the kit's ${esc(pv)}, newer than the installed ${esc(v)}; ${how}`});
  const age=Number(k.age_days);
  if(k.old===true&&Number.isInteger(age)&&age>0)out.push({checker:'kit',text:`the installed kit was released ${esc(Math.floor(age*12/365.25+0.5))} months ago, and it never checks for newer releases itself; ${how}`});
  return out;
}
function homeFlags(s,raw){
  const out=[], st=raw.state||{}, store=st.store||{};
  if(st.kit&&typeof st.kit==='object')out.push(...kitFlags(st.kit));
  const files=(rows,kind,key,checker,folder,answer)=>{
    const bad=rows.filter(r=>Array.isArray(r.problems)&&r.problems.length), n=bad.reduce((a,r)=>a+r.problems.length,0);
    if(n)out.push({checker,header:true,text:`${n} problem${n>1?'s':''} in ${bad.length} ${folder} file${bad.length>1?'s':''}`});
    bad.forEach(r=>r.problems.forEach(p=>out.push({checker,kind,id:r[key],text:'its file:',detail:p})));
    ((answer||{}).problems||[]).forEach(p=>out.push({checker,text:`the ${folder} folder:`,detail:p}));
  };
  files(((raw.tasks||{}).tasks)||[],'task','id','tasks','task',raw.tasks);
  files(((raw.ideas||{}).ideas)||[],'idea','slug','ideas','idea',raw.ideas);
  s.sessions.filter(x=>!x.empty).forEach(x=>{
    if(x.refused)out.push({checker:'sessions',kind:'session',id:x.session_id,text:`its report of ${whenAt(x.refused.at)} was refused:`,detail:x.refused.text||''});
    if(x.state==='unreported')out.push({checker:'sessions',kind:'session',id:x.session_id,text:'has never sent its three lines'});
    if(x.overdue)out.push({checker:'sessions',kind:'session',id:x.session_id,text:`said it would be back by ${stamp(x.expect_by)}`});
  });
  if(store.state==='off'||store.state==='paused')out.push({checker:'records',text:store.state==='off'?'the records are off in this folder':'the records are paused: nothing is saved'});
  const k=Number(store.skipped_lines)||0;
  if(k>0)out.push({checker:'records',text:`${k} line${k>1?'s':''} of the records could not be read and ${k>1?'were':'was'} skipped`});
  return out;
}

/* ── a session, by its id: the id is the token, its name on the hover ── */
const tokSess = (name, id, title) => id && SID_OK.test(id) ? sessWho(id, name, title)
  : name ? tok(name, 'sess', id || name, title || (id ? name + ' · ' + id : name))
  : '<span class="dim">—</span>';

// a token count, short: 950, 41k, 1.25M
function kt(n){if(n==null)return '—';if(n<1000)return String(n);if(n<1e6)return (n/1e3).toFixed(n<1e4?1:0)+'k';return (n/1e6).toFixed(2)+'M'}
// The context in use is the number that says when to compact or start fresh, so it is the one on the card's face.
function tokens(t){const win=t.window?`/${kt(t.window)}`:'';const pct=t.used_pct!=null?` (${Math.round(t.used_pct)}%)`:'';
  return `<span class="tk${t.hot?' hot':''}" title="${t.context} tokens in the window${t.window?` of ${t.window}${pct}`:''}${t.total!=null?`, ${t.total} spent`:''}">${'<b>'+kt(t.context)+'</b>'}${win}<span class="u">ctx</span></span>`}
// The spend, on the card's second line under the context: a helper's spend is counted in it.
function spentCell(t){
  if(!t||t.total==null)return '<span class="tk sp"></span>';
  return `<span class="tk sp" title="${t.total} tokens spent over the whole session${t.subagents?`, ${t.subagents} helper${t.subagents>1?'s':''} inside`:''}"><b>${kt(t.total)}</b><span class="u">spent</span></span>`}
// what the session waits on, until when, and what it left running in the background
function backgroundLine(x){const bg=x.background||0;if(!x.waiting_on&&!bg)return '';
  return `<dt>waiting on</dt><dd${x.overdue?' class="warn"':''} title="what its last report said it waits on, and when it expected to be back">${x.waiting_on?esc(x.waiting_on):'<span class="dim">nothing</span>'}${x.expect_by?` <span class="dim">· until</span> ${esc(whenAt(x.expect_by))}`:''}${x.overdue?' · overdue':''}${bg?` <span class="dim">·</span> ${bg} <span class="dim">in the background</span>`:''}</dd>`}
// The model, as a chip: family letter and version (`O4.1`, `S4.5`), the full name in the title.
function modelShort(m){if(!m)return '';const s=String(m).replace(/^claude-/,'').replace(/\[1m\]$/,'').replace(/-\d{8}$/,'');
  const mm=/^([a-z]+)-?([\d.-]*)/i.exec(s);if(!mm)return s.slice(0,4);
  return mm[1][0].toUpperCase()+(mm[2]||'').replace(/-/g,'.').replace(/\.$/,'')}
const KIND_GROUP={idea:'ideas',reading:'reading',doc:'docs',code:'code',data:'data'};
// Working on, the documents first: the file the session pointed at, under its kind; its code and data behind one fold.
const WK_SHOWN=['handoff','task','idea','reading','doc'], WK_FOLD=['code','data'];
const WK_GROUP=Object.assign({},KIND_GROUP,{handoff:'hand-offs',task:'tasks'});
// a file's kind as the files answer names it, else as the task and idea answers list it; a pointer into `handoffs/`
// is a hand-off; any other file a document
const wkKind=r=>{const f=LOG&&LOG.sid===r.sid?(LOG.files||[]).find(f=>f.path===r.path):null;
  if(f&&WK_SHOWN.concat(WK_FOLD).includes(f.kind))return f.kind;
  const raw=Kit.raw||{}, at=rows=>(Array.isArray(rows)?rows:[]).some(x=>x&&x.path===r.path);
  if(at(((raw.tasks||{}).tasks)))return 'task';
  if(at(((raw.ideas||{}).ideas)))return 'idea';
  if(at(((raw.ideas||{}).reading)))return 'reading';
  return /(^|\/)handoffs\//.test(r.path||'')?'handoff':'doc'};
// the file the session pointed at, as a reference: only one that names a file the Docs view can open
function pointerRefs(x){const p=x.pointer;if(!p||!p.text||p.broken)return [];
  const [path,sec]=String(p.text).split('#');
  return /^[A-Za-z0-9_][\w./-]*\.md$/.test(path)&&!/(^|\/)\.\.?(\/|$)/.test(path)?[{id:path,path,label:path,sec:sec||null,sid:x.session_id}]:[]}
const DOC_HERE='click to read it here · ⌘-click for a new tab';
function wkTok(e){const k=['idea','handoff'].includes(e.kind)?e.kind:'doc';
  return `<a class="tok ent ent-${k}" href="${esc(Kit.href.doc(e.path))}" data-path="${esc(e.path)}"${e.secs.length===1?` data-sec="${esc(e.secs[0])}"`:''} title="${esc(e.path+' · '+DOC_HERE)}">${esc(e.label)}</a>`}
function workingBlock(x){
  const by=new Map();
  for(const r of pointerRefs(x)){
    const e=by.get(r.id)||Object.assign({},r,{kind:wkKind(r),secs:[]});
    if(r.sec&&!e.secs.includes(r.sec))e.secs.push(r.sec);
    by.set(r.id,e);
  }
  if(!by.size)return '';
  const of=k=>[...by.values()].filter(e=>e.kind===k);
  const grp=([k,v])=>`<div class="fg"><span class="fk k-${k}">${WK_GROUP[k]||k}</span><div class="fl">${
    v.map(e=>`<div>${wkTok(e)}${e.secs.length?`<span class="sec"> §${e.secs.map(esc).join(' · §')}</span>`:''}</div>`).join('')}</div></div>`;
  const shown=WK_SHOWN.map(k=>[k,of(k)]).filter(g=>g[1].length), folded=WK_FOLD.map(k=>[k,of(k)]).filter(g=>g[1].length);
  const key='wk:'+(x.session_id||''), open=OPEN.has(key);
  const fold=folded.length?`<button class="fold aside" data-cxfold="${esc(key)}" title="${open?'fold them away':'the code and data files it pointed at'}">${open?'▾':'▸'} ${folded.map(([k,v])=>`${v.length} ${k}`).join(' · ')}</button>`:'';
  const body=shown.map(grp).join('')+(open?folded.map(grp).join(''):'');
  return `<div class="sh"><span>working on</span>${fold}</div>${body?`<div class="files2">${body}</div>`:''}`;
}
/* What the session is on, and where it stands: each task it holds by id, title and type; under them the "Where we
   are" of the session's newest reply that has one (the log's `where`, which arrives a moment after the card opens).
   Until it arrives, or for a session that never wrote one, the first task's plain words from its file stand in, and
   the line above the text says which of the two it is. Three lines until clicked. */
function onBlock(x){
  const tids=headTids(x).filter(t=>t&&(TASKS[t]||(x.on_task&&x.on_task.id===t)));
  const heads=tids.map(t=>{const d=TASKS[t]||{text:x.on_task.text};
    return `<div class="onh">${tokT(t)}<span class="ont" title="${esc(d.text||'')}">${esc(d.text||'')}</span>${d.type?`<span class="type">${esc(d.type)}</span>`:''}</div>`}).join('');
  const w=whereHtml(x);
  return heads||w?`<div class="onx">${heads}<div class="where" data-where="${esc(x.session_id||'')}">${w}</div></div>`:'';
}
// a task's plain words and first paragraph, from the task list or, for the card's own task, from the card
function taskWords(x,tid){const d=TASKS[tid]||{}, o=x.on_task&&x.on_task.id===tid?x.on_task:{};
  return {plain:d.plain||o.plain||'',lede:d.lede||o.lede||''}}
function whereHtml(x){
  const sid=x.session_id||'', key='rf:'+sid, open=OPEN.has(key);
  const w=LOG&&LOG.sid===sid&&LOG.where&&LOG.where.text?LOG.where:null;
  const tid=headTids(x).find(t=>t&&(TASKS[t]||(x.on_task&&x.on_task.id===t))), d=tid?taskWords(x,tid):null;
  const txt=w?w.text:d?(d.plain||d.lede||''):'';
  if(!txt)return '';
  const src=w?`where we are · its reply of ${whenAt(w.ts)}`
    :d.plain?`${tid} in plain words · from the task file${LOG&&LOG.sid===sid?'; this session has written no “where we are” yet':''}`
    :`${tid}'s first paragraph · its task file has no plain words yet`;
  return `<div class="rfsrc">${esc(src)}</div><div class="rf${open?' open':''}" data-rf="${esc(key)}" title="${open?'click to fold it to three lines':'click to read all of it'}">${
    txt.split(/\n\s*\n/).map(q=>`<p>${replyMd(q)}</p>`).join('')}</div>`;
}
// the open card's "where we are", again, once its session's log has arrived
function renderWhere(sid){
  const el=SID_OK.test(sid||'')?document.querySelector(`#sessions-cards .card.open .where[data-where="${sid}"]`):null;
  const x=el&&(CURRENT.sessions||[]).find(x=>x.session_id===sid);
  if(x)paint(el,whereHtml(x));
}
// the file the session pointed at: a link into Docs when it names one there, struck through when it names nothing
function pointerLine(x){const p=x.pointer;if(!p||!p.text)return '';
  const path=String(p.text).split('#')[0], ok=!p.broken&&/^[A-Za-z0-9_][\w./-]*\.md$/.test(path)&&!/(^|\/)\.\.?(\/|$)/.test(path);
  const t=p.broken?'it names no file':DOC_HERE;
  return `<dt>pointer</dt><dd>${ok?`<a class="tok ent ent-doc" href="${esc(Kit.href.doc(path))}" data-path="${esc(path)}" title="${esc(t)}">${esc(p.text)}</a>`
    :`<span class="tok ent${p.broken?' broken':''}" title="${esc(t)}">${esc(p.text)}</span>`}</dd>`}

// A session, named the way the cards name it: the id first (it never changes), its name on the hover; a click copies it.
function sessWho(id,name,title,aka,o={}){
  if(!id&&!name)return '<span class="dim">—</span>';
  const tt=[title?`“${title}”`:null,id,name].filter(Boolean).join(' · ');
  if(!id)return `<span data-copy="${esc(name)}">${tok(name,'sess',name,tt+' · click to copy')}</span>`;
  const nm=name&&o.withName, copy=`${id.slice(0,8)}${nm?' · '+name:''}`;
  return `<span data-copy="${esc(copy)}"><span class="tok sess sid" data-id="${esc(id)}" title="${esc(tt)} · click to copy">${esc(id.slice(0,8))}</span>${nm?` <span class="dim">•</span> <span class="snm" title="${esc(tt)} · click to copy">${esc(name)}</span>`:''}</span>`;
}

/* ── the session states, and what each means ── */
const STATE_WHY={
  running:'its last record was a prompt, or a report that said running',
  waiting:'it said it waits on something outside itself',
  idle:'its turn ended with nothing of its own running',
  returned:'finished a unit of work and handed it back',
  unreported:'live in this folder but has never sent its three lines',
  gone:'the session ended',
  archived:'archived from the dashboard — set aside until it stirs again'};
// the state as a class, from a fixed list
const STATE_CLS=['running','waiting','idle','returned','unreported','gone'];
// how long a session rests idle before its state word turns amber
const LONG_IDLE_MS=3*3600e3;

/* ── Needs you. A chip per task filters the rows, several at once, remembered on this device; a task whose questions
      have all closed stops filtering on its own. `snooze` puts a decision or a review off for 4 h, a day or three
      days; it leaves the list and the tab count until then and comes back by itself, and the `snoozed` chip lists
      what is put off, each with a `wake`. A note (fyi) has `seen` and nothing else. ── */
const ASK_T=new Set();try{const v=JSON.parse(localStorage.getItem(KIT_KEY+'board.askt')||'[]');
  if(Array.isArray(v))v.forEach(t=>{if(typeof t==='string')ASK_T.add(t)})}catch(e){}
let ASK_SNOOZED=false;
function saveAskT(){try{localStorage.setItem(KIT_KEY+'board.askt',JSON.stringify([...ASK_T]))}catch(e){}}
const askKey=a=>a.tid||'—';
// `in 18h 20m`: how long until a snoozed question comes back
function inTxt(iso,now=Kit.now()){const d=parseTs(iso);if(!d)return '—';const m=Math.max(0,Math.round((d-now)/60e3));
  if(m<60)return 'in '+m+' min';const h=Math.floor(m/60);if(h<24)return 'in '+h+'h '+pad(m%60)+'m';return 'in '+Math.floor(h/24)+'d '+(h%24)+'h'}
const SNOOZE_HOURS=[[4,'4 h'],[24,'1 day'],[72,'3 days']];
// where a question goes when its session has ended, said before the question
function homeTag(a){
  if(a.answered)return `<span class="ahome" title="${esc(answeredWhy(a))}">answered ·</span> `;
  const h=a.home;if(!h)return '';
  const why='its session has ended';
  if(h.kind==='holder')return `<span class="ahome" title="${esc(why)}; ${esc(h.session_id)} holds ${esc(a.tid)} now: an answer typed here goes to it">with ${esc((h.session_id||'').slice(0,8))} ·</span> `;
  if(h.kind==='waiting')return `<span class="ahome" title="${esc(why)} and no session holds ${esc(a.tid)}: an answer typed here is kept for the next session that picks the task up">waits for ${esc(a.tid)}'s next session ·</span> `;
  return `<span class="ahome" title="${esc(why)} and the question names no task: an answer typed here stays unread">session closed ·</span> `;
}
function answeredWhy(a){return `it holds an answer to act on; it stays open until its session closes it · ${routeWord(a)}`}
// where an answer to this question goes now
function routeWord(a){
  if(a.route==='asker')return `an answer goes to ${String(a.goes_to||a.from_id||'').slice(0,8)}`;
  if(a.route==='owner')return `its session has ended: an answer goes to ${String(a.goes_to||'').slice(0,8)}, which holds ${a.tid}`;
  if(a.route==='next-pick-up')return `its session has ended: an answer waits for ${a.tid}'s next session`;
  return 'its session has ended and it names no task: an answer stays unread';
}
// whether an answer has reached its session
const TOLD={yes:'told to its session',no:'not yet told to its session'};
// one answer on the question, with who gave it and whether its session has been told
function answerLine(x){
  const sid=String(x.session||'').slice(0,8);
  const who=x.foreign===true?FOREIGN:x.by==='human'?'yours, on the dashboard':x.relayed===true?(sid?`yours, relayed by ${sid}`:'yours, relayed by a session'):(sid?`given by ${sid}`:'given by a session');
  const told=x.told===true?' · '+TOLD.yes:x.told===false?' · '+TOLD.no:'';
  return `<div class="opts">answer · ${esc(who)} · ${esc(whenAt(x.at))}${esc(told)}: <b>${esc(x.text)}</b></div>`;
}
const PILL_TYPE=['decision','review','fyi'];
function askRow(a,held,inPane){
  const acts=held
    ?`<button class="dismiss" data-defer="${esc(a.id)}" data-hours="0" title="back on the list now">wake</button>`
    // one button a row: a note is closed with `seen`, and anything that wants an answer can only be put off
    :a.type==='fyi'?`<button class="dismiss" data-dismiss="${esc(a.id)}" title="close it — a note wants nothing from you">seen</button>`
     :`<button class="dismiss" data-snooze="${esc(a.id)}" title="put it off for 4 hours, a day or three days — off the list and the tab count until then; it comes back on its own">snooze</button>`;
  return `
    <div class="row ask ${a.blocking?'is-blocking':''} ${held?'is-held':''} ${OPEN.has(a.id)?'open':''}" data-open="${esc(a.id)}">
      <span><span class="caret">▸</span>${tok(a.id,'ask')}</span>
      <span>${a.blocking?'<span class="pill block">blocking</span>':`<span class="pill type-${PILL_TYPE.includes(a.type)?a.type:'review'}">${esc(a.type)}</span>`}</span>
      ${tokSess(a.from, a.from_id)}
      ${tokT(a.tid)}
      <div class="body">
        <div class="q" title="${esc(a.question)}${a.recommendation?'\n\nrec: '+esc(a.recommendation):''}">${homeTag(a)}${esc(a.question)}</div>
        <div class="detail">
          ${a.recommendation?`<div class="rec">${esc(a.recommendation)}</div>`:''}
          ${a.answers.map(answerLine).join('')}${a.answers.length&&!a.answered?`<div class="opts">${esc(TO_READ)}</div>`:''}
          <div class="opts">${a.from_id&&!inPane?`<button class="lnk" data-gosess="${esc(a.from_id)}" title="this session: its card open in the rail, its other questions beside it">its session ›</button> · `:''}${a.type==='fyi'?'fyi · no reply needed':`${esc(a.type)} · ${esc(routeWord(a))}`}</div>
          ${a.type!=='fyi'&&!held?`<div class="answer">
            <input class="ansin" data-answer="${esc(a.id)}" placeholder="what you decided · enter to send it">
            <button class="dismiss" data-dismiss="${esc(a.id)}" title="close it with no answer on record — for a question that has gone stale or moot">close unanswered</button>
          </div>`:''}
        </div>
      </div>
      <span class="acts">${acts}</span>
      <span class="meta age num" title="${held?'back '+esc(stamp(a.deferred_until)):'opened '+esc(stamp(a.opened))}">${held?inTxt(a.deferred_until):ago(a.opened)}</span>
    </div>`;
}
function renderAsks(s){
  const el=document.getElementById('asks-rows'), aside=document.getElementById('asks-aside'), chips=document.getElementById('asks-chips');
  const all=s.asks||[], held=s.asks_deferred||[];
  // the task chips sit on the strip above the rail: one pick filters these rows and the rail's cards together
  const on=tidsOn(s);
  const pick=a=>!on.length||on.includes(askKey(a));
  const shown=all.filter(pick), heldShown=held.filter(pick);
  // `seen all fyi`: one click closes the notes in view as seen; the chip carries their ids and counts them
  const fyis=shown.filter(a=>a.type==='fyi');
  paint(chips,(held.length?`<button class="chip snz${ASK_SNOOZED?' on':''}" data-asksnz="1" title="${esc(ASK_SNOOZED?'hide the snoozed questions':'show the questions you snoozed: each comes back on its own, or wake it now')}">snoozed<b>${held.length}</b></button>`:'')
    +(fyis.length&&!SHUT.has('asks')?`<button class="chip seen" data-seenall="${esc(fyis.map(a=>a.id).join(' '))}" title="close the ${fyis.length} open fyi${fyis.length===1?'':'s'} listed below as seen — a note wants nothing from you${on.length?' (only those on the tasks picked above)':''}">seen all fyi<b>${fyis.length}</b></button>`:''));
  const blocking=shown.filter(a=>a.blocking).length;
  paint(aside,all.length?`<b>${shown.length}</b>${on.length?` of ${all.length}`:''} open · <b>${blocking}</b> blocking`:'');
  ASKS_SHOWN=shown.map(a=>a.id);
  setFoldGlyph('asks',shown.some(a=>OPEN.has(a.id)));
  const heldHtml=ASK_SNOOZED&&heldShown.length?`<div class="snzhd">snoozed · each comes back on its own</div>`+heldShown.map(a=>askRow(a,true)).join(''):'';
  paint(el,(shown.length?shown.map(a=>askRow(a,false)).join('')
    :`<div class="empty">${all.length?'no open question on the tasks picked above':'nothing waits on you'}</div>`)+heldHtml+closedAsks(s,pick));
}
/* The questions already dealt with, newest first, grouped by the session that raised them. A group that names a
   session opens that session's pane. */
let ASK_CLOSED=false;
function closedAsks(s,pick){
  const a=(s.archive||[]).filter(x=>pick({tid:x.tid}));
  // the count is the state's own until a task is picked, and the fetched list's once one is
  const k=tidsOn(s).length&&CLOSED_ROWS?a.length:s.closed_total!=null?s.closed_total:CLOSED_ROWS?a.length:null;
  if(k===0)return '';
  const n=k!=null?`the ${k} closed`:'the closed';
  const head=`<div class="snzhd"><button class="lnk" data-askclosed="1" title="every question already answered and closed, seen or closed unanswered, grouped by the session that raised it">${ASK_CLOSED?'hide':'show'} ${n}</button></div>`;
  if(!ASK_CLOSED)return head;
  if(!CLOSED_ROWS)return head+'<div class="empty">asking for the closed questions…</div>';
  if(!a.length)return head;
  const groups=new Map();
  for(const x of a){const k=x.session_id||x.from||'—';
    if(!groups.has(k))groups.set(k,{names:x.names||[],label:x.label||x.from,sid:x.session_id,rows:[]});
    groups.get(k).rows.push(x)}
  return head+[...groups.values()].map(g=>`<div class="arcgrp"><div class="hd">${g.sid
      ?`<button class="lnk" data-gosess="${esc(g.sid)}" title="this session's pane"><b class="sid" title="${esc(g.names.length?g.names[g.names.length-1]:g.label||'')}">${esc(g.sid.slice(0,8))}</b> ›</button>`
      :`<span class="dim">${esc(g.label||'—')}</span>`}<span class="meta">${g.rows.length} closed</span></div>${g.rows.map(arcRow).join('')}</div>`).join('');
}
// Asks for every question, keeps the closed ones, and draws the Board again with them.
async function loadClosed(){
  try{const r=await Kit.api('/api/asks');
    CLOSED_ROWS=((r&&r.asks)||[]).filter(q=>q.open===false&&AID_OK.test(q.id||'')).map(closedRow)}
  catch(err){CLOSED_ROWS=CLOSED_ROWS||[];toast(Kit.sentence(err&&err.code))}
  if(CURRENT){CURRENT.archive=CLOSED_ROWS;renderHome(CURRENT)}
}

// The helper's kind in a word: a general-purpose helper as `general`, any other kind by its own name.
const AGENT_WORD={'general-purpose':'general','workflow-subagent':'agent','claude-code-guide':'guide','statusline-setup':'status line',
  explore:'explorer',plan:'planner'};
const agentWord=a=>!a?'agent':(AGENT_WORD[String(a).toLowerCase()]||String(a).toLowerCase());
// the last two parts of a path: a narrow cell clips from the right, and the file's name is the half worth reading
const tailPath=p=>{const q=String(p).replace(/\/+$/,'').split('/');
  return q.length>2?'…/'+q.slice(-2).join('/'):q.join('/')};
// how long a helper ran and what it spent: `4m 18s · 6.0k tokens`
function durTxt(ms){if(!ms)return '';const s=Math.floor(ms/1000);return s<60?s+'s':s<3600?Math.floor(s/60)+'m '+pad(s%60)+'s':Math.floor(s/3600)+'h '+pad(Math.floor(s%3600/60))+'m'}
function costOf(x){return [durTxt(x.duration_ms),x.tokens?kt(x.tokens)+' tokens':''].filter(Boolean).join(' · ')}

/* ── in flight, inside a session's card: one line per task the session holds or names -- what runs under it, what
      blocks it, when it last moved -- and a click on a line lists the helpers under it. ── */
function underIt(t){
  const r=t.running||{}, run=[];
  if(r.subagents)run.push(`${r.subagents} agent${r.subagents===1?'':'s'}`);
  const rest=[t.finished?`${t.finished} finished`:''].filter(Boolean).join(' · ');
  const bits=[run.length?`<span class="run">${run.join(' · ')} running</span>`:'',rest?`<span class="dim">${rest}</span>`:''].filter(Boolean);
  return bits.length?bits.join(' <span class="dim">·</span> '):'<span class="dim">—</span>';
}
function endWhy(x){return x.end?'how it ended, as the kit\'s helper records say it':''}
const QI_CLS=['running','returned','finished','failed','stopped'];
function flightItem(i,g){
  const kind=agentWord(i.agent_type);
  // a finished helper says how it ended and what it cost
  const state=i.state==='returned'&&i.end?i.end:i.state;
  const cost=costOf(i);
  const what=(i.what||'')+(cost?' · '+cost:'');
  // its kind under the task, its state and what it did under the next two, its clock under the last
  return `<div class="qitem"><span class="k" title="${esc([i.via,i.agent_type].filter(Boolean).join(' · '))}">${esc(kind)}</span><span class="qw" title="${esc(what)}"><span class="qs ${QI_CLS.includes(state)?state:''}" title="${esc(endWhy(i))}">${esc(state)}</span>${esc(what)||'<span class="dim">—</span>'}</span><span class="when" title="${esc(i.when?stamp(i.when):'')}">${i.when?whenShort(i.when):''}</span></div>`;
}
// a blocker in the column is its short form, the full sentence on hover: a question is only its id
function blkHtml(b){return b.kind==='ask'&&b.id?tok(b.id,'ask',b.id,b.text):`<span class="b" title="${esc(b.text)}">${esc(b.short||b.text)}</span>`}
function taskLine(g,t){
  const key=`q:${g.session_id||''}:${t.tid||'—'}`, bl=t.blockers||[];
  const tag=t.claim==='none'?' <span class="dim">· not claimed</span>'
    :t.claim==='named'?' <span class="dim" title="this session is open and its last report names the task, but it holds no claim on it: it handed the task back with returned, or never picked it up">· open here, not held</span>':'';
  const n=(t.items||[]).length;
  const task=t.tid?tokT(t.tid):`<span class="dim" title="work that names no task">no task</span>`;
  return `<div class="row qtask ${OPEN.has(key)?'open':''}${t.blocked?' blocked':''}" data-open="${esc(key)}" title="${n?`click to ${OPEN.has(key)?'hide':'show'} the ${n} ${n===1?'row':'rows'} under it`:''}">
    <span class="tg${n?'':' none'}">▸</span>
    <span class="task">${task}${t.type?` <span class="type">${esc(t.type)}</span>`:''}${tag}</span>
    <span class="under" title="${esc(underIt(t).replace(/<[^>]+>/g,''))}">${underIt(t)}</span>
    <span class="blk">${bl.length?bl.map(blkHtml).join('<span class="dim"> · </span>'):'<span class="dim">—</span>'}</span>
    <span class="when" title="${esc(t.last?stamp(t.last):'')}">${t.last?ago(t.last):'—'}</span>
    <div class="detail">${(t.items||[]).map(i=>flightItem(i,g)).join('')}</div>
  </div>`;
}
// the column heads of the in-flight block of a session's card
function queueHead(){return `<div class="row qtask qhd"><span></span><span>task</span><span title="the helpers running under it first, then the ones that finished">under it</span><span title="an open question on the task (its id: the question is under Needs you)">blocked by</span><span class="when" title="the newest activity on the task">last</span></div>`}

/* The helpers a session started: one row per helper, newest last. Each row says its kind, its model and how it
   ended; its numbers are on the row's hover, and running is a word on the row. */
const KIDS_SHOWN=8;
const msOf=v=>{const t=Date.parse(v||'');return isNaN(t)?0:t};
function spawnGroups(x){
  const kids=x.children||[], agents={}, groups=[], direct={};
  kids.filter(k=>k.depth===1).forEach(k=>{
    const key=k.id;
    if(!direct[key]){direct[key]={kind:'sub',tid:k.tid,model:null,agents:[],n:0,at:0};groups.push(direct[key])}
    const g=direct[key];g.agents.push(k);g.n++;g.model=g.model||k.model;g.at=Math.max(g.at,msOf(k.opened));
  });
  return groups.sort((a,b)=>a.at-b.at);
}
function spawnRow(g){
  const types={};
  g.agents.forEach(k=>{const a=agentWord(k.agent_type);types[a]=(types[a]||0)+1});
  const mix=Object.entries(types).sort((a,b)=>b[1]-a[1]).map(([a,n])=>`${n} ${a}`).join(', ');
  const run=g.agents.filter(k=>k.state==='running').length;
  const live=run>0;
  // how the finished ones ended: a failed or stopped helper is named, never folded into `done`
  const ended=k=>k.end||(k.state==='returned'?'finished':null);
  const bad=['failed','stopped'].map(e=>[e,g.agents.filter(k=>ended(k)===e).length]).filter(([,n])=>n);
  const word=run?run+' running':bad.length?bad.map(([e,n])=>`${n} ${e}`).join(' · '):'done';
  const cost=g.agents.length===1?costOf(g.agents[0]):'';
  const what=g.agents.length===1?g.agents[0].id:'';
  const full=['a helper this session started',g.tid,g.model].filter(Boolean).join(' · ')+(cost?' · '+cost:'')
    +'\n'+g.agents.map(k=>`  ${k.id} · ${k.agent_type||'agent'} · ${ended(k)||k.state}${costOf(k)?' · '+costOf(k):''}${k.tool_uses!=null?` · ${k.tool_uses} tool call${k.tool_uses===1?'':'s'}`:''}${k.failed?`, ${k.failed} failed`:''}`).join('\n');
  return `<div class="kid ${live?'run':''}${!live&&bad.length?' bad':''}" title="${esc(full)}">`
    + `<span class="via">agents</span>`
    + `<span>${g.tid?tokT(g.tid):'<span class="dim">—</span>'}</span>`
    + `<span class="mdl" title="${esc(g.model||'model not recorded')}">${esc(modelShort(g.model))}</span>`
    + `<span class="what">${esc(what)}</span>`
    + `<span class="mix">${esc(mix||g.n+' '+(g.n===1?'agent':'agents'))}</span>`
    + `<span class="st">${esc(word)}</span></div>`;
}
// The log tier's first block, one line until opened.
function kidsBlock(x){
  const groups=spawnGroups(x);
  if(!groups.length)return '';
  const key='kids:'+(x.session_id||''), open=OPEN.has(key);
  const n=groups.reduce((a,g)=>a+g.n,0), run=groups.reduce((a,g)=>a+g.agents.filter(k=>k.state==='running').length,0);
  const shown=groups.slice(-KIDS_SHOWN), more=groups.length-shown.length;
  return `<button class="sh fold" data-cxfold="${esc(key)}" title="the helper agents this session started, one row each, newest last; hover a row for its numbers"><span>${open?'▾':'▸'} helper agents</span><b>${n}</b>${run?`<span class="run">${run} running</span>`:`<span>all finished</span>`}</button>`
    +(open?`<dl class="kv"><dd class="kids">${more?`<div class="kidnote">+${more} earlier</div>`:''}${shown.map(spawnRow).join('')}</dd></dl>`:'');
}

/* ── home. The Sessions panel is the rail: a card is a row you pick, and the pane beside it shows either the whole
      bench (`overview`: every open question, and the flags) or the one session picked: its questions. The picked
      card opens in place onto the rest. The pick is remembered on this device. ── */
let HOME_SID='';try{HOME_SID=localStorage.getItem(KIT_KEY+'board.home')||''}catch(e){}
if(!SID_OK.test(HOME_SID))HOME_SID='';
// a second click on the picked card's own two lines shuts its detail; a new pick opens again
let CARD_SHUT=false;
const asksOf=(s,sid)=>sid?(s.asks||[]).filter(a=>a.from_id===sid):[];
const heldOf=(s,sid)=>sid?(s.asks_deferred||[]).filter(a=>a.from_id===sid):[];
// the questions on the tasks a session holds, raised by other sessions: they count on its card and list in its pane
function taskAsksOf(s,sid){
  if(!sid)return [];
  const g=(s.in_flight||[]).find(g=>g.session_id===sid);
  const held=new Set(((g&&g.tasks)||[]).filter(t=>t.claim==='live'&&t.tid).map(t=>t.tid));
  return held.size?(s.asks||[]).filter(a=>a.from_id!==sid&&a.tid&&held.has(a.tid)):[];
}
// every task a card is on: the ones it named or holds, and the ones its open questions name
function sessTids(x,s){
  const out=[...headTids(x),...mentionedTids(x)].filter(Boolean);
  asksOf(s,x.session_id).forEach(a=>{const k=askKey(a);if(!out.includes(k))out.push(k)});
  return out;
}
/* ── the strip above both halves: one chip per task in flight or with an open question that no card in the rail's
      view carries. Picking one filters both: the rail lists every session on that task whatever view it sits in,
      Needs you lists that task's questions. ── */
// the strip's chips: the tasks in flight, the tasks with an open question, then the tasks the cards in the view hold or name
function homeTasks(s){
  const order=[], cnt={}, blk={}, held=new Set();
  (s.in_flight||[]).forEach(g=>(g.tasks||[]).forEach(t=>{if(t.tid&&!order.includes(t.tid))order.push(t.tid)}));
  (s.asks||[]).forEach(a=>{const k=askKey(a);cnt[k]=(cnt[k]||0)+1;blk[k]=(blk[k]||0)+(a.blocking?1:0);if(!order.includes(k))order.push(k)});
  order.sort((x,y)=>(x==='—')-(y==='—'));
  sessionRows(s).forEach(x=>headTids(x).filter(Boolean).forEach(t=>{if(!order.includes(t)){order.push(t);held.add(t)}}));
  return {order,cnt,blk,held};
}
function tidsOn(s){const o=homeTasks(s).order;return [...ASK_T].filter(k=>o.includes(k))}
// the strip shows only what the cards do not, and a task picked now, so a pick can always be dropped
function stripTasks(s,order,on){
  const onCards=new Set(sessionRows(s).flatMap(x=>sessTids(x,s)));
  return order.filter(k=>on.includes(k)||!onCards.has(k));
}
function renderHomeBar(s){
  const el=document.getElementById('home-tids');
  const {order:all,cnt,blk,held}=homeTasks(s), on=tidsOn(s);
  const order=stripTasks(s,all,on);
  renderFlight(s,cnt,blk);
  el.parentElement.hidden=!order.length;
  if(!order.length){paint(el,'');return}
  paint(el,`<span class="fk" title="the tasks in flight or with an open question whose session has no card in the rail's ${esc(SESS_VIEW)} view${on.length?', and the tasks picked now':''} — pick one to see its sessions and its questions">not on a card here</span>`
    +order.map(k=>{const d=TASKS[k];
      const tt=[k==='—'?'questions that name no task':(d?d.text:k),
                cnt[k]?`${cnt[k]} open question${cnt[k]>1?'s':''}${blk[k]?' · '+blk[k]+' blocking':''}`:held.has(k)?`held or named by a session in the rail's ${SESS_VIEW} view; nothing in flight, no open question`:'in flight, no open question',
                blk[k]?'an amber count means one of them is blocking':'',
                on.includes(k)?'click to stop filtering on it':'click to show only this task: its sessions in the rail, its questions beside them · several at once'].filter(Boolean).join(' · ');
      return `<button class="chip${on.includes(k)?' on':''}${blk[k]?' blk':''}${held.has(k)?' held':''}" data-askt="${esc(k)}" title="${esc(tt)}">${esc(k)}${cnt[k]?`<b>${cnt[k]}</b>`:''}</button>`}).join('')
    +(on.length?'<button class="chip clr" data-asktclear="1" title="stop filtering: every task again">all tasks</button>':''));
}
// The tasks in flight, split: `parked` is a task whose every holder is a session you archived. `by`: the sessions under each.
function flightTasks(s){
  const lines=[], by={}, pk={};
  (s.in_flight||[]).forEach(g=>(g.tasks||[]).forEach(t=>{if(!t.tid||t.tid==='—')return;
    lines.push(t);(by[t.tid]=by[t.tid]||[]).push((g.session_id||'').slice(0,8)||'no session');
    pk[t.tid]=(pk[t.tid]??true)&&!!g.parked}));
  const all=[...new Set(lines.map(t=>t.tid))];
  return {lines,by,live:all.filter(k=>!pk[k]),parked:all.filter(k=>pk[k])};
}
// The pane's half of the strip: every task in flight as a chip that opens the task's card; then the open questions counted.
function renderFlight(s,cnt,blk){
  const asks=s.asks||[], b=asks.filter(a=>a.blocking).length;
  const {lines,live,parked,by}=flightTasks(s);
  // a task whose only lines are `named`: an open session is on it and nobody holds it
  const named=new Set(live.filter(k=>lines.every(t=>t.tid!==k||t.claim==='named')));
  const chip=(k,pk)=>{const d=TASKS[k]||{}, n=cnt[k]||0;
    const tt=[`${k}${d.text?' · '+d.text:''}`,d.type?`type: ${d.type}`:'',
      named.has(k)?'worked in an open session that does not hold it':'',
      pk?`parked: held only by ${by[k].length>1?'sessions':'a session'} you archived (${by[k].join(', ')}); pick it up in a new session to take it on`:'',
      n?`${n} open question${n>1?'s':''}${blk[k]?`, ${blk[k]} blocking`:''}`:'no open question','click for what it is'].filter(Boolean).join('\n');
    return `<span class="tok tid tfl${pk?' pk':''}${d.type&&typeCls(d.type)?' '+typeCls(d.type):''}" data-id="${esc(k)}" title="${esc(tt)}"><i></i>${esc(k)}${n?`<b${blk[k]?' class="blk"':''}>${n}</b>`:''}</span>`};
  paint(document.getElementById('home-flight'),(live.length||parked.length)
    ?live.map(k=>chip(k,false)).join('')+(parked.length?`<span class="pkh" title="tasks held only by sessions you archived">parked</span>`+parked.map(k=>chip(k,true)).join(''):'')
    :'<span class="dim">none</span>');
  paint(document.getElementById('home-aside'),`<b>${asks.length}</b> open question${asks.length===1?'':'s'}${b?` · <b class="blk">${b}</b> blocking`:''}`);
}
// The rail's cards: the view that is on, or, with a task picked above, every session on that task, the active ones first.
function railRows(s){
  const on=tidsOn(s);
  if(!on.length)return {rows:sessionRows(s),mixed:false};
  const all=s.sessions.filter(x=>!x.empty&&sessTids(x,s).some(t=>on.includes(t)));
  return {rows:all.filter(x=>sessView(x)!=='archived').concat(all.filter(x=>sessView(x)==='archived')),mixed:true};
}
// A question can outlive its session's card: a stub, so that question still has a pane.
function sessById(s,sid){
  const x=(s.sessions||[]).find(x=>x.session_id===sid);
  if(x)return x;
  const a=[...(s.asks||[]),...(s.asks_deferred||[])].find(a=>a.from_id===sid);
  if(a)return {stub:true,session_id:sid,state:'gone',inactive:true};
  // ...and so does a closed one: its session's pane is where its answer is read
  const c=(s.archive||[]).find(a=>a.session_id===sid);
  return c?{stub:true,closedOnly:true,session_id:sid,state:'gone',inactive:true}:null;
}
// What the picked card opens onto, under its two lines: what it is on, what it holds in flight (the same lines and
// blockers for each task) and what it waits on, the documents it works in, who it is, and the files it read and changed.
function cardDetail(x,s,p){
  const sid=x.session_id||'';
  const g0=(s.in_flight||[]).find(g=>g.session_id===sid);
  // a line that only restates the card's top line -- its own task, nothing under it, nothing in its way -- is left
  // out; the block goes when no line is left
  const said=headTids(x), r0=t=>t.running||{};
  const g=g0&&Object.assign({},g0,{tasks:(g0.tasks||[]).filter(t=>!said.includes(t.tid)||(t.blockers||[]).length
    ||r0(t).subagents||t.finished)});
  // what it waits on sits under the same heading, so every card says it in one place
  const lines=g?g.tasks:[];
  const flight=!(lines.length||p.wait)?'':
    `<div class="sh"><span>in flight</span>${lines.length?`<b>${lines.length}</b><span>task${lines.length===1?'':'s'}</span>`:''}</div>`
    +(lines.length?`<div class="rows">${queueHead()}${lines.map(t=>taskLine(g,t)).join('')}</div>`:'')
    +(p.wait?`<dl class="kv">${p.wait}</dl>`:'');
  if(x.stub)return `<div class="cx"><div class="empty">no card: this session has left the records${x.closedOnly?'. Its closed questions are beside this':', and a question of its is still open'}.</div></div>`;
  // tiers with a rule between them: now (the task, where it stands, what runs and waits), the documents, who the
  // session is, and, where its records were read, the log (its helpers, the files it read and changed)
  const now=p.on+(p.facts?`<dl class="kv">${p.facts}</dl>`:'')+flight;
  const files=x.read?filesHtml(x.session_id):'';
  return `<div class="cx">${now?`<div class="tier">${now}</div>`:''}`
    +(p.working?`<div class="tier">${p.working}</div>`:'')
    +`<div class="tier"><dl class="kv">${p.meta}</dl></div>`
    +(p.kids||files?`<div class="tier log">${p.kids}<div id="one-files">${files}</div></div>`:'')+'</div>';
}
/* Archive from the card's face: a box at the end of the card's second line. Locked while the session has an open
   decision or review. An archived card carries the same box with an arrow out, which puts it back. */
const ARCH_BOX='<rect x="2" y="2.8" width="12" height="3.4" rx=".7"/><path d="M3.2 6.2v6.2c0 .5.4.8.8.8h8c.4 0 .8-.3.8-.8V6.2"/>';
const ARCH_SVG=`<svg viewBox="0 0 16 16" aria-hidden="true">${ARCH_BOX}<path d="M6.3 9h3.4"/></svg>`;
const UNARCH_SVG=`<svg viewBox="0 0 16 16" aria-hidden="true">${ARCH_BOX}<path d="M8 11.6V8.3M6.5 9.7 8 8.2l1.5 1.5"/></svg>`;
const LOCK_SVG='<svg viewBox="0 0 16 16" aria-hidden="true"><rect x="3.5" y="7" width="9" height="6.5" rx="1.2"/><path d="M5.6 7V5.2a2.4 2.4 0 0 1 4.8 0V7"/></svg>';
function archBtn(x,asks){
  const sid=x.session_id||'';
  if(!sid||x.stub)return '';
  if(sessView(x)==='archived'){
    if(x.archived)return `<button class="carch" data-archive="${esc(sid)}" data-act="unarchive" title="put it back with the active sessions" aria-label="unarchive">${UNARCH_SVG}</button>`;
    return '';
  }
  // a note does not lock it: archiving marks the session's notes seen in the same step; a decision or review locks it
  const want=asks.filter(a=>a.type!=='fyi'), fyi=asks.filter(a=>a.type==='fyi');
  if(want.length){const n=want.length;
    return `<button class="carch locked" aria-disabled="true" data-archlocked="1" title="${esc(`locked: ${n} open question${n>1?'s':''} (${want.map(a=>a.id).join(' ')}); close or answer ${n>1?'them':'it'} first, then archive`)}" aria-label="archive, locked">${LOCK_SVG}</button>`}
  const also=fyi.length?`, and its ${fyi.length} fyi (${fyi.map(a=>a.id).join(' ')}) marked seen`:'';
  return `<button class="carch" data-archive="${esc(sid)}" data-act="archive" title="archive: off the active list${esc(also)}; it comes back the moment the session stirs" aria-label="archive">${ARCH_SVG}</button>`;
}
// the helpers a session started, and what it left in the background, as one count on the card's second line
function helpersCell(x){
  const h=x.helpers||{}, run=Number(h.running)||0, done=Number(h.done)||0, bg=x.background||0;
  if(!run&&!done&&!bg)return '';
  const tt=[`${run} helper${run===1?'':'s'} running, ${done} finished`,bg?`${bg} task${bg>1?'s':''} in the background`:''].filter(Boolean).join(' · ');
  return `<span class="asks" title="${esc(tt)}"><b>${run+bg}</b> running</span>`;
}
function railCard(x,s){
  const p=sessParts(x), sid=x.session_id||'';
  const asks=asksOf(s,sid), theirs=taskAsksOf(s,sid), all=asks.concat(theirs), blk=all.filter(a=>a.blocking).length;
  const ans=all.filter(a=>a.answered).length;
  const askTitle=all.length?[`${all.length} open question${all.length>1?'s':''}${blk?', '+blk+' blocking':''}${ans?', '+ans+' answered and not yet closed':''}`,
    asks.length?`${asks.length} its own: ${asks.map(a=>a.id).join(' ')}`:'',
    theirs.length?`${theirs.length} on the task${new Set(theirs.map(a=>a.tid)).size>1?'s':''} it holds, raised by another session: ${theirs.map(a=>`${a.id} (${a.tid}, from ${(a.from_id||'').slice(0,8)||a.from})`).join(' ')}`:''].filter(Boolean).join(' · '):'';
  const on=!!HOME_SID&&HOME_SID===sid, open=on&&!CARD_SHUT;
  // `.ctop` is the card's two lines: the click target, and on the open card the part that sticks
  return `<div class="card ${p.cls}${on?' on':''}${open?' open':''}" data-sess="${esc(sid)}"><div class="ctop"${on?` title="click to ${open?'shut':'open'} this card's detail"`:''}>${p.head}
    <div class="hd acts">${p.state}<span class="ago" title="${esc(p.agoTitle)}">${esc(p.ago)}</span>${on?`<span class="cfold">${open?'shut ▴':'open ▾'}</span>`:''}<span class="gap"></span>${helpersCell(x)}${all.length?`<span class="asks${blk?' blk':''}" title="${esc(askTitle)}"><b>${all.length}</b> ask${all.length>1?'s':''}</span>`:''}${p.spent}${archBtn(x,asks)}</div></div>${open?cardDetail(x,s,p):''}
  </div>`;
}
// the height of the rail's pinned head, which the open card's two lines stick under
function railHead(){
  const pan=document.getElementById('p-sessions'), h=pan.querySelector('.rhead').offsetHeight;
  pan.style.setProperty('--rail-head-h',h+'px');return h;
}
if(typeof ResizeObserver!=='undefined')new ResizeObserver(railHead).observe(document.querySelector('#p-sessions .rhead'));
// A picked card goes to the top of the rail, right under the pinned head; a refresh never moves the rail. Its files
// arrive after the pick, so `RAIL_SNAP` is the pick still owed one more placing once they have made the card as long as
// it will be.
let RAIL_SNAP='';
function railTo(){
  const pan=document.getElementById('p-sessions'), c=pan&&pan.querySelector('#sessions-cards .card.on');
  if(!c)return;
  const d=c.getBoundingClientRect().top-pan.getBoundingClientRect().top-railHead()-2;
  if(Math.abs(d)>1)pan.scrollTop+=d;
}
function renderSessions(s){
  const el=document.getElementById('sessions-cards'), aside=document.getElementById('sessions-aside');
  // `overview` is pinned in the rail's head: the whole bench in the pane
  const asks=s.asks||[], blocking=asks.filter(a=>a.blocking).length, ft=flightTasks(s), nf=ft.live.length, np=ft.parked.length;
  paint(document.getElementById('sessions-top'),`<div class="card all${HOME_SID?'':' on'}" data-sess="" title="every open question and the flags: the whole bench in the pane${HOME_SID?' · click to go back to it; the open card shuts':''}">
      <div class="hd"><span class="nm">overview</span><span class="sd">asks · flags</span><span class="ago" title="${nf} task${nf===1?'':'s'} in flight${np?`, and ${np} parked: held only by sessions you archived (${esc(ft.parked.join(' '))})`:''} — the strip above Needs you">${nf} in flight${np?` · ${np} parked`:''}</span>${asks.length?`<span class="asks${blocking?' blk':''}"><b>${asks.length}</b> ask${asks.length>1?'s':''}</span>`:''}</div>
    </div>`);
  // Two views, one on at a time, each with its count: `active` and `archived` partition the cards.
  const n={active:0,archived:0};
  s.sessions.forEach(x=>{const v=sessView(x);if(v)n[v]++});
  const unused=s.sessions.filter(x=>x.empty);
  const {rows,mixed}=railRows(s);
  const bits=SESS_VIEWS.map(v=>`<button class="lnk tg${!mixed&&SESS_VIEW===v?' on':''}" data-sessview="${v}" aria-pressed="${!mixed&&SESS_VIEW===v}" title="${esc(SESS_VIEW_WHY[v]+(mixed?' · a task is picked above, so the rail lists every session on it; click to drop the task and see this view':''))}">${v} <b>${n[v]}</b></button>`);
  paint(aside,bits.join(' ')+(unused.length?` <span class="dim" title="${esc(`started and never given a prompt, so no card: ${unused.map(x=>x.session_id.slice(0,8)).join(', ')}. Its card appears with its first prompt.`)}">+${unused.length} unused</span>`:''));
  let top='';
  // the questions whose session is not on the rail as it stands: said under the cards, never hidden
  const shown=new Set(rows.map(x=>x.session_id));
  const onCard=new Set(rows.flatMap(x=>taskAsksOf(s,x.session_id).map(a=>a.id)));
  const away=asks.filter(a=>!shown.has(a.from_id)&&!onCard.has(a.id));
  const note=!mixed&&SESS_VIEW!=='archived'&&away.length
    ?`<div class="railnote">${away.length} open question${away.length>1?'s are':' is'} from ${new Set(away.map(a=>a.from_id||a.from)).size===1?'a session':'sessions'} not in this view — all under <b>overview</b>, or <button data-sessview="archived">show archived</button></div>`:'';
  // the pane's session, when no row of the rail is it: its card heads the list, so there is always a lit "you are here"
  const here=HOME_SID&&!shown.has(HOME_SID)?sessById(s,HOME_SID):null;
  if(here)top+='<div class="railsep">picked · not in this list</div>'+railCard(here,s);
  if(!rows.length){paint(el,top+`<div class="empty">${mixed?'no session on the task picked above':SESS_EMPTY[SESS_VIEW]}</div>`+note);return}
  let sep=false;
  paint(el,top+rows.map(x=>{
    const cut=mixed&&!sep&&sessView(x)==='archived'?(sep=true,'<div class="railsep">archived · inactive</div>'):'';
    return cut+railCard(x,s)}).join('')+note);
}
/* ── one session, in the pane: its head and its questions ── */
function arcRow(x){
  return `<div class="arcrow" title="${esc(x.question)}${x.answer?'\n\nanswer: '+esc(x.answer):''}">
    ${tok(x.id,'ask')}
    <span class="pill type-${PILL_TYPE.includes(x.type)?x.type:'review'}">${esc(x.type)}</span>
    ${tokT(x.tid)}
    <span>${esc(x.question)}${x.answer?`<span class="ans"> → ${esc(x.answer)}</span>`:''}</span>
    <span class="when">${day(x.closed)} ${hm(x.closed)}</span>
  </div>`;
}
function renderOne(s){
  const all=document.getElementById('home-all'), one=document.getElementById('home-one');
  const x=HOME_SID?sessById(s,HOME_SID):null;
  all.hidden=!!x;one.hidden=!x;
  if(!x)return;
  const p=sessParts(x), sid=x.session_id;
  paint(document.getElementById('one-head'),p.head);
  paint(document.getElementById('one-acts'),p.state+'<span class="gap"></span>'+p.spent);
  // its questions on top: the open ones as Needs you draws them, the snoozed ones under them, the closed ones a click away
  const own=asksOf(s,sid), theirs=taskAsksOf(s,sid), open=own.concat(theirs), held=heldOf(s,sid), closed=(s.archive||[]).filter(a=>a.session_id===sid);
  const blk=open.filter(a=>a.blocking).length, ck='closed:'+sid, shut=!OPEN.has(ck);
  paint(document.getElementById('one-asks'),
    `<div class="sh"><span>needs you</span><b>${open.length}</b><span>open</span>${blk?`<span class="b">${blk} blocking</span>`:''}${held.length?`<span>· ${held.length} snoozed</span>`:''}`
    +((!CLOSED_ROWS&&s.closed_total!==0)||closed.length?`<span class="aside"><button class="lnk" data-oneclosed="${esc(ck)}" title="the questions from this session already dealt with, newest first, each with its answer">${shut?'show':'hide'} ${CLOSED_ROWS?`the ${closed.length} closed`:'the closed'}</button></span>`:'')+'</div>'
    +(open.length||held.length?`<div class="rows">${own.map(a=>askRow(a,false,true)).join('')}${theirs.length?'<div class="snzhd">on the tasks it holds · raised by other sessions</div>'+theirs.map(a=>askRow(a,false,false)).join(''):''}${held.length?'<div class="snzhd">snoozed · each comes back on its own</div>'+held.map(a=>askRow(a,true,true)).join(''):''}</div>`:'')
    +(!shut&&closed.length?`<div class="rows">${closed.map(arcRow).join('')}</div>`:''));
  // its log under them, where its records were read: asked for at the pick, and again once the session has moved
  const logs=!!(s.reads&&x.read), lg=document.querySelector('#p-one .onelog');
  if(lg)lg.hidden=!logs;
  if(logs){if(LOG_SID!==sid)openLog(sid);else if(!(LOG&&LOG.paged)&&LOG_AT!==logStamp(x))loadLog()}
}
/* The files this session read and changed (`/api/session/files`): how often it read each and how much of it, and its
   edits. Documents first, grouped by kind; the code, the data and the rest behind one fold. */
const FD_ORDER=['handoff','idea','task','reading','doc','code','data','file'];
const FD_GROUP={idea:'ideas',task:'tasks',handoff:'hand-offs',reading:'reading',doc:'docs',code:'code',data:'data',file:'other'};
// a file by a link into Docs when it can be read there, else by its tail
function fileName(f,opts={}){
  const tail=tailPath(f.path).replace(/^…\//,''), i=tail.lastIndexOf('/');
  // the folder and the file as two parts: where the name must be clipped, the folder gives way first. `bare` leaves the
  // folder out under a heading that already names it.
  const parts=i<0||opts.bare?`<span class="fbase">${esc(tail.slice(i+1))}</span>`:`<span class="fdir">${esc(tail.slice(0,i))}</span><span class="fbase">/${esc(tail.slice(i+1))}</span>`;
  return f.doc&&docOk(f.doc)?`<a class="fp" href="${esc(Kit.href.doc(f.doc))}" title="${esc(f.path)} · read it in the Docs tab">${parts}</a>`:`<span class="fp" title="${esc(f.path)}">${parts}</span>`;
}
// A file's measures, one cell each so they line up down the block: READ, how often and how much of the file;
// CHANGED, edits or whole writes and the lines they moved. A cell says the short thing; its hover says the sentence.
function readCell(f){
  if(!f.reads)return ['',''];
  const n=f.reads>1?`<b>${f.reads}×</b> `:'', times=`read ${f.reads===1?'once':f.reads+' times'}`;
  if(f.img)return [n+'image',times+' · an image'];
  if(f.covered==null)return [n+'<span class="dim">read</span>',times+' · no line count on record'];
  if(!f.total)return [`${n}${f.covered} lines`,`${times} · ${f.covered} lines`];
  if(f.covered>=f.total)return [`${n}all ${f.total}`,`${times} · all ${f.total} lines`];
  const pct=Math.round(100*f.covered/f.total);
  return [`${n}${f.covered}/${f.total}<span class="cov"><i data-w="${Math.max(4,pct)}"></i></span>`,
    `${times} · ${f.covered} of ${f.total} lines, ${pct}% of the file${f.reads>1?' · lines read twice are counted once':''}`];
}
function changedCell(f){
  const k=(f.edits||0)+(f.writes||0);
  if(!k)return ['',''];
  const moved=f.plus||f.minus?` +${f.plus||0} −${f.minus||0}`:'';
  return [`${f.writes&&!f.edits?'wrote':'edited'}${k>1?` <b>${k}×</b>`:''}${moved}`,
    [f.edits?`${f.edits} edit${f.edits>1?'s':''}`:'',f.writes?`written whole ${f.writes===1?'once':f.writes+' times'}`:'',
     moved?`${f.plus||0} lines added, ${f.minus||0} removed`:''].filter(Boolean).join(' · ')];
}
// SHELL, the third measure: the shell commands that named the file, drawn while any file has one
function fileRow(f,shell){
  const [r,rt]=readCell(f), [c,ct]=changedCell(f);
  return `<div class="fr"><span class="fn" title="${esc(f.path)}${f.last?' · last touched '+esc(stamp(f.last)):''}">${fileName(f,{bare:FD_BARE.includes(f.kind)})}</span>`
    +`<span class="fc" title="${esc(rt)}">${r}</span><span class="fc" title="${esc(ct)}">${c}</span>`
    +(shell?`<span class="fc sh9" title="${f.shell?`named in ${f.shell} shell command${f.shell>1?'s':''}: a cat, a sed, a grep. That reads a file with no Read call, so this is a mention and not a measure`:''}">${f.shell?`<b>${f.shell}×</b>`:''}</span>`:'')+'</div>';
}
// Every document is listed; of the code and the data, the newest twelve of each kind with the rest a click away.
const FD_DOCS=['idea','task','handoff','reading','doc'];
// the kinds whose heading already says the folder
const FD_BARE=['task','handoff','reading'];
const FD_SHOWN=12;
function filesHtml(sid){
  const files=LOG&&LOG.sid===sid?(LOG.files||[]):null;
  if(!files)return '';
  const head0=fold=>`<div class="sh" title="every file this session's tool calls read, edited or wrote${LOG.files_more?' · the newest of them: the rest are not listed':''}"><span>files</span><b>${files.length}${LOG.files_more?'+':''}</b><span>read or changed</span>${fold||''}</div>`;
  const head=head0('');
  if(!files.length)return head+`<div class="empty">no file read or changed through a tool call yet</div>`;
  const shell=files.some(f=>f.shell>0);
  const cols=`<div class="fr fh"><span></span><span title="how often its tool calls read the file, and how much of it came back">read</span><span title="edits, or whole writes, and the lines they moved">changed</span>${shell?'<span class="sh9" title="shell commands that named the file: a mention, not a measure">shell</span>':''}</div>`;
  const grp=([k,v])=>{
    const key='fd:'+sid+':'+k, capped=!FD_DOCS.includes(k)&&v.length>FD_SHOWN, all=!capped||OPEN.has(key);
    return `<div class="fgh k-${k}">${FD_GROUP[k]}<b>${v.length}</b></div>${(all?v:v.slice(0,FD_SHOWN)).map(f=>fileRow(f,shell)).join('')}${
      capped?`<button class="more" data-fdmore="${esc(key)}">${all?'the newest '+FD_SHOWN+' only':'+'+(v.length-FD_SHOWN)+' earlier'}</button>`:''}`};
  const gs=FD_ORDER.map(k=>[k,files.filter(f=>f.kind===k)]).filter(g=>g[1].length);
  const docs=gs.filter(g=>FD_DOCS.includes(g[0])), rest=gs.filter(g=>!FD_DOCS.includes(g[0]));
  const fk='fdrest:'+sid, fopen=OPEN.has(fk);
  const fold=rest.length?`<button class="fold aside" data-fdfold="${esc(fk)}" title="${fopen?'fold them away':'the code, data and other files it read or changed'}">${fopen?'▾':'▸'} ${rest.map(([k,v])=>`${v.length} ${FD_GROUP[k]}`).join(' · ')}</button>`:'';
  const shownGs=docs.concat(fopen?rest:[]);
  return head0(fold)+(shownGs.length?`<div class="fdig${shell?' shell':''}">${cols}${shownGs.map(grp).join('')}</div>`:'');
}
// the block sits inside the open card: drawn in place when the card is open, with the card when it is not yet drawn;
// the card's "where we are" with it
function renderFiles(sid){const el=document.getElementById('one-files');if(el){paint(el,filesHtml(sid));renderWhere(sid)}else if(CURRENT)renderSessions(CURRENT)}
function selectSession(sid,opts={}){
  HOME_SID=sid||'';CARD_SHUT=false;
  try{localStorage.setItem(KIT_KEY+'board.home',HOME_SID)}catch(e){}
  if(!opts.quiet)try{history.replaceState(null,'','#board'+(HOME_SID?'='+HOME_SID:''))}catch(e){}
  // picked from a question, a session may sit in another view: the rail goes to it, so the pane's session is always a lit card
  const x=HOME_SID?(CURRENT.sessions||[]).find(x=>x.session_id===HOME_SID):null;
  if(x&&!tidsOn(CURRENT).length&&sessView(x)&&sessView(x)!==SESS_VIEW)SESS_VIEW=sessView(x);
  renderSessions(CURRENT);renderOne(CURRENT);railTo();RAIL_SNAP=HOME_SID;
  if(!HOME_SID)document.getElementById('p-sessions').scrollTop=0;      // back to `overview`: the list from its top
  if(!opts.keepScroll)try{window.scrollTo(0,0)}catch(e){}
}
function renderHome(s){
  // a pick that no longer names a card or an open question falls back to the overview
  if(HOME_SID&&!sessById(s,HOME_SID))HOME_SID='';
  renderHomeBar(s);renderAsks(s);renderSessions(s);renderOne(s);
  try{renderFlags(s)}catch(e){console.error(e)}
}
document.addEventListener('click',e=>{
  const m=e.target.closest('[data-fdmore],[data-fdfold]');
  if(m){e.stopPropagation();const k=m.dataset.fdmore||m.dataset.fdfold;OPEN.has(k)?OPEN.delete(k):OPEN.add(k);renderFiles(HOME_SID);return}
  // the open card's own folds (working on's code and data, its helpers) and its plain words; a click on an id inside
  // the plain words is the id's
  const f=e.target.closest('[data-cxfold]')||(!e.target.closest('.tok')&&!getSelection().toString()&&e.target.closest('[data-rf]'));
  if(f){e.stopPropagation();const k=f.dataset.cxfold||f.dataset.rf;OPEN.has(k)?OPEN.delete(k):OPEN.add(k);renderSessions(CURRENT);return}
  const c=e.target.closest('[data-oneclosed]');
  if(c){e.stopPropagation();const k=c.dataset.oneclosed;OPEN.has(k)?OPEN.delete(k):OPEN.add(k);
    if(OPEN.has(k))loadClosed();renderOne(CURRENT);return}
  // a field, a button or a link inside a card is itself; so is a text selection
  if(e.target.closest('input,textarea,button,a')||getSelection().toString())return;
  const r=e.target.closest('.card[data-sess]');if(!r)return;
  // ...and so is the open card's detail; its own two lines shut the detail and open it again
  if(e.target.closest('.cx'))return;
  if(r.dataset.sess&&r.dataset.sess===HOME_SID){CARD_SHUT=!CARD_SHUT;renderSessions(CURRENT);if(!CARD_SHUT)railTo();return}
  if(r.dataset.sess&&!sessById(CURRENT,r.dataset.sess))return;
  selectSession(r.dataset.sess);
});
// A session's card in its parts: the head line, the state word, and what the open card shows. The pane's head repeats the head line.
function sessParts(x){
    const t=x.read?x.tokens:null, sid=x.session_id||'';
    const late=!!(x.quiet||x.overdue||x.refused);
    const longIdle=x.state==='idle'&&!x.quiet&&Kit.now()-(+parseTs(x.since)||Kit.now())>=LONG_IDLE_MS;
    // the dot: filled while it runs, amber while it waits, hollow while it rests, grey once it has ended
    const dotCls=x.state==='gone'?'off':x.state==='running'?'':x.state==='waiting'?'wait':'idle';
    const dotTitle=x.state==='gone'?'the session ended':x.state==='running'?'running':x.state==='waiting'?'waiting':'live, doing nothing of its own';
    const stTitle=`${STATE_WHY[x.state]||''}`+(x.archived?' · '+STATE_WHY.archived:'')+(x.said&&x.said!==x.state&&x.state!=='unreported'?` · its last report said ${x.said}`:'')
      +(longIdle?' · quiet over 3 h':'')+(x.quiet?' · quiet: no record for a day':'')+(x.overdue?` · overdue: it said it would be back by ${stamp(x.expect_by)}`:'')+(x.refused?` · its report of ${stamp(x.refused.at)} was refused`:'');
    // the id is fixed; beside it the newest name the session answers to: a nickname set on the card, else its title in
    // VS Code, unless that title is only a task id
    const vsTitle=x.read&&x.title?x.title:null;
    const named=x.nickname||(vsTitle&&!/^[Tt]\d{1,4}$/.test(vsTitle)?vsTitle:null)||'';
    const nameTitle=[vsTitle?`VS Code: “${vsTitle}”`:null,x.nickname?`nickname “${x.nickname}”`:null,sid,
      x.last_active?`last active ${agoAgo(x.last_active)}`:null].filter(Boolean).join(' · ');
    const head=`<div class="hd"><span class="dot ${dotCls}" title="${esc(dotTitle)}"></span><span class="tok sess" data-id="${esc(sid)}" title="${esc(nameTitle)}">${esc(sid.slice(0,8))}</span><span class="sd" data-copy="${esc(sid.slice(0,8))}" title="${esc([x.nickname?`nickname “${x.nickname}”`:null,vsTitle?`VS Code: “${vsTitle}”`:null,sid].filter(Boolean).join(' · '))} · click to copy ${esc(sid.slice(0,8))}">${named?'• '+esc(named):''}</span><span class="tids">${headTids(x).map(t=>tokT(t)).join('')}</span>${t&&t.context!=null?tokens(t):''}</div>`;
    const state=`<span class="st ${STATE_CLS.includes(x.state)?x.state:''}" title="${esc(stTitle)}">${esc(x.state)}</span>`;
    // how long since it was last active; what needs a look is said on the state word
    const last=lastAt(x), agoText=last?ago(last):'', agoTitle=last?'last active '+stamp(last):'';
    // the open card reads most important first: what the session is on and where it stands; what is in flight under it
    // and what it waits on; the documents it works in; then who it is; then, where its records were read, the log. Each
    // fact once: the context and the spend sit in the card's two lines, the model rides on the session row.
    const spent=t?spentCell(t):'';
    const working=workingBlock(x);
    const facts=(x.state==='unreported'?'<dt>note</dt><dd class="dim">never reported — ask it for its three lines</dd>':'')
      +(x.refused?`<dt>refused</dt><dd class="warn" title="${esc(x.refused.text||'')}">its report of ${esc(whenAt(x.refused.at))}${x.refused.text?' · '+esc(x.refused.text):''}</dd>`:'')
      +mentionedLine(x)
      +(working?'':pointerLine(x));
    const mdl=x.read&&x.model?` <span class="mdl" title="${esc(x.model+' · the model on its last turn')}">${esc(modelShort(x.model))}</span>`:'';
    // the nickname stands in the box as its value; a changed value is a draft until it is sent
    const nick=`<input class="nickin" data-nick="${esc(sid)}" value="${esc(x.nickname||'')}" maxlength="40" placeholder="nickname" title="a nickname for this card: 2–3 words, enter to save, empty clears">`;
    // its first turn where its record was read, and its last: the record's last turn, else the kit's last record of it
    const spoke=x.read&&x.spoke?x.spoke:x.last_active;
    const clock=`<dt>started</dt><dd title="${esc(x.read&&x.started?'started '+stamp(x.started)+(spoke?' · last spoke '+stamp(spoke):''):spoke?'last spoke '+stamp(spoke):'')}">${x.read&&x.started?esc(whenAt(x.started)):'—'}${spoke?` <span class="dim">· last spoke</span> ${esc(agoAgo(spoke))}`:''}</dd>`;
    const vs=x.reading?`<span class="dim" title="the session's title in VS Code, read from its record, so it follows a rename there">vs code</span> ${vsTitle?`<span class="ttl" title="${esc(vsTitle)}">${esc(vsTitle)}</span>`:'<span class="dim">no title</span>'}`:'';
    const meta=`<dt>session</dt><dd title="${esc(sid)}"><span data-copy="${esc(sid.slice(0,8))}" title="click to copy ${esc(sid.slice(0,8))}"><span class="tok sess sid" data-id="${esc(sid)}">${esc(sid.slice(0,8))}</span></span>${mdl}</dd>
        <dt>names</dt><dd class="names">${nick}${vs}</dd>
        ${clock}`;
    return {head,state,spent,ago:agoText,agoTitle,on:onBlock(x),facts,wait:backgroundLine(x),working,
            meta,kids:kidsBlock(x),sid,cls:`${late||longIdle?'flag-idle':''} ${x.archived||x.inactive?'archived':''}`};
}

/* ── Flags: one row per check, its problems under each other; a check's summary line heads the row ── */
// the thing a flag names: a task or an idea opens in its view, a session opens its card
function flagWho(f){
  if(f.kind==='task')return TID_OK.test(f.id||'')?`<a class="tok" href="${esc(Kit.href.task(f.id))}" title="open the task">${esc(f.id)}</a>`:tok(f.id,'');
  if(f.kind==='idea')return SLUG_OK.test(f.id||'')?`<a class="tok ent ent-idea" href="${esc(Kit.href.idea(f.id))}" title="open the idea">${esc(f.id)}</a>`:tok(f.id,'');
  if(f.kind==='session')return `<span class="tok sess sid" data-gosess="${esc(f.id)}" data-id="${esc(f.id)}" title="open its card">${esc(String(f.id).slice(0,8))}</span>`;
  return '';
}
function flagBody(f){
  const who=flagWho(f);
  return `<div class="fp">${who?who+' ':''}${esc(f.text)}${f.detail?' '+esc(f.detail):''}</div>`;
}
function renderFlags(s){
  const el=document.getElementById('flags-rows'), aside=document.getElementById('flags-aside');
  const probs=s.flags.filter(f=>!f.header);
  paint(aside,probs.length?`<b>${probs.length}</b> outstanding`:'clean');
  if(!probs.length){paint(el,`<div class="empty">the kit's checks — nothing outstanding</div>`);return}
  const by=new Map();
  s.flags.forEach(f=>{if(!by.has(f.checker))by.set(f.checker,[]);by.get(f.checker).push(f)});
  paint(el,[...by].map(([chk,fs])=>`<div class="row frow"><span class="chk">${esc(chk)}</span><div class="txt">${
    fs.map(f=>f.header?`<div class="fh">${esc(f.text)}</div>`:flagBody(f)).join('')}</div></div>`).join(''));
}

/* ── the log: one session's feed, the lower part of its pane, where its records were read. Asked for a page at a time
      (`/api/session/log`, newest last) with its files (`/api/session/files`): at the pick, and again once the session
      has moved; a page further back on asking. ── */
let LOG_SID='';
let LOG=null, LOG_BUSY=false, LOG_AGAIN=null, LOG_AT='';
const LOG_OPEN=new Set();
const LOG_FAILED='The log could not be read. ';
// what has moved in a session since its log was asked for: its last turn, its spend, its helpers' states
const logStamp=x=>[x.spoke,x.tokens&&x.tokens.total,(x.children||[]).map(k=>k.state+(k.end||'')).join()].join('|');
/* ── a tool call, as one row: the tool, what it was aimed at, and how much. A Read says which lines came back and of how
      many; an Edit how many lines it moved; a Bash its one-line description, the command on its hover. Nothing of a
      result's text is here. ── */
function callWhat(c){
  if(c.path)return `<span title="${esc(c.path)}">${fileName(c)}</span>`;
  return `<span title="${esc(c.cmd||c.note||'')}">${esc(c.note||'')}${c.agent?` <span class="dim">· ${esc(c.agent)}</span>`:''}</span>`;
}
function callHow(c){
  if(c.error)return 'failed';
  if(c.interrupted)return 'interrupted';
  if(c.name==='Read'){
    if(c.img)return 'image';
    if(c.lines==null)return '';
    if(c.total&&c.lines>=c.total)return `all ${c.total} lines`;
    const a=c.start||1, b=a+c.lines-1;
    return `lines ${a}–${b}${c.total?` of ${c.total}<span class="cov" title="${Math.round(100*c.lines/c.total)}% of the file"><i data-ml="${Math.min(96,Math.round(100*(a-1)/c.total))}" data-w="${Math.max(4,Math.round(100*c.lines/c.total))}"></i></span>`:''}`;
  }
  if(c.created)return `new${c.lines!=null?` · ${c.lines} lines`:''}`;
  if(c.plus||c.minus)return `+${c.plus||0} −${c.minus||0}`;
  return c.bg?'in the background':'';
}
function callRow(c){
  const how=callHow(c);
  return `<div class="tc${c.error||c.interrupted?' bad':''}"><span class="tn" title="${esc(c.name||'')}">${esc(c.name||'')}</span><span class="what">${callWhat(c)}</span><span class="how">${how}</span></div>`;
}
// What a run of calls touched, said on its shut line: the documents it read or changed, each with how much.
const KEY_KINDS=['idea','task','handoff','reading','doc'];
function runKeys(e){
  const by=new Map();
  for(const c of e.calls||[]){
    if(!c.path||!KEY_KINDS.includes(c.kind)||c.error)continue;
    const f=by.get(c.path)||{path:c.path,kind:c.kind,doc:c.doc,reads:0,spans:[],total:null,edits:0};
    if(c.name==='Read'){f.reads++;f.total=c.total||f.total;
      if(c.lines!=null)f.spans.push([c.start||1,(c.start||1)+c.lines-1])}else f.edits++;
    by.set(c.path,f);
  }
  const fs=[...by.values()];
  if(!fs.length)return '';
  // the union of the slices, never their sum: five reads of the same 200 lines are 200 lines
  for(const f of fs){let end=0;f.lines=0;
    for(const [a,b] of f.spans.sort((x,y)=>x[0]-y[0])){const from=Math.max(a,end+1);if(b>=from){f.lines+=b-from+1;end=b}}}
  const one=f=>`<span class="kf">${fileName(f)}<span class="how"> ${[f.reads?(f.total?(f.lines>=f.total?'all':Math.min(99,Math.round(100*f.lines/f.total))+'%'):'read'):'',f.edits?'edited':''].filter(Boolean).join(' · ')}</span></span>`;
  return ` <span class="keys">· ${fs.slice(0,5).map(one).join(' · ')}${fs.length>5?` · +${fs.length-5} more`:''}</span>`;
}
/* ── a helper's run, in its session's feed: one line where it started, its calls counted and the failed ones named,
      whether it is still running. ── */
const childWord=c=>c.state==='running'?'running':(c.end||'done');
const QS_CLS=['running','finished','failed','stopped'];
function childCounts(c){return `${c.n} tool call${c.n===1?'':'s'}${c.failed?` · <span class="b">${c.failed} failed</span>`:''}`}
function childCalls(c){const calls=c.calls||[], more=c.n-calls.length;
  return (more>0?`<div class="dim">${more} call${more===1?'':'s'}, listed in the helper's own record only</div>`:'')+(calls.length?calls.map(callRow).join(''):more>0?'':'<div class="dim">no call yet</div>')}
function childEntry(e,t){
  const k=`${e.sid}:${e.id}`, word=childWord(e);
  const open=`<div class="le child ${LOG_OPEN.has(k)?'open':''}" data-lt="${esc(k)}" data-k="${esc(e.id)}">${t}<div class="lx">`;
  return open+`<span class="lsum" title="click to list its calls"><span class="caret">▸</span> <span class="via">${esc(e.agent||'helper')}</span> ${esc(e.what||e.id)}</span> <span class="keys">· ${childCounts(e)} · <span class="qs ${QS_CLS.includes(word)?word:''}">${esc(word)}</span></span>`
    +`<div class="ltools">${childCalls(e)}</div></div></div>`;
}
/* ── an agent's prose: its task and question ids and the files it names, found in its text, as tokens -- a file's
      opens in the panel -- and the rest as text with its bold and code marks ── */
const PROSE_REF=/`([A-Za-z0-9_][\w./-]*\.md|[TA][1-9][0-9]{0,5})`|(^|[^\w./-])([A-Za-z0-9_][\w./-]*\.md)(?![\w/-])|\b([TA][1-9][0-9]{0,5})\b/g;
function proseRefs(s){
  const out=[], re=new RegExp(PROSE_REF.source,'g'), text=t=>{if(t)out.push({kind:'text',text:t})};
  let at=0, m;
  while((m=re.exec(s))){
    const id=m[1]||m[3]||m[4], from=m.index+(m[2]||'').length;
    const r=/\.md$/.test(id)?(docOk(id)?{kind:'file',path:id}:null):{kind:id[0]==='T'?'task':'ask',id};
    if(!r)continue;
    text(s.slice(at,from));out.push(r);at=m.index+m[0].length;
  }
  text(s.slice(at));
  return out;
}
function proseTok(r){
  if(r.kind==='text')return `<span class="txt">${mdLite(esc(r.text))}</span>`;
  if(r.kind==='task')return tokT(r.id);
  if(r.kind==='ask')return tok(r.id,'ask');
  return wkTok({kind:wkKind({path:r.path,sid:LOG&&LOG.sid}),path:r.path,label:r.path,secs:[]});
}
function proseHtml(refs){return refs.length?`<span class="refs wrap">${refs.map(proseTok).join('')}</span>`:''}
function logEntry(e){
  const t=`<span class="lt" title="${esc(stamp(e.t))}">${hm(e.t)}</span><span class="ld"></span>`, who='';
  const cut=e.more?' <span class="dim" title="the text went past the cap and was cut here">[cut]</span>':'';
  const key=`data-k="${esc(e.t+'|'+e.kind)}"`;       // what the feed finds again after a redraw
  if(e.kind==='prose')return `<div class="le prose" ${key}>${t}${who}<div class="lx">${proseHtml(proseRefs(e.text))}${cut}</div></div>`;
  if(e.kind==='prompt')return `<div class="le prompt" ${key}>${t}${who}<div class="lx"><b>you ›</b> ${esc(e.text)}${cut}</div></div>`;
  // a /compact (or an automatic one): one folded line, the summary under it, a copy of all of it a click away
  if(e.kind==='compact'){const k=`${e.sid}:${e.t}:compact`, kt=n=>n>=1000?Math.round(n/1000)+'k':String(n);
    const how=[e.trigger==='manual'?'/compact':e.trigger==='auto'?'automatic, the window was full':'',
      e.pre?`${kt(e.pre)} → ${kt(e.post||0)} tokens`:''].filter(Boolean).join(' · ');
    return `<div class="le compact ${LOG_OPEN.has(k)?'open':''}" data-lt="${esc(k)}" ${key}>${t}${who}<div class="lx"><span class="lsum" title="click to read the summary the conversation was compacted to"><span class="caret">▸</span><span class="ctag">compacted</span>${esc(how)}</span>`
      +`<button class="lcopy" data-logcopy="${esc(e.t)}" title="copy the whole summary">copy</button><div class="lcbody">${esc(e.text)}${cut}</div></div></div>`}
  if(e.kind==='tools'){const k=`${e.sid}:${e.t}`, calls=e.calls||[];
    return `<div class="le tools ${LOG_OPEN.has(k)?'open':''}" data-lt="${esc(k)}" ${key}>${t}${who}<div class="lx"><span class="lsum" title="click to list the calls"><span class="caret">▸</span> ${e.n} tool call${e.n>1?'s':''}</span>${runKeys(e)}<div class="ltools">${calls.map(callRow).join('')}${e.n>calls.length?`<div class="dim">+${e.n-calls.length} more</div>`:''}</div></div></div>`}
  return childEntry(e,t+who);
}
// a page of the log holds this many entries of its record, and the helper lines that fall among them
const LOG_PAGE=40;
// how many days the entries drawn reach back from the log's time
function logDays(d){const a=parseTs((d.entries[0]||{}).t), b=parseTs(d.as_of);
  return a&&b?Math.max(1,Math.ceil((b-a)/864e5)):0}
function renderLog(d,keepScroll){
  LOG=d;
  const feed=document.getElementById('log-feed'), head=document.getElementById('log-head');
  const n=d.entries.length, k=d.more?d.earlier:0, days=logDays(d);
  document.getElementById('log-aside').textContent=`${k!=null?`${n} of ${n+k} entries`:`${n} entr${n===1?'y':'ies'} · more before them`}${days?` · last ${days} day${days===1?'':'s'}`:''}${d.as_of?` · as of ${hm(d.as_of)}`:''}`;
  paint(head,`<span class="lg"><span><i class="lg-a"></i>agent</span><span><i class="lg-p"></i>you ›</span><span><i class="lg-t"></i>▸ tool calls</span><span title="a helper this session started: one line, where it started"><i class="lg-c"></i>▸ its helpers</span><span title="the conversation cut down to a summary by /compact, or by Claude Code when the window filled"><i class="dash"></i>▸ compacted</span></span>`);
  const older=d.more?`<div class="logmore"><button data-logmore="1">↑ ${k?`${Math.min(LOG_PAGE,k)} `:''}earlier</button> <span>${k?`${k} `:''}more before this</span></div>`:'';
  // Reading the newest entry: stay there as the feed grows. Scrolled up into it, or paging back: stay on the entry you
  // were at, found again by its key and put back where it sat.
  const atEnd=feed.scrollHeight-feed.scrollTop-feed.clientHeight<24;
  let anchor=null;
  if(keepScroll==='older'||(keepScroll&&!atEnd)){const top=feed.getBoundingClientRect().top;
    for(const el of feed.querySelectorAll('.le')){const r=el.getBoundingClientRect();
      if(r.bottom>top){anchor={k:el.dataset.k,d:r.top-top};break}}}
  paint(feed,older+(d.entries.length?d.entries.map(e=>logEntry(e)).join(''):'<div class="empty">nothing in its record yet</div>'));
  const back=anchor&&[...feed.querySelectorAll('.le')].find(el=>el.dataset.k===anchor.k);
  if(back)feed.scrollTop+=back.getBoundingClientRect().top-feed.getBoundingClientRect().top-anchor.d;
  else feed.scrollTop=feed.scrollHeight;
  // a font arriving after this re-wraps the feed and leaves the newest entry below the fold
  if(!keepScroll&&document.fonts&&document.fonts.status!=='loaded'){const top=feed.scrollTop;
    document.fonts.ready.then(()=>{if(Math.abs(feed.scrollTop-top)<2)feed.scrollTop=feed.scrollHeight})}
  if(d.sid)renderFiles(d.sid);
  if(d.sid&&d.sid===RAIL_SNAP){RAIL_SNAP='';railTo()}
}
// The feed is as tall as the questions above it leave. Read at its newest entry, it stays on that entry when a question
// opens or shuts over it.
{const feed=document.getElementById('log-feed');let atEnd=true;
 feed.addEventListener('scroll',()=>{atEnd=feed.scrollHeight-feed.scrollTop-feed.clientHeight<24},{passive:true});
 if(typeof ResizeObserver!=='undefined')new ResizeObserver(()=>{if(atEnd)feed.scrollTop=feed.scrollHeight}).observe(feed)}
// a session was picked: its feed from the newest entry, the last one's cleared first
function openLog(sid){
  if(LOG_SID!==sid){LOG_SID=sid;LOG=null;
    paint(document.getElementById('log-feed'),'<div class="empty">loading…</div>');
    paint(document.getElementById('log-head'),'');document.getElementById('log-aside').textContent='';
    renderFiles(sid)}
  loadLog();
}
async function loadLog(opts={}){
  if(!LOG_SID)return;
  if(LOG_BUSY){LOG_AGAIN=opts;return}                    // a pick or a page asked for mid-fetch is loaded after it
  LOG_BUSY=true;
  const sid=LOG_SID, x=sessById(CURRENT||{},sid), q='?session='+encodeURIComponent(sid);
  const same=LOG&&LOG.sid===sid, older=opts.before!=null&&same&&Number.isInteger(opts.before)&&opts.before>0;
  if(x)LOG_AT=logStamp(x);
  try{const [lg,fl]=await Promise.all([Kit.api('/api/session/log'+q+(older?'&before='+opts.before:'')),older?null:Kit.api('/api/session/files'+q)]);
    if(sid!==LOG_SID){/* the pick moved on while this was in flight */}
    else renderLog(logOf(sid,lg,fl,older?LOG:null),older?'older':same)}
  catch(err){if(sid===LOG_SID)paint(document.getElementById('log-feed'),`<div class="err">${esc(LOG_FAILED+Kit.sentence(err&&err.code))}</div>`)}
  finally{LOG_BUSY=false;if(LOG_AGAIN){const o=LOG_AGAIN;LOG_AGAIN=null;loadLog(o)}}
}
// a compaction's copy: the whole summary, read from the feed the dashboard holds
document.addEventListener('click',async e=>{
  const b=e.target.closest('[data-logcopy]');if(!b)return;
  e.stopPropagation();e.preventDefault();
  const x=((LOG&&LOG.entries)||[]).find(x=>x.kind==='compact'&&x.t===b.dataset.logcopy);
  if(x)toast(await copyText(x.text)?`copied · the summary, ${x.text.length.toLocaleString()} characters`:'could not reach the clipboard — open it and select it by hand');
},true);
document.addEventListener('click',e=>{
  const m=e.target.closest('[data-logmore]');
  if(m){e.stopPropagation();if(LOG&&LOG.before)loadLog({before:LOG.before});return}
  // a run's own line opens and shuts it: a run of calls, a helper, a compaction; a file's link inside it is itself
  const sum=e.target.closest('.lsum'), t=sum&&sum.closest('[data-lt]');
  if(t){const k=t.dataset.lt;LOG_OPEN.has(k)?LOG_OPEN.delete(k):LOG_OPEN.add(k);t.classList.toggle('open');return}
});

/* ── the Sessions panel's two views: `active` is every session still at work; `archived` is every one you archived,
      every one that has ended, and every one with no record for a day that nothing holds open ── */
const SESS_VIEWS=['active','archived'];
const SESS_VIEW_WHY={active:'every session still at work, newest first',
  archived:'every session you archived, every one that has ended, and every one with no record for a day that nothing holds open'};
const SESS_EMPTY={active:'no active session — the rest are under archived',archived:'nothing archived or inactive'};
let SESS_VIEW='active';try{const v=localStorage.getItem(KIT_KEY+'board.sessions');if(SESS_VIEWS.includes(v))SESS_VIEW=v}catch(e){}
// a session never given a prompt (`empty`) is in no view at all: the rail counts it
const sessView=x=>x.empty?null:x.archived||x.inactive?'archived':'active';
// the one filter the Sessions panel and the strip share: the cards of the view that is on
function sessionRows(s){return s.sessions.filter(x=>sessView(x)===SESS_VIEW)}
// The card head's chips: the tasks it holds; a session that holds nothing shows the task it named.
function headTids(x){const out=[...(x.tids||[])].filter(Boolean);
  (x.claimed_tids||[]).forEach(t=>{if(!out.includes(t))out.push(t)});
  const held=x.claimed_tids||[];
  if(held.length)return out.filter(t=>held.includes(t));
  return out.length?out:[x.tid]}
function mentionedTids(x){const held=x.claimed_tids||[];
  if(!held.length)return [];
  return [...new Set([...(x.tids||[]),x.tid].filter(t=>t&&!held.includes(t)))]}
// who holds a task now
function holdersOf(tid){return ((CURRENT||{}).in_flight||[]).filter(g=>(g.tasks||[]).some(t=>t.tid===tid&&t.claim==='live'))}
function mentionedLine(x){const m=mentionedTids(x);
  if(!m.length)return '';
  const who=t=>{const h=holdersOf(t).filter(g=>g.session_id!==x.session_id);
    return h.length?'<span class="dim">held by</span> '+h.map(g=>sessWho(g.session_id,g.session_name)).join(', '):'<span class="dim">held by no session now</span>'};
  return `<dt title="the tasks this session holds: it picked them up">holds</dt><dd>${headTids(x).map(t=>tokT(t)).join(' ')}</dd>`
    +`<dt title="tasks this session named in its report without holding them">mentioned</dt><dd>${m.map(t=>`${tokT(t)} <span class="dim">·</span> ${who(t)}`).join('<br>')}</dd>`}
document.addEventListener('click',e=>{
  const b=e.target.closest('[data-sessview]');if(!b)return;
  e.stopPropagation();const v=b.dataset.sessview;if(!SESS_VIEWS.includes(v))return;SESS_VIEW=v;
  try{localStorage.setItem(KIT_KEY+'board.sessions',SESS_VIEW)}catch(x){}
  // a view asked for by name drops a task pick: the pick lists every view at once
  if(ASK_T.size){ASK_T.clear();saveAskT();renderHome(CURRENT)}else{renderSessions(CURRENT);renderHomeBar(CURRENT)}
});

// A question's address opens the Board with its row open; a closed one opens the closed questions.
openAsk=function(id){
  if(!AID_OK.test(id)||!CURRENT)return;
  const t=document.getElementById('tab-board');if(t.getAttribute('aria-selected')!=='true')t.click();
  if(HOME_SID)selectSession('',{keepScroll:true});
  OPEN.add(id);
  if(!knownAsk(id)&&!ASK_CLOSED){ASK_CLOSED=true;loadClosed()}
  renderHome(CURRENT);
  const r=document.querySelector(`#asks-rows .row.ask[data-open="${id}"]`);if(r&&typeof r.scrollIntoView==='function')r.scrollIntoView({block:'center'});
};

/* ── the writes. Each takes its id from the state, never from the markup alone, and says a refusal in its own words. ── */
const knownAsk=id=>[...((CURRENT||{}).asks||[]),...((CURRENT||{}).asks_deferred||[])].find(a=>a.id===id);
const knownSess=sid=>((CURRENT||{}).sessions||[]).find(x=>x.session_id===sid);
/* ── archive a session: off the active list, and back the moment it reports again ── */
document.addEventListener('click',async e=>{
  const l=e.target.closest('[data-archlocked]');
  if(l){e.stopPropagation();toast(l.title);return}
  const b=e.target.closest('[data-archive]');
  if(!b)return;
  e.stopPropagation();
  const x=knownSess(b.dataset.archive), act=b.dataset.act;if(!x||(act!=='archive'&&act!=='unarchive'))return;
  b.disabled=true;b.classList.add('busy');
  try{
    await Kit.api('/api/session/archive',{session:x.session_id,archived:act==='archive'});
    unpaint(b);toast(act==='archive'?`archived · ${x.session_id.slice(0,8)} · it comes back when it stirs`:`back with the active sessions · ${x.session_id.slice(0,8)}`);refresh(true);
  }catch(err){b.disabled=false;b.classList.remove('busy');toast(Kit.sentence(err&&err.code))}
});
/* ── seen, close unanswered, snooze and wake: one question at a time ── */
document.addEventListener('click',async e=>{
  const d=e.target.closest('[data-dismiss],[data-defer]');
  if(!d)return;
  const defer=d.hasAttribute('data-defer');
  e.stopPropagation();
  const a=knownAsk(defer?d.dataset.defer:d.dataset.dismiss), hours=+d.dataset.hours;
  if(!a||(defer&&![0,4,24,72].includes(hours)))return;
  d.disabled=true;d.textContent='…';closeSnooze();
  try{
    await (defer?Kit.api('/api/ask/defer',{id:a.id,hours}):Kit.api('/api/ask/close',{id:a.id,text:a.type==='fyi'?'seen':''}));
    unpaint(d);if(ASK_CLOSED||OPEN.has('closed:'+a.from_id))loadClosed();
    refresh(true);
  }catch(err){d.disabled=false;d.textContent='failed';toast(Kit.sentence(err&&err.code))}
});
/* ── seen all fyi: each note the chip lists, still an open note in the state, is closed the way its own `seen`
      button closes it ── */
document.addEventListener('click',async e=>{
  const b=e.target.closest('[data-seenall]');if(!b)return;
  e.stopPropagation();
  if(b.disabled||!CURRENT||b.closest('.panel.shut'))return;
  const listed=[...new Set(String(b.getAttribute('data-seenall')||'').split(' ').filter(id=>AID_OK.test(id)))];
  const ids=listed.filter(id=>(CURRENT.asks||[]).some(a=>a.id===id&&a.type==='fyi'));
  if(!ids.length)return;
  b.disabled=true;b.textContent='…';let bad=0;
  for(const id of ids){                        // one at a time: the records take one line at a time
    try{await Kit.api('/api/ask/close',{id,text:'seen'})}catch(err){bad++}
  }
  if(bad){b.disabled=false;b.textContent=`${bad} failed`}else unpaint(b);
  refresh(true);
});
/* ── snooze: a small menu under the button -- 4 h, a day, three days ── */
const snzEl=document.getElementById('snzmenu');
function closeSnooze(){snzEl.hidden=true;snzEl.innerHTML=''}
document.addEventListener('click',e=>{
  const b=e.target.closest('[data-snooze]');
  if(!b){if(!e.target.closest('#snzmenu'))closeSnooze();return}
  e.stopPropagation();
  const a=knownAsk(b.dataset.snooze);if(!a)return;
  snzEl.innerHTML=`<span class="dim">snooze ${esc(a.id)}</span>`+SNOOZE_HOURS.map(([h,w])=>`<button class="dismiss" data-defer="${esc(a.id)}" data-hours="${h}">${w}</button>`).join('');
  snzEl.hidden=false;
  const r=b.getBoundingClientRect(), w=snzEl.offsetWidth;
  snzEl.style.top=(r.bottom+4)+'px';snzEl.style.left=Math.max(8,Math.min(r.right-w,innerWidth-w-8))+'px';
});
addEventListener('scroll',closeSnooze,{passive:true});
/* ── the task chips: filter, several at once; `snoozed` lists what is put off; a session's link opens its pane ── */
document.addEventListener('click',e=>{
  const g=e.target.closest('[data-gosess]');
  if(g){e.stopPropagation();if(sessById(CURRENT,g.dataset.gosess))selectSession(g.dataset.gosess);return}
  const c=e.target.closest('[data-askt],[data-asksnz],[data-asktclear],[data-askclosed]');if(!c)return;
  e.stopPropagation();
  if(c.dataset.asksnz)ASK_SNOOZED=!ASK_SNOOZED;
  else if(c.dataset.askclosed){ASK_CLOSED=!ASK_CLOSED;if(ASK_CLOSED)loadClosed()}
  else if(c.dataset.asktclear){ASK_T.clear();saveAskT()}
  else{const k=c.dataset.askt;ASK_T.has(k)?ASK_T.delete(k):ASK_T.add(k);saveAskT()}
  renderHome(CURRENT);
});
/* ── an answer: enter sends it; the box is off while it is on its way ── */
document.addEventListener('keydown',async e=>{
  const i=e.target.closest&&e.target.closest('[data-answer]');
  if(!i||e.key!=='Enter')return;
  e.preventDefault();e.stopPropagation();
  const text=i.value.trim(), a=knownAsk(i.dataset.answer);
  if(!text||!a||a.type==='fyi'){i.classList.add('bad');return}
  if(i.disabled)return;
  i.disabled=true;
  try{
    await Kit.api('/api/ask/answer',{id:a.id,text});
    i.disabled=false;i.value='';DRAFTS.delete('a:'+a.id);copyDraft(i);i.blur();
    toast(`${a.id} answered · ${routeWord(a)}`);refresh(true);
  }catch(err){i.disabled=false;i.classList.add('bad');toast(Kit.sentence(err&&err.code))}
});
/* ── a session's name: enter saves it, an empty box clears it ── */
document.addEventListener('keydown',async e=>{
  const i=e.target.closest&&e.target.closest('[data-nick]');
  if(!i||e.key!=='Enter')return;
  e.preventDefault();e.stopPropagation();
  const x=knownSess(i.dataset.nick);if(!x||i.disabled)return;
  // an unchanged name sends nothing; an empty box clears the name
  const want=i.value;if(want.trim()===(x.nickname||'').trim())return;
  i.disabled=true;
  try{
    await Kit.api('/api/session/name',{session:x.session_id,name:want});
    i.disabled=false;i.classList.remove('bad');DRAFTS.delete('n:'+x.session_id);i.blur();refresh(true);
  }catch(err){i.disabled=false;i.classList.add('bad');toast(Kit.sentence(err&&err.code))}
});
/* ── typed words: kept by question, and by session for a name, as they are typed, and shown in every box of that
      question or session; put back after every draw, with the caret where it was while the box held the focus;
      dropped once sent. They stay in this tab's memory and are never stored. ── */
const DRAFTS=new Map();
const draftKey=i=>i.hasAttribute('data-answer')?'a:'+i.getAttribute('data-answer'):i.hasAttribute('data-nick')?'n:'+i.getAttribute('data-nick'):'';
const caretOf=i=>[Number(i.selectionStart)||0,Number(i.selectionEnd)||0];
function noteDraft(i){
  const k=draftKey(i);if(!k)return;
  const x=k[0]==='n'?knownSess(k.slice(2)):null;
  if(k[0]==='n'?i.value===((x&&x.nickname)||''):!i.value)DRAFTS.delete(k);
  else DRAFTS.set(k,{text:i.value,at:caretOf(i)});
}
// whether a box holds words typed and not sent
function typedIn(i){return DRAFTS.has(draftKey(i))}
// every other box of the same question or session shows the same words
function copyDraft(i){
  const k=draftKey(i);if(!k)return;
  document.querySelectorAll('[data-answer],[data-nick]').forEach(o=>{if(o!==i&&draftKey(o)===k&&o.value!==i.value)o.value=i.value});
}
document.addEventListener('input',e=>{const i=e.target.closest&&e.target.closest('[data-answer],[data-nick]');if(i){noteDraft(i);copyDraft(i)}});
document.addEventListener('keyup',e=>{const i=e.target.closest&&e.target.closest('[data-answer],[data-nick]');
  if(i&&DRAFTS.has(draftKey(i)))DRAFTS.get(draftKey(i)).at=caretOf(i)});
// before a draw replaces a box that holds the focus: its caret, and its key so the new box takes the focus back
function draftsBefore(el){
  const f=document.activeElement, i=f&&f.closest&&f.closest('[data-answer],[data-nick]');
  if(!i||!el.contains(i))return null;
  const k=draftKey(i);if(DRAFTS.has(k))DRAFTS.get(k).at=caretOf(i);
  return k;
}
// after every draw, changed or not: each box holds its draft, or its drawn value when it has none
function draftsAfter(el,keep){
  el.querySelectorAll('[data-answer],[data-nick]').forEach(i=>{
    const k=draftKey(i), d=DRAFTS.get(k), want=d?d.text:i.hasAttribute('data-nick')?(i.getAttribute('value')||''):'';
    if(i.value!==want)i.value=want;
    if(k!==keep)return;
    i.focus();
    if(d&&typeof i.setSelectionRange==='function')try{i.setSelectionRange(d.at[0],d.at[1])}catch(e){}
  });
}
// signing out shows them, so that no typed word is lost without a word
Kit.unsent(()=>[...DRAFTS].map(([k,d])=>[k[0]==='a'?k.slice(2):'the name of '+k.slice(2,10),d.text]));
