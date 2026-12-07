/* The settings view: this project's title and accent, saved from here; this machine's choices and the kit's version,
   shown with the command that changes each. */

/* ── the adapter: the project, this machine's choices and the kit, from the state ── */
Kit.adapt((s,raw)=>{
  const st=raw.state||{}, pr=st.project&&typeof st.project==='object'?st.project:{};
  const pieces=pr.pieces&&typeof pr.pieces==='object'?Object.keys(pr.pieces).filter(k=>pr.pieces[k]===true):[];
  s.settings={
    title:typeof pr.title==='string'?pr.title:'',
    mark:typeof pr.mark==='string'?pr.mark:'',
    accent:SET_ACCENTS().includes(pr.accent)?pr.accent:SET_ACCENTS()[0],
    pieces,
    types:Array.isArray(st.task_types)?st.task_types.filter(t=>typeof t==='string'):[],
    choices:st.choices&&typeof st.choices==='object'?st.choices:null,
    kit:st.kit&&typeof st.kit==='object'?st.kit:null,
  };
});

// the accents by name, in the kit's order; the first is the one shown when none is named
const SET_ACCENTS=()=>Array.isArray(Kit.accents)&&Kit.accents.length?Kit.accents:['carmine','vermillion','ochre','green','teal','indigo'];
const SET_MARK_MAX=40;
const SET_WORD=/^[a-z][a-z0-9-]{0,19}$/;
const SET_VERSION=/^(?:0|[1-9]\d{0,5})\.(?:0|[1-9]\d{0,5})\.(?:0|[1-9]\d{0,5})$/;
const SET_DAY=/^\d{4}-\d\d-\d\d$/;
const SET_HEAD='Settings';
const SET_PROJECT='this project', SET_PROJECT_WHERE='.ledger/config.json · it travels with the repository';
const SET_MACHINE='this machine', SET_MACHINE_WHERE='.ledger/config.local.json · it stays here; change it in a terminal';
const SET_KIT='the kit';
const SET_TITLE_WHY='the word in the header: enter to save; an empty box shows the folder\'s name';
const SET_TITLE_LONG='A title is one line of at most 40 characters.';
const SET_ACCENT_WHY='the dashboard\'s colour: a press saves it';
const SET_TYPES_WHY='the words a task\'s type may take; /setup changes them';
const SET_PIECES_WHY='the pieces turned on; /setup turns one on, %h remove <piece> takes one out';
const SET_NO_PIECE='none';
const SET_SAVED_TITLE='saved · the title', SET_SAVED_ACCENT='saved · the colour';
const SET_COPY='copy';
// What each of this machine's choices means, by its value, with the command that changes it: the tool's handle in
// place of `%h`, the port in place of `%p`.
const SET_CHOICE={
  new:['new each start','The dashboard takes a new address each time it starts, so a bookmark stops working after a restart.','%h settings set dashboard.port=pick'],
  fixed:['fixed · port %p','The dashboard keeps one address, port %p, each time it starts; it runs only while you start it.','%h settings set dashboard.port=new'],
  always:['always on · port %p','A login service keeps the dashboard running at port %p: it starts at login and again after a crash.','%h dashboard service remove'],
  ends:['until it stops','A browser stays signed in until the dashboard stops, then signs in again from a new link.','%h settings set dashboard.remember=yes'],
  endsNew:['until it stops','A browser stays signed in until the dashboard stops; it can be kept for 30 days only at a fixed address.','%h settings set dashboard.port=pick dashboard.remember=yes'],
  kept:['kept 30 days','A browser stays signed in for up to 30 days, across restarts, at the fixed address.','%h settings set dashboard.remember=no'],
  off:['off','The dashboard does not read Claude Code\'s own files, so a session\'s card shows only what the session reported.','%h settings set reads.claude_code=yes'],
  on:['on','The dashboard reads Claude Code\'s own files on this machine for each session\'s detail; nothing leaves the machine.','%h settings set reads.claude_code=no'],
  installed:['installed','A login service starts the dashboard at login and again after a crash.','%h dashboard service remove'],
  absent:['not installed','Nothing starts the dashboard at login; it needs a fixed address first.','%h dashboard service install'],
};
const SET_CHOICE_ROWS=[['address','address'],['sign-in','signin'],['session detail','reads'],['service','service']];
const SET_KIT_NOW='installed on this machine';
const SET_KIT_UP='the version this project was set up with';
const SET_KIT_UNKNOWN='not recorded';
const SET_KIT_QUIET='The kit never checks for newer releases itself.';
const SET_KIT_PAGE='the release\'s page', SET_KIT_PAGES='every release';

