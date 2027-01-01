import {openNotices} from './notice-window.js';
import {renderScene, place} from './scene.js';
import {shop, bag, care, nursery, workshop, assets, equipment, useProduct, fungus, breedingPanel, bouquet} from './panels.js';
import {collections, neighbors, galleryStrip, market, messageBoard, messageSettings, wornBadges} from './collections.js';

const root = document.querySelector('#garden');
const mode = root.dataset.mode;
const profile = root.dataset.profile;
const proof = root.dataset.proof;
const readonly = root.dataset.kind === 'ai';
const esc = value => String(value ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
const num = value => new Intl.NumberFormat('zh-CN',{maximumFractionDigits:2}).format(value);
const state = {data:null, filterScroll:{}, pageScroll:{}, tab:'balcony', shopGroup:'', shopLifecycle:'all', shopQuery:'', bagGroup:'goods', neighbors:{offset:0,q:'',relationship:'all'}, visit:null};
const availableTabs = [
  ['balcony',0,'阳台'], ['shop',25,'商店'], ['bag',50,'背包'],
  ...(mode==='world' ? [['neighbors',75,'邻居']] : []), ['collections',100,'收藏']
];
const sessionKey = 'garden-ui/'+profile+'/'+mode;
try {
  const saved=JSON.parse(sessionStorage.getItem(sessionKey)||'{}');
  if(availableTabs.some(t=>t[0]===saved.tab))state.tab=saved.tab;
  for(const key of ['shopGroup','shopLifecycle','shopQuery','bagGroup','neighbors','filterScroll','pageScroll'])if(saved[key]!==undefined)state[key]=saved[key];
} catch {}
function saveNavigation(){
  const {tab,shopGroup,shopLifecycle,shopQuery,bagGroup,neighbors,filterScroll,pageScroll}=state;
  try { sessionStorage.setItem(sessionKey,JSON.stringify({tab,shopGroup,shopLifecycle,shopQuery,bagGroup,neighbors,filterScroll,pageScroll})); } catch {}
}
let callbacks = new Map(), counter = 0, rendering = false, shownPage = "";
let thumbnails;
const loadedThumbnails=new WeakMap();
const observedPlots=new WeakSet();
let sceneEffects;
if(availableTabs.some(tab=>tab[0]===root.dataset.tab))state.tab=root.dataset.tab;
const id = callback => {const key=String(++counter);callbacks.set(key,callback);return key;};
const button = (label, callback, options={}) =>
  '<button type="button" class="'+esc(options.style||'')+'" data-call="'+id(callback)+'"'+
  (options.disabled ? ' disabled' : '')+(options.current ? ' aria-current="page"' : '')+'>'+esc(label)+'</button>';
const link = (name, href) => '<a class="button quiet" href="'+esc(href)+'">'+esc(name)+'</a>';
const notice = message => '<p class="subtle">'+esc(message)+'</p>';
function select(name, choices, value, placeholder='请选择') {
  return '<select name="'+esc(name)+'" required><option value="">'+esc(placeholder)+'</option>'+
    choices.map(([key,n])=>'<option value="'+esc(key)+'"'+(String(value)===String(key)?' selected':'')+'>'+esc(n)+'</option>').join('')+'</select>';
}
const number = (name, value, min=0,max=10000,step=1) =>
  '<input type="number" inputmode="decimal" name="'+esc(name)+'" value="'+esc(value)+'" min="'+min+'" max="'+max+'" step="'+step+'" required>';
const field = (label, control) => '<label>'+esc(label)+control+'</label>';
const text = (name,value='',max=80) => '<input name="'+esc(name)+'" value="'+esc(value)+'" maxlength="'+max+'">';
const textarea = (name,max=500,value='') => '<textarea name="'+esc(name)+'" maxlength="'+max+'">'+esc(value)+'</textarea>';
function nonce(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),v=>v.toString(16).padStart(2,'0')).join('');}
async function api(task, query={}, payload, signal) {
  const params=new URLSearchParams({mode,...query});
  const response=await fetch('/garden-api/'+task+'?'+params,{
    method:payload?'POST':'GET',cache:'no-store',signal,headers:{'X-Garden-Proof':proof,...(payload?{'Content-Type':'application/json'}:{})},
    body:payload?JSON.stringify(payload):undefined
  });
  const result=await response.json();
  if(!response.ok||result.ok===false) throw Error(result.error||'操作没有完成，请重试。');
  return result;
}
function toast(message) {
  const current=document.querySelector('.toast'); if(current) current.remove();
  const node=document.createElement('div');node.className='toast';node.setAttribute('role','status');node.textContent=message;document.body.append(node);
  setTimeout(()=>node.remove(),2400);
}
function close() {document.querySelector('#sheet')?.close();}
const entryWindows={
  '园丁手册':['handbook',0],'园丁节':['festival',1],'交易流水':['ledger',2],
  '黄金钟':['bell',3],'设置':['settings',4],'浏览器推送':['push',5],
  '世界市场':['market',6],'单机行情':['market',6],'玩家种子市场':['market',6],
  '成就与徽章':['badges',7],'品种登记册':['catalog',8],
  '育苗盘':['nursery','nursery'],'选择花束配方':['bouquet','bouquet'],
  '花展与订单':['workshop','workshop'],'园艺设备':['equipment','equipment'],
  '杂交育种':['breeding','breeding'],'场地与仓库':['storage','storage'],
  '阳台留言板':['guestbook','guestbook'],'摆放物品':['placement','equipment'],
  '选择放置位置':['placement','equipment'],'赠送礼物':['gifts',5],'随机推荐':['recommend',5],
  '留言板权限':['guestbook',5],'钟下留言':['bell',3],'上传写生照片':['album',8],
  '杂交种子':['breeding','breeding'],'人工授粉':['breeding','breeding'],
  '通知':['push',5],'历史公告':['push',5],'公告':['push',5],'访客簿':['guestbook',5],
  '扩充仓库':['storage','storage'],'本地预览倍速':['settings',4],'阳台环境':['settings',4],
};
function show(title, html, setup, theme) {
  const sheet=document.querySelector('#sheet');
  sheet.dataset.theme=theme||(sheet.open?sheet.dataset.theme:state.tab);
  const entry=Object.hasOwn(entryWindows,title)?title:(!theme&&sheet.open?sheet.dataset.entry:'');
  const [windowKind,art]=Object.hasOwn(entryWindows,entry)?entryWindows[entry]:['',null];
  sheet.dataset.entry=entry;
  sheet.dataset.window=windowKind;
  const motif=typeof art==='number'?
    '<span class="sheet-motif entrance-motif" style="--entrance-tile:'+(art%3)*50+'% '+Math.floor(art/3)*50+'%" aria-hidden="true"></span>':
    art?'<img class="sheet-motif entrance-image" src="/garden-assets/balcony-'+art+'.webp" width="42" height="28" alt="">':
    '<span class="sheet-motif" aria-hidden="true"></span>';
  sheet.setAttribute('aria-labelledby','sheet-title');
  sheet.innerHTML='<header class="dialog-title">'+motif+
    '<h2 id="sheet-title">'+esc(title)+'</h2><button type="button" data-close aria-label="关闭">关闭</button></header>'+
    '<div class="dialog-body">'+html+'</div>';
  if(!sheet.open) sheet.showModal();
  setup?.(sheet);
}
function balconyShortcuts(secondary=false){
  const entries=secondary?[
    ['杂交育种','breeding',()=>breedingPanel(game)],
    ['场地与仓库','storage',()=>assets(game)],
    ...(mode==='world'&&!readonly?[['留言板','guestbook',()=>messageBoard(game)]]:[])
  ]:[
    ['育苗盘','nursery',()=>nursery(game)],
    ['制作花束','bouquet',()=>bouquet(game)],
    ['花展与订单','workshop',()=>workshop(game)],
    ['设备','equipment',()=>equipment(game)]
  ];
  const illustrated=entries.map(([label,art,open])=>'<button class="balcony-shortcut" type="button" data-call="'+id(open)+
    '"><img src="/garden-assets/balcony-'+art+'.webp" width="44" height="32" alt=""><span>'+esc(label)+'</span></button>').join('');
  return '<div class="balcony-shortcuts'+(secondary?' balcony-shortcuts-secondary':'')+
    '" role="group" aria-label="'+(secondary?'阳台其他入口':'阳台快捷入口')+'">'+illustrated+'</div>';
}
function calendarDate(season,stamp){
  const date=stamp.match(/^花历\s*(\d+)年\s*(\d+)月\s*(\d+)日\s*(\d{1,2}:\d{2})$/);
  if(!date)return '<div class="calendar-date"><b>'+esc(season)+'</b><small>'+esc(stamp)+'</small></div>';
  const [,year,month,day,clock]=date;
  return '<div class="calendar-date" aria-label="'+esc(season+' '+stamp)+'">'+
    '<span class="calendar-day" aria-hidden="true">'+esc(day)+'<span class="calendar-day-unit">日</span></span>'+
    '<span class="calendar-caption" aria-hidden="true"><span class="calendar-month">花历'+esc(year)+'年 '+esc(month)+'月</span>'+
    '<span class="calendar-time"><b>'+esc(season)+'</b><time>'+esc(clock)+'</time></span></span></div>';
}
let syncAt=null, syncError='', syncTimer, syncing=false, syncQueued=false;
function paintSync() {
  const label=root.querySelector('[data-sync-status]');
  if(label)label.textContent=(syncAt?'上次同步 '+syncAt.toLocaleTimeString('zh-CN'):'尚未同步')+
    (syncError?' · '+syncError:'');
}
function synced() {syncAt=new Date();syncError='';paintSync();}
const sceneRevisions=new WeakMap();
async function sceneSnapshot(previous,query={},signal){
  const update=await api('scene',{...query,known:sceneRevisions.get(previous)||''},undefined,signal);
  if(!update.changes)return update;
  const snapshot={...previous,...update.changes};
  for(const key of update.removed)delete snapshot[key];
  sceneRevisions.set(snapshot,update.revision);
  return snapshot;
}
async function refresh() {state.data=await sceneSnapshot(state.data);await render();synced();}

