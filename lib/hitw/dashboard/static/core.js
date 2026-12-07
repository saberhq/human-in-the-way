/* The dashboard's shared part: ids as tokens, the clock, the tooltip, the toast, the folds, the theme, the tabs,
   the keys, the addresses, the footer, and the refresh that draws every view. */

/* ── the adapter: what the footer reads, from the kit's answers ── */
Kit.adapt((s,raw)=>{
  const tasks=((raw.tasks||{}).tasks)||[], ideas=((raw.ideas||{}).ideas)||[], st=raw.state||{};
  const open=tasks.filter(t=>t.status==='open'), byP={};
  open.forEach(t=>{if(/^p[123]$/.test(t.priority||''))byP[t.priority]=(byP[t.priority]||0)+1});
  const ib={};ideas.forEach(i=>{const k=String(i.status||'');if(k)ib[k]=(ib[k]||0)+1});
  s.repo={tasks:{open:open.length,partial:0,by_priority:byP,held:open.filter(t=>t.hold).length,
    retired:tasks.filter(t=>t.status==='retired').length},ideas_by_status:ib};
  const sess=(st.sessions||[]).filter(x=>!x.archived&&!x.empty), needs=st.needs_you||[];
  const pr=st.project||{}, pieces=pr.pieces&&typeof pr.pieces==='object'?Object.keys(pr.pieces).filter(k=>pr.pieces[k]===true):[];
  const asks=needs.concat(st.notes||[]);
  s.foot={title:typeof pr.mark==='string'&&pr.mark.trim()?pr.mark:typeof pr.title==='string'?pr.title:'',pieces,sessions:sess.length,needs:sess.filter(x=>x.needs_you===true).length,
    asks:asks.length,blocking:needs.filter(a=>a.blocking===true).length,store:(st.store||{}).state||''};
  // the repository's cells, the plan's usage as Claude Code last stored it, and this machine's choices
  const rp=st.repo&&typeof st.repo==='object'?st.repo:null, ch=st.choices&&typeof st.choices==='object'?st.choices:null;
  if(rp)Object.assign(s.repo,{trees:rp.trees,commits:rp.commits,last_commit:rp.last_commit,left_out:rp.left_out,git:rp.git});
  s.choices=ch;
  s.kit=st.kit&&typeof st.kit==='object'?st.kit:null;
  s.task_types=taskTypesOf(st.task_types);
  s.usage=ch&&ch['reads.claude_code']===true&&st.usage&&typeof st.usage==='object'?st.usage:null;
});

/* ── tokens: every id is a plain mono text run, copyable; hover lights its copies ── */
const tok = (text, cls, id, title) => `<span class="tok ${cls||''}" data-id="${esc(id||text)}"${title?` title="${esc(title)}"`:''}>${esc(text)}</span>`;
// every task by id, rebuilt on each draw, so a task id anywhere can say what it is
let TASKS={};
// every idea's status by slug, rebuilt on each draw
let IDEA_STATUS={};
// a task id looks the same wherever it is
const tokT = tid => {
  if(!tid) return '<span class="dim">—</span>';
  const d=TASKS[tid];
  return `<span class="tok tid" data-id="${esc(tid)}" title="${esc(d?d.text:'no task by this id')}">${esc(tid)}</span>`;
};
const tokS = name => name ? tok(name, 'sess', null, name) : '<span class="dim">—</span>';

/* ── a task's type: a word of the project's list, coloured by its place in that list ── */
const TYPE_OK=/^[a-z][a-z0-9-]{0,19}$/, TYPE_MAX=10;
const TYPE_WHY='its type, from the task file', TYPE_ODD='its type, from the task file; not one of the project\'s task types';
// the project's list, as the last answer gave it
let TASK_TYPES=[];
function taskTypesOf(v){const out=[];
  (Array.isArray(v)?v:[]).forEach(w=>{if(typeof w==='string'&&TYPE_OK.test(w)&&!out.includes(w)&&out.length<TYPE_MAX)out.push(w)});
  return out}
// a type as an answer gave it, or null when it is not a word of the allowed shape
const taskType=v=>typeof v==='string'&&TYPE_OK.test(v)?v:null;
// the colour of a type: its place in the project's list, or none for a word the list does not hold
function typeCls(v){const i=TASK_TYPES.indexOf(v);return i>=0&&i<TYPE_MAX?'ty-'+i:''}
const typePill=t=>t.type?`<span class="pill ty${typeCls(t.type)?' '+typeCls(t.type):''}" title="${esc(typeCls(t.type)?TYPE_WHY:TYPE_ODD)}">${esc(t.type)}</span>`:'<span class="dim">—</span>';

