/* Docs: the adapter that turns the kit's answers into what DocView reads, the tab that mounts it, a file opened in
   the panel over the dashboard, and the kit's file addresses. */

/* ── the adapter: the kit's answers as DocView reads them ── */
const DOCS_ENT={task:'task',handoff:'handoff',idea:'idea',reading:'reading',doc:'doc'};
const DOCS_KIND_WORD={task:'task',handoff:'hand-off',idea:'idea',reading:'reading note',doc:'doc'};
const DOCS_IDEA_STATUS=['raw','testing','kept','parked','killed','merged'];
const DOCS_PRIORITY=['p1','p2','p3'];
const DOCS_TASK=/^T[1-9][0-9]{0,5}$/, DOCS_SLUG=/^[a-z0-9]+(?:-[a-z0-9]+)*$/, DOCS_DAY=/^\d{4}-\d{2}-\d{2}$/;
const DOCS_MONTH=/^(\d{4}-\d{2})/, DOCS_README=/(^|\/)_*readme\.md$/i;
// a task folder's sub-headings, in their order
const DOCS_TASK_SUBS=[...DOCS_PRIORITY,'no priority','retired','about'];
const DOCS_PROBLEM={'too-large':'This file is too large to show here.'};
const DOCS_UNREAD='This file could not be shown.';
const DOCS_PLAIN='The reader could not lay this file out, so it is shown as plain text.';
const DOCS_TRIMMED='This file is long: the part past what the reader lays out is shown as plain text.';
const DOCS_NO_READER='The file reader did not load.';
const DOCS_UNLINKED='its name holds characters the dashboard will not put in a link, so it cannot be opened here';
const DOCS_LEFT_OUT=n=>`${n} more file${n===1?' is':'s are'} in this folder and not listed: the dashboard lists so many files and no more`;
const DOCS_FOLDER_PROBLEM={'not-found':'this folder is not there','not-allowed':'this folder is outside the project, so it is not read',
  'too-many':'this folder holds too many files to read them all'};