let activeControls = 0;
let lastInteraction = 0;
for (const event of ['pointerdown', 'keydown', 'input', 'scroll']) {
  window.addEventListener(event, () => {lastInteraction=performance.now();}, {capture:true, passive:true});
}
function canAutoRefresh(resume=false) {
  return !document.hidden && !activeControls &&
    !root.querySelector('dialog[open]') &&
    !document.activeElement?.matches('input,select,textarea,[contenteditable]') &&
    (resume||performance.now()-lastInteraction>15000);
}
function scheduleAutoRefresh(delay=180000+Math.random()*15000) {
  clearTimeout(syncTimer);
  if(!document.hidden)syncTimer=setTimeout(autoRefresh,delay);
}
async function autoRefresh(resume=false) {
  if(document.hidden)return;
  if(syncing){syncQueued ||= resume;return;}
  if(rendering||!canAutoRefresh(resume)){scheduleAutoRefresh(15000);return;}
  syncing=true;
  let retry=false;
  try {
    const previous=state.data, interaction=lastInteraction;
    const stillIdle=()=>canAutoRefresh(resume)&&interaction===lastInteraction;
    const snapshot=await sceneSnapshot(previous,{passive:'1'},AbortSignal.timeout?.(20000));
    if(!rendering && state.data===previous && stillIdle()){
      state.data=snapshot;
      let updated=false;
      try {updated=await render(stillIdle);}
      finally {if(!updated && state.data===snapshot)state.data=previous;}
      if(updated)synced();else retry=true;
    }else retry=true;
  }catch(error){
    syncError='自动同步失败';
    paintSync();
    console.warn('阳台自动同步失败',error);
  }finally{
    syncing=false;
    if(syncQueued){syncQueued=false;scheduleAutoRefresh(0);}
    else scheduleAutoRefresh(retry?15000:undefined);
  }
}
document.addEventListener('visibilitychange',()=>{
  if(document.hidden)clearTimeout(syncTimer);
  else autoRefresh(true);
});
window.addEventListener('pageshow',event=>{if(event.persisted)autoRefresh(true);});
window.addEventListener('online',()=>autoRefresh(true));
function showReceipt(receipt){
  const signed=value=>value>0?'+'+num(value):num(value);
  const fields=[
    ['评定',receipt.grade],['评分',receipt.score===undefined?undefined:num(receipt.score)+' 分'],
    ['报名费',receipt.fee===undefined?undefined:num(receipt.fee)+' 花币'],
    ['奖金',receipt.prize===undefined?undefined:num(receipt.prize)+' 花币'],
    ['订单额外奖励',receipt.bonus===undefined?undefined:num(receipt.bonus)+' 花币'],
    ['花币变化',receipt.coins_delta===undefined?undefined:signed(receipt.coins_delta)+' 花币'],
    ['当前余额',receipt.balance===undefined?undefined:num(receipt.balance)+' 花币'],
    ['鲜花库存',receipt.flowers_delta===undefined?undefined:receipt.flowers_delta===0?'参展鲜花仍在库存':signed(receipt.flowers_delta)+' 枝'],
    ['野生工蜂',receipt.wild_bees_delta===undefined?undefined:signed(receipt.wild_bees_delta)+' 只'],
    ['蜂王',receipt.queen_delta===undefined?undefined:signed(receipt.queen_delta)+' 只'],
    ['下次可捕蜂',receipt.next_capture_at?countdown(receipt.next_capture_at):undefined],
  ];
  show(receipt.title,fields.filter(([,value])=>value!==undefined)
    .map(([label,value])=>notice(label+' · '+value)).join(''));
}
async function perform(action,args,request=nonce(),onSuccess) {
  const result=await api('act',{}, {action,args,nonce:request});
  if (action==='world_visit') {state.tab='neighbors';state.visit=result;await render();}
  else {
    if(state.visit&&state.visit.player_id===args.target_id){
      const visit=state.visit, plant=visit.plants.find(row=>row.id===args.plant_id);
      if(action==='world_water_friend'&&plant){plant.water=result.water;visit.interaction.watered.push(plant.id);}
      if(action==='world_steal_flower'&&plant){plant.flower_count=Math.max(0,plant.flower_count-1);visit.interaction.already_picked=true;}
      if(action==='world_steal_fungus'){
        const box=visit.fungi.find(row=>row.box_id===args.box_id);
        if(box)box.harvestable=Math.max(0,box.harvestable-1);
        visit.interaction.already_picked_fungus=true;
      }
      if(action==='world_mist_fungus_friend'){
        visit.interaction.misted.push(args.box_id);
        const box=visit.fungi.find(row=>row.box_id===args.box_id);
        if(box)Object.assign(box,{moisture:result.moisture,can_mist:false,misted_today:true});
      }
      if(action==='world_feed_friend')visit.bee_sugar_feed_capacity=result.sugar_feed_capacity;
    }
    try{await refresh();}
    catch(error){if(!result.receipt)throw error;console.warn('操作后同步失败',error);}
    if(result.receipt)showReceipt(result.receipt);
    else{
      toast(result.final_bloom_note||'操作完成');
      if(onSuccess) onSuccess(result);
    }
  }
  return result;
}
function form(title, html, action, convert, options={}) {
  if(readonly && !['set_game_speed','equip_badges'].includes(action))return show(title,notice('AI 园丁请通过 MCP 执行这项操作。'));
  let request=nonce();
  show(title,'<form class="stack sheet-form">'+html+'<div class="feedback" role="alert"></div><div class="row sheet-submit"><button class="primary" type="submit">'+
    esc(options.submit||title)+'</button></div></form>', sheet=>{
    const form=sheet.querySelector('form');
    options.setup?.(form);
    form.addEventListener('submit',async event=>{
      event.preventDefault();
      const submit=form.querySelector('[type=submit]');
      if(submit.disabled)return;
      const feedback=form.querySelector('.feedback');
      try {
        const args=convert(Object.fromEntries(new FormData(form)),form);
        if(options.confirm && submit.dataset.confirmed!=='yes'){
          submit.dataset.confirmed='yes'; submit.textContent=options.confirm;
          feedback.textContent='请核对后再确认。';return;
        }
        submit.disabled=true;feedback.textContent='';
        await perform(typeof action==='function'?action(args):action,args,request,options.onSuccess);
      }catch(error){feedback.textContent=error.message;submit.disabled=false;}
    });
    form.addEventListener('input',()=>{request=nonce();const submit=form.querySelector('[type=submit]');delete submit.dataset.confirmed;submit.textContent=options.submit||title;});
  },options.theme);
}
function simple(title,action,args,options={}){
  form(title, options.note?notice(options.note):'',action,()=>args,options);
}
function countdown(target) {
  if(!target)return '—';
  const gamemillis=Date.parse(target)-Date.parse(state.data.time);
  if(!Number.isFinite(gamemillis)||gamemillis<0)return '已过时限';
  const hours=gamemillis/3600000;
  const estimate=state.data.speed>0 ? '约现实 '+num(Math.ceil(hours*60/state.data.speed))+' 分钟' : '已暂停';
  return '花历剩 '+num(hours)+' 小时 · '+estimate;
}
function rememberScroll(){
  if(shownPage)state.pageScroll[shownPage]=window.scrollY;
  for(const strip of root.querySelectorAll("[data-scroll-key]")){
    state.filterScroll[strip.dataset.scrollKey]=strip.scrollLeft;
  }
}
window.addEventListener("pagehide",()=>{rememberScroll();saveNavigation();});