/* ── helpers ── */
function esc(s){return String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
function pad(n){return String(n).padStart(2,'0')}
/* Every time is shown in the browser's own time zone, through one formatter. */
const BOARD_TZ=Intl.DateTimeFormat().resolvedOptions().timeZone;
const _ZF=new Intl.DateTimeFormat('en-US',{timeZone:BOARD_TZ,hourCycle:'h23',year:'numeric',month:'numeric',
  day:'numeric',hour:'numeric',minute:'numeric',second:'numeric'});
// a moment's wall clock in that zone: {y, mo (1-12), d, h, mi, s}
function zp(d){const o={};for(const p of _ZF.formatToParts(d))o[p.type]=+p.value;return {y:o.year,mo:o.month,d:o.day,h:o.hour%24,mi:o.minute,s:o.second}}
// how far the zone's clock is from UTC at that moment, in minutes
function zoff(d){const p=zp(d);return (Date.UTC(p.y,p.mo-1,p.d,p.h,p.mi,p.s)-Math.floor(d.getTime()/1e3)*1e3)/60e3}
// `YYYY-MM-DD`, the zone's day of a stamp
function ymd(iso){const d=parseTs(iso);if(!d)return '';const p=zp(d);return `${p.y}-${pad(p.mo)}-${pad(p.d)}`}
// a stamp, or a bare date read as midnight of that day in the zone
function parseTs(iso){if(!iso)return null;const m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if(m){const t=Date.UTC(+m[1],m[2]-1,+m[3]);return new Date(t-zoff(new Date(t))*60e3)}
  const d=new Date(iso);return isNaN(d)?null:d}
function hm(iso){const d=parseTs(iso);if(!d)return '—';const p=zp(d);return `${pad(p.h)}:${pad(p.mi)}`}
// `Mar 12 15:30`, or `Mar 12` for a bare date
function stamp(iso){const d=parseTs(iso);if(!d)return '—';return /^\d{4}-\d{2}-\d{2}$/.test(iso)?day(iso):`${day(iso)} ${hm(iso)}`}
function hms(iso){const d=new Date(iso);if(isNaN(d))return '—';const p=zp(d);return `${pad(p.h)}:${pad(p.mi)}:${pad(p.s)}`}
// the zone's short name as this browser spells it, for the header clock
function tz(){try{return (new Intl.DateTimeFormat('en-US',{timeZone:BOARD_TZ,timeZoneName:'short'}).formatToParts(new Date())
  .find(p=>p.type==='timeZoneName')||{}).value||''}catch(e){return ''}}
const MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
// the day a stamp falls on: `Mar 12`
function day(iso){const m=/^(\d{4})-(\d{2})-(\d{2})$/.exec(iso||'');if(m)return `${MON[m[2]-1]} ${+m[3]}`;
  const d=parseTs(iso);if(!d)return '—';const p=zp(d);return `${MON[p.mo-1]} ${p.d}`}
// `21:07` for today and `Mar 11` before; `whenAt` keeps the time on an older day
function isToday(iso){return day(iso)===day(new Date(Kit.now()).toISOString())}
function whenShort(iso){return parseTs(iso)?(isToday(iso)?hm(iso):day(iso)):''}
function whenAt(iso){return parseTs(iso)?(isToday(iso)?hm(iso):`${day(iso)} ${hm(iso)}`):'—'}
function ago(iso,now=Kit.now()){const d=parseTs(iso);if(!d)return '—';const m=Math.max(0,Math.round((now-d)/60e3));if(m<1)return 'now';if(m<60)return m+' min';const h=Math.floor(m/60);if(h<24)return h+'h '+pad(m%60)+'m';return Math.floor(h/24)+'d '+(h%24)+'h'}
// `6 min ago`, and `just now` for the first minute
const agoAgo=iso=>{const a=ago(iso);return a==='now'?'just now':a+' ago'};
function emptyEl(name,writer){return `<div class="empty">${esc(name)} — no rows yet — written by ${esc(writer)}</div>`}
// a name drawn without the nine marks that reorder text around them: U+202A–U+202E and U+2066–U+2069
const BIDI=/[‪-‮⁦-⁩]/g;
const unbidi=s=>String(s??'').replace(BIDI,'');
// Text read from outside the kit (a title, a model, a path, a log's words): one line with no control, direction or
// invisible character, `max` characters at most; empty when it is not text.
const READ_DROP=/[\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]/g;
function readLine(v,max){if(typeof v!=='string')return '';const t=v.replace(READ_DROP,' ').replace(/\s+/g,' ').trim();
  return t.length>max?t.slice(0,max-1).trimEnd()+'…':t}
// ...and as several lines: the line break and the tab kept
function readText(v,max){if(typeof v!=='string')return '';const t=v.replace(/\r\n?/g,'\n').replace(READ_DROP,c=>c==='\n'||c==='\t'?c:'');
  return t.length>max?t.slice(0,max):t}
// a count from an answer: a whole number from zero, or null
const readCount=v=>Number.isInteger(v)&&v>=0?v:null;
// a time from an answer, as the records write one, or null
const READ_ISO=/^\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d:\d\d)$/;
const readWhen=v=>typeof v==='string'&&READ_ISO.test(v)&&parseTs(v)?v:null;
// a percentage from an answer, 0 to 100, or null
const readPct=v=>typeof v==='number'&&isFinite(v)?Math.max(0,Math.min(100,v)):null;
// The widths a bar takes from a number (`data-w`, `data-ml`, in %), set through each element's style once the
// markup is in place.
function dress(root){
  if(!root||typeof root.querySelectorAll!=='function')return;
  root.querySelectorAll('[data-w],[data-ml]').forEach(n=>{
    const w=Number(n.getAttribute('data-w')), ml=Number(n.getAttribute('data-ml'));
    if(n.hasAttribute('data-w')&&isFinite(w))n.style.width=Math.max(0,Math.min(100,w))+'%';
    if(n.hasAttribute('data-ml')&&isFinite(ml))n.style.marginLeft=Math.max(0,Math.min(100,ml))+'%';
  });
}

/* ── the controls that write, in one place. A container's markup is written only when it differs from what was
      written last, and the time of that write is kept. A press (a pointer going down on a write control, or Enter
      or Space on one that holds the focus) is refused when its container was written less than 600 ms before it, or
      between the press and its release; and once when a resting pointer has another write under it than before the
      container was written. A click writes only on the control that took the press. ── */