const DOCS_FOLDER_UNREAD='this folder could not be read';
const docsOwn=(o,k)=>typeof k==='string'&&Object.prototype.hasOwnProperty.call(o,k);
const docsText=x=>typeof x==='string'?x:'';
// a path the reader may name: a Markdown file under the project, with no control character and no markup
function docsPathOk(p){
  return typeof p==='string'&&p.length>0&&p.length<=1024&&/\.md$/i.test(p)&&p[0]!=='/'&&
    !/[\u0000-\u001f\u007f<>"\\]/.test(p)&&!/(^|\/)\.{1,2}(\/|$)/.test(p);
}
// a Markdown path of the right shape whose name holds a character the dashboard will not put in a link
function docsNameOnly(p){
  return typeof p==='string'&&p.length>0&&p.length<=1024&&/\.md$/i.test(p)&&p[0]!=='/'&&!/(^|\/)\.{1,2}(\/|$)/.test(p)&&!docsPathOk(p);
}
// such a file's name as plain text: each character that cannot be shown is a replacement mark
const docsShownName=p=>p.split('/').pop().replace(/[\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/g,'\ufffd').slice(0,200);
// an element id of a rendered file: lower-case letters, digits and hyphens
const docsAnchorOk=a=>typeof a==='string'&&/^[a-z0-9][a-z0-9-]{0,199}$/.test(a);
// the rows of an answer's list, by their path
function docsByPath(rows){
  const m=new Map();
  (Array.isArray(rows)?rows:[]).forEach(r=>{if(r&&typeof r.path==='string'&&!m.has(r.path))m.set(r.path,r)});
  return m;
}
function docsMaps(raw){
  const ideas=(raw&&raw.ideas)||{};
  return {tasks:docsByPath(((raw&&raw.tasks)||{}).tasks),ideas:docsByPath(ideas.ideas),reading:docsByPath(ideas.reading)};
}
// one file as the rail reads it: its name, its title, its kind, and what the task and idea answers say of it
function docsEntry(f,maps){
  const kind=docsOwn(DOCS_ENT,f.kind)?f.kind:'doc', name=f.path.split('/').pop(), stem=name.replace(/\.md$/i,'');
  const e={path:f.path,kind,ent:DOCS_ENT[kind],stem:unbidi(stem),label:unbidi(name),title:unbidi(docsText(f.label)||name)};
  const changed=docsText(f.changed)&&parseTs(f.changed);
  if(changed){e.mtime=changed.getTime()/1e3;e.edited=ymd(f.changed)}
  if(DOCS_README.test(f.path)){e.label=unbidi(f.path);return e}
  if(kind==='task'){
    const t=maps.tasks.get(f.path);
    if(t&&DOCS_TASK.test(t.id)){
      e.label=t.id;e.num=t.id;e.ref=t.id;e.title=unbidi(docsText(t.title))||e.title;
      if(DOCS_PRIORITY.includes(t.priority))e.priority=t.priority;
      if(taskType(t.type))e.type=taskType(t.type);
      if(t.status==='retired')e.status='retired';
    }
  }else if(kind==='idea'){
    const i=maps.ideas.get(f.path);
    e.label='['+unbidi(stem)+']';
    if(i&&DOCS_SLUG.test(i.slug)){e.label='['+i.slug+']';e.ref=i.slug}
    if(i&&DOCS_IDEA_STATUS.includes(i.status))e.status=i.status;
  }else if(kind==='handoff')e.label=unbidi(stem);
  return e;
}
// the sub-heading a file sits under in a folder of `kind`: an idea's status, a task's priority or `retired`, a
// hand-off's month, a folder's README `about`; none in any other folder
function docsSub(kind,e){
  if(DOCS_README.test(e.path))return 'about';
  if(kind==='idea')return e.status||'no status';
  if(kind==='task')return e.kind!=='task'?'about':e.status==='retired'?'retired':e.priority||'no priority';
  if(kind==='handoff'){const m=DOCS_MONTH.exec(e.stem);return m?m[1]:'undated'}
  return undefined;
}
const docsCmp=(a,b)=>a<b?-1:a>b?1:0;
const docsAt=(list,w)=>{const i=list.indexOf(w);return i<0?list.length:i};
const docsNum=e=>DOCS_TASK.test(e.num||'')?Number(e.num.slice(1)):-1;
const DOCS_ORDER={
  idea:(a,b)=>docsCmp(docsAt(DOCS_IDEA_STATUS,a.status),docsAt(DOCS_IDEA_STATUS,b.status))||docsCmp(a.stem,b.stem),
  task:(a,b)=>docsCmp(docsAt(DOCS_TASK_SUBS,a.sub),docsAt(DOCS_TASK_SUBS,b.sub))||docsNum(b)-docsNum(a),
  handoff:(a,b)=>docsCmp(DOCS_MONTH.test(b.stem),DOCS_MONTH.test(a.stem))||docsCmp(b.stem,a.stem),
};
// a folder's rows under their sub-headings: ideas by status, tasks by priority then `retired` and the newest id first,
// hand-offs by month and the newest first, any other folder in the server's order; its README last
function docsGroup(entries){
  const one=entries.find(e=>e.kind!=='doc'), kind=one?one.kind:'doc';
  entries.forEach(e=>{const w=docsSub(kind,e);if(w)e.sub=w});
  const by=docsOwn(DOCS_ORDER,kind)?DOCS_ORDER[kind]:()=>0, about=e=>e.sub==='about'?1:0;
  return entries.map((e,i)=>[e,i]).sort((x,y)=>about(x[0])-about(y[0])||by(x[0],y[0])||x[1]-y[1]).map(x=>x[0]);
}
// `/api/docs`: one shelf whose groups are the listed folders in the server's order; the first opens by default
function docsAdaptList(a,raw){
  const maps=docsMaps(raw), groups=[];
  (a&&Array.isArray(a.folders)?a.folders:[]).forEach(f=>{
    if(!f||typeof f!=='object')return;
    const files=Array.isArray(f.files)?f.files:[];
    const entries=docsGroup(files.filter(x=>x&&docsPathOk(x.path)).map(x=>docsEntry(x,maps)));
    const unlinked=files.filter(x=>x&&docsNameOnly(x.path)).map(x=>({name:docsShownName(x.path),note:DOCS_UNLINKED}));
    const notes=[], left=Number(f.left_out);
    if(f.problem)notes.push(docsOwn(DOCS_FOLDER_PROBLEM,f.problem)?DOCS_FOLDER_PROBLEM[f.problem]:DOCS_FOLDER_UNREAD);
    if(Number.isInteger(left)&&left>0)notes.push(DOCS_LEFT_OUT(left));
    const dir=docsText(f.dir)||'files';
    groups.push({key:groups.length?'g'+groups.length:'core',label:dir.charAt(0).toUpperCase()+dir.slice(1),entries,unlinked,notes});
  });
  const ideas=(((raw&&raw.ideas)||{}).ideas||[]).filter(i=>i&&DOCS_IDEA_STATUS.includes(i.status)).map(i=>({status:i.status}));
  return {groups,status_order:DOCS_IDEA_STATUS,ideas};
}
// the rail of one file: its headings and, under each, its dated entries, in the file's order
function docsToc(d){
  const hs=(Array.isArray(d.headings)?d.headings:[]).filter(h=>h&&docsAnchorOk(h.anchor)&&typeof h.text==='string');
  const es=(Array.isArray(d.entries)?d.entries:[]).filter(x=>x&&docsAnchorOk(x.anchor)&&typeof x.text==='string'&&DOCS_DAY.test(x.date));
  const levels=hs.map(h=>Number(h.level)).filter(n=>n>=1&&n<=6), top=levels.length?Math.min(...levels):2;
  const known=new Set(hs.map(h=>h.anchor)), toc=[];
  let last=-1;
  const dated=under=>es.filter(under).forEach(x=>toc.push({id:x.anchor,kind:'date',date:x.date,depth:Math.min(last+1,3),text:x.text}));
  dated(x=>!known.has(x.heading));
  hs.forEach(h=>{
    const depth=Math.min(Math.max(0,(Number(h.level)||top)-top),3);last=depth;
    toc.push({id:h.anchor,kind:'h',depth,text:h.text});
    dated(x=>x.heading===h.anchor);
  });
  return toc;
}
// `/api/doc`: one file, with its chips and dates from the task and idea answers; `src` is the answer for the reader
function docsAdaptDoc(a,raw){
  const d=a&&a.doc;
  if(!d||typeof d!=='object'||!docsPathOk(d.path))return {error:DOCS_UNREAD};
  if(d.problem)return {error:docsOwn(DOCS_PROBLEM,d.problem)?DOCS_PROBLEM[d.problem]:DOCS_UNREAD};
  const maps=docsMaps(raw), e=docsEntry({path:d.path,kind:d.kind,label:d.title},maps), chips=[], dates=[];
  const day=(key,v)=>{if(DOCS_DAY.test(v))dates.push({key,value:v})};
  const t=e.kind==='task'&&maps.tasks.get(d.path), i=e.kind==='idea'&&maps.ideas.get(d.path), r=e.kind==='reading'&&maps.reading.get(d.path);
  if(t){
    const ty=taskType(t.type);
    if(ty)chips.push({key:'type',text:ty,cls:'ty'+(typeCls(ty)?' '+typeCls(ty):'')});
    if(e.priority)chips.push({key:'priority',text:e.priority,cls:'pri'+(e.priority==='p1'?' p1':'')});
    if(docsText(t.hold))chips.push({key:'hold',text:t.hold,cls:'hold'});
    day('opened',t.opened);day('retired',t.retired);
  }
  if(i){day('opened',i.opened);day('last outcome',i.latest_outcome)}
  if(r)day('read',r.date);
  const toc=docsToc(d), listed=docsListed(d.path), lines=Number(d.lines);
  return Object.assign(e,{title:docsText(d.title)||e.stem,kind_word:DOCS_KIND_WORD[e.kind],chips,dates,toc,
    edited:(listed&&listed.edited)||null,lines:Number.isInteger(lines)&&lines>=0?lines:null,
    error:d.plain_text===true?DOCS_PLAIN:d.trimmed===true?DOCS_TRIMMED:null,src:d,sig:JSON.stringify(d)});
}
// `/api/docsearch`: the files that hold every word, each with where its first lines sit
function docsAdaptHits(a){
  if(!a||typeof a!=='object')return null;
  const words=(Array.isArray(a.words)?a.words:[]).filter(w=>typeof w==='string'&&w.length>1&&w.length<=100).slice(0,20);
  const hits=(Array.isArray(a.hits)?a.hits:[]).filter(h=>h&&docsPathOk(h.path)).map(h=>({path:h.path,
    kind:docsOwn(DOCS_ENT,h.kind)?h.kind:'doc',title:docsText(h.title)||h.path,n:Math.max(0,Number(h.n)||0),
    snips:(Array.isArray(h.snips)?h.snips:[]).filter(s=>s&&typeof s==='object')
      .map(s=>({line:Number(s.line)||0,text:docsText(s.text),h:docsAnchorOk(s.h)?s.h:null}))}));
  return {q:docsText(a.q),words,hits,files:Math.max(0,Number(a.files)||0),lines:Math.max(0,Number(a.lines)||0),
    more:a.more===true};
}
// the list again only when an answer it is built from changed, so a refresh that changed nothing redraws nothing
let DOCS_SEEN='', DOCS_LIST=null;
// a file's row in the list last read, by its path
function docsListed(path){
  for(const g of (DOCS_LIST&&DOCS_LIST.groups)||[])for(const x of g.entries)if(x.path===path)return x;
  return null;
}
function docsList(){
  return Kit.api('/api/docs').then(a=>{
    const raw=Kit.raw||{}, seen=JSON.stringify([a,raw.tasks,raw.ideas]);
    if(seen!==DOCS_SEEN||!DOCS_LIST){DOCS_SEEN=seen;DOCS_LIST=docsAdaptList(a,raw)}
    return DOCS_LIST;
  });
}
function docsGet(path){
  return Kit.api('/api/doc?path='+encodeURIComponent(path)).then(a=>docsAdaptDoc(a,Kit.raw||{}),e=>({error:Kit.sentence(e&&e.code)}));
}
// an address the server does not know means it cannot search: the filter then reads names only; a query it will not
// search (too short or too long) leaves the box filtering names; any other failure is said in place of the hits
function docsSearch(words){
  return Kit.api('/api/docsearch?q='+encodeURIComponent(words)).then(a=>docsAdaptHits(a)||{failed:Kit.sentence('failed')},e=>{
    const code=e&&e.code;
    if(code==='not-found'&&typeof DocView!=='undefined'){DocView.noSearch();return null}
    if(code==='bad-request')return null;
    return {failed:Kit.sentence(code)};
  });
}
// who cites a file: the ideas that name a task, or the ideas that cite an idea
function docsCitedBy(ref){
  const raw=Kit.raw||{}, ok=x=>typeof x==='string'&&DOCS_SLUG.test(x);
  if(DOCS_TASK.test(ref)){const t=(((raw.tasks||{}).tasks)||[]).find(x=>x&&x.id===ref);return t&&Array.isArray(t.ideas)?t.ideas.filter(ok):[]}
  const i=(((raw.ideas||{}).ideas)||[]).find(x=>x&&x.slug===ref);
  return i&&Array.isArray(i.cited_by)?i.cited_by.filter(ok):[];
}

// the landing page's title: the project's header word, the folder's name until the state gives one
function docsTitle(){
  const pr=((Kit.raw||{}).state||{}).project||{};
  return (typeof pr.mark==='string'&&pr.mark.trim())||(CURRENT&&CURRENT.title)||'';
}

/* ── Docs: docview.js is the reader; the dashboard hands it its reads, its task tokens and who cites what. A
      `#docs=<path>` link from anywhere switches to the tab; the reader opens the file itself. ── */
let docsMounted=false;
function docsTab(){
  if(typeof DocView==='undefined'){document.getElementById('docview').innerHTML=`<div class="empty">${DOCS_NO_READER}</div>`;return}
  if(!docsMounted){docsMounted=true;
    DocView.mount(document.getElementById('docview'),{
      list:docsList,
      doc:docsGet,
      search:docsSearch,
      citedBy:docsCitedBy,
      refHtml:id=>/^T\d+$/.test(id)?tokT(id):null,
      title:docsTitle,
    });
  }
  DocView.activate();
}
addEventListener('hashchange',()=>{if(location.hash.startsWith('#docs=')&&document.getElementById('view-docs').hidden)document.getElementById('tab-docs').click()});

/* ── one file, read over the dashboard: the Docs tab's own rendering, in the reader panel, at a heading (`h`) or the
      section a pointer names (`s`) ── */
async function openDoc(path,at={}){
  if(!docsPathOk(path))return;
  const seq=++DOC_SEQ;
  reader.hidden=false;reader.classList.add('doc');rBody.className='rbody doc';
  rWho.textContent=path;
  rWhen.innerHTML=`<a class="lnk" href="${esc(DocView.href(path,at.h,at.s))}" target="_blank" rel="noopener" title="the Docs tab, in a new tab (⌘-click: in the background)">open in Docs ↗</a>`;
  if(!(DOC_OPEN&&DOC_OPEN.path===path)){
    rBody.textContent='loading…';
    try{
      const d=await docsGet(path);
      if(seq!==DOC_SEQ)return;
      if(!d.src){rBody.innerHTML=`<div class="err">${esc(d.error||DOCS_UNREAD)}</div>`;DOC_OPEN=null;return}
      DOC_OPEN=d;
      if(DocView.noteRead)DocView.noteRead(path);       // the Docs tab's "continue reading" counts it
      rBody.innerHTML='<div class="dv-prose"></div>';
      App.reader(rBody.firstChild,d.src.html,{path});
    }catch(err){if(seq===DOC_SEQ)rBody.innerHTML=`<div class="err">${esc(DOCS_UNREAD)}</div>`;return}
  }
  const norm=x=>String(x).toLowerCase().replace(/[^a-z0-9]+/g,' ').trim(), want=at.s?norm(at.s):'', toc=DOC_OPEN.toc||[];
  const hit=(at.h&&toc.some(t=>t.id===at.h)?at.h:null)||(want?((toc.find(t=>norm(t.text)===want)||toc.find(t=>norm(t.text).startsWith(want))||toc.find(t=>norm(t.text).includes(want)))||{}).id:null);
  const el=hit&&rBody.querySelector('#'+CSS.escape(hit));
  if(el)el.scrollIntoView({block:'start'});else rBody.scrollTop=0;
}
// a link to another file inside the panel, or to an idea, opens that file in the same panel
rBody.addEventListener('click',e=>{
  if(e.defaultPrevented||e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
  const a=e.target.closest('a[href^="#/doc/"],a[href^="#/idea/"]');if(!a)return;
  const at=kitFileAt(a.getAttribute('href'));if(!at)return;
  e.preventDefault();e.stopPropagation();openDoc(at.path,{h:at.h});
});
/* A file token, a `#docs=` link or a kit file address outside the Docs tab opens the file in the panel on the right,
   so the view never moves; Esc or a click outside closes it. ⌘-click is left to the browser, which opens a new tab.
   Inside the Docs tab its own list, search and reader move in place; inside the panel, and inside a file shown in a
   drawer, a kit address is the reader's own. An idea named in a file's text is read as its file. */
const TOUCH=matchMedia('(hover: none)').matches;
const KIT_DOC=/^#\/doc\/([^#]+)(?:#(.+))?$/, KIT_IDEA=/^#\/idea\/([^#/]+)$/;
// a kit file address as a place: its path and the heading it names; null when it is not one
function kitDocAt(href){
  const m=KIT_DOC.exec(href||'');if(!m)return null;
  try{const h=m[2]?decodeURIComponent(m[2]):null;return {path:decodeURIComponent(m[1]),h:docsAnchorOk(h)?h:null,s:null}}catch(x){return null}
}
// an idea's address as a place, its own file; null when it is not one or the ideas' answer does not list it
function kitIdeaAt(href){
  const m=KIT_IDEA.exec(href||'');if(!m)return null;
  let slug;try{slug=decodeURIComponent(m[1])}catch(x){return null}
  const i=((((Kit.raw||{}).ideas)||{}).ideas||[]).find(x=>x&&x.slug===slug);
  return i&&docsPathOk(i.path)?{path:i.path,h:null,s:null}:null;
}
// the file a link in a file's text leads to: a file's address, or an idea's
const kitFileAt=href=>kitDocAt(href)||kitIdeaAt(href);
// a link inside a rendered file to a place in that same file, which its container scrolls to
function inOwnFile(a,at){const c=a.closest('.s-doc');return !!(c&&at.h&&c.querySelector('#'+CSS.escape(at.h)))}
document.addEventListener('click',e=>{
  if(e.button)return;
  const t=e.target.closest('.tok.ent[data-path],a[href^="#docs="],a[href^="#/doc/"],.s-doc a[href^="#/idea/"]');if(!t||typeof DocView==='undefined')return;
  if(t.closest('#reader .rh'))return;                                  // its `open in Docs`: the browser's
  const mod=e.metaKey||e.ctrlKey||e.shiftKey, href=t.getAttribute('href')||'';
  const idea=!t.dataset.path&&href.startsWith('#/idea/'), kit=idea||(!t.dataset.path&&href.startsWith('#/doc/'));
  const at=t.dataset.path?{path:t.dataset.path,s:t.dataset.sec||null,h:null}:kit?kitFileAt(href):DocView.parseHash(href);
  if(kit&&at&&(t.closest('#reader')||inOwnFile(t,at)))return;
  if(!at||!docsPathOk(at.path))return;
  if(mod){if(t.matches('a[href]'))return;                              // the browser's background tab
    e.preventDefault();e.stopPropagation();window.open(location.pathname+DocView.href(at.path,at.h,at.s),'_blank','noopener');return}
  // inside the Docs tab an idea named in a file's text opens its file there, as a file's link does
  if(idea&&t.closest('#docview')){e.preventDefault();e.stopPropagation();openDocPath(at.path,null);return}
  if(t.closest('#docview'))return;
  e.preventDefault();e.stopPropagation();
  try{getSelection().removeAllRanges()}catch(x){}
  openDoc(at.path,at);
},true);

/* ── the kit's file address, `#/doc/<path>#<id>`: the Docs tab, at that file ── */
openDocPath=function(path,anchor){
  if(!docsPathOk(path)||typeof DocView==='undefined')return;
  if(!reader.hidden)closeReader();
  const want=DocView.href(path,docsAnchorOk(anchor)?anchor:null);
  if(document.getElementById('view-docs').hidden){
    try{history.replaceState(null,'',want)}catch(e){}
    document.getElementById('tab-docs').click();
    return;
  }
  if(location.hash===want)DocView.open(path,{h:docsAnchorOk(anchor)?anchor:null});
  else location.hash=want;
};

/* ── a name in a file's text does what it does anywhere else on the dashboard, and the view stays where it is: a
      task's id pins its card, a session's id is copied, a question's id is only its name. With ⌘, ctrl or shift held
      the click is the browser's, which opens the address in a new tab. ── */
const REF_STAYS='.s-doc a[href^="#/task/"],.s-doc a[href^="#/ask/"],.s-doc a[href^="#board="]';
const DOCS_ASK=/^A[1-9][0-9]{0,5}$/, DOCS_SESSION=/^[0-9a-z]{8}(?:[0-9a-z]{4})?$/;
document.addEventListener('click',async e=>{
  if(e.button||e.metaKey||e.ctrlKey||e.shiftKey||e.altKey)return;
  const a=e.target.closest(REF_STAYS);if(!a)return;
  const href=a.getAttribute('href')||'', id=href.slice(7);
  if(href.startsWith('#/task/')){if(!DOCS_TASK.test(id))return;e.preventDefault();e.stopPropagation();pinTip(a,id);return}
  if(href.startsWith('#/ask/')){if(DOCS_ASK.test(href.slice(6))){e.preventDefault();e.stopPropagation()}return}
  if(!DOCS_SESSION.test(id))return;
  e.preventDefault();e.stopPropagation();
  toast(await copyText(id)?`copied · ${id}`:'could not reach the clipboard — select it by hand');
},true);
// a task's id says its title on hover
document.addEventListener('mouseover',e=>{
  const a=e.target&&e.target.closest?e.target.closest('.s-doc a[href^="#/task/"]'):null;
  if(!a||a.hasAttribute('title'))return;
  const d=TASKS[(a.getAttribute('href')||'').slice(7)];
  if(d&&d.text)a.setAttribute('title',d.text);
});