function clearVisitLink(){
  const url=new URL(location.href);
  if(url.searchParams.has("visit")||url.searchParams.has("tab")){
    url.searchParams.delete("visit");url.searchParams.delete("tab");
    history.replaceState(null,"",url);
  }
}
let handbook;
async function openHandbook(control,topicId){
  control.disabled=true;
  try {
    handbook ||= await api('handbook');
    if(!control.isConnected)return;
    const topics=handbook.topics;
    const groups=new Map();
    for(const topic of topics){
      if(!groups.has(topic.section))groups.set(topic.section,[]);
      groups.get(topic.section).push(topic);
    }
    const notes=[...groups].map(([section,entries])=>'<details class="handbook-section"><summary>'+esc(section)+'</summary>'+
      entries.map(topic=>'<article data-topic="'+esc(topic.topic)+'"><h3>'+esc(topic.title)+'</h3>'+
        '<dl>'+[['先看',topic.flow],['平时怎么做',topic.requirements],['可能的损失',topic.tradeoffs],['还能怎么补救',topic.related]]
          .map(([label,value])=>'<dt>'+label+'</dt><dd>'+esc(value)+'</dd>').join('')+'</dl></article>').join('')+'</details>').join('');
    show('园丁手册',field('搜索手册','<input type="search" maxlength="100" placeholder="例如烂根、蜜蜂离开">')+
      '<div class="handbook-notes" role="region" aria-label="园丁手册分类" tabindex="0">'+notes+
      '<p data-no-results hidden>没有找到相关便签。</p></div>',sheet=>{
        const sections=sheet.querySelectorAll('.handbook-section');
        const records=new Map(topics.map(topic=>[topic.topic,topic]));
        sheet.querySelector('input').addEventListener('input',event=>{
          const query=event.target.value.trim().toLowerCase();
          let found=false;
          for(const section of sections){
            const cards=[...section.querySelectorAll('article')];
            for(const card of cards){
              const topic=records.get(card.dataset.topic);
              card.hidden=!!query && !(card.textContent+' '+topic.section+' '+topic.keywords).toLowerCase().includes(query);
            }
            section.hidden=cards.every(card=>card.hidden);
            section.open=!!query&&!section.hidden;
            found ||= !section.hidden;
          }
          sheet.querySelector('[data-no-results]').hidden=found;
        });
        const target=[...sheet.querySelectorAll('[data-topic]')].find(card=>card.dataset.topic===topicId);
        if(target){
          target.closest('details').open=true;
          const list=sheet.querySelector('.handbook-notes');
          list.scrollTop=target.getBoundingClientRect().top-list.getBoundingClientRect().top;
        }
      });
  } finally {control.disabled=false;}
}
const game={state,readonly,esc,num,button,link,notice,select,number,field,text,textarea,show,close,api,perform,form,simple,countdown,refresh,toast,openHandbook,nonce,
  go:async tab=>{state.tab=tab;state.visit=null;clearVisitLink();saveNavigation();await render();},
  update:()=>render(), place:(...args)=>place(game,...args), use:(...args)=>useProduct(game,...args)};