const WRITE_BUTTONS='[data-dismiss],[data-defer],[data-snooze],[data-seenall],[data-archive]';
// the boxes that hold the person's words: an answer, a session's name
const WORD_BOXES=['ansin','nickin'];
const MOVED='The list changed as you clicked, so nothing was sent.';
// a press this soon after its container was written is refused; a draw waits this long at most for a pointer that is
// down; the container of a box that holds typed words waits this long after the last key
const PRESS_FRESH_MS=600, DOWN_WAIT_MS=2e3, WORDS_WAIT_MS=10e3;
// a finger's click comes a moment after it lifts: the draw that waited for it waits this long more, or for the click
const TAP_CLICK_MS=500;
const DRAWN=new WeakMap(), HELD=new Set();
// SEEN: the write under a hovering pointer when it last moved or pressed; PRESS: the press being made; DOWN: a pointer
// that is down; WAITING: the draw that waits for it
let SEEN=null, PRESS=null, DOWN=null, AT_XY=null, KEY_AT=-Infinity, WAITING=null, WAIT_T=0;
const tick=()=>typeof performance!=='undefined'&&performance.now?performance.now():Date.now();
const isWordBox=x=>!!(x&&x.classList&&WORD_BOXES.some(c=>x.classList.contains(c)));
// what a press on a write control is a press for: its act, its ids and its words
const writeOf=c=>['dismiss','defer','hours','snooze','seenall','archive','act'].map(k=>c.getAttribute('data-'+k)||'').join('|')+'|'+c.textContent;
// when the containers around a node were last written: the latest of them
function paintedAt(n){let at=-Infinity;for(;n&&n.nodeType===1;n=n.parentNode){const d=DRAWN.get(n);if(d&&d.at>at)at=d.at}return at}
// the container of the box that holds the focus and typed words waits, until the box loses the focus or ten seconds
// pass without a key
function typing(el){
  const a=document.activeElement;
  if(!isWordBox(a)||!el.contains(a))return false;
  return (typeof typedIn==='function'?typedIn(a):!!String(a.value||'').trim())&&tick()-KEY_AT<WORDS_WAIT_MS;
}
// Writes `html` into `el`, unless it is what was written last or a box in `el` is being typed into; true when written.
// Typed words are put back in every box either way.
function paint(el,html){
  if(!el)return false;
  const last=DRAWN.get(el);
  if(last&&last.markup===html&&last.first===el.firstChild){if(typeof draftsAfter==='function')draftsAfter(el,null);return false}
  if(typing(el)){HELD.add(el);return false}
  const keep=typeof draftsBefore==='function'?draftsBefore(el):null, aim=aimed(el);
  el.innerHTML=html;DRAWN.set(el,{markup:html,first:el.firstChild,at:tick()});HELD.delete(el);dress(el);
  if(typeof draftsAfter==='function')draftsAfter(el,keep);
  if(aim!==null)refocus(el,aim);
  return true;
}
// the write of the control in `el` that holds the focus, so the draw can give the focus back to the same control
function aimed(el){const a=document.activeElement;return a&&a.matches&&el.contains(a)&&a.matches(WRITE_BUTTONS)?writeOf(a):null}
function refocus(el,w){const c=[...el.querySelectorAll(WRITE_BUTTONS)].find(x=>writeOf(x)===w);if(c)c.focus({preventScroll:true})}
// a control a handler changed by hand: every container around it is written again at its next draw
function unpaint(n){for(;n&&n.nodeType===1;n=n.parentNode){const d=DRAWN.get(n);if(d)DRAWN.set(n,{markup:null,first:null,at:d.at})}}
// a draw waits while a pointer is down, two seconds at most
function whenFree(draw){
  const left=DOWN?DOWN_WAIT_MS-(tick()-DOWN.at):0;
  clearTimeout(WAIT_T);
  if(left<=0){WAITING=null;try{draw()}catch(e){console.error(e)}return}
  WAITING=draw;WAIT_T=setTimeout(drawWaiting,left);
}
function drawWaiting(){clearTimeout(WAIT_T);const d=WAITING;WAITING=null;if(d)try{d()}catch(e){console.error(e)}}
// once the box has lost the focus, the containers that waited for it are drawn, unless a whole draw already waits
function drawHeld(){
  setTimeout(()=>{if(HELD.size&&CURRENT&&!WAITING&&typeof renderHome==='function')whenFree(()=>renderHome(CURRENT))},0);
}
document.addEventListener('focusout',()=>{if(HELD.size)drawHeld()},true);
document.addEventListener('keydown',e=>{if(isWordBox(e.target))KEY_AT=tick()},true);
document.addEventListener('input',e=>{if(isWordBox(e.target))KEY_AT=tick()},true);
// A press on `c` now, with `seen` the write a hovering pointer had under it; refused when the container was written
// under 600 ms ago (unless the pointer rested on this same write before it was), or was written since the pointer
// last moved and put another write under it.
function judge(c,seen){
  const w=writeOf(c), at=tick(), drawn=paintedAt(c);
  const kept=!!seen&&seen.write===w&&seen.at<drawn;
  const fresh=at-drawn<PRESS_FRESH_MS&&!kept;
  const slid=!!seen&&seen.write!==w&&drawn>seen.at;
  return {el:c,write:w,at,refused:fresh||slid};
}
const isTouch=e=>e.pointerType==='touch';
const writeAt=e=>{const t=e.target;return t&&t.closest?t.closest(WRITE_BUTTONS):null};
document.addEventListener('pointermove',e=>{
  if(isTouch(e)||(AT_XY&&AT_XY.x===e.clientX&&AT_XY.y===e.clientY))return;
  AT_XY={x:e.clientX,y:e.clientY};
  const c=writeAt(e);SEEN={write:c?writeOf(c):null,at:tick()};
},true);
document.addEventListener('pointerdown',e=>{
  if(e.isPrimary===false)return;
  DOWN={at:tick()};
  const c=writeAt(e);
  PRESS=c?Object.assign(judge(c,isTouch(e)?null:SEEN),{by:'pointer'}):null;
  // a finger rests nowhere; the write under a mouse or a pen is remembered, refused or not
  SEEN=isTouch(e)?null:{write:c?writeOf(c):null,at:tick()};
},true);
function released(e){
  if(e.isPrimary===false)return;
  DOWN=null;if(isTouch(e))SEEN=null;
  if(WAITING)setTimeout(drawWaiting,isTouch(e)?TAP_CLICK_MS:0);
}
document.addEventListener('pointerup',e=>{
  released(e);
  // the control that took the press has left the document: no click will come, so the refusal is said here
  if(e.isPrimary!==false&&PRESS&&PRESS.by==='pointer'&&!document.documentElement.contains(PRESS.el)){PRESS=null;toast(MOVED)}
},true);
document.addEventListener('pointercancel',e=>{released(e);if(e.isPrimary!==false&&PRESS&&PRESS.by==='pointer')PRESS=null},true);
document.addEventListener('keydown',e=>{
  if(e.key!=='Enter'&&e.key!==' ')return;
  const c=writeAt(e);if(c)PRESS=Object.assign(judge(c,null),{by:'key'});
},true);
document.addEventListener('click',e=>{
  if(WAITING)setTimeout(drawWaiting,0);
  const c=writeAt(e);
  if(!c)return;
  // a click with no press of its own (a script's, an assistive tool's) is judged as a press made now
  const p=PRESS?PRESS:judge(c,null);PRESS=null;
  if(p.el===c&&!p.refused&&paintedAt(c)<=p.at)return;
  e.preventDefault();e.stopPropagation();toast(MOVED);
},true);
// task and question ids inside escaped text, as tokens
function linkIds(html){return html.replace(/\b([TA]\d+)\b/g,m=>m[0]==='T'?tokT(m):tok(m,'ask'))}
function mdLite(h){return h.replace(/\*\*([^*\n]+)\*\*/g,'<b>$1</b>').replace(/`([^`\n]+)`/g,'<code>$1</code>')}
function replyMd(q){return linkIds(mdLite(esc(q)).replace(/\[([^\]\n]+)\]\([^)\s]+\)/g,'$1')).replace(/\n(?=\s*(?:[-*]|\d+\.) )/g,'<br>').replace(/\n/g,' ')}

/* ── the keys this device keeps, under the kit's prefix ── */
const KIT_KEY=Kit.prefix();

/* ── the footer: one cell per figure, each with its sentence on hover ── */
// the window the commits cell counts over, remembered on this device
const COMMIT_WINS=['7d','1m','life'];
let COMMIT_WIN='life';try{const v=localStorage.getItem(KIT_KEY+'board.commitwin');if(COMMIT_WINS.includes(v))COMMIT_WIN=v}catch(e){}
const FOOT_SUBJECT_CHARS=44;
function footHeight(){const f=document.getElementById('foot');if(f)document.documentElement.style.setProperty('--foot-h',f.offsetHeight+'px')}
if(typeof ResizeObserver!=='undefined')new ResizeObserver(footHeight).observe(document.getElementById('foot'));
const footCell=(k,v,title,cls)=>`<div class="fc${cls?' '+cls:''}"${title?` title="${esc(title)}"`:''}><div class="fk">${k}</div><div class="fv">${v}</div></div>`;
const FOOT_STORE={paused:'paused',off:'off'};
// what is wrong with the records and what to do, with the tool's handle in place of `%s`
const FOOT_STORE_WHY={paused:'git lists a record file, so nothing is saved until that is mended: run `%s doctor`',
  off:'the kit is not turned on in this folder: run `%s init` here'};
function renderFoot(s){
  const r=s.repo||{}, el=document.getElementById('foot-in');
  const cell=footCell;
  const f=s.foot||{}, n=x=>Number(x)||0;
  const np=(f.pieces||[]).length;
  const project=cell(esc(f.title||'project'),`<b>${np}</b> <span class="dim">piece${np===1?'':'s'} on</span>`,(f.pieces||[]).join(' · '),'fg-project');
  const sessions=cell('sessions',`<b>${n(f.sessions)}</b>${n(f.needs)?` <span class="dim">· ${n(f.needs)} need${n(f.needs)===1?'s':''} you</span>`:''}`,
    `${n(f.sessions)} session${n(f.sessions)===1?'':'s'} on the dashboard, ${n(f.needs)} need${n(f.needs)===1?'s':''} you`,'fg-sessions');
  const questions=cell('questions',`<b>${n(f.asks)}</b>${n(f.blocking)?` <span class="dim">· ${n(f.blocking)} blocking</span>`:''}`,
    `${n(f.asks)} open question${n(f.asks)===1?'':'s'}, ${n(f.blocking)} blocking`,'fg-questions');
  // A repository: what a push would carry, then every file of the working tree nobody has committed (changed and new
  // together). Each cell is drawn only where the answer carries its figures.
  const tree=(label,t,key)=>{if(!t||typeof t!=='object')return '';
    const a=readCount(t.ahead), dirty=n(readCount(t.changed))+n(readCount(t.new)), br=readLine(t.branch,60);
    return cell(`${esc(label)} <span class="sub">${esc(br||'—')}</span>`,
      `${a==null?'<span class="dim">no upstream</span>':a?`<b class="warn">${a}</b> <span class="dim">to push</span>`:`<span class="ok">in sync</span>`}`
      +` <span class="dim">·</span> ${dirty?`<b>${dirty}</b> <span class="dim">changed</span>`:'<span class="dim">clean</span>'}`,
      `${label} on ${br||'?'}: ${a==null?'no upstream to compare with':a+' commit'+(a===1?'':'s')+' a push would carry'}. In the working tree: ${n(readCount(t.changed))} tracked file${readCount(t.changed)===1?'':'s'} changed and ${n(readCount(t.new))} new.`,'fg-'+key)};
  const trees=r.trees&&typeof r.trees==='object'?r.trees:{};
  const lc=r.last_commit&&typeof r.last_commit==='object'&&readWhen(r.last_commit.time)?r.last_commit:null, subj=lc?readLine(lc.subject,200):'', sha=lc?readLine(lc.sha,12):'';
  const last=lc?cell('last commit',`<b>${esc(whenAt(lc.time))}</b> <span class="dim">${esc(sha)}</span><span class="fsubj"> ${esc(subj.length>FOOT_SUBJECT_CHARS?subj.slice(0,FOOT_SUBJECT_CHARS-1).trimEnd()+'…':subj)}</span>`,`${stamp(lc.time)} · ${ownKey(REPO_WORD,lc.repo)?REPO_WORD[lc.repo]:'repo'} · ${sha}\n${subj}`,'grow fg-last'):'';
  // the window picked, or 7 days when the answer has no count for it
  const cwOf=w=>r.commits&&typeof r.commits==='object'&&r.commits[w]&&typeof r.commits[w]==='object'?r.commits[w]:null;
  const cwAt=[COMMIT_WIN,'7d'].find(cwOf)||'', cw=cwAt?cwOf(cwAt):null;
  // the window's buttons stand one over another beside the figure
  const commits=cw?`<div class="fc fstack fg-commits" title="${esc(`commits in the window picked: ${n(readCount(cw.public))} in the repository${trees.private?`, ${n(readCount(cw.private))} in the private one`:''}`)}">`
    +`<div class="fcol"><div class="fk">commits</div><div class="fv"><b>${n(readCount(cw.public))+n(readCount(cw.private))}</b></div></div>`
    +`<span class="win vstack">${COMMIT_WINS.map(w=>`<button class="wb ${w===cwAt?'on':''}" data-win="${w}">${w}</button>`).join('')}</span></div>`:'';
  const why=ownKey(LEFT_OUT,r.left_out)?LEFT_OUT[r.left_out]:'';
  const gone=why?cell('repo','<span class="dim">left out</span>',why.replace('%s',readLine(r.git,20)||'?'),'fg-public'):'';
  const repo=gone||`${tree(REPO_WORD.public,trees.public,'public')}${tree(REPO_WORD.private,trees.private,'private')}${last}${commits}`;
  const t=r.tasks||{}, bp=t.by_priority||{};
  const tasks=cell('tasks',`<b>${n(t.open)+n(t.partial)}</b> <span class="dim">open${bp.p1?` · ${n(bp.p1)} p1`:''}</span>`,
    `${n(t.open)} open tasks (${['p1','p2','p3'].filter(k=>bp[k]).map(k=>k+' '+n(bp[k])).join(' · ')}); ${n(t.held)} carry a hold word; ${n(t.retired)} retired`,'fg-tasks');
  const ib=r.ideas_by_status||{}, itotal=Object.values(ib).reduce((a,b)=>a+n(b),0);
  const ideas=cell('ideas',`<b>${itotal}</b>${ib.testing?` <span class="dim">· ${n(ib.testing)} testing</span>`:''}`,Object.entries(ib).map(([k,v])=>`${n(v)} ${k}`).join(' · '),'fg-ideas');
  const word=FOOT_STORE[f.store]||'';
  const records=word?cell('records',`<b class="warn">${word}</b>`,FOOT_STORE_WHY[word].replace('%s',Kit.handle()),'warn'):'';
  paint(el,`<div class="fr">${project}${repo}${sessions}${questions}${tasks}${ideas}${usageCell(s.usage,!!(s.choices&&s.choices['reads.claude_code']===true))}${records}${kitCell(s.kit)}</div>`);
  footFit();
  footHeight();
}
// The footer is one row at every width: the last commit's subject shortens first, to FOOT_SUBJ_MIN at the least; then
// the least needed cells give way, whole, until it fits: the kit's own three first, then the rest; after the seven
// named first, the subject goes and leaves the commit's time and id.
const FOOT_GIVE=['project','questions','sessions','extra','usage','ideas','commits','subject','tasks','private','public','last'];
const FOOT_SUBJ_MIN=96;
// The keys of the cells that give way, in order, for cells `[{key, w}]` in a row `room` wide, `subject` the width of
// the last commit's subject.
function footGive(cells,room,subject){
  let need=cells.reduce((a,c)=>a+(Number(c.w)||0),0);const out=[];
  const sw=Number(subject)||0, kept=Math.min(sw,FOOT_SUBJ_MIN), shrunk=Math.min(sw-kept,Math.max(0,need-room));
  need-=shrunk;
  for(const k of FOOT_GIVE){
    if(need<=room)break;
    let w=k==='subject'?kept:cells.filter(c=>c.key===k).reduce((a,c)=>a+(Number(c.w)||0),0);
    if(k==='last')w-=shrunk+(out.includes('subject')?kept:0);
    if(w<=0)continue;
    need-=w;out.push(k);
  }
  return out;
}
const footKey=c=>(/(?:^|\s)fg-([a-z]+)/.exec(c.className||'')||[])[1]||'';
function footFit(){
  const fr=document.querySelector('#foot-in .fr');if(!fr)return;
  const cells=Array.from(fr.children).filter(c=>c.classList.contains('fc'));
  cells.forEach(c=>c.classList.remove('gone'));fr.classList.remove('short');fr.classList.add('measure');
  const room=fr.clientWidth;if(!(room>0)){fr.classList.remove('measure');return}
  const sub=fr.querySelector('.fsubj');
  const out=footGive(cells.map(c=>({key:footKey(c),w:c.getBoundingClientRect().width})),room,sub?sub.getBoundingClientRect().width:0);
  fr.classList.remove('measure');
  cells.forEach(c=>{if(out.includes(footKey(c)))c.classList.add('gone')});
  fr.classList.toggle('short',out.includes('subject'));
}
addEventListener('resize',()=>{footFit();footHeight()});
if(document.fonts&&document.fonts.ready)document.fonts.ready.then(()=>{footFit();footHeight()});
// whether a fixed table has a key of its own by this name
const ownKey=(o,k)=>typeof k==='string'&&Object.prototype.hasOwnProperty.call(o,k);
// the repository trees by the words the cells use
const REPO_WORD={public:'repo',private:'private'};
// why the repository cells are left out, with the version of git found in place of `%s`
const LEFT_OUT={'no-git':'git was not found, so the repository cells are left out',
  'old-git':'git %s is older than 2.45, so the repository cells are left out',
  'git-is-a-file':"this folder's .git is a file (a worktree or a submodule), so the repository cells are left out",
  'not-yours':"this folder's .git belongs to another account, so the repository cells are left out",
  'bad-filter':"the repository's settings name a filter that cannot be switched off safely, so the repository cells are left out",
  failed:'git failed or took longer than ten seconds, so the repository cells are left out'};
document.addEventListener('click',e=>{
  const w=e.target.closest('[data-win]');if(!w)return;
  e.stopPropagation();if(!COMMIT_WINS.includes(w.dataset.win))return;
  COMMIT_WIN=w.dataset.win;try{localStorage.setItem(KIT_KEY+'board.commitwin',COMMIT_WIN)}catch(x){}renderFoot(CURRENT);
});
const USAGE_NONE='Claude Code has stored no usage reading for this account yet; any session writes one.';
// The plan's limits, as Claude Code last stored them: the 5-hour and weekly windows in one cell, the month's extra
// usage in the next. The reading's age is on the hover, and in the label once it is more than half an hour old.
function usageCell(u,on){
  if(!u)return on?footCell('usage','<span class="dim">no reading</span>',USAGE_NONE,'fg-usage'):'';
  const win=(w,lab)=>{const pct=w&&typeof w==='object'?readPct(w.pct):null;if(pct==null)return '';
    const hot=pct>=80;
    return `<span class="uw"><span class="dim">${esc(lab)}</span><span class="meter${hot?' hot':''}"><i data-w="${pct}"></i></span><b class="${hot?'warn':''}">${Math.round(pct)}%</b></span>`};
  const meters=win(u.five_hour,'5h')+win(u.seven_day,'7d');
  if(!meters)return '';
  const am=readCount(u.age_min), age=am==null?'':(am<90?am+' min':Math.round(am/60)+' h')+' ago';
  const pw=w=>w&&typeof w==='object'?readPct(w.pct):null, at=w=>readWhen(w.resets)?`, resets ${stamp(w.resets)}`:'';
  const lines=[pw(u.five_hour)!=null&&`5-hour window: ${Math.round(pw(u.five_hour))}% used${at(u.five_hour)}`,
    pw(u.seven_day)!=null&&`weekly, all models: ${Math.round(pw(u.seven_day))}% used${at(u.seven_day)}`,
    ...(Array.isArray(u.scoped)?u.scoped:[]).filter(w=>pw(w)!=null).map(w=>`weekly, ${readLine(w.name,40)||'one model'}: ${Math.round(pw(w))}% used`),
    `read ${readWhen(u.as_of)?stamp(u.as_of):'?'}${age?` (${age})`:''}: as fresh as the last session that refreshed it; the dashboard never refreshes it`].filter(Boolean);
  const stale=am!=null&&am>30?` <span class="sub">${esc(age)}</span>`:'';
  const main=footCell(`usage${stale}`,meters,lines.join('\n'),'fg-usage');
  const x=u.extra&&typeof u.extra==='object'?u.extra:null, used=x&&typeof x.used==='number'&&isFinite(x.used)?x.used:null,
    limit=x&&typeof x.limit==='number'&&isFinite(x.limit)?x.limit:null, cur=x?readLine(x.currency,8):'', xp=x?readPct(x.pct):null;
  return main+(used!=null&&limit!=null?footCell('extra',`<b class="${xp!=null&&xp>=80?'warn':''}">${esc(cur)} ${Math.round(used)}</b> <span class="dim">/ ${Math.round(limit)}</span>`,
    `extra usage this month: ${cur} ${used.toFixed(2)} of ${limit.toFixed(2)}${xp!=null?` (${Math.round(xp)}%)`:''}. It covers you once a plan limit is reached.`,'fg-extra'):'');
}
// The installed kit's version, last in the footer. A project set up by a newer kit links that release's page, an old
// kit links the list of releases, and a project set up by an older kit names `/setup`; the hover says the state's
// sentences, as the state gave them. The dashboard never asks whether a release exists.
const KIT_VERSION=/^(?:0|[1-9]\d{0,5})\.(?:0|[1-9]\d{0,5})\.(?:0|[1-9]\d{0,5})$/;
const KIT_SCHEME='https', KIT_URL=/^[a-z]+:\/\/[A-Za-z0-9.-]+(?:\/[A-Za-z0-9._~-]+)+$/;
const KIT_NOW='the version of the kit installed on this machine';
const KIT_PAGE='The release\'s page lists what the update adds.';
const KIT_NEWER='newer may exist', KIT_AVAILABLE='available', KIT_SETUP='/setup';
// a page of the kit's releases as the state gave it, with the ending its link needs; null for anything else
function kitUrl(v,end){
  return typeof v==='string'&&v.length<=200&&KIT_URL.test(v)&&v.split(':')[0]===KIT_SCHEME&&v.endsWith(end)?v:null;
}
// a link that holds its address outside `href` until the browser follows it
const outLink=(url,text)=>`<a class="d-out" data-address="${esc(url)}" target="_blank" rel="noopener noreferrer" tabindex="0" role="link">${esc(text)}</a>`;
function kitCell(k){
  if(!k||typeof k!=='object')return '';
  const v=typeof k.version==='string'&&KIT_VERSION.test(k.version)?k.version:null;
  if(!v)return '';
  const pv=typeof k.project_version==='string'&&KIT_VERSION.test(k.project_version)?k.project_version:null;
  const rel=k.ahead===true&&pv?kitUrl(k.release_url,'/releases/tag/v'+pv):null;
  const all=k.old===true&&!rel?kitUrl(k.releases_url,'/releases'):null;
  const said=(Array.isArray(k.sentences)?k.sentences:[]).map(x=>readLine(x,600)).filter(Boolean);
  const dot=' <span class="dim">·</span> ';
  const val=`<b>v${esc(v)}</b>`+(rel?dot+outLink(rel,`v${pv} ${KIT_AVAILABLE}`):'')+(all?dot+outLink(all,KIT_NEWER):'')
    +(k.behind===true?dot+`<span class="dim">${esc(KIT_SETUP)}</span>`:'');
  return footCell('kit',val,(said.length?said:[KIT_NOW]).concat(rel||all?[KIT_PAGE]:[]).join('\n'),'fg-kit');
}
// Gives a link its address for the browser's own handling of this event, and takes it back once it is done.
function lendOut(a){a.setAttribute('href',a.getAttribute('data-address'));setTimeout(()=>a.removeAttribute('href'),0)}
['click','auxclick','contextmenu','keydown'].forEach(type=>document.getElementById('foot-in').addEventListener(type,e=>{
  const a=e.target&&e.target.closest?e.target.closest('a.d-out[data-address]'):null;if(!a)return;
  if(type==='keydown'){if(e.key!=='Enter')return;e.preventDefault();lendOut(a);a.click();return}
  if(type==='auxclick'&&e.button!==1)return;
  lendOut(a);
}));

/* ── header: the last refresh, as a date and a time, and its light ── */
// The light is off while the last refresh is under an hour old, orange past an hour, red past twelve.
const LAMP_H=[[12,'h12'],[1,'h1']];
function renderClock(s){
  document.getElementById('gen-clock').innerHTML=parseTs(s.generated)?`<span class="d">${day(s.generated)} ·</span> ${hm(s.generated)} ${esc(tz())}`:'—';
  tickAge(s);
}
function tickAge(s){
  const h=(Date.now()-new Date(s.generated))/36e5, el=document.getElementById('lamp'), lv=(LAMP_H.find(([n])=>h>=n)||[])[1]||'';
  el.className='lamp'+(lv?' '+lv:'');
  document.getElementById('sync').title=`last refreshed ${stamp(s.generated)}, ${ago(s.generated)==='now'?'just now':ago(s.generated)+' ago'}`
    +` · the dashboard refreshes itself every five seconds; the light turns orange after an hour without a refresh, red after twelve`;
}

/* ── expand / collapse: a click on a row that carries `data-open`. Survives refresh. ── */
const OPEN=new Set();
document.addEventListener('click',e=>{
  if(e.target.closest('input,textarea,button'))return;             // a field is not the card body
  // a text selection is not a click on the card
  if(getSelection().toString())return;
  const r=e.target.closest('[data-open]');if(!r)return;
  const k=r.dataset.open;OPEN.has(k)?OPEN.delete(k):OPEN.add(k);r.classList.toggle('open');
  if(r.closest('#asks-rows'))setFoldGlyph('asks',ASKS_SHOWN.some(id=>OPEN.has(id)));
});

/* ── one control per section: open every row, or shut every one. ⊞ opens, ⊟ shuts. ── */
let ASKS_SHOWN=[];   // the questions in view: what open-all and shut-all act on
function setFoldGlyph(which,anyOpen){
  const b=document.querySelector(`[data-foldall="${which}"]`);
  if(b){b.innerHTML=anyOpen?'&#8863;':'&#8862;';b.title=(anyOpen?'shut':'open')+' every row in this section'}
}
document.addEventListener('click',e=>{
  const b=e.target.closest('[data-foldall]');
  if(!b)return;
  e.stopPropagation();
  const keys=ASKS_SHOWN.length?ASKS_SHOWN:((CURRENT||{}).asks||[]).map(a=>a.id);   // the one section with rows that open in place
  const anyOpen=keys.some(k=>OPEN.has(k));
  keys.forEach(k=>anyOpen?OPEN.delete(k):OPEN.add(k));
  if(typeof renderAsks==='function'&&CURRENT)renderAsks(CURRENT);
});

/* ── a task id says what it is: `title` on hover, and a pinned card on click. Capture phase, so a click on an id
      does not also toggle the card it sits in. ── */
const tipEl=document.getElementById('tip');
// a task's card: its title and its plain words, or the first paragraph of its file
function tipBody(d){
  const body=d.plain||d.lede, src=d.plain?'in plain words · from the task file':d.lede?'its task file’s first paragraph: no plain words yet':'';
  return (body?`<div class="tt">${esc(d.text||'')}</div><div class="pw">${String(body).split(/\n\s*\n/).map(q=>`<p>${replyMd(q)}</p>`).join('')}</div>`
      :`<div>${linkIds(esc(d.full||d.text))}</div>`)
    +`<div class="m">${[src,d.retired?`retired ${esc(d.retired)}`:''].filter(Boolean).join(' · ')}</div>`;
}
function hideTip(){tipEl.classList.remove('on')}
// pins the card of task `id` under the element `t` that names it
function pinTip(t,id){
  const d=TASKS[id];
  tipEl.innerHTML=`<div class="h">${esc(id)}${d?`<span class="pill">${esc(d.flag)}</span>`:''}${d&&d.type?typePill(d):''}${d&&d.section?`<span class="meta">${esc(d.section)}</span>`:''}</div>`
    +(d?tipBody(d):'<div class="m">no task by this id</div>');
  const r=t.getBoundingClientRect();
  tipEl.style.left=Math.max(8,Math.min(r.left,innerWidth-448))+'px';
  // shown first, then placed, so a tall card is measured by its own height
  tipEl.style.top='0px';
  tipEl.classList.add('on');
  const h=tipEl.getBoundingClientRect().height;
  const top0=(document.querySelector('header.top')||{getBoundingClientRect:()=>({bottom:0})}).getBoundingClientRect().bottom+6;
  tipEl.style.top=Math.max(top0,(r.bottom+6+h+8<=innerHeight)?r.bottom+6:Math.min(r.top-h-6,innerHeight-h-8))+'px';
  tipEl.scrollTop=0;
}
document.addEventListener('click',e=>{
  const t=e.target.closest('.tok.tid');
  if(!t||t.closest('#sessions-cards .ctop')){if(!e.target.closest('#tip'))hideTip();return}
  if(!t.closest('.ent'))e.stopPropagation();
  pinTip(t,t.dataset.id);
},true);
document.addEventListener('keydown',e=>{if(e.key==='Escape')hideTip()});

/* ── copy: a click on anything that carries `data-copy` puts its value on the clipboard. Capture phase, so the card
      it sits in never sees the click. ── */
const toastEl=document.getElementById('toast');let toastT=0;
function toast(msg){toastEl.textContent=msg;toastEl.classList.add('on');clearTimeout(toastT);toastT=setTimeout(()=>toastEl.classList.remove('on'),1400)}
async function copyText(text){
  try{await navigator.clipboard.writeText(text);return true}catch(e){}
  const ta=document.createElement('textarea');ta.value=text;ta.style.cssText='position:fixed;opacity:0';document.body.appendChild(ta);ta.select();
  let ok=false;try{ok=document.execCommand('copy')}catch(e){}ta.remove();return ok}
document.addEventListener('click',async e=>{
  const c=e.target.closest('[data-copy]');if(!c||c.closest('#sessions-cards .ctop')||getSelection().toString())return;
  e.stopPropagation();e.preventDefault();
  toast(await copyText(c.dataset.copy)?`copied · ${c.dataset.copy}`:'could not reach the clipboard — select it by hand');
},true);

/* ── the reader: one file, shown over the dashboard; a view's `openDocPath` fills it ── */
const reader=document.getElementById('reader'), rWho=document.getElementById('reader-who'),
      rWhen=document.getElementById('reader-when'), rBody=document.getElementById('reader-body');
function closeReader(){reader.hidden=true;rBody.textContent='';rBody.className='rbody';reader.classList.remove('doc');DOC_OPEN=null}
let DOC_OPEN=null, DOC_SEQ=0;
document.addEventListener('click',e=>{
  if(!reader.hidden&&!e.target.closest('#reader'))closeReader();     // click away to dismiss
});

/* ── fold: a panel's choice to be shut is kept on this device. A click on a control in its header is the
      control's, not the fold's. ── */
const FOLD_KEY=KIT_KEY+'board.fold';
let FOLD_SAVED={};try{FOLD_SAVED=JSON.parse(localStorage.getItem(FOLD_KEY)||'{}')||{}}catch(e){}
if(typeof FOLD_SAVED!=='object'||Array.isArray(FOLD_SAVED))FOLD_SAVED={};
const SHUT=new Set();
document.querySelectorAll('.panel.fold[data-fold]').forEach(pan=>{
  const k=pan.dataset.fold, ph=pan.querySelector(':scope>.ph');
  if(Object.prototype.hasOwnProperty.call(FOLD_SAVED,k)&&typeof FOLD_SAVED[k]==='boolean')pan.classList.toggle('shut',FOLD_SAVED[k]);
  if(pan.classList.contains('shut'))SHUT.add(k);
  if(ph){ph.tabIndex=0;ph.setAttribute('role','button');ph.setAttribute('aria-expanded',String(!SHUT.has(k)))}
});
function toggleFold(ph){
  const pan=ph.parentElement, k=pan.dataset.fold;
  SHUT.has(k)?SHUT.delete(k):SHUT.add(k);
  pan.classList.toggle('shut',SHUT.has(k));ph.setAttribute('aria-expanded',String(!SHUT.has(k)));
  FOLD_SAVED[k]=SHUT.has(k);
  try{localStorage.setItem(FOLD_KEY,JSON.stringify(FOLD_SAVED))}catch(x){}
  // a chip in a panel's head that acts on its rows shows only while the rows do
  if(typeof renderAsks==='function'&&CURRENT)renderAsks(CURRENT);
}
document.addEventListener('click',e=>{
  const ph=e.target.closest('.panel.fold>.ph');if(!ph)return;
  if(e.target.closest('button,a,input,.chip,.lnk,.tok'))return;
  toggleFold(ph);
});
document.addEventListener('keydown',e=>{
  if(e.key!=='Enter'&&e.key!==' ')return;
  const ph=e.target.closest&&e.target.closest('.panel.fold>.ph');if(!ph||e.target!==ph)return;
  e.preventDefault();toggleFold(ph);
});
document.getElementById('reader-close').addEventListener('click',closeReader);
document.addEventListener('keydown',e=>{if(e.key==='Escape')closeReader()});

/* ── cross-highlight: hover any token → every token with the same id lights up ── */
// only when there is something to match
document.addEventListener('mouseover',e=>{const t=e.target.closest('.tok');if(!t)return;
  const all=document.querySelectorAll(`.tok[data-id="${CSS.escape(t.dataset.id)}"]`);
  if(all.length>1)all.forEach(x=>x.classList.add('hl'))});
document.addEventListener('mouseout',e=>{const t=e.target.closest('.tok');if(!t)return;document.querySelectorAll('.tok.hl').forEach(x=>x.classList.remove('hl'))});

/* ── render all ── */
let CURRENT=null;
function render(s){
  CURRENT=s;
  TASKS=Object.fromEntries(((s.ledger&&s.ledger.tasks.rows)||[]).map(r=>[r.id,r]));
  TASK_TYPES=s.task_types||[];
  if(s.ledger&&s.ledger.ideas)IDEA_STATUS=Object.fromEntries(s.ledger.ideas.order.flatMap(st=>(s.ledger.ideas.by_status[st]||[]).map(i=>[i.slug,st])));
  // each part draws on its own: one that throws says so in its own place and the rest still draw
  for(const [fn,el] of [[renderClock],[typeof renderHome==='function'&&renderHome,'home-all'],[renderFoot,'foot-in']])
    if(fn)try{fn(s)}catch(e){console.error(e);const x=el&&document.getElementById(el);
      if(x&&el!=='home-all')x.innerHTML=`<div class="empty">${esc(fn.name)} failed: ${esc(e&&e.message||e)}</div>`}
  const vis=id=>!document.getElementById(id).hidden;
  if(vis('view-tasks')&&typeof renderTasks==='function')renderTasks(s);
  if(vis('view-ideas')&&typeof renderIdeas==='function')renderIdeas(s);
  if(vis('view-docs')&&typeof DocView!=='undefined')DocView.refresh();
  if(vis('view-settings')&&typeof renderSettings==='function')renderSettings(s);
}

/* ── refresh: the kit's three answers, every view drawn in place ── */
const refreshBtn=document.getElementById('refresh');
async function fetchState(fresh){
  return Kit.load();
}
// every refresh, the timer's, the button's and a write's, draws by the same rules: it waits while a pointer is down,
// and leaves alone the container of a box being typed into
async function refresh(fresh){
  refreshBtn.disabled=true;refreshBtn.classList.add('busy');
  try{const s=await fetchState(fresh===true);document.body.classList.remove('is-down');
    whenFree(()=>render(s))}
  catch(err){document.body.classList.add('is-down')}
  finally{refreshBtn.disabled=false;refreshBtn.classList.remove('busy')}
}
refreshBtn.addEventListener('click',()=>refresh(true));

/* ── the dashboard refreshes itself every five seconds, and on coming back to a tab left behind ── */
const REFRESH_MS=5e3;
let REFRESH_T=0;
function startLoop(){
  REFRESH_T=setInterval(()=>{if(!document.hidden)refresh()},REFRESH_MS);
  document.addEventListener('visibilitychange',()=>{
    if(document.visibilityState==='visible'&&CURRENT&&Date.now()-new Date(CURRENT.generated)>REFRESH_MS)refresh()});
  Kit.onStop(()=>clearInterval(REFRESH_T));
}

/* ── theme: saved only when the switch is pressed ── */
const themeBtn=document.getElementById('theme');
function setTheme(t,keep){document.documentElement.dataset.theme=t;themeBtn.setAttribute('aria-checked',String(t==='dark'));
  if(keep)try{localStorage.setItem(KIT_KEY+'board.theme',t)}catch(e){}}
themeBtn.addEventListener('click',()=>setTheme(document.documentElement.dataset.theme==='dark'?'light':'dark',true));
let themePref=null;try{themePref=localStorage.getItem(KIT_KEY+'board.theme')}catch(e){}
if(themePref!=='dark'&&themePref!=='light')themePref=null;
setTheme(themePref||(matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'));

/* ── tabs ── */
const VIEWS={'tab-board':'view-board','tab-docs':'view-docs','tab-tasks':'view-tasks','tab-ideas':'view-ideas','tab-settings':'view-settings'};
document.querySelectorAll('.tab').forEach(t=>t.addEventListener('click',()=>{
  document.querySelectorAll('.tab').forEach(x=>x.setAttribute('aria-selected',String(x===t)));
  for(const [tab,view] of Object.entries(VIEWS))document.getElementById(view).hidden=tab!==t.id;
  if(typeof DbView!=='undefined')DbView.closePeek();       // a drawer belongs to the tab it was opened on
  if(t.id==='tab-tasks'&&typeof renderTasks==='function'&&CURRENT)renderTasks(CURRENT);
  if(t.id==='tab-ideas'&&typeof renderIdeas==='function'&&CURRENT)renderIdeas(CURRENT);
  if(t.id==='tab-docs'&&typeof docsTab==='function')docsTab();
  if(t.id==='tab-settings'&&typeof renderSettings==='function'&&CURRENT)renderSettings(CURRENT);
  // the tab in the address, so a reload or the back button opens on it while the dashboard runs: /#tasks, /#board=<session id>; a file the Docs
  // tab is opening keeps its own `#docs=<path>`
  if(!(t.id==='tab-docs'&&location.hash.startsWith('#docs=')))try{history.replaceState(null,'','#'+t.id.replace('tab-','')+(t.id==='tab-board'&&typeof HOME_SID!=='undefined'&&HOME_SID?'='+HOME_SID:''))}catch(e){}
}));