// the value, the sentence and the command of one of this machine's rows
function setChoice(c,row){
  const port=Number.isInteger(c['dashboard.port'])&&c['dashboard.port']>0&&c['dashboard.port']<65536?c['dashboard.port']:null;
  const k=row==='address'?(c.service===true&&port!=null?'always':port!=null?'fixed':'new')
    :row==='signin'?(c['dashboard.remember']===true&&port!=null?'kept':port!=null?'ends':'endsNew')
    :row==='reads'?(c['reads.claude_code']===true?'on':'off')
    :(c.service===true?'installed':'absent');
  const h=Kit.handle()||'the tool', fill=t=>t.replace(/%h/g,h).replace(/%p/g,String(port));
  return SET_CHOICE[k].map(fill);
}
const setCopy=cmd=>`<code class="set-cmd">${esc(cmd)}</code><button class="btn set-copy" data-copy="${esc(cmd)}" title="${esc(cmd)}">${SET_COPY}</button>`;

// the title row: drawn on its own, and left alone while its box holds the focus or words not saved
function setMarkRow(x){
  return `<dt>title</dt><dd class="set-mark"><input class="nickin set-in" data-setmark maxlength="${SET_MARK_MAX}" value="${esc(x.mark)}" placeholder="${esc(x.title)}" aria-label="the dashboard's title" title="${esc(SET_TITLE_WHY)}"><span class="dim">${esc(SET_TITLE_WHY)}</span></dd>`;
}
function setProjectRows(x){
  const sw=SET_ACCENTS().map(n=>`<button class="set-sw${n===x.accent?' on':''}" data-accent="${n}" data-setaccent="${n}" data-act="accent-${n}" aria-pressed="${n===x.accent}" title="${n}"><i></i><span>${n}</span></button>`).join('');
  const types=x.types.filter(t=>SET_WORD.test(t));
  const h=Kit.handle()||'the tool';
  return `<dt>accent</dt><dd class="set-acc"><span class="set-sws" role="group" aria-label="the dashboard's colour">${sw}</span><span class="dim">${esc(SET_ACCENT_WHY)}</span></dd>`
    +`<dt>task types</dt><dd class="set-list">${types.map(t=>`<span class="chip">${esc(t)}</span>`).join('')}<span class="dim">${esc(SET_TYPES_WHY)}</span></dd>`
    +`<dt>pieces</dt><dd class="set-list">${x.pieces.length?x.pieces.map(p=>`<span class="chip">${esc(p)}</span>`).join(''):`<span class="dim">${SET_NO_PIECE}</span>`}<span class="dim">${esc(SET_PIECES_WHY.replace('%h',h))}</span></dd>`;
}
function setMachineRows(x){
  const c=x.choices||{};
  return SET_CHOICE_ROWS.map(([label,row])=>{const [value,line,cmd]=setChoice(c,row);
    return `<dt>${label}</dt><dd class="set-ch"><b>${esc(value)}</b><span class="set-line">${esc(line)}</span><span class="set-do">${setCopy(cmd)}</span></dd>`}).join('');
}
function setKitRows(x){
  const k=x.kit||{};
  const v=typeof k.version==='string'&&SET_VERSION.test(k.version)?k.version:null;
  const day=typeof k.released==='string'&&SET_DAY.test(k.released)?k.released:null;
  const pv=typeof k.project_version==='string'&&SET_VERSION.test(k.project_version)?k.project_version:null;
  const said=(Array.isArray(k.sentences)?k.sentences:[]).map(t=>readLine(t,600)).filter(Boolean);
  const url=(u,end)=>typeof kitUrl==='function'?kitUrl(u,end):null;
  const rel=url(k.release_url,'/releases/tag/v'+(k.ahead===true&&pv?pv:v)), all=url(k.releases_url,'/releases');
  const link=(u,t)=>u&&typeof outLink==='function'?outLink(u,t):'';
  return `<dt>installed</dt><dd><b>${v?'v'+esc(v):'—'}</b>${day?` <span class="dim">· released ${esc(day)}</span>`:''} <span class="dim">· ${SET_KIT_NOW}</span></dd>`
    +`<dt>set up with</dt><dd><b>${pv?'v'+esc(pv):'—'}</b> <span class="dim">· ${pv?SET_KIT_UP:SET_KIT_UNKNOWN}</span></dd>`
    +`<dt>state</dt><dd class="set-said">${(said.length?said:[SET_KIT_QUIET]).map(t=>`<span>${esc(t)}</span>`).join('')}</dd>`
    +(rel||all?`<dt>releases</dt><dd class="set-links">${[link(rel,SET_KIT_PAGE),link(all,SET_KIT_PAGES)].filter(Boolean).join(' <span class="dim">·</span> ')}</dd>`:'');
}