async function render(stillIdle){
  if(rendering)return;
  rendering=true;
  root.setAttribute("aria-busy","true");
  const previousCallbacks=callbacks;
  try {return (await renderPage(stillIdle))!==false;}
  catch(error){callbacks=previousCallbacks;throw error;}
  finally {rendering=false;root.removeAttribute("aria-busy");}
}
function artKey(img){
  return img.dataset.art!==undefined?'own:'+img.dataset.art:
    img.dataset.publicArt!==undefined?'public:'+img.dataset.publicArt+':'+img.dataset.frame:'';
}

function patchChildren(current,next){
  const wanted=Array.from(next.childNodes);
  for(let index=0;index<wanted.length;index++){
    const target=wanted[index];
    const existing=current.childNodes[index];
    if(!existing){current.append(target);continue;}
    if(existing.isEqualNode(target))continue;
    if(existing.nodeName!==target.nodeName){
      existing.replaceWith(target);
    }else if(existing.nodeType===Node.TEXT_NODE){
      existing.nodeValue=target.nodeValue;
    }else if(existing.nodeType===Node.ELEMENT_NODE){
      const sameImage=existing.tagName==='IMG'&&artKey(existing)&&artKey(existing)===artKey(target);
      for(const {name} of Array.from(existing.attributes)){
        if(!target.hasAttribute(name)&&!(sameImage&&name==='src')&&name!=='data-animate')existing.removeAttribute(name);
      }
      for(const {name,value} of target.attributes){
        if(existing.getAttribute(name)!==value)existing.setAttribute(name,value);
      }
      patchChildren(existing,target);
    }
  }
  while(current.childNodes.length>wanted.length)current.lastChild.remove();
}

