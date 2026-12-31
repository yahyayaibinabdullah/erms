'use strict'
// All examples and changes remain in this browser page.
const app = document.querySelector('#app')
const examples = document.querySelector('#examples')
let ar = false
const t = (en,arabic) => ar ? arabic : en
const esc = s => String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
const code = value => `<bdi dir="ltr">${esc(value)}</bdi>`
const pad = n => String(n).padStart(2,'0')
const num = n => 'MV-'+String(n).padStart(3,'0')
const drawings = {
  arrow:'M4 12h16m-7-7 7 7-7 7', back:'M20 12H4m7-7-7 7 7 7',
  right:'M9 5l7 7-7 7',left:'M15 5l-7 7 7 7', more:'M7 10l5 5 5-5',
  find:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6',
  site:'M12 2 2 8H22ZM5 11v7m5-7v7m4-7v7m5-7v7M2 21h20',
  box:'M3 4h18v5H3zM5 9v12h14V9M10 13h4',
  move:'M9 5H4v16h16V5h-5M9 3h6v4H9zM8 14h8m-3-3 3 3-3 3',
  plus:'M12 4v16M4 12h16',check:'M3 12l6 6L21 6',
  alert:'M12 3 2 21h20ZM12 10v4m0 3v.1',
  lock:'M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3M12 14v3',
  info:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM12 16v-4m0-4v.1',
  print:'M6 9V3h12v6M6 18H3V9h18v9h-3M6 14h12v7H6zM17 12h1',
  pause:'M8 5v14M16 5v14',play:'M6 4v16l14-8Z',sort:'M8 9l4-4 4 4m-8 6 4 4 4-4'
}
const icon = k => k ? `<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" class="${['arrow','right','back','left'].includes(k)?'turn':''}" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="${drawings[k]}"/></svg>` : ''
const art = (k,w=68) => `<svg class="scene" width="${w}" height="${w*.85}" aria-hidden="true"><use href="#mo-${k}"/></svg>`
const btn = (k,label,cl='',i='',attr='') => `<button type="button" data-do="${k}" class="${cl}" ${attr}>${icon(i)}${label}</button>`
const opts = (entries,v) => entries.map(([k,s])=>`<option value="${k}" ${k===v?'selected':''}>${s}</option>`).join('')
const note = (s,c='') => `<div class="note ${c}" role="status">${icon(c==='good'?'check':c?'alert':'info')}<div class="grow">${s}</div></div>`
const badge = (s,c='') => `<span class="pill ${c}">${s}</span>`
const foot = (a,b='') => `<div class="foot">${a}<div class="buttons">${b}</div></div>`
const hero = (a,b,c,k='to') => `<div class="hero">${art(k,77)}<div class="grow"><div class="eyebrow">${b}</div><h1>${a}</h1></div>${c}</div>`
const exampleNames = {
  setup:['Assign or move a group','تخصيص مجموعة أو نقلها'],
  orders:['Move orders · 12 workers','أوامر النقل · 12 موظفًا'],
  conflict:['Three conflicting orders','ثلاثة أوامر متعارضة'],
  slots:['Boxes → slots','صناديق إلى مواضع'],
  loose:['Loose → shelf','ملفات مباشرة على رف'],
  'shelf-boxes':['Boxes → shelf','صناديق على رف'],
  mixed:['Mixed → shelf · 7 free','صناديق وملفات · 7 أماكن متاحة'],
  short:['Mixed → shelf · 5 free','صناديق وملفات · 5 أماكن متاحة'],
  boxes:['Boxes → room','صناديق في غرفة'],
  room:['Loose → room · unknown limit','ملفات في غرفة · سعة غير معروفة'],
  'room-mixed':['Mixed → room · unknown limit','صناديق وملفات في غرفة'],
  waiting:['Room · incoming order','غرفة · أمر نقل وارد'],
  home:['Change assigned location','تغيير الموقع المخصص'],
  permanent:['Move and reassign','نقل وإعادة تخصيص'],
  work:['Paused · 8 of 20 placed','متوقف · تم وضع 8 من 20'],
  picklist:['A4 · pickup and placement','A4 · السحب والوضع']
}
const statusName = v => t(...({
  draft:['Draft','مسودة'], conflict:['Conflict','تعارض'], released:['Released','صادر'],
  active:['In progress','قيد التنفيذ'], paused:['Paused','متوقف مؤقتًا'], complete:['Completed','مكتمل']
})[v])
const workers = [
 ['Omar Ibrahim','عمر إبراهيم'],['Rana Ali','رنا علي'],['Maha Omar','مها عمر'],['Fatima Salem','فاطمة سالم'],
 ['Aisha Nasser','عائشة ناصر'],['Adel Saeed','عادل سعيد'],['Huda Mansour','هدى منصور'],['Zaid Rashid','زيد راشد'],
 ['Nada Ali','ندى علي'],['Noura Amin','نورة أمين'],['Abdullah Salem','عبد الله سالم'],['Salma Khalid','سلمى خالد']
]
const title = o => t(...workers[o.owner])
const items = { box:[4,3,2,4,3], loose:[0,0,0,0,0], mixed:[4,0,0,0] }
// A positive number is the number of separately tracked members in a box.
function make(key,id=48,owner=0) {
  const room=['boxes','room','room-mixed','waiting'].includes(key)
  const slots=['slots','conflict','work','picklist'].includes(key)
  const kind=slots||['boxes','shelf-boxes'].includes(key)?'box':['room','loose'].includes(key)?'loose':'mixed'
  const repeated=key==='work'||key==='picklist'
  const demand=repeated?Array(20).fill(4):items[kind].slice()
  const state=key==='work'?'paused':key==='picklist'?'released':'draft'
  const site=slots?'AW-SZ':room?(kind==='box'?'AR-B':kind==='mixed'?'AR-M':'AR-L'):(kind==='box'?'SH-B':kind==='mixed'?'SH-M':'SH-L')
  const blocked=['short','waiting','conflict'].includes(key)
  const stage=demand.map((_,i)=>key==='work'?(i<8?2:i<10?1:0):0)
  const base=id===24?4:id*25
  return {key,id,owner,site,room,slots,kind,demand,state,stage,base,blocked,rev:1,
    home:key==='home',both:key==='permanent',unknown:room&&kind!=='box',alt:false,fit:false,
    trip:key==='work'?1:0,mode:0,source:1,target:2}
}
const orders=Array.from({length:24},(_,i)=>{
  const key=['work','mixed','room','conflict','boxes','loose','slots','shelf-boxes','room-mixed','mixed','boxes','slots'][i%12]
  const o=make(key,24+i,i%12)
  if(i===0)return o
  if(i===3){o.source=12;o.target=9;return o}
  if([30,35,47].includes(o.id)){
    if(o.id===47)o.owner=10
    o.target=9;o.source=i+13;o.state='released';o.reserved=[30,35,47].indexOf(o.id)*2+1
    o.demand=[4];o.stage=[0]
    return o
  }
  o.source=i+1
  o.target=i+2
  o.blocked=false
  o.state=['draft','released','active','draft','complete','paused'][i%6]
  o.stage=o.demand.map((_,j)=>o.state==='complete'?2:['active','paused'].includes(o.state)?(j<2?2:j===2?1:0):0)
  return o
})
const count=(o,v)=>o.stage.filter(x=>x===v).length
const ID=(o,i)=>o.demand[i]?'BX'+String(o.base+i).padStart(6,'0'):`${1113+o.base+i}/1/2026`
const destRoom=o=>o.target+(o.alt&&o.room?1:0)
function space(o,d,p=0){
  const s=o.site+'/RM'+pad(d?destRoom(o):o.source)
  if(o.room)return s
  return s+(o.slots?'/BY01/RW01':'')+'/SH'+pad(d?(o.alt&&!o.slots?4:3)+p:1+p)
}
const slot=(o,i,d)=>'SL'+pad(!d?i%5+1:o.reserved?o.reserved:o.key==='conflict'?(o.alt?[11,2,12,4,13]:[1,2,3,4,5])[i%5]:[6,2,8,4,3][i%5])
const address=(o,i,d)=>space(o,d,Math.floor(i/5))+(o.slots?'/'+slot(o,i,d):'')
const condition=o=>o.blocked&&!o.alt
const showState=o=>o.state==='draft'&&condition(o)?'conflict':o.state
const defaultFilter=()=>({q:'',worker:'',site:'',state:''})
let filter=defaultFilter(),draft=defaultFilter(),mine=false,sort='id',direction=1,pg=0
let current,example,screen,detail,step,chosen=[],message='',returnTo='review',check=false
function start(k){
  example=Object.hasOwn(exampleNames,k)?k:'orders'
  current=example==='conflict'?make('conflict',27,3):make(example,example==='work'||example==='picklist'?24:Math.max(...orders.map(o=>o.id))+1)
  if(example==='conflict'){current.source=12;current.target=9}
  if(example==='setup')current=make('mixed',Math.max(...orders.map(o=>o.id))+1)
  chosen=[];message='';check=false;step=example==='work'?1:0
  screen=example==='orders'?'list':example==='setup'?'setup':example==='work'?'work':example==='picklist'?'paper':'review'
  returnTo=example==='picklist'?'work':screen
  render()
}
function pager(prefix,p,n,text){
  const pages=Math.ceil(n/5)
  const arrow=(j,ic,l)=>btn(prefix+':'+j,'','',ic,`aria-label="${l}" ${j<0||j>=pages?'disabled':''}`)
  return `<div class="pager"><span>${text}</span>${pages<2?'':`<div class="buttons">${arrow(p-1,'left',t('Previous','السابق'))}${Array.from({length:pages},(_,i)=>btn(prefix+':'+i,i+1,i===p?'selected':'')).join('')}${arrow(p+1,'right',t('Next','التالي'))}</div>`}</div>`
}
const field=(label,el)=>`<label class="field">${label}${el}</label>`
const heading=(tab)=>`<div class="heading">${art('from',62)}<div class="grow"><h1>${t('Physical spaces','المساحات المادية')}</h1><p class="small">${t('Amana Wathaiq · Storage management','أمانة وثائق · إدارة التخزين')}</p></div>${btn('new',t('New move order','أمر نقل جديد'),'primary','plus')}</div>
<nav>${[['sites',t('Sites','المواقع'),'site'],['boxes',t('Boxes','الصناديق'),'box'],['list',t('Move orders','أوامر النقل'),'move']].map(([k,l,i])=>btn(k,l,'',i,k===tab?'aria-current="page"':'')).join('')}</nav>`
const unit=(o,i)=>`<span class="unit">${art(o.demand[i]?'box':'folder',32)}${code(ID(o,i))}</span>`
const formatTime=o=>`${30-Math.floor((o.id-24)/8)} ${t('Dec','ديسمبر')} · ${pad(16-(o.id-24)%8)}:15`
const labelRoute=(o,d)=>t('Room ','الغرفة ')+(d?destRoom(o):o.source)+(o.room?'':' · '+t('Shelf ','الرف ')+(d?(o.alt&&!o.slots?4:3):1)+(o.stage.length>5?'–'+(d?6:4):''))
function listing(){
  const q=filter.q.toLowerCase().trim(),w=filter.worker.trim().toLowerCase()
  const match=orders.filter(o=>(!mine||o.owner===0)&&(!filter.state||showState(o)===filter.state)&&(!filter.site||filter.site===o.site)&&workers[o.owner].join(' ').toLowerCase().includes(w)&&
    (!q||[num(o.id),o.site,...o.stage.flatMap((_,i)=>[ID(o,i),address(o,i,0),address(o,i,1)])].some(x=>x.toLowerCase().includes(q))))
  const key=o=>sort==='worker'?title(o):sort==='id'?o.id:sort==='progress'?count(o,2)/o.stage.length:sort==='state'?statusName(showState(o)):sort==='date'?-o.id:space(o,0)
  match.sort((a,b)=>direction*(typeof key(a)==='number'?key(a)-key(b):key(a).localeCompare(key(b)))||a.id-b.id)
  pg=Math.max(0,Math.min(pg,Math.ceil(match.length/5)-1))
  const cols=[['id',t('Order','الأمر')],['space',t('Source → Destination','المصدر ← الوجهة')],['worker',t('Worker','الموظف')],['progress',t('Placed','تم الوضع')],['state',t('Status','الحالة')],['date',t('Updated','التحديث')]]
  const head=cols.map(([k,l])=>`<th class="${k==='date'?'time':''}">${btn('sort:'+k,l+(sort===k?(direction>0?' ↑':' ↓'):''),'text',sort===k?'':'sort')}</th>`).join('')
  const rows=match.slice(pg*5,pg*5+5).map(o=>{
    const n=count(o,2),m=o.stage.length
    return `<tr><td class="order-cell">${btn('open:'+o.id,code(num(o.id)),'text')}</td>
      <td class="route-cell"><div class="line ink"><strong>${labelRoute(o,false)}</strong>${icon('arrow')}<strong>${labelRoute(o,true)}</strong></div><div class="small">${code(o.site)}</div></td>
      <td>${title(o)}</td><td class="progress">${code(n+' / '+m)}<span class="meter"><i style="width:${100*n/m}%"></i></span></td>
      <td class="status">${badge(statusName(showState(o)),showState(o))}</td><td class="time small">${formatTime(o)}</td>
      <td>${btn('open:'+o.id,'','text','right','aria-label="'+num(o.id)+'"')}</td></tr>`
  }).join('')
  const tab=(own,l)=>btn(own?'mine':'all',l,'','',`aria-pressed="${own===mine}"`)
  return heading('list')+`<section class="stack"><div class="spread"><h2>${t('Move orders','أوامر النقل')} ${badge(match.length)}</h2>
    <div class="seg">${tab(true,t('My orders','أوامري'))}${tab(false,t('All orders','كل الأوامر'))}</div></div>
    <form>${field(t('Order, box, aggregation or address','الأمر أو الصندوق أو الملف أو العنوان'),`<input name="q" value="${esc(draft.q)}" placeholder="${t('Number or address','الرقم أو العنوان')}" dir="auto">`)}
    ${field(t('Worker','الموظف'),`<input name="worker" value="${esc(draft.worker)}" placeholder="${t('Name','الاسم')}">`)}
    ${field(t('Site','الموقع'),`<select name="site">${opts([['',t('All Sites','كل المواقع')],...[...new Set(orders.map(o=>o.site))].sort().map(v=>[v,v])],draft.site)}</select>`)}
    ${field(t('Status','الحالة'),`<select name="state">${opts([['',t('All statuses','كل الحالات')],...['draft','conflict','released','active','paused','complete'].map(v=>[v,statusName(v)])],draft.state)}</select>`)}
    <div class="buttons"><button type="submit" class="primary">${icon('find')}${t('Search','بحث')}</button>${btn('reset',t('Reset','إعادة ضبط'),'text')}</div></form>
    ${rows?`<div class="frame"><table class="orders"><thead><tr>${head}<th></th></tr></thead><tbody>${rows}</tbody></table></div>`:note(t('No matching orders. Change the filters.','لا توجد أوامر مطابقة. غيّر عوامل التصفية.'))}
    ${pager('page',pg,match.length,(match.length?(pg*5+1)+'–'+Math.min(pg*5+5,match.length):0)+t(' of ',' من ')+match.length+' · Asia/Dubai')}</section>`
}
const operation=o=>o.home?t('Change assigned location','تغيير الموقع المخصص'):o.both?t('Move and reassign','نقل وإعادة تخصيص'):t('Move only','نقل فقط')
const handling=o=>o.kind==='loose'?t('Loose aggregations','ملفات دون صناديق'):o.kind==='box'?t('Boxes','صناديق'):t('Boxes and loose aggregations','صناديق وملفات خارج الصناديق')
const picture=o=>o.room?'bare':o.slots?'slot':'shelf'
const policy=o=>o.kind==='loose'?t('Direct placement','وضع مباشر'):o.kind==='box'?t('Boxes required','الصناديق إلزامية'):t('Boxes optional','الصناديق اختيارية')
const need=o=>o.slots?o.demand.length:o.demand.reduce((a,b)=>a+(b||1),0)
const tally=(o,i)=>o.demand[i]||1
const complete=o=>o.state==='complete'
const plan=o=>o.state==='draft'
const subset=o=>o.stage.map((_,i)=>i).filter(i=>Math.floor(i/5)===o.trip)
const sequence=(o,d)=>subset(o).sort((a,b)=>address(o,a,d).localeCompare(address(o,b,d)))
const available=o=>o.room?20:o.alt?16:o.key==='short'?5:7
const total=o=>o.room?200:40
const fromList=()=>btn('list',t('Move orders','أوامر النقل'),'text','back')
const printBtn=()=>btn('paper',t('A4 picklist','قائمة السحب A4'),'text','print')
const stats=arr=>`<div class="stats">${arr.map(([l,v,c])=>`<div class="stat"><span>${l}</span><b class="${c||''}">${v}</b></div>`).join('')}</div>`
function route(o) {
  const card=d=>`<article>${art(picture(o),70)}<section><div class="small">${d?t('Destination','الوجهة'):t('Source','المصدر')}</div>
   <strong ${d?'class="blue"':''}>${t('Room ','الغرفة ')}${d?destRoom(o):o.source}${o.room?'':' · '+t('Shelf ','الرف ')+((d?(o.alt&&!o.slots?4:3):1)+o.trip)}</strong>${code(space(o,d,o.trip))}</section></article>`
  return `<div class="route">${card(false)}${icon('arrow')}${card(true)}</div>`
}
function chooser(tab){
  const choices=tab==='boxes'?['slots','shelf-boxes','boxes','mixed']:['mixed','loose','room','boxes','room-mixed','shelf-boxes','slots','permanent','home']
  return heading(tab)+
    `<section class="stack"><h2>${t('Review a sample selection','مراجعة عينة مختارة')}</h2>
    <div class="linkgrid">${choices.map(key=>{
      const ex=make(key)
      return btn('example:'+key,art(tab==='boxes'?'box':picture(ex),65)+`<div class="grow">${t(...exampleNames[key])}<p class="small">${code(ex.site)} · ${policy(ex)}</p></div>`+icon('right'))
    }).join('')}</div></section>`+foot(fromList())
}
function capacity(o){
  if(condition(o)&&o.slots)return ''
  if(o.unknown) return note(t('Capacity unknown. Check that the entire load fits in this room. Only one incoming order can use it at a time.','السعة غير معروفة. تأكد من أن الغرفة تتسع للحمولة كاملة. يُسمح بأمر نقل وارد واحد في الوقت نفسه.'),'warning')
  if(o.slots) return note(o.home?t('Reserve one home slot per box. The boxes stay where they are.','يُحجز موضع مخصص لكل صندوق. تبقى الصناديق في مواقعها الحالية.'):t('Reserve one slot per box. Members travel with their box.','يُحجز موضع واحد لكل صندوق. تنتقل الملفات مع صندوقها.'))
  const free=available(o),d=need(o),missing=free<d
  return `<div><div class="spread"><h3>${t('Capacity in aggregations','السعة بعدد الملفات')}</h3><span class="small">${t('Limit','الحد')} · ${total(o)}</span></div></div>`+
    stats([[t('Already committed','محجوز مسبقًا'),total(o)-free],[t('Available','متاح'),free],[t('This group','هذه المجموعة'),d,'blue'],[missing?t('Shortage','العجز'):t('Remaining','المتبقي'),Math.abs(free-d),missing?'red':'teal']])
}
const statusOf=(o,i)=>[t('To pick','بانتظار السحب'),t('In transit','قيد النقل'),t('Placed','تم الوضع')][o.stage[i]]
const unitLoc=(o,i)=>o.stage[i]===1?t('In transit · Trolley 01','قيد النقل · العربة 01'):code(address(o,i,!o.home&&o.stage[i]===2))
const unitHome=(o,i)=>code(address(o,i,(o.home||o.both)&&o.stage[i]===2))
const back=k=>btn(k,t('Back','رجوع'),'text','back')
const checkLine=(k,s,v)=>`<label class="check"><input type="checkbox" data-check="${k}" ${v?'checked':''}>${s}</label>`
function unitRows(o,working=false){
  const rows=sequence(o,working?step:0)
  const pickable=i=>working&&o.stage[i]===step&&!complete(o)&&o.state!=='paused'
  const ticks=rows.some(pickable)
  const conflict=i=>condition(o)&&o.slots&&i%2===0
  const headers=[...(ticks?['']:[]),o.kind==='loose'?t('Aggregation','الملف'):o.kind==='box'?t('Box','الصندوق'):t('Unit','الوحدة'),
   ...(o.slots?[t('From','من'),t('To','إلى')]:[]),
   ...(o.kind==='loose'?[]:[t('Aggregations','الملفات')]),working?t('Status','الحالة'):condition(o)&&o.slots?t('Availability','الإتاحة'):o.slots?t('Availability','الإتاحة'):o.kind==='mixed'?t('Type','النوع'):'']
  return `<div class="frame"><table class="units ${o.slots?'withslots':''}"><thead><tr>${headers.map(l=>`<th>${l}</th>`).join('')}</tr></thead><tbody>${rows.map(i=>{
   const state=working?badge(statusOf(o,i),['draft','','active'][o.stage[i]]):conflict(i)?`<strong class="red">${code(['MV-030','MV-035','MV-047'][i/2])}</strong>`:o.slots?badge(t('Free','متاح'),'ready'):o.kind==='mixed'?(o.demand[i]?t('Box','صندوق'):t('Loose aggregation','ملف خارج الصندوق')):icon('right')
   return `<tr>
     ${ticks?`<td class="tick"><label><input aria-label="${ID(o,i)}" data-unit="${i}" type="checkbox" ${pickable(i)?'':'disabled'} ${chosen.includes(i)?'checked':''}></label></td>`:''}
     <td class="ident">${btn('detail:'+i,unit(o,i),'text')}<span class="path">${o.slots?code(slot(o,i,0))+icon('arrow')+code(slot(o,i,1)):''}</span></td>
     ${o.slots?`<td class="src">${code(slot(o,i,0))}</td><td class="dst ${conflict(i)?'red':'blue'}">${code(slot(o,i,1))}</td>`:''}
     ${o.kind==='loose'?'':`<td class="members">${tally(o,i)}</td>`}<td class="item-state">${state}</td></tr>`
  }).join('')}</tbody></table></div>`
}
function conflictText(o) {
  if(o.slots) return t('Three other orders hold slots in this plan. No boxes or slots were held for this order.','ثلاثة أوامر أخرى تحجز مواضع في هذه الخطة. لم يُحجز أي صندوق أو موضع لهذا الأمر.')
  if(o.unknown)return t('Another incoming order is using Room 2. Wait or inspect Room 3. This draft has no holds.','الغرفة 2 مخصصة لأمر نقل وارد آخر. انتظر أو افحص الغرفة 3. لا توجد حجوزات لهذه المسودة.')
  return t('The shelf is short by two places. Review Shelf 4 or change the group. No places were held.','ينقص الرف مكانان. راجع الرف 4 أو غيّر المجموعة. لم تُحجز أي أماكن.')
}
function review(o) {
  const fail=condition(o)
  const loose=o.kind==='loose'
  const units=handling(o)+' · '+o.stage.length
  const aggs=o.demand.reduce((n,k)=>n+(k||1),0)
  const primary=fail?btn('alternative',t('Review alternative','مراجعة البديل'),'primary','arrow'):
    btn('release',o.home?t('Confirm changes','تأكيد التغييرات'):t('Release move','إصدار أمر النقل'),'primary',o.home?'check':'lock',o.unknown&&!o.fit?'disabled':'')
  const changed=o.alt?note(o.slots?t('Only the three conflicting slots changed. Review the revised positions before release.','تغيّرت المواضع الثلاثة المتعارضة فقط. راجعها قبل الإصدار.'):t('The whole group will go to the alternative destination.','ستُنقل المجموعة كاملة إلى الوجهة البديلة.')):''
  const effect=o.home?t('Only the assigned location will change. The current location stays the same. No move order is needed.','سيتغير الموقع المخصص فقط. يبقى الموقع الحالي كما هو. لا يلزم أمر نقل.'):
    o.both?t('Placement updates both the current and assigned locations.','يتغير الموقعان الحالي والمخصص عند تأكيد الوضع.'):t('Placement changes the current location. The assigned location stays the same.','يتغير الموقع الحالي عند تأكيد الوضع. يبقى الموقع المخصص كما هو.')
  return hero(t('Review movement','مراجعة النقل'),operation(o)+' · '+code(o.site),badge(statusName(showState(o)),showState(o)),picture(o))+
    `<section class="stack"><div class="spread"><strong>${policy(o)}</strong><span class="muted">${o.slots?t('Exact slots','مواضع محددة'):o.room?t('Room is the last level','الغرفة هي المستوى الأخير'):t('Shelf is the last level','الرف هو المستوى الأخير')}</span></div>`+
    route(o)+changed+capacity(o)+(fail?note(conflictText(o),'danger'):'')+
    `<div class="spread"><h3>${o.kind==='mixed'?(o.home?t('Units to reassign','وحدات لإعادة التخصيص'):t('Units to carry','وحدات للنقل'))+' · '+o.stage.length:units}</h3>${loose?'':`<span class="muted">${aggs} ${t('aggregations','ملفات')}</span>`}</div>`+
    unitRows(o)+(!fail?(o.unknown?checkLine('fit',t('I checked the room. This load fits.','فحصت الغرفة وتأكدت من أنها تتسع للحمولة.'),o.fit):'')+`<div class="small">${effect}</div>`:'')+
    '</section>'+foot(o.alt?back('original'):example==='setup'?back('setup'):fromList(),`<span class="muted">${o.home?'':t('No holds yet','لا توجد حجوزات بعد')}</span>`+primary)
}
function work(o) {
  const paused=o.state==='paused',done=complete(o)
  const remaining=o.stage.length-count(o,2)
  const currentTrip=subset(o), open=currentTrip.some(i=>o.stage[i]===step)
  const finished=currentTrip.every(i=>o.stage[i]===2)
  const trip=t('Trip ','الرحلة ')+(o.trip+1)+t(' of ',' من ')+Math.ceil(o.stage.length/5)
  const holds=o.unknown?(remaining?1:0):o.demand.reduce((sum,x,i)=>sum+(o.stage[i]===2?0:o.slots?1:x||1),0)
  const counts=stats([[t('To pick','بانتظار السحب'),count(o,0)],[t('In transit','قيد النقل'),count(o,1),'blue'],[t('Placed','تم الوضع'),count(o,2),'teal'],[o.unknown?t('Room held','غرفة محجوزة'):o.slots?t('Slots held','مواضع محجوزة'):t('Places held','أماكن محجوزة'),holds]])
  const tabs=[t('Pick · Source order','السحب · ترتيب المصدر'),t('Place · Destination order','الوضع · ترتيب الوجهة')].map((l,j)=>btn('step:'+j,l,'','',`aria-pressed="${j===step}"`)).join('')
  const action=done?'':paused?btn('resume',t('Resume work','استئناف العمل'),'primary','play'):finished?btn('next',t('Next open trip','الرحلة التالية'),'primary','arrow'):!open?btn('step:'+(1-step),step?t('Go to pickup','الانتقال للسحب'):t('Go to placement','الانتقال للوضع'),'primary','arrow'):
      btn('verify',(step?t('Review placement','مراجعة الوضع'):t('Review pickup','مراجعة السحب'))+' ('+chosen.length+')','primary','check',chosen.length?'':'disabled')
  const msg=message?note(message,'good'):paused?note(t('Work paused. The remaining holds stay active.','العمل متوقف مؤقتًا. تستمر الحجوزات المتبقية.'),'warning'):done?note(t('All units placed. No temporary holds remain.','وُضعت جميع الوحدات وانتهت الحجوزات المؤقتة.'),'good'):''
  return hero(handling(o),code(num(o.id))+' · '+t('Rev. ','الإصدار ')+o.rev+' · '+operation(o),badge(statusName(o.state),o.state),picture(o))+
    `<section class="stack">${counts}${msg}<div class="spread"><h3>${title(o)} · ${trip}</h3>${done?'':printBtn()}</div>${route(o)}
    <div class="spread"><div class="seg">${tabs}</div>${btn('ordersheet',t('Location details','تفاصيل المواقع'),'text','info')}</div>
    ${unitRows(o,true)}${currentTrip.length<o.stage.length?pager('trip',o.trip,o.stage.length,trip):''}</section>`+
    foot(fromList(),(!paused&&!done?btn('pause',t('Pause','إيقاف مؤقت'),'','pause'):'')+action)
}
function details(o){
  const rows=detail===null?subset(o):[detail]
  const row=(l,v)=>`<div class="entry"><span class="muted grow">${l}</span>${v}</div>`
  return hero(t('Location details','تفاصيل المواقع'),o.home?operation(o):code(num(o.id)),badge(statusName(showState(o)),showState(o)),picture(o))+
   `<section class="stack">${rows.map(i=>`<div class="frame"><div class="entry">${unit(o,i)}${o.demand[i]?badge(o.demand[i]+' '+t('aggregations','ملفات')):''}</div>`+
    row(t('Current location','الموقع الحالي'),unitLoc(o,i))+row(t('Assigned location','الموقع المخصص'),unitHome(o,i))+
    (o.stage[i]===1?row(t('Picked from','موقع السحب'),code(address(o,i,0))):'')+
    (o.stage[i]===2?'':row(t('Planned destination','الوجهة المخططة'),code(address(o,i,1))))+'</div>').join('')}</section>`+foot(back('return'))
}
function verify(o){
  const label=step?t('Confirm placement','تأكيد الوضع'):t('Confirm pickup','تأكيد السحب')
  return hero(label,code(num(o.id))+' · '+title(o),badge(chosen.length),picture(o))+`<section class="stack">
   ${route(o)}<div class="frame">${sequence(o,step).filter(i=>chosen.includes(i)).map(i=>`<div class="entry">${unit(o,i)}${code(address(o,i,step))}</div>`).join('')}</div>
   ${note(step?(o.both?t('Both locations will change.','سيتغير الموقعان.'):t('The assigned home will stay the same.','سيبقى الموقع المخصص كما هو.')):t('These units will show as in transit with the worker.','ستظهر هذه الوحدات قيد النقل مع الموظف.'))}
   ${checkLine('confirm',step?t('I placed these units at the destinations shown.','وضعت هذه الوحدات في الوجهات المحددة.'):t('I picked these units from the sources shown.','سحبت هذه الوحدات من المواقع المحددة.'),check)}</section>`+
   foot(back('work'),btn('commit',label,'primary','check',check?'':'disabled'))
}
function paper(o){
  const part=d=>`<h3 class="${d?'green':''}">${d?'الوضع في الوجهة · Place':'السحب من المصدر · Pick'} · ${code(space(o,d,o.trip))}</h3>
    <table><thead><tr><th>الترتيب<small>Stop</small></th><th>الرقم<small>Unit ID</small></th>
    ${o.slots?'<th>الموضع<small>Slot</small></th>':''}<th>النوع<small>Type</small></th><th>تم<small>Done</small></th></tr></thead>
    <tbody>${sequence(o,d).map((i,j)=>`<tr><td>${j+1}</td><td>${code(ID(o,i))}</td>
     ${o.slots?`<td>${code(slot(o,i,d))}</td>`:''}<td>${o.demand[i]?'صندوق<small>Box</small>':'ملف<small>Aggregation</small>'}</td><td>${o.stage[i]>d?'✓':'☐'}</td></tr>`).join('')}</tbody></table>`
  const page=o.key==='picklist'&&!o.trip&&!count(o,1)&&!count(o,2)?'<img src="../../specs/assets/physical-move-orders/a4-trip.png" alt="Arabic and English sample with two routes and matching barcodes">':
    `<div class="sheet" lang="ar" dir="rtl"><div class="spread"><h2>وثق · قائمة النقل<small>Wathiq · Movement list</small></h2>${code(num(o.id)+' · R'+o.rev)}</div>
     <p>الرحلة · Trip ${code(`${o.trip+1} / ${Math.ceil(o.stage.length/5)}`)} · ${workers[o.owner][1]} · ${workers[o.owner][0]}</p>${part(0)}${part(1)}
     <br><p>ملاحظات · Notes ___________________________________</p></div>`
  return hero(t('Picklist preview','معاينة قائمة السحب'),code(num(o.id)),badge(t('Example','مثال')))+
    `<section class="stack">${page}${pager('sheet',o.trip,o.stage.length,t('Trip ','الرحلة ')+(o.trip+1))}</section>`+foot(back('return'))
}
function render() {
  document.documentElement.dir=ar?'rtl':'ltr'
  document.documentElement.lang=ar?'ar':'en'
  examples.innerHTML=`<label>${t('Review example','مثال للمراجعة')}<select id="example">${opts(Object.entries(exampleNames).map(([k,v])=>[k,t(...v)]),example)}</select></label>
    <span>${t('Design draft · Sample data','مسودة التصميم · بيانات تجريبية')}</span>${btn('restart',t('Restart','إعادة البدء'),'text')}${btn('lang',ar?'English':'العربية','outline')}`
  app.className=['list','boxes','sites'].includes(screen)?'':'narrow'
  const views={list:listing,sites:()=>chooser('sites'),boxes:()=>chooser('boxes'),new:()=>chooser('new'),
    setup,review,work,detail:details,verify,paper}
  app.innerHTML=views[screen](current)
}
function jump(k){
  history.replaceState(null,'','#'+k)
  start(k)
}
function trip(j){
  current.trip=j
  step=Number(subset(current).some(i=>current.stage[i]===1))
  chosen=[]
}
function selectOrder(id){
  current=orders.find(o=>o.id===id)
  screen=plan(current)?'review':'work'
  chosen=[]
  trip(current.trip)
}
function recordOrder(){
  const existing=orders.findIndex(it=>it.id===current.id)
  if(existing>=0)orders[existing]=current
  else {
    current.id=Math.max(...orders.map(o=>o.id))+1
    orders.unshift(current)
  }
}
document.addEventListener('submit',e=>{
  e.preventDefault()
  draft=Object.fromEntries(new FormData(e.target))
  filter={...draft}; pg=0; render()
})
document.addEventListener('input',e=>{
  if(e.target.form)draft=Object.fromEntries(new FormData(e.target.form))
})
document.addEventListener('change',e=>{
  const el=e.target
  if(el.id==='example'){ jump(el.value);return }
  if(el.id==='preset'){
    const old=current
    current=make(el.value,Math.max(...orders.map(o=>o.id))+1)
    current.home=old.home;current.both=old.both
    render();return
  }
  if(el.id==='operation'){
    current.home=el.value==='home';current.both=el.value==='permanent'
    current.fit=false;render();return
  }
  if(el.form)return
  if(el.dataset.unit!==undefined){
    const id=Number(el.dataset.unit)
    chosen=el.checked?[...chosen,id]:chosen.filter(x=>id!==x)
    const verifyButton=app.querySelector('[data-do=verify]')
    if(verifyButton){
      verifyButton.disabled=!chosen.length
      verifyButton.innerHTML=icon('check')+(step?t('Review placement','مراجعة الوضع'):t('Review pickup','مراجعة السحب'))+' ('+chosen.length+')'
    }
    return
  }
  if(el.dataset.check==='fit'){ current.fit=el.checked;app.querySelector('[data-do=release]').disabled=!current.fit }
  if(el.dataset.check==='confirm'){ check=el.checked;app.querySelector('[data-do=commit]').disabled=!check }
})
document.addEventListener('click',e=>{
  const el=e.target.closest('button[data-do]')
  if(!el||el.disabled)return
  const [action,arg]=el.dataset.do.split(':'), o=current
  message=''
  switch(action){
    case 'lang': ar=!ar;break
    case 'restart': location.reload();return
    case 'example': jump(arg);return
    case 'sites':case 'boxes':screen=action;break
    case 'new':jump('setup');return
    case 'review':screen='review';break
    case 'setup':screen='setup';break
    case 'list': if(current.key==='work')recordOrder(); example='orders';screen='list';history.replaceState(null,'','#orders');break
    case 'all':case 'mine':mine=action==='mine';pg=0;break
    case 'reset':filter=defaultFilter();draft=defaultFilter();pg=0;break
    case 'sort':direction=sort===arg?-direction:1;sort=arg;pg=0;break
    case 'page':pg=Number(arg);break
    case 'open':selectOrder(Number(arg));break
    case 'original':case 'alternative':o.alt=action==='alternative';o.fit=false;break
    case 'release':
      if(!plan(o)||condition(o)||(o.unknown&&!o.fit))return
      if(o.home){o.stage.fill(2);o.state='complete';detail=null;screen='detail';returnTo='list';break}
      recordOrder()
      o.state='released';screen='work';trip(0)
      message=t('Released. The units remain at their sources until pickup.','صدر الأمر. تبقى الوحدات في مواقعها حتى السحب.')
      break
    case 'detail':case 'ordersheet':
      detail=arg===undefined?null:Number(arg)
      returnTo=screen;screen='detail';break
    case 'return':
      screen=returnTo
      if(screen==='list'){example='orders';history.replaceState(null,'','#orders')}
      break
    case 'paper':returnTo=screen;screen='paper';break
    case 'sheet':case 'trip':trip(Number(arg));break
    case 'next':trip(Math.floor(o.stage.findIndex(i=>i!==2)/5));break
    case 'step':chosen=[];step=Number(arg);break
    case 'pause':o.state='paused';chosen=[];break
    case 'resume':o.state='active';trip(o.trip);break
    case 'verify':if(!chosen.length)return;screen='verify';check=false;break
    case 'work':screen='work';break
    case 'commit':
      if(!check||!chosen.length||!chosen.every(i=>o.stage[i]===step))return
      chosen.forEach(i=>o.stage[i]++)
      o.state=count(o,2)===o.stage.length?'complete':'active'
      screen='work';trip(o.trip);check=false;break
  }
  render()
  if(!['lang','sort','mine','all','page','reset','step','sheet'].includes(action))window.scrollTo(0,0)
})
function fromHash(){ start(location.hash.slice(1)||'orders') }
window.addEventListener('hashchange',fromHash)
fromHash()
function setup(o) {
  const values=['mixed','loose','shelf-boxes','boxes','room','room-mixed','slots']
  const preset=field(t('Source and destination · sample selection','المصدر والوجهة · اختيار تجريبي'),
    '<select id="preset">'+opts(values.map(k=>[k,t(...exampleNames[k])]),o.key)+'</select>')
  const operationField=field(t('Operation','العملية'),'<select id="operation">'+opts([['move',t('Move only','نقل فقط')],['permanent',t('Move and reassign','نقل وإعادة تخصيص')],['home',t('Change assigned location','تغيير الموقع المخصص')]],o.home?'home':o.both?'permanent':'move')+'</select>')
  const setting=o.unknown?t('Capacity unknown · Check the room in person.','السعة غير معروفة · افحص الغرفة في الموقع.'):o.slots?t('One box per slot','صندوق واحد لكل موضع'):t('Limit in aggregations','الحد بعدد الملفات')+' · '+total(o)
  const effect=o.home?t('Change the assigned home only. No physical work is recorded.','تغيير الموقع المخصص فقط. لا يُسجّل أي نقل فعلي.'):o.both?t('Update both locations when placement is confirmed.','تحديث الموقعين عند تأكيد الوضع.'):t('Keep the assigned home when moving these units.','الاحتفاظ بالموقع المخصص أثناء النقل.')
  return hero(t('Assign or move a group','تخصيص مجموعة أو نقلها'),code(o.site)+' · '+policy(o),badge(t('Draft','مسودة'),'draft'),picture(o))+
    '<section class="stack">'+operationField+note(effect)+preset+
    '<div class="spread"><h3>'+handling(o)+' · '+o.demand.length+'</h3>'+btn('ordersheet',t('View units','عرض الوحدات'),'text','info')+'</div>'+
    route(o)+'<div class="spread"><b>'+(o.slots?t('Individual slots','مواضع محددة'):o.room?t('One destination room','غرفة وجهة واحدة'):t('One destination shelf','رف وجهة واحد'))+'</b><span class="muted">'+setting+'</span></div></section>'+
    foot(fromList(),btn('review',t('Review movement','مراجعة النقل'),'primary','arrow'))
}