const SET_FRAME=`<div class="ph"><span class="label">${SET_HEAD}</span></div>`
  +`<section class="set-grp"><div class="sh"><span>${SET_PROJECT}</span><span class="aside">${SET_PROJECT_WHERE}</span></div><dl class="kv set-kv" id="set-mark"></dl><dl class="kv set-kv" id="set-project"></dl></section>`
  +`<section class="set-grp"><div class="sh"><span>${SET_MACHINE}</span><span class="aside">${SET_MACHINE_WHERE}</span></div><dl class="kv set-kv" id="set-machine"></dl></section>`
  +`<section class="set-grp"><div class="sh"><span>${SET_KIT}</span></div><dl class="kv set-kv" id="set-kit"></dl></section>`;

// whether the title box holds the focus, or words that are neither the word drawn nor the state's: then its row is
// not drawn again
function setTyping(x){
  const i=document.querySelector('[data-setmark]');
  return !!i&&(document.activeElement===i||(i.value!==(i.getAttribute('value')||'')&&i.value!==x.mark));
}
function renderSettings(s){
  const el=document.getElementById('p-settings');if(!el||!s||!s.settings)return;
  if(!document.getElementById('set-kit'))paint(el,SET_FRAME);
  const x=s.settings;
  if(!setTyping(x))paint(document.getElementById('set-mark'),setMarkRow(x));
  paint(document.getElementById('set-project'),setProjectRows(x));
  paint(document.getElementById('set-machine'),setMachineRows(x));
  paint(document.getElementById('set-kit'),setKitRows(x));
}

/* ── a save: the title on enter, the colour on a press; the box or the swatch is off while it is on its way, and the
      state is asked again so the header and the colour change at once ── */
async function setSave(name,value,done,el){
  el.disabled=true;
  try{
    await Kit.api('/api/settings',{name,value});
    el.disabled=false;el.classList.remove('bad');toast(done);await refresh(true);
    return true;
  }catch(err){el.disabled=false;el.classList.add('bad');toast(Kit.sentence(err&&err.code));return false}
}
document.addEventListener('keydown',async e=>{
  const i=e.target&&e.target.closest&&e.target.closest('[data-setmark]');
  if(!i)return;
  const x=CURRENT&&CURRENT.settings;
  if(e.key==='Escape'&&x){i.value=x.mark;i.classList.remove('bad');return}
  if(e.key!=='Enter'||!x)return;
  e.preventDefault();e.stopPropagation();
  if(i.disabled)return;
  const want=i.value.trim();
  // an unchanged title sends nothing; an empty box unsets it, so the folder's name shows
  if(want===x.mark.trim()&&want){i.setAttribute('value',i.value);i.blur();return}
  if([...want.normalize('NFKC')].length>SET_MARK_MAX){i.classList.add('bad');toast(SET_TITLE_LONG);return}
  if(await setSave('mark',want,SET_SAVED_TITLE,i)){i.setAttribute('value',i.value);i.blur()}
});
// a press on a swatch is judged as the dashboard's other writes are: refused when its row was drawn under 600 ms
// before it, or between the press and the click
let SET_PRESS=null;
const setSwatch=e=>e.target&&e.target.closest?e.target.closest('[data-setaccent]'):null;
document.addEventListener('pointerdown',e=>{if(e.isPrimary===false)return;const c=setSwatch(e);SET_PRESS=c?{el:c,at:tick()}:null},true);
document.addEventListener('keydown',e=>{if(e.key!=='Enter'&&e.key!==' ')return;const c=setSwatch(e);if(c)SET_PRESS={el:c,at:tick()}},true);
document.addEventListener('click',e=>{
  const c=setSwatch(e);if(!c)return;
  e.preventDefault();e.stopPropagation();
  const p=SET_PRESS?SET_PRESS:{el:c,at:tick()};SET_PRESS=null;
  const drawn=paintedAt(c);
  if(p.el!==c||p.at-drawn<PRESS_FRESH_MS||drawn>p.at){toast(MOVED);return}
  const x=CURRENT&&CURRENT.settings, name=c.getAttribute('data-setaccent');
  if(!x||!SET_ACCENTS().includes(name)||c.disabled||name===x.accent)return;
  setSave('accent',name,SET_SAVED_ACCENT,c);
});
// an outside link on this view holds its address until the browser follows it
['click','auxclick','contextmenu','keydown'].forEach(type=>document.getElementById('p-settings').addEventListener(type,e=>{
  const a=e.target&&e.target.closest?e.target.closest('a.d-out[data-address]'):null;if(!a||typeof lendOut!=='function')return;
  if(type==='keydown'){if(e.key!=='Enter')return;e.preventDefault();lendOut(a);a.click();return}
  if(type==='auxclick'&&e.button!==1)return;
  lendOut(a);
}));