async function renderPage(stillIdle){
  const d=state.data;if(!d)return;
  rememberScroll();
  const previousCallbacks=callbacks;
  callbacks=new Map();
  const nextPage=state.visit?"visit-"+state.visit.player_id:state.tab;
  const samePage=shownPage===nextPage;
  const pending=d.pending_friend_requests||0;
  const unread=(d.unread||0)+pending;
  const notification='<a class="top-notification" data-open-notices href="/notifications" aria-label="通知'+
    (unread?'，'+num(unread)+' 条未读或待处理':'')+'">通知'+
    (unread?'<span class="count-badge" aria-hidden="true">'+(unread>99?'99+':num(unread))+'</span>':'')+'</a>';
  const bellControl=button('黄金钟',async control=>{
    await bell();
    state.data.bell_chat_unread=false;
    state.data.bell_events_unread=false;
    control.querySelector('.push-dot')?.remove();
  });
  const nav=availableTabs.map(([key,icon,title])=>'<button data-tab="'+key+'" data-call="'+id(()=>game.go(key))+'" '+(state.tab===key?'aria-current="page"':'')+'><span class="tab-icon" aria-hidden="true" style="--tab-art:'+icon+'%"></span>'+title+
    (key==='neighbors'&&pending?' <small data-neighbor-pending>待处理 '+num(pending)+'</small>':'')+'</button>').join('');
  const stamp=d.flower_date ? d.flower_date : new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}).format(new Date(d.time));
  let body='';
  if(state.tab==='balcony') body = renderScene(game,null,balconyShortcuts())+balconyShortcuts(true)+galleryStrip(game);
  if(state.tab==='shop')body=shop(game);
  if(state.tab==='bag')body=bag(game);
  if(state.tab==='neighbors')body=await neighbors(game);
  if(state.tab==='collections')body=collections(game);
  if(stillIdle && !stillIdle()){
    callbacks=previousCallbacks;
    return false;
  }
  const previousPlot=root.querySelector('.scene .plot-scroll');
  const plotZoom=previousPlot?.querySelector('.plot').dataset.zoom;
  const plotScroll=previousPlot?.scrollLeft;
  const plotScrollTop=previousPlot?.scrollTop;
  let sheet=document.querySelector('#sheet');
  if(sheet?.open) sheet.close();
  const socialCounts = d.social_counts ? '<small class="social-counts">全服园丁 '+num(d.social_counts.gardeners)+' 位 · 好友 '+num(d.social_counts.friends)+' 位</small>' : '';
  const profileBadges=wornBadges(game,d.profile.badges);
  const rentNotice = d.facility.rent_reminder ? '花房欠租已达 '+d.facility.rent_reminder+' 花历日，剩 '+num(d.facility.remaining_flower_days)+' 花历日。' :
    d.facility.terminated_at ? '花房租约已结束，欠租 '+num(d.facility.rent_due)+' 花币。' : '';
  root.classList.toggle('balcony-page',state.tab==='balcony');
  root.dataset.page=state.tab;
  root.toggleAttribute('data-visiting',state.tab==='neighbors'&&Boolean(state.visit));
  const page=document.createElement('template');
  page.innerHTML='<main class="shell"><header class="top"><div><h1>'+esc(d.profile.name)+'</h1><small>园丁 '+esc(d.profile.id)+(readonly?' · AI':' · 人类')+'</small>'+socialCounts+(profileBadges?'<div class="profile-badges" aria-label="佩戴的徽章">'+profileBadges+'</div>':'')+'</div><div class="top-tools">'+
    '<span class="wallet"><img src="/garden-assets/balcony-coin.webp" width="30" height="30" alt="">'+
    '<span>花币 '+num(d.coins)+'</span></span>'+notification+'</div></header>'+
    '<div class="mode calendar-bar"><div class="row spread calendar-heading">'+calendarDate(d.season,stamp)+
    link(mode==='solo'?'去联机':'去单机',mode==='solo'?'/':'/solo')+
    '</div><div class="row calendar-actions">'+
    newFeatureButton('设置',()=>settings(),'settings')+
    button('园丁手册',openHandbook,{style:'compact-action'})+
    button(d.festival.active?'园丁节进行中':'园丁节',festivalDetails,{style:'compact-action'})+
    button('流水',()=>transactions())+
    (mode==='world'?((d.bell_chat_unread||d.bell_events_unread)?bellControl.replace('</button>','<span class="push-dot" aria-label="黄金钟有新动态"></span></button>'):bellControl):
      button('行情',()=>market(game)))+'</div></div>'+
    (d.security_notice?'<div class="row rent-notice" role="alert"><strong>'+esc(d.security_notice.title)+'</strong><small>'+
      esc(d.security_notice.message)+'</small>'+link('管理 MCP 链接','/link')+'</div>':'')+
    (rentNotice?'<div class="row rent-notice"><small>'+esc(rentNotice)+'</small>'+button('查看租约',()=>assets(game),{style:'compact-action'})+'</div>':'')+
    '<small class="quiet-meta" data-sync-status></small><div id="view" class="stack">'+body+'</div></main><nav class="tabs" aria-label="游戏导航">'+nav+'</nav><dialog id="sheet"></dialog>';
  const oldPlots=Array.from(root.querySelectorAll('.scene .plot'));
  const oldImages=Array.from(root.querySelectorAll('img[data-art],img[data-public-art]'));
  patchChildren(root,page.content);
  sceneEffects ||= new IntersectionObserver(entries=>{
    for(const entry of entries) entry.target.toggleAttribute('data-animate',entry.isIntersecting);
  });
  for(const plot of oldPlots)if(!plot.isConnected)sceneEffects.unobserve(plot);
  for(const image of oldImages)if(!image.isConnected)thumbnails?.unobserve(image);
  for(const plot of root.querySelectorAll('.scene .plot')){
    if(!observedPlots.has(plot)){
      observedPlots.add(plot);
      sceneEffects.observe(plot);
    }
  }
  paintSync();
  shownPage=nextPage;
  if(samePage && plotZoom){
    const viewport=root.querySelector('.scene .plot-scroll');
    const plot=viewport?.querySelector('.plot');
    if(plot){
      plot.dataset.zoom=plotZoom;
      plot.style.width=(100*Number(plotZoom))+'%';
      viewport.scrollLeft=plotScroll;
      viewport.scrollTop=plotScrollTop;
    }
  }
  for(const strip of root.querySelectorAll("[data-scroll-key]")){
    strip.scrollLeft=state.filterScroll[strip.dataset.scrollKey]||0;
  }
  window.scrollTo(0,state.pageScroll[shownPage]||0);
  saveNavigation();
  thumbnails ||= new IntersectionObserver(entries=>{
    for(const {target,isIntersecting} of entries){
      if(!isIntersecting)continue;
      thumbnails.unobserve(target);
      const key=artKey(target);
      if(!key||loadedThumbnails.get(target)===key)continue;
      loadedThumbnails.set(target,key);
      const args=target.dataset.publicArt
        ? ['public-art',{player:target.dataset.publicArt,frame:target.dataset.frame}]
        : ['art',{id:target.dataset.art}];
      api(...args).then(art=>{
        if(!target.isConnected||artKey(target)!==key)return;
        if(art.image_base64){
          target.src='data:image/webp;base64,'+art.image_base64;
        }else if(art.svg){
          const url=URL.createObjectURL(new Blob([art.svg],{type:'image/svg+xml'}));
          const release=()=>URL.revokeObjectURL(url);
          target.addEventListener('load',release,{once:true});
          target.addEventListener('error',release,{once:true});
          target.src=url;
        }
      }).catch(()=>{loadedThumbnails.delete(target);target.alt='画作预览加载失败';});
    }
  });
  root.querySelectorAll('img[data-art],img[data-public-art]').forEach(img=>{
    if(loadedThumbnails.get(img)!==artKey(img))thumbnails.observe(img);
  });
}
root.addEventListener('submit',event=>{
  if(!event.target.matches('[data-live-search]'))return;
  event.preventDefault();
  const value=event.target.querySelector('input').value;
  if(state.tab==='shop')state.shopQuery=value;
  if(state.tab==='neighbors')state.neighbors.q=value;
  render();
});
function festivalDetails(){
  const f=state.data.festival;
  const benefits=[
    ['鲜花束包装','五折'],['花展报名','七折'],['系统商店','九五折'],
    ['野外捕蜂','成功率 50%'],['蜜蜂许愿','指定花色 +4 个百分点'],['本期成熟菌菇','采收窗口 +12 花历小时'],
  ];
  show('园丁节','<div class="entry-banner"><b>'+(f.active?'园丁节进行中':'下一次园丁节')+'</b>'+
    '<small>每花历月 18 日 00:00 至 21 日 00:00 · 免费参加</small>'+
    '<span class="entry-chip">'+(f.active?'距结束':'距开始')+' '+num(f.remaining_hours)+' 花历小时</span></div>'+
    '<dl class="entry-grid">'+benefits.map(([label,value])=>'<div><dt>'+label+'</dt><dd>'+value+'</dd></div>').join('')+'</dl>'+
    notice('菌菇只在节内首次成熟时获得延长，可与保鲜罩叠加。'));
}
async function transactions(direction='all',before_id=null){
  const data=await api('act',{}, {action:'get_transactions',args:{limit:31,direction,before_id},nonce:nonce()});
  const rows=Array.isArray(data)?data:data.items||data.transactions||[];
  const warehouse=before_id===null ? await api('act',{}, {action:'get_warehouse',args:{},nonce:nonce()}).catch(()=>null) : null;
  const pending=(warehouse?.bouquets||[]).filter(row=>row.status==='listed'&&row.due).map(row=>{
    const hours=Math.max(0,(Date.parse(row.due)-Date.parse(warehouse.game_time))/3600000);
    const timing=hours>0?'预计 '+num(hours)+' 花历小时后成交':'已到预计成交时间';
    const realTime=row.estimated_real_sale_at
      ? '预计现实成交：'+new Intl.DateTimeFormat('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(row.estimated_real_sale_at))
      : '单机已暂停，恢复后会重新计算现实成交时间。';
    return '<article class="card"><span class="pill">寄售中</span>'+
      notice(row.name+' · '+timing)+notice(realTime)+'</article>';
  }).join('');
  show('交易流水','<div class="filters">'+
    [['all','全部'],['income','收入'],['expense','支出']]
      .map(([key,label])=>button(label,()=>transactions(key),{current:direction===key})).join('')+'</div>'+
    '<div class="entry-banner balance-banner"><small>'+(mode==='solo'?'单机阳台':'联机阳台')+' · 当前余额</small>'+
    '<b>'+num(warehouse?.balance??state.data.coins)+' 花币</b></div>'+
    (before_id===null?notice('园丁低保 · 每月5、10、15、20、25、30日，余额低于10花币有50%机会获得1花币。'):'')+
    (pending?'<h3>待成交花束</h3>'+pending:'')+
    (rows.length?'<ul class="ledger-entries">'+rows.slice(0,30).map(row=>'<li><div><b>'+esc(row.description)+'</b>'+
      '<small>花历 '+new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'numeric',day:'numeric',
        hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(new Date(row.created_at))+'</small></div>'+
      '<div class="ledger-total"><b class="'+(row.amount>=0?'income':'expense')+'">'+(row.amount>0?'+':'')+
      num(row.amount)+' 花币</b><small>余额 '+num(row.balance_after)+'</small></div></li>').join('')+'</ul>':

      notice('这页没有符合条件的资金变动。'))+
    (before_id!==null?button('回到最新',()=>transactions(direction)):'')+
    (rows.length>30?button('更早记录',()=>transactions(direction,rows[29].id)):''));
}
async function bell(before_id=null,history_before_id=null){
  const data=await api('act',{}, {action:'world_golden_bell',args:{before_id,history_before_id},nonce:nonce()});
  const minutes=value=>num(Math.ceil(value/60))+' 分钟';
  const messages=data.messages.map(row=>'<article class="entry-note"><b>'+esc(row.name)+'</b><small> #'+esc(row.player_id)+
    ' · '+esc(row.flower_date)+'</small><p>'+esc(row.body)+'</p></article>').join('');
  const status='<div class="entry-banner"><b>世界 '+num(data.speed)+' 倍</b><small>拨钟者 '+esc(data.gardener||'—')+
    ' · 拨钟 '+num(data.price)+' 花币</small></div><dl class="entry-grid">'+
    '<div><dt>生效剩余</dt><dd>'+minutes(data.active_seconds)+'</dd></div>'+
    '<div><dt>冷却剩余</dt><dd>'+minutes(data.cooldown_seconds)+'</dd></div></dl>';
  show('黄金钟',status+(readonly?'':button('拨钟',async()=>{const recent=before_id?(await api('act',{}, {action:'world_golden_bell',args:{},nonce:nonce()})).messages.map(row=>notice(row.name+'：'+row.body)).join(''):messages;return form('拨响黄金钟',status+
    notice('这会影响全服园丁。持续现实12小时，成功后全服冷却24小时。近期留言：')+recent+
    field('倍速',number('speed',5,1,10)),
    'world_ring_bell',v=>({speed:Number(v.speed),confirm:true}),{confirm:'确认拨钟并支付',onSuccess:()=>bell()});},
    {disabled:!!data.cooldown_seconds}))+
    '<h3>钟下留言</h3>'+notice('留言只供交流，每现实24小时最多5条。')+(messages||notice('还没有钟下留言。'))+
    (readonly?'':button('写留言',()=>form('钟下留言',field('留言',textarea('body',300)),'world_bell_message',v=>({body:v.body}),{onSuccess:()=>bell()})))+
    (data.next_before_id?button('更早留言',()=>bell(data.next_before_id,history_before_id)):'')+
    '<h3>拨钟纪事</h3>'+data.history.map(row=>notice(row.flower_date+' · '+row.name+' · '+row.speed+' 倍')).join('')+
    (data.next_history_before_id?button('更早纪事',()=>bell(before_id,data.next_history_before_id)):''));
}
const pushSeenKey='garden-push-seen/'+profile;
function seenFeature(key){
  try{return localStorage.getItem(pushSeenKey+'/'+key)==='1';}catch{return false;}
}
function markFeature(key){
  try{localStorage.setItem(pushSeenKey+'/'+key,'1');}catch{}
}
function newFeatureButton(label,open,key){
  const result=button(label,control=>{markFeature(key);control.querySelector('.push-dot')?.remove();return open();});
  return seenFeature(key)?result:result.replace('</button>','<span class="push-dot" aria-label="新功能"></span></button>');
}
function pushResult(result){
  if(result==='accepted')return '推送服务已接收，请检查手机系统通知。';
  if(result==='HTTP 404'||result==='HTTP 410')return '此设备的订阅已失效，请重新启用。';
  if(result==='HTTP 401'||result==='HTTP 403')return '推送服务拒绝了授权，请重新启用后再试。';
  if(result.startsWith('relay-')){
    const labels={'relay-config':'中转配置不完整','relay-auth':'Worker 验证失败','relay-rate-limit':'Worker 已限流',
      'relay-connection':'云服务器连不上 Worker','relay-provider-connection':'Worker 连不上推送服务',
      'relay-target':'推送地址未通过白名单','relay-unexpected-response':'Worker 返回了非预期响应'};
    return (labels[result.split(':')[0]]||'中转失败')+'（'+result+'）。';
  }
  if(/Timeout|Connection/.test(result))return '服务器连接推送服务超时或失败（'+result+'）。';
  return '发送失败（'+result+'）。';
}
async function pushSettings(){
  markFeature('push');
  const supported=isSecureContext&&'serviceWorker' in navigator&&'PushManager' in window&&'Notification' in window;
  if(!supported){
    show('浏览器推送',notice('当前浏览器不支持后台推送。iPhone 或 iPad 请先将阳台添加到主屏幕，再从主屏幕打开。'));
    return;
  }
  const config=await api('push');
  if(!config.public_key){show('浏览器推送',notice('推送服务尚未就绪，请稍后再试。'));return;}
  const worker=await navigator.serviceWorker.register('/garden-worker.js');
  const registration=worker.active?worker:await navigator.serviceWorker.ready;
  const subscription=await registration.pushManager.getSubscription();
  const encoded=config.public_key.replaceAll('-','+').replaceAll('_','/');
  const key=Uint8Array.from(atob(encoded.padEnd(Math.ceil(encoded.length/4)*4,'=')),c=>c.charCodeAt(0));
  const savedKey=subscription?.options?.applicationServerKey;
  const keyMismatch=savedKey && (savedKey.byteLength!==key.length ||
    new Uint8Array(savedKey).some((byte,index)=>byte!==key[index]));
  const delivery=subscription?await api('push',{}, {command:'status',endpoint:subscription.endpoint}):null;
  const preferences='garden-push-categories/'+profile;
  let selected=Object.keys(config.categories);
  try{selected=JSON.parse(localStorage.getItem(preferences))||selected;}catch{}
  if(delivery?.registered)selected=delivery.categories;
  show('浏览器推送',notice(Notification.permission==='denied'?'浏览器已拒绝通知权限，可在网站权限设置中开启。':
    delivery?.registered?'此设备已订阅当前账号。'+(selected.includes('message')?' 阳台留言推送已开启。':' 阳台留言推送已关闭。'):
    subscription?'浏览器已有订阅，当前账号尚未绑定此设备。':'当前浏览器尚未订阅。')+
    notice('系统通知权限 '+({granted:'已允许',denied:'已拒绝',default:'待授权'}[Notification.permission])+
      ' · 推送后台 '+(registration.active?'正常':'准备中')+
      ' · 发送 '+(config.transport==='worker'?'Cloudflare Worker 中转':'直连')+
      (delivery?.provider?' · 服务 '+delivery.provider:''))+
    (keyMismatch?notice('此浏览器的订阅使用旧密钥，重新启用可更新。'):'')+
    (delivery?.last_attempt?notice('最近投递 '+new Date(delivery.last_attempt).toLocaleString('zh-CN')+' · '+pushResult(delivery.result)):'')+
    notice('此账号已有 '+config.devices+' 个设备订阅。')+
    '<form class="stack"><fieldset><legend>要接收的通知</legend>'+Object.entries(config.categories).map(([key,label])=>
      '<label><input type="checkbox" name="category" value="'+esc(key)+'"'+(selected.includes(key)?' checked':'')+'> '+esc(label)+'</label>').join('')+
    '</fieldset><button type="submit" class="primary"'+(Notification.permission==='denied'?' disabled':'')+'>启用推送并保存分类</button>'+
    '<p class="feedback" role="status"></p></form>'+
    '<div class="row">'+button('发送测试推送',async control=>{
      const output=control.closest('dialog').querySelector('[data-push-test]');
      control.disabled=true;
      output.textContent='正在向此设备发送…';
      let expired=false;
      try {
        const result=await api('push',{}, {command:'test',endpoint:subscription.endpoint});
        expired=result.expired;
        output.textContent=pushResult(result.result);
        if(expired)await subscription.unsubscribe();
      }catch(error){output.textContent=error.message;}
      finally{control.disabled=expired;}
    },{disabled:!delivery?.registered||Notification.permission!=='granted'||!!keyMismatch})+
    button('关闭此设备推送',async()=>{
      if(subscription){await api('push',{}, {command:'disable',endpoint:subscription.endpoint});await subscription.unsubscribe();}
      await pushSettings();
    },{disabled:!subscription})+button('关闭全部设备推送',async()=>{
      await api('push',{}, {command:'disable_all'});if(subscription)await subscription.unsubscribe();await pushSettings();
    },{disabled:!config.devices})+'</div><p data-push-test role="status"></p>',sheet=>{
      const form=sheet.querySelector('form');
      form.addEventListener('submit',async event=>{
        event.preventDefault();
        const submit=form.querySelector('button'),feedback=form.querySelector('.feedback');
        if(submit.disabled)return;
        submit.disabled=true;
        try{
          const permission=await Notification.requestPermission();
          if(permission!=='granted'){feedback.textContent=permission==='denied'?'浏览器已拒绝通知。':'尚未授权通知。';return;}
          const existing=await registration.pushManager.getSubscription();
          if(existing&&keyMismatch)await existing.unsubscribe();
          const target=await registration.pushManager.getSubscription()||
            await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});
          const categories=new FormData(form).getAll('category');
          await api('push',{}, {command:'enable',subscription:target.toJSON(),categories});
          try{localStorage.setItem(preferences,JSON.stringify(categories));}catch{}
          await pushSettings();toast('浏览器推送已保存');
        }catch(error){feedback.textContent=error.message||'无法启用推送。';console.warn('订阅推送失败',error);}
        finally{submit.disabled=false;}
      });
    });
}