/* ── the kit's own addresses, which the server's rendered files link to: each opens its thing the dashboard's way.
      A view fills the function of its kind. ── */
function openTask(id){}
function openAsk(id){}
function openIdea(slug){}
function openDocPath(path,anchor){}
const KIT_TABS={'':'tab-board',docs:'tab-docs',tasks:'tab-tasks',ideas:'tab-ideas',settings:'tab-settings'};
const KIT_ROUTES=[
  [/^#\/task\/(T[1-9][0-9]{0,5})$/,m=>openTask(m[1])],
  [/^#\/ask\/(A[1-9][0-9]{0,5})$/,m=>openAsk(m[1])],
  [/^#\/idea\/([^#/]+)$/,m=>openIdea(decodeURIComponent(m[1]))],
  [/^#\/doc\/([^#]+)(?:#(.+))?$/,m=>openDocPath(decodeURIComponent(m[1]),m[2]?decodeURIComponent(m[2]):null)],
  [/^#\/(docs|tasks|ideas|settings)?$/,m=>{const t=document.getElementById(KIT_TABS[m[1]||'']);if(t)t.click()}],
];
// Opens what a kit address names; false when the address is not one of them.
function kitRoute(hash){
  for(const [re,go] of KIT_ROUTES){const m=re.exec(String(hash||''));if(!m)continue;
    try{go(m)}catch(e){return false}
    return true}
  return false;
}
addEventListener('hashchange',()=>kitRoute(location.hash));
document.addEventListener('click',e=>{
  if(e.defaultPrevented||e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
  const a=e.target.closest('a[href^="#/"]');if(!a)return;
  if(kitRoute(a.getAttribute('href')))e.preventDefault();
});

/* ── one key per tab: the first letter of its name that no tab holds yet, shown in its colour; never while typing
      in a field, never with a modifier held ── */
const TAB_KEYS={};
document.querySelectorAll('.tab:not([hidden])').forEach(t=>{
  const txt=t.firstChild;if(!txt||txt.nodeType!==3)return;
  const word=txt.textContent, i=[...word].findIndex(ch=>/[a-z]/i.test(ch)&&!TAB_KEYS[ch.toLowerCase()]);
  if(i<0)return;
  TAB_KEYS[word[i].toLowerCase()]=t;
  const key=document.createElement('span');key.className='key';key.textContent=word[i];
  t.insertBefore(document.createTextNode(word.slice(0,i)),txt);t.insertBefore(key,txt);txt.textContent=word.slice(i+1);
  t.title=`press ${word[i].toUpperCase()}`;
});
document.addEventListener('keydown',e=>{
  if(e.metaKey||e.ctrlKey||e.altKey||e.repeat)return;
  const el=e.target;if(el&&(el.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName||'')))return;
  const t=TAB_KEYS[String(e.key).toLowerCase()];if(!t)return;
  // focus follows the key, so the focus ring does not stay on the tab left behind
  e.preventDefault();t.click();t.focus();
});
// The tab the address names, once every view is in: `#tasks`, `#board=<session id>`, or a kit address.
function startTabs(){
 if(kitRoute(location.hash))return;
 const want=location.hash.replace('#','');const wk=want.split('=')[0];const tab=want&&document.getElementById('tab-'+wk);
 const m=/^board=([\w-]+)/.exec(want);
 // the address's session wins over the one this device remembered, and the pane follows it
 if(m&&typeof HOME_SID!=='undefined'&&m[1]!==HOME_SID){if(typeof selectSession==='function'&&CURRENT)selectSession(m[1],{quiet:true,keepScroll:true});else HOME_SID=m[1]}
 if(tab&&VIEWS[tab.id]&&tab.id!=='tab-board')tab.click()}

/* Esc puts the tab you are on back to its first state; anything open on top (the look-up bar's answer, the reader,
   the drawer, the tooltip) takes the first Esc itself. */
function resetTab(){
  const on=(document.querySelector('.tab[aria-selected="true"]')||{}).id||'';
  if(on==='tab-board'){
    if(typeof ASK_T!=='undefined'){ASK_T.clear();saveAskT()}OPEN.clear();
    if(typeof selectSession==='function')selectSession('');                       // draws the sessions, the pane and the questions, and scrolls to the top
    if(typeof renderHome==='function'&&CURRENT)renderHome(CURRENT);
  }else if(on==='tab-tasks'||on==='tab-ideas'){
    const v=document.getElementById('view-'+on.slice(4));const b=v&&v.querySelector('[data-dbreset]');if(b)b.click();
    try{window.scrollTo(0,0)}catch(e){}
  }else if(on==='tab-docs'){
    const f=document.querySelector('#view-docs .dv-filter');if(f&&f.value){f.value='';f.dispatchEvent(new Event('input'))}
    const h=document.querySelector('#view-docs [data-dvhome]');if(h)h.click();
    try{window.scrollTo(0,0)}catch(e){}
  }else{try{window.scrollTo(0,0)}catch(e){}}
}
// The mark opens the Board as it first shows, from every view, as Esc on the Board does; a modified or middle click is
// the browser's, which opens the Board in a new tab.
document.getElementById('mark').addEventListener('click',e=>{
  if(e.defaultPrevented||e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
  e.preventDefault();
  const b=document.getElementById('tab-board');if(b)b.click();
  resetTab();
});
// looked at on the way down, before the other Esc handlers close what they close
let ESC_SPENT=false;
document.addEventListener('keydown',e=>{
  if(e.key!=='Escape')return;
  ESC_SPENT=!reader.hidden||tipEl.classList.contains('on')||!!document.querySelector('aside.peek:not([hidden])');
},true);
document.addEventListener('keydown',e=>{
  if(e.key!=='Escape'||e.metaKey||e.ctrlKey||e.altKey||e.defaultPrevented)return;
  const t=e.target;if(t&&(t.isContentEditable||/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName||'')))return;
  if(typeof LK!=='undefined'&&LK.open){LK.open=false;lkDraw();return}
  if(ESC_SPENT)return;
  resetTab();
});
/* the header is as tall as its rows are, and what sticks under it follows */
function topHeight(){const h=document.querySelector('header.top');if(h)document.documentElement.style.setProperty('--top-h',h.offsetHeight+'px')}
if(typeof ResizeObserver!=='undefined')new ResizeObserver(topHeight).observe(document.querySelector('header.top'));
topHeight();