function settings(){
  const rename=()=>{
    const available=state.data.profile.next_rename_at;
    if(available&&Date.parse(available)>Date.now()){
      const time=new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',dateStyle:'medium',timeStyle:'medium'}).format(new Date(available));
      return show('修改昵称',notice('每 7 个现实日可改名一次。下次可改名时间 · 北京时间 '+time));
    }
    form('修改昵称',field('新昵称',text('name',state.data.profile.name,24))+
      notice('昵称限 1–24 字，全服唯一。成功改名后须等 7 个现实日。两个阳台共用昵称，可用新昵称或四位编号登录。'),
      'rename_gardener',values=>({name:values.name}));
  };
  const themes=[['classic','简约'],['modern','花间']].map(([view,label])=>
    button(label,async control=>{
      const controls=Array.from(control.parentElement.querySelectorAll('button'));
      controls.forEach(item=>{item.disabled=true;});
      try{
        const result=await api('theme',{}, {view});
        root.dataset.theme=result.view;
        settings();
      }catch(error){toast(error.message);}
      finally{controls.forEach(item=>{item.disabled=false;});}
    },{current:root.dataset.theme===view})).join('');
  let body='<section class="settings-group"><h3>阳台主题</h3><div class="row">'+themes+'</div></section>'+
    '<section class="settings-group"><h3>账号与界面</h3><div class="row">'+link('切换账号','/accounts')+link('账号安全','/account-security')+
    (state.data.profile.admin?link('管理后台','/admin'):'')+
    (readonly?link('管理 MCP 链接','/link')+link('徽章','/badges'):
      link('高级操作','/play?mode='+mode)+button('修改昵称',rename))+'</div>'+
    (readonly?notice('AI 园丁可通过自己的 MCP 调用 rename_gardener 修改昵称。'):'')+'</section>';
  if(mode==='solo'){
    const env=state.data.environment;
    const environment=()=>form('阳台环境',field('朝向',select('orientation',[['south','南'],['north','北'],['east','东'],['west','西']],env.orientation))+
      [['遮阴比例','shade_factor',0,.9,.05],['通风比例','ventilation',0,1,.05],['雨水暴露','rain_exposure',0,1,.05],
       ['地面面积（m²）','floor_area_m2',.5,100,.1],['阳台高度（m）','height_m',.5,10,.1],['承重（kg）','load_limit_kg',1,2000,1]]
        .map(([label,key,min,max,step])=>field(label,number(key,env[key],min,max,step))).join(''), 'configure_balcony',
      values=>Object.fromEntries(Object.entries(values).map(([key,value])=>[key,key==='orientation'?value:Number(value)])));
    body+='<section class="settings-group"><h3>单机阳台</h3><div class="row">'+'<span>时间：'+(state.data.speed?state.data.speed+' 倍':'暂停')+'</span>'+[0,1,5,10].map(speed=>button(speed?speed+' 倍':'暂停',()=>simple('调整时间','set_game_speed',{speed}),{current:speed===state.data.speed})).join('')+
      (readonly?'':button('阳台环境',environment))+'</div></section>';
  }
  show('设置',body+'<section class="settings-group"><h3>通知与隐私</h3><div class="row">'+newFeatureButton('浏览器推送',()=>pushSettings(),'push')+
    (mode==='world'&&!readonly?button('留言板权限',()=>messageSettings(game)):'')+'</div></section>');
}
function setNoticeCount(pending){
  state.data.pending_friend_requests=pending;
  state.data.unread=0;
  const noticeLink=root.querySelector('[data-open-notices]');
  let badge=noticeLink?.querySelector('.count-badge');
  if(noticeLink&&pending&&!badge){
    badge=document.createElement('span');badge.className='count-badge';badge.setAttribute('aria-hidden','true');
    noticeLink.append(badge);
  }
  noticeLink?.setAttribute('aria-label',pending?'通知，'+num(pending)+' 条待处理':'通知');
  if(badge){badge.textContent=pending>99?'99+':num(pending);badge.hidden=!pending;}
  const tab=root.querySelector('[data-tab="neighbors"]');
  if(tab){
    let mark=tab.querySelector('[data-neighbor-pending]');
    if(pending&&!mark){mark=document.createElement('small');mark.dataset.neighborPending='';tab.append(' ',mark);}
    if(mark){mark.textContent='待处理 '+num(pending);mark.hidden=!pending;}
  }
}
root.addEventListener('click',async event=>{
  const noticeLink=event.target.closest('[data-open-notices]');
  if(noticeLink&&!event.ctrlKey&&!event.metaKey&&!event.shiftKey&&!event.altKey){
    event.preventDefault();
    if(rendering||activeControls)return;
    activeControls++;
    try{await openNotices(game,setNoticeCount);}catch(error){toast(error.message);}
    finally{activeControls--;}
    return;
  }
  const closeButton=event.target.closest('[data-close]');
  if(closeButton){close();return;}
  const control=event.target.closest('[data-call]');
  if(rendering||!control||control.disabled)return;
  activeControls++;
  try{await callbacks.get(control.dataset.call)?.(control);}
  catch(error){toast(error.message);}
  finally{activeControls--;}
});
scheduleAutoRefresh();
refresh().then(async()=>{
  if(root.dataset.openPush)return pushSettings();
  if(!root.dataset.visit)return;
  try {await perform("world_visit",{target_id:root.dataset.visit});}
  catch(error){toast(error.message);}
}).catch(error=>{root.textContent=error.message;console.warn('首次同步失败',error);scheduleAutoRefresh(15000);});
