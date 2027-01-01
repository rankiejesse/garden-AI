import {floralArt} from './florist-art.js';
import {deviceArt, devicePicture, plantArt, culturePicture, cropCopies, soilArt, potAnchor} from './scene-art.js';
import {productSprites} from './shop-art.js';

const groups = [
  ['seeds','种子与种苗',['seed','cutting','bulb']],['pots','花盆',['pot']],['soil','土壤与改良',['soil','amendment']],
  ['feed','肥料',['nutrient','solid_fertilizer']],['health','药剂',['treatment','prevention']],
  ['fungi','菌菇用品',['fungus_box','fungus_bag','fungus_device']],
  ['bees','养蜂用品',['beehive','bee_sugar','bee_queen']],['nursery','育苗用品',['seedling_tray','seedling_dome','seedling_label','nursery_soil']],
  ['tools','工具与设备',['tool','water_tank','drip_kit','plant_support','pot_cover','trap']],
  ['decor','装饰与其他',['album','frame','decoration']]
];
const plantStages={seed:'种子期',germination:'萌发期',germinating:'萌发期',seedling:'幼苗期',vegetative:'生长期',
  bud:'花苞期',budding:'花苞期',flowering:'开花期',post_flowering:'花后恢复期',dormancy:'休眠期',senescence:'衰老期',dead:'已枯萎'};
export const plantStage=plant=>plant.alive===false||plant.alive===0?'已枯萎':
  Object.hasOwn(plantStages,plant.stage)?plantStages[plant.stage]:'未知阶段';
function productArt(item){
  const sprite=productSprites.get(item.id??item.item_id);
  if(!sprite)return '';
  return '<span class="product-art" aria-hidden="true" style="--shop-atlas:url(/garden-assets/shop-items-'+sprite.sheet+
    '.webp);--art-x:'+sprite.x+'%;--art-y:'+sprite.y+'%"></span>';
}
const owned=(g,kinds)=>g.state.data.products.filter(p=>p.owned>0&&kinds.includes(p.kind));
const choices=products=>products.map(item=>[item.id,item.name+' · '+item.owned+' '+item.unit]);
const seedsFor=products=>products.map(item=>[item.seed,item.name+' · 余 '+item.owned+item.unit+
  ' · 根系 '+item.root_space_l+' L'+(item.soil_range?' · pH '+item.soil_range.ph.join('–'):'')]);
const pots=g=>g.state.data.pots.map(pot=>[pot.id,'花盆 '+pot.id+' · '+g.num(pot.soil_l)+' / '+g.num(pot.capacity_l)+' L']);
const metrics=(g, list)=>list.map(([label,value])=>'<div class="meter"><span>'+g.esc(label)+'</span><progress max="100" value="'+g.esc(value)+'"></progress><small>'+g.num(value)+'%</small></div>').join('');
const card=(g,title,body,art='')=>'<article class="card"><h3'+(art?' class="product-title"':'')+'>'+art+g.esc(title)+'</h3>'+body+'</article>';
const noticesWithHandbook=(g,warnings=[])=>warnings.map(warning=>g.notice(warning.message+
  (warning.status==='confirmed'?' · 严重度 '+g.num(warning.severity)+' / 100 · 建议用 '+warning.treatment_name:'')+
  (warning.advice?'。'+warning.advice:''))+(warning.topic?g.button('查看手册',control=>g.openHandbook(control,warning.topic),
    {style:'compact-action'}):'')).join('');

async function saleQuote(g,action,args){
  return g.api('act',{}, {action,args,nonce:g.nonce()});
}
function sellByQuantity(g,title,quoteAction,saleAction,args,max){
  g.form(title,g.field('数量',g.number('quantity',max,1,max))+'<p class="subtle" data-estimate>正在计算预计收益…</p>',
    saleAction,v=>({...args,quantity:Number(v.quantity)}),{confirm:'确认出售',setup:form=>{
      let sequence=0;
      const estimate=form.querySelector('[data-estimate]');
      const submit=form.querySelector('[type=submit]');
      const update=async()=>{
        const seq=++sequence;submit.disabled=true;
        try{
          const result=await saleQuote(g,quoteAction,{...args,quantity:Number(form.elements.quantity.value)});
          if(seq===sequence){estimate.textContent='预计收入 '+g.num(result.estimated_revenue)+' 花币';submit.disabled=false;}
        }catch(error){if(seq===sequence)estimate.textContent=error.message;}
      };
      form.elements.quantity.addEventListener('input',update);update();
    }});
}
function growthPicture(g, item, label, panel=false){
  const hour=Number((g.state.data.flower_date||'').match(/ (\d{2}):\d{2}$/)?.[1]);
  const handmade=item.species_id?plantArt(item):'';
  const pot=item.species_id?g.state.data.pots.find(p=>p.id===item.pot_id):null;
  const potItem=pot?.item_id||'pot_medium';
  const substrate=pot?(g.state.data.layout?.objects||[]).find(p=>p.type==='pot'&&p.id===pot.id)?.substrate:null;
  const assembly=item.species_id?'<span class="pot-assembly" style="'+potAnchor(potItem)+'">'+
    deviceArt(potItem)+soilArt(substrate)+'<span class="rim-canopy">'+handmade+'</span></span>':
    (item.box_id?culturePicture(item,Number.isFinite(hour)&&(hour<6||hour>=18)):'');
  if(assembly)return '<span class="growth-picture illustrated'+(panel?' large':'')+'" role="img" aria-label="'+
    g.esc(label)+'">'+assembly+'</span>';
  const picture=item.portrait||item.icon;
  return picture?'<img draggable="false" class="growth-picture'+(panel?' large':'')+'" src="data:image/svg+xml;base64,'+
    g.esc(picture)+'" alt="'+g.esc(label)+'">':'';
}
function productCard(g,p,shopMode){
  const amount=shopMode?g.num(p.price)+' 花币 / '+p.unit:'持有 '+g.num(p.owned)+' '+p.unit;
  return card(g,p.name,'<span class="amount">'+g.esc(amount)+'</span>'+
    (shopMode?'<small>已持有 '+g.num(p.owned)+(p.limit===null?'':' · 还可购买 '+p.remaining)+'</small>':'')+
    '<p class="subtle">'+g.esc(p.purpose)+'</p>'+
    (!shopMode&&p.id==='pollination_brush'?brushDetails(g):'')+
    (shopMode?seasonLabel(g,p)+lifecycleDetails(g,p.lifecycle):'')+
    g.button(g.readonly?'查看详情':shopMode?'查看并购买':'查看或使用',
      ()=>g.readonly?g.show(p.name,g.notice(p.purpose)+productDetails(g,p)+g.notice(p.rules)):
        shopMode?buy(g,p):useProduct(g,p),{style:'compact-action'}),productArt(p));
}
function lifecycleDetails(g,life){
  if(!life)return '';
  return '<p><small class="quiet-meta">'+g.esc([life.label,
    '寿命 '+(life.lifespan_game_days===null?'无固定上限':g.num(life.lifespan_game_days)+' 花历日'),
    '首次开花约 '+g.num(life.growth_game_days)+' 日','基础花期 '+g.num(life.flowering_game_days)+' 日',
    life.rebloom_gap_game_days===null?'不复花':'复花间隔 '+g.num(life.rebloom_gap_game_days)+' 日',
    life.dormancy,life.held_flowers_pause_cycle?'留花会暂停花期循环':''].filter(Boolean).join(' · '))+'</small></p>';
}
function productDetails(g,p){
  const range=values=>values.join('–');
  const soil=p.soil_range, culture=p.culture_needs;
  return seasonLabel(g,p)+'<small class="quiet-meta">'+g.esc([
    p.weight_kg?'重量 '+p.weight_kg+' kg':'',
    soil?'根系需 '+p.root_space_l+' L · 适宜土壤 pH '+range(soil.ph)+' · 排水 '+range(soil.drainage):'',
    culture?'适温 '+range(culture.temperature)+' °C · 湿度 '+range(culture.humidity)+'% · 光照 '+range(culture.light)+' · 通风 '+range(culture.air):''
  ].filter(Boolean).join(' · '))+'</small>';
}

function seasonLabel(g, product){
  const seasonal=g.state.data.seasonal_seed;
  if(seasonal?.seed_item!==product.id)return '';
  return '<small class="pill">'+g.esc('当季限定 · '+seasonal.name)+'</small>'+
    g.notice('可普通播种，也可种出「'+seasonal.name+'」。限定播种消耗 1 份普通种子，不额外收花币。');
}

function growthDetails(g, preview){
  if(!preview)return '';
  const duration=(hours, game=true)=>{
    const totalMinutes=Math.round(hours*60);
    const days=Math.floor(totalMinutes/1440);
    const remainder=Math.floor(totalMinutes/60)%24;
    const minutes=totalMinutes%60;
    return [days?g.num(days)+(game?' 花历日':' 天'):'',
      remainder?g.num(remainder)+(game?' 花历小时':' 小时'):'',
      minutes?g.num(minutes)+' 分钟':''].filter(Boolean).join(' ')||'不到 1 分钟';
  };
  const speed=g.state.data.speed;
  const real=speed>0?' · 保持 '+g.num(speed)+' 倍时约现实 '+duration(preview.total_game_hours/speed,false):' · 当前时间已暂停';
  const stages=preview.stages.map(stage=>stage.label+' '+duration(stage.game_hours)).join(' · ');
  const window=preview.harvest_window_game_hours?' · 成熟后最佳采收窗口 '+duration(preview.harvest_window_game_hours):'';
  return '<div><p><b>'+g.esc('理想条件下，'+preview.milestone+'约需 '+duration(preview.total_game_hours))+'</b></p>'+
    '<small class="quiet-meta">'+g.esc(stages+window+real)+'<br>'+g.esc(preview.assumptions)+'</small></div>';
}
export function shop(g){
  const {data,shopGroup,shopQuery,shopLifecycle}=g.state;
  const known=new Set(groups.flatMap(row=>row[2]));
  const groupsWithOther=[...groups,['other','其他设施',[]]];
  const current=groupsWithOther.find(row=>row[0]===shopGroup);
  const query=shopQuery.trim().toLowerCase();
  const matches=p=>!query||(p.name+' '+p.purpose).toLowerCase().includes(query);
  const visible=data.products.filter(p=>shopGroup!=='permanent'&&(!current||
    (current[0]==='other'?!known.has(p.group_kind):current[2].includes(p.group_kind)))&&matches(p)&&
    (shopGroup!=='seeds'||shopLifecycle==='all'||p.lifecycle?.type===shopLifecycle));
  const permanent=(!shopGroup||shopGroup==='permanent')?data.permanent_shop.filter(matches):[];
  const leaseMatches=!query||'花房租赁'.includes(query)||
    Object.values(data.facility_plans||{}).some(plan=>plan.name.toLowerCase().includes(query));
  const lease=(!shopGroup||shopGroup==='other')&&leaseMatches?'<section>'+leaseCard(g)+'</section>':'';
  return '<div class="row spread"><h2 class="section-title">园艺商店</h2><form class="row" data-live-search><input aria-label="搜索商品" placeholder="搜索种子、花盆…" value="'+g.esc(shopQuery)+'"><button>搜索</button></form></div>'+
    (data.festival.active?g.notice('园丁节 · 系统商店九五折，所示为当前折后价。'):'')+
    (data.mode==='world'&&!g.readonly?g.button('玩家种子市场',()=>seedMarket(g)):'')+
    '<div class="filters" data-scroll-key="shop-filters">'+[['','全部'],...groupsWithOther,['permanent','永久设施']].map(([key,title])=>g.button(title,()=>{g.state.shopGroup=key;g.update();},{current:shopGroup===key})).join('')+'</div>'+
    (shopGroup==='seeds'?'<div class="filters" aria-label="生命周期筛选">'+[['all','全部'],['annual','一年生'],['perennial','多年生']]
      .map(([key,title])=>g.button(title,()=>{g.state.shopLifecycle=key;g.update();},{current:shopLifecycle===key})).join('')+'</div>':'')+
    (permanent.length?'<section><h3>永久设施</h3><div class="cards">'+permanent.map(item=>permanentCard(g,item)).join('')+'</div></section>':'')+
    lease+
    (visible.length?'<div class="cards">'+visible.map(p=>productCard(g,p,true)).join('')+'</div>':'')+
    (visible.length||permanent.length||lease?'':g.notice('没有找到商品。'));
}
function permanentCard(g,item){
  const label={owned:"已拥有",available:"可购买",locked:"待解锁"}[item.state];
  const detail=item.state==="available"&&g.state.data.coins<item.price?g.notice("花币不足。"):"";
  return card(g,item.name,'<span class="amount">'+g.num(item.price)+' 花币</span><span class="pill">'+label+'</span>'+
    g.notice(item.purpose)+g.notice(item.limits)+detail+
    (g.readonly?'':g.button(item.state==="owned"?'已拥有':item.state==="locked"?'先购买第一层':'购买',()=>{
      g.simple('购买 '+item.name,item.action,item.args,{confirm:'确认购买',
        note:item.purpose+' 一次支付 '+g.num(item.price)+' 花币，购买后余额 '+g.num(g.state.data.coins-item.price)+' 花币。'});
    },{disabled:item.state!=="available"||g.state.data.coins<item.price,style:"primary"})),productArt(item));
}

function buy(g,p){
  const max=p.remaining??1000;
  const unit=['soil','amendment'].includes(p.kind)?.5:1;
  if(!max){g.show(p.name,g.notice('这座阳台已达到购买上限。'));return;}
  g.form('购买 '+p.name,'<div class="purchase-details">'+productArt(p)+g.notice(p.purpose)+productDetails(g,p)+growthDetails(g,p.growth_preview)+'<details><summary>使用条件</summary>'+g.notice(p.rules)+'</details></div>'+
    g.field('数量（'+p.unit+'）',g.number('quantity',1,unit,max,unit))+'<p aria-live="polite" data-total></p>','buy_item',
    values=>({item_id:p.id,quantity:Number(values.quantity)}),{theme:'shop',submit:'核对购买',confirm:'确认购买',setup:form=>{
      const update=()=>{const factor=g.state.data.festival.active?g.state.data.festival.shop_factor:1;
        const total=Math.round(Number(form.elements.quantity.value)*p.base_price*factor*100)/100;form.querySelector('[data-total]').textContent=
        '总价 '+g.num(total)+' 花币 · '+(total>g.state.data.coins?'花币不足':'购买后 '+g.num(g.state.data.coins-total)+' 花币');};
      form.addEventListener('input',update);update();
    },onSuccess:()=>g.show('已放进背包','<div class="row">'+g.button('继续购物',g.close)+
      g.button('立即使用',()=>useProduct(g,g.state.data.products.find(item=>item.id===p.id)))+g.button('返回阳台',()=>g.go('balcony'))+'</div>')});
}
export function useProduct(g,p){
  if(!p)return;
  const d=g.state.data;
  if(p.kind==='pot')return g.place('create_pot',p);
  if(p.kind==='fungus_box')return g.place('create_fungus_box',p);
  if(p.kind==='beehive')return g.place('install_beehive',p);
  if(p.id==='pollination_brush')return breedingPanel(g);
  if(['seed_trait_analyzer','seed_trait_reagent'].includes(p.id))return seedWallet(g);
  if(['seed','cutting','bulb'].includes(p.kind)){
    const species=p.seed||p.id.replace(/^(seed|cutting|bulb)_/,'');
    const targets=d.pots.filter(pot=>!pot.overflow&&pot.root_space_remaining_l+1e-6>=p.root_space_l).map(pot=>[pot.id,'花盆 '+pot.id+' · '+g.num(pot.soil_l)+' L 土']);
    if(!targets.length)return g.show(p.name,productDetails(g,p)+g.notice('目前没有具备足够根系空间的合法花盆。'));
    const seasonal=d.seasonal_seed?.seed_item===p.id?d.seasonal_seed:null;
    const choices=seasonal?g.field('播种方式',g.select('sow_kind',[
      ['ordinary','普通播种'],['seasonal','限定播种 · '+seasonal.name]
    ],'ordinary')):'';
    return g.form('播种 '+p.name,productDetails(g,p)+g.notice('库存 '+p.owned+' '+p.unit)+
      g.field('选择花盆',g.select('pot',targets))+choices,
      args=>args.expected_seed_item?'plant_seasonal':'plant_seed',
      v=>({pot_id:Number(v.pot),...(seasonal&&v.sow_kind==='seasonal'?
        {expected_seed_item:seasonal.seed_item}:{species_id:species})}));
  }
  if(p.kind==='soil')return fill(g,null,p.id);
  if(p.kind==='fungus_bag'){
    const targets=d.fungi.filter(b=>!b.overflow&&['empty','spent','contaminated'].includes(b.stage)).map(b=>[b.box_id,'培养箱 '+b.box_id]);
    if(!targets.length)return g.show(p.name,g.notice('需要一个空培养箱。'));
    return g.form('装入菌包',productDetails(g,p)+g.notice('库存 '+p.owned+' 包')+g.field('选择培养箱',g.select('box',targets)),'load_fungus_bag',v=>({box_id:Number(v.box),species_id:p.id.replace('fungus_bag_','')}));
  }
  if(p.kind==='fungus_device')return installFungus(g,null,p.id);
  if(p.kind==='water_tank')return g.simple('安装水箱','install_water_tank',{item_id:p.id});
  if(p.kind==='drip_kit')return installDrip(g);
  if(p.id==='seedling_tray')return g.simple('摆放育苗盘','create_seedling_tray',{});
  if(p.kind==='bee_sugar')return feedBees(g);
  if(p.kind==='nutrient'||p.kind==='treatment'){
    const targets=d.plants.filter(pl=>pl.alive&&(p.kind!=='treatment'||pl.problems.some(issue=>p.treats?.includes(issue.id))));
    if(!targets.length)return g.show(p.name,g.notice('当前没有适用的植株。'));
    return g.form(p.name,g.field('选择植株',g.select('plant',targets.map(pl=>[pl.id,pl.name+' · 花盆 '+pl.pot_id])))+
      (p.kind==='nutrient'?g.field('用量（毫升）',g.number('amount',10,1,100)):''),p.kind==='nutrient'?'apply_nutrient':'treat_plant',
      v=>p.kind==='nutrient'?{plant_id:Number(v.plant),amount_ml:Number(v.amount),nutrient_item_id:p.id}:{plant_id:Number(v.plant),item_id:p.id});
  }
  g.show(p.name,g.notice(p.purpose)+g.notice(p.rules)+g.link('高级用品操作','/play?mode='+d.mode+'&q='+encodeURIComponent(p.name)));
}
export function bag(g){
  const d=g.state.data;
  const tabs=[['goods','普通库存'],['hybrids','杂交种子'],['flowers','鲜花仓库'],['fungi','菌菇收成']];
  let body='';
  if(g.state.bagGroup==='goods')body=(d.stored_pots||[]).map(p=>card(g,p.label||p.name,
    g.notice('已收起 · 原土 '+g.num(p.soil_l)+' L')+g.button('重新摆放',()=>g.place('place_stored_pot',p)))).join('')+
    (d.stored_fungus_boxes||[]).map(b=>card(g,b.name||'空培养箱',
      g.notice('已收起 · '+b.stage_label+' · '+g.num(b.weight_kg)+' kg')+g.button('重新摆放',()=>g.place('place_stored_fungus_box',b)))).join('')+
    d.products.filter(p=>p.owned>0).map(p=>productCard(g,p,false)).join('');
  if(g.state.bagGroup==='hybrids')body=d.breeding.seeds.map(seed=>seedCard(g,seed)).join('');
  if(g.state.bagGroup==='flowers')body=d.flowers.map(f=>card(g,f.name,floralArt('flower',f)+g.notice('品质 '+g.num(f.score)+' · '+g.countdown(f.expires))+g.button('查看用途',()=>flowerActions(g,f)))).join('')+
    d.bouquets.map(b=>card(g,b.recipe_name,floralArt('bouquet',b)+
      g.notice('品质 '+g.num(b.score)+' · '+(b.status==='listed'?'寄售中':'待售'))+
      '<div class="row">'+g.button('查看花束',()=>bouquetDetail(g,b),{style:'compact-action'})+
      (!g.readonly&&b.status!=='listed'?g.button('寄售花束',()=>consignBouquet(g,b),{style:'compact-action'}):'')+
      '</div>')).join('');
  if(g.state.bagGroup==='fungi')body=d.fungus_harvests.map(h=>card(g,h.species_name,g.notice(h.quantity+' 朵 · 品质 '+g.num(h.quality)+' · '+g.countdown(h.expires))+
    '<div class="row">'+g.button('出售',()=>sellByQuantity(g,'出售菌菇','quote_fungi','sell_fungi',{harvest_id:h.id},h.quantity),{disabled:Date.parse(h.expires)<=Date.parse(d.time)})+
    g.button('制成标本',()=>g.form('制成标本',g.field('寄语',g.textarea('dedication')),'preserve_fungus',v=>({harvest_id:h.id,dedication:v.dedication}),{confirm:'确认制作'}))+'</div>')).join('');
  return '<h2 class="section-title">背包</h2><div class="filters" data-scroll-key="bag-filters">'+tabs.map(([k,t])=>g.button(t,()=>{g.state.bagGroup=k;g.update();},{current:g.state.bagGroup===k})).join('')+'</div>'+
    (g.state.bagGroup==='flowers'?g.notice('占用 '+d.warehouse.used+' / '+d.warehouse.capacity+' 格 · 散花和花束各占一格'):'')+
    (body?'<div class="cards">'+body+'</div>':g.notice('这个收纳区还是空的。'));
}
async function consignBouquet(g,b){
  const q=await saleQuote(g,'quote_bouquet_sale',{bouquet_id:b.id});
  g.form('寄售 '+b.recipe_name,floralArt('bouquet',b,true)+
    g.notice('预计 '+g.num(q.estimated_revenue)+' 花币。1–3 个花历日后按成交时行情结算。'),
    'sell_bouquet',()=>({bouquet_id:b.id}),{confirm:'确认寄售',theme:'shop'});
}
function bouquetDetail(g,b){
  const stems=b.materials||[];
  g.show(b.recipe_name,floralArt('bouquet',b,true)+'<small class="floral-caption">款式插画</small>'+g.notice('品质 '+g.num(b.score)+' · '+(b.status==='listed'?'寄售中':'待售'))+
    (stems.length?'<ul class="floral-materials">'+stems.map(stem=>'<li><span>'+g.esc(stem.species)+'</span><b>'+
      g.num(stem.quantity)+' 枝</b></li>').join('')+'</ul>':'')+
    (g.readonly||b.status==='listed'?'':g.button('寄售花束',()=>consignBouquet(g,b),{style:'primary'})),undefined,'collections');
}
function flowerActions(g,f){
  g.show(f.name,floralArt('flower',f,true)+g.notice('品质 '+g.num(f.score)+' · '+g.countdown(f.expires))+
    (f.breeding_multiplier>1?g.notice('杂交鲜花 · 售价溢价 '+Math.round((f.breeding_multiplier-1)*100)+'%'):'')+'<div class="row">'+
    g.button('直接出售',async()=>{
      const quote=await saleQuote(g,'quote_fresh_flower',{flower_id:f.id});
      g.simple('出售 '+f.name,'sell_fresh_flower',{flower_id:f.id},
        {confirm:'确认出售',note:'按行情七折，计入鲜度与杂交溢价。免包装，即时到账。预计收入 '+g.num(quote.estimated_revenue)+' 花币。'});
    },{disabled:f.score<=0})+
    g.button('加入花束',()=>bouquet(g,f.id))+g.button('保存为干花',()=>g.form('保存干花',floralArt('dried',f,true)+g.field('寄语',g.textarea('dedication')),'preserve_flower',v=>({flower_id:f.id,dedication:v.dedication}),{confirm:'确认保存'}))+
    (g.state.data.mode==='world'?g.button('赠送好友',async()=>{
      const result=await g.api('act',{}, {action:'world_friends',args:{},nonce:g.nonce()});
      const friends=result.friends.filter(friend=>friend.status==='friends');
      if(!friends.length){g.show('赠花',g.notice('先添加好友。'));return;}
      g.form('赠送鲜花',g.field('收花人',g.select('target',friends.map(fr=>[fr.player_id,fr.name])))+
        g.field('赠语（选填）',g.textarea('note',300)),'world_gift_flower',
        v=>({target_id:v.target,flower_id:f.id,note:v.note}),{confirm:'确认赠送'});
    }):'')+'</div>'+g.notice('散花可用于花束、订单或花展。'));
}
function fill(g,pot,soilId){
  const types=owned(g,['soil']);
  if(!types.length)return g.show('填土',g.notice('背包没有土壤。')+g.button('去商店',()=>g.go('shop')));
  const target=pot?'':g.field('花盆',g.select('pot',pots(g)));
  g.form('填土',target+g.field('土壤',g.select('soil',choices(types),soilId||types[0].id))+
    g.field('填入多少升',g.number('litres',.01,.01,100,.01))+'<p class="subtle" data-soil-limit></p>',
    'fill_pot',v=>({pot_id:pot?.id||Number(v.pot),soil_l:Number(v.litres),soil_item_id:v.soil}),
    {onSuccess:()=>pot&&care(g,pot.id),setup:form=>{
      const input=form.elements.litres;
      const submit=form.querySelector('[type=submit]');
      const sync=()=>{
        const selected=pot||g.state.data.pots.find(item=>item.id===Number(form.elements.pot?.value));
        const stock=types.find(item=>item.id===form.elements.soil.value)?.owned||0;
        const room=selected?Math.max(0,selected.capacity_l-selected.soil_l):0;
        const max=Math.min(Math.floor(stock*100),Math.floor((room+1e-9)*100))/100;
        input.max=max.toFixed(2);
        input.value=max>=.01?String(max):'';
        submit.disabled=max<.01;
        form.querySelector('[data-soil-limit]').textContent=!selected?'先选择花盆。':max>=.01?
          '最多可填 '+g.num(max)+' L':'当前可填土量不足 0.01 L。';
      };
      form.elements.pot?.addEventListener('change',sync);
      form.elements.soil.addEventListener('change',sync);
      sync();
    }});
}
export function care(g,potId){
  const d=g.state.data;
  const pot=d.pots.find(p=>p.id===potId);
  if(!pot)return;
  const plants=d.plants.filter(plant=>plant.pot_id===potId);
  const seeds=owned(g,['seed','bulb','cutting']);
  const hybridSeeds=d.breeding.seeds.filter(seed=>!seed.listing_id);
  const seasonal=d.seasonal_seed;
  const seasonalProduct=seeds.find(seed=>seed.id===seasonal?.seed_item);
  const sowChoices=[...seedsFor(seeds).map(([key,label])=>[key, key===seasonalProduct?.seed?'普通播种 · '+label:label]),
    ...(seasonalProduct?[['seasonal','限定播种 · '+seasonal.name+'（库存 '+g.num(seasonalProduct.owned)+'）']]:[]),
    ...hybridSeeds.map(seed=>[
    'hybrid:'+seed.id, seed.species+' · 杂交种子 #'+seed.id+' · F1 不可育'
  ])];
  const seedlings=d.seedlings.filter(seed=>seed.transplant_ready);
  const drip=d.irrigation.drips.some(line=>line.pot_id===potId);
  const actions=g.button('移动花盆',()=>g.place('move_pot',pot))+
    g.button('收起花盆',()=>g.simple('收起花盆','store_pot',{pot_id:potId},
    {note:'原来的盆土和标签会一起收进背包。'}),{disabled:plants.length>0||drip})+
    (drip?g.button('拆下滴灌',()=>g.simple('拆下滴灌','remove_equipment',{target:'drip',target_id:potId},
      {confirm:'确认拆下',note:'按原有规则，滴灌耗材不会返还。',onSuccess:()=>care(g,potId)})):'')+
    g.button('填土',()=>fill(g,pot),{disabled:pot.soil_l>=pot.capacity_l})+
    g.button('播种',()=>g.form('播种',g.field('选择种子或种苗',g.select('seed',sowChoices)),
      args=>args.expected_seed_item?'plant_seasonal':args.seed_id===undefined?'plant_seed':'sow_hybrid_seed',
      ({seed})=>seed==='seasonal'?{pot_id:pot.id,expected_seed_item:seasonal.seed_item}:
        seed.startsWith('hybrid:')?{pot_id:pot.id,seed_id:Number(seed.slice(7))}:
        {pot_id:pot.id,species_id:seed},{onSuccess:()=>care(g,pot.id)}),
      {disabled:pot.overflow||!pot.soil_l||!sowChoices.length})+
    g.button('移栽幼苗',()=>g.form('移栽幼苗',g.field('选择幼苗',g.select('seedling',seedlings.map(p=>[p.id,p.label||p.species]))),'transplant_seedling',v=>({seedling_id:Number(v.seedling),destination_pot_id:pot.id})),{disabled:pot.overflow||!pot.soil_l||!seedlings.length});
  const soil=!pot.soil_l?'空盆，先填土。':!sowChoices.length?'背包目前没有可播种的种子。':'';
  g.show('花盆 '+pot.id,'<dl class="sheet-facts"><div><dt>土量</dt><dd>'+g.num(pot.soil_l)+' / '+g.num(pot.capacity_l)+' L</dd></div>'+
    '<div><dt>根系已占</dt><dd>'+g.num(pot.root_space_used_l)+' L</dd></div>'+
    '<div><dt>当前重量</dt><dd>'+g.num(pot.weight_kg)+' kg</dd></div></dl>'+
    (pot.overflow?g.notice('超额占用，可继续养护。移回合法区域或扩容后可重新种植。'):'')+g.notice(soil)+(drip?g.notice('已连接滴灌。'):'')+
    (g.readonly?'':'<div class="row">'+actions+'</div>')+
    '<div class="cards">'+plants.map(p=>card(g,p.name,growthPicture(g,p,p.name+'长势')+g.notice(plantStage(p)+(p.flower_count?' · '+p.flower_count+' 朵花':''))+cropCopies(p)+
      (p.problems?.length?g.notice('病虫害：'+p.problems.map(issue=>issue.name).join('、')):'')+
      (p.warnings||[]).map(warning=>g.notice(warning.message)).join('')+'<div class="row">'+g.button('查看植株',()=>plantDetail(g,p.id))+
      (!g.readonly&&p.alive?pruneButton(g,p):'')+'</div>')).join('')+'</div>');
}
function pruneButton(g,p){
  return g.button('修剪',()=>g.simple('修剪 '+p.name,'prune_plant',{plant_id:p.id}),
    {disabled:!p.alive,style:'compact-action'});
}
function plantDetail(g,plantId){
  const d=g.state.data,p=d.plants.find(row=>row.id===plantId);
  if(!p)return;
  const siblings=d.plants.filter(plant=>plant.pot_id===p.pot_id);
  const index=siblings.findIndex(plant=>plant.id===plantId);
  const step=delta=>{const next=siblings[index+delta];if(next)plantDetail(g,next.id);};
  const paging=siblings.length>1?'<div class="row spread">'+g.button('上一株',()=>step(-1),{disabled:index===0})+
    '<small>'+(index+1)+'/'+siblings.length+'</small>'+g.button('下一株',()=>step(1),{disabled:index===siblings.length-1})+'</div>':'';
  const nutrients=owned(g,['nutrient']);
  const treatments=owned(g,['treatment']).filter(pill=>p.problems.some(problem=>pill.treats?.includes(problem.id)));
  const result=g.button('浇水',()=>g.form('给 '+p.name+' 浇水',
    (p.warnings?.some(w=>w.id==='overwet')?g.notice('当前盆土过湿。继续浇水可能加重积水与伤根。'):'')+
    g.field('水量（毫升）',g.number('amount',100,1,2000)),
    'water_plant',v=>({plant_id:p.id,amount_ml:Number(v.amount)}),{onSuccess:()=>plantDetail(g,p.id)}),{disabled:!p.alive,style:'primary'})+
    g.button('施液肥',()=>g.form('施肥',g.field('营养液',g.select('item',choices(nutrients)))+g.field('用量（毫升）',g.number('amount',10,1,100)),
      'apply_nutrient',v=>({plant_id:p.id,nutrient_item_id:v.item,amount_ml:Number(v.amount)})),{disabled:!p.alive||!nutrients.length})+
    pruneButton(g,p)+
    g.button('治疗',()=>g.form('治疗 '+p.name,g.field('可用药剂',g.select('item',choices(treatments))),'treat_plant',v=>({plant_id:p.id,item_id:v.item})),{disabled:!p.alive||!treatments.length})+
    g.button('采花',()=>g.form('采收 '+p.name,g.field('数量',g.number('count',1,1,p.flower_count)),'harvest_flowers',v=>({plant_id:p.id,flower_count:Number(v.count)})),{disabled:!p.alive||!p.flower_count})+
    g.button('繁殖',()=>g.form('繁殖 '+p.name,g.field('接收花盆',g.select('destination',pots(g))),'propagate_plant',v=>({mother_plant_id:p.id,destination_pot_id:Number(v.destination)})),{disabled:!p.propagation.eligible})+
    (!p.sterile&&p.alive&&p.stage==='flowering'&&p.flower_count?
      g.button('给这株授粉',()=>pollination(g,p)):'')+
    (p.can_name_hybrid?g.button('命名杂交品种',()=>g.form('命名杂交品种',
      g.field('品种名',g.text('name')),'name_hybrid',v=>({plant_id:p.id,name:v.name}),
      {onSuccess:()=>plantDetail(g,p.id)})):'')+
    g.button('拔除',()=>g.simple('拔除 '+p.name,'uproot_plant',{plant_id:p.id,confirm:true},
      {confirm:'确认拔除',note:'拔除后无法恢复这株植物，会损耗部分盆土，尚未成熟的种荚也会失效。'}),{style:'danger'});
  const pods=d.breeding.pods.filter(pod=>pod.mother_id===p.id);
  g.show(p.name,paging+'<div class="plant-swipe">'+growthPicture(g,p,p.name+'长势',true)+g.notice(p.species+' · '+plantStage(p)+' · '+p.color+' · 株高 '+g.num(p.height_cm)+' cm')+
    g.notice(p.appearance.description)+
    (p.flower_count?'<div class="sheet-harvest"><b>可采鲜花 '+g.num(p.flower_count)+' 朵</b>'+cropCopies(p)+'</div>':'')+
    (p.alive&&p.appearance.growth_percent<100?
      metrics(g,[['首次开花进度',p.appearance.growth_percent]])+
      g.notice('按生长年龄还需约 '+g.num(p.appearance.hours_to_first_bloom)+' 花历小时，休眠会影响实际时间。'):'')+
    metrics(g,[['水分',p.water],['健康',p.health],['根系',p.root_health],['营养',p.nutrients]])+
    noticesWithHandbook(g,p.warnings)+
    g.notice(p.problems.length?'病虫害：'+p.problems.map(issue=>issue.name).join('、'):p.appearance.symptoms.join('、')||
      (p.warnings?.length?'':'没有记录的异常。'))+
    (!treatments.length&&p.problems.length?g.notice('背包中没有适用药剂。'):'')+
    (p.sterile?g.notice('杂交 F1 · 不可再次授粉、结籽或无性繁殖。')+
      (p.legacy_cultivar_name?g.notice('原有品种名 '+p.legacy_cultivar_name):'')+
      (p.breeding?g.notice('亲本记录 · 父株 '+p.breeding.father_id+' · 母株 '+p.breeding.mother_id):''):
      p.propagation.propagation_method==='seed'?g.notice('这个品种通过播种繁殖。'):
      g.notice('母株评分 '+g.num(p.propagation.mother_score)+' / '+p.propagation.required_score+
        ' · '+(p.propagation.eligible?'可以繁殖':p.propagation.unmet_conditions.join('；')))+
      (p.propagation.cooldown_remaining_seconds?g.notice('冷却剩余 '+
        g.num(p.propagation.cooldown_remaining_seconds/3600)+' 花历小时'):'')+
      g.notice('繁殖成功后冷却 '+p.propagation.cooldown_days+' 花历日。'))+
    pods.map(pod=>podCard(g,pod,()=>plantDetail(g,p.id))).join('')+'</div>'+
    (g.readonly?'':'<div class="row">'+result+'</div>'),sheet=>{
    const swipe=sheet.querySelector('.plant-swipe');
    let start;
    swipe.addEventListener('pointerdown',event=>{start=[event.clientX,event.clientY];swipe.setPointerCapture(event.pointerId);});
    swipe.addEventListener('pointerup',event=>{if(!start)return;const dx=event.clientX-start[0],dy=event.clientY-start[1];
      if(Math.abs(dx)>42&&Math.abs(dx)>Math.abs(dy)*1.5)step(dx<0?1:-1);start=null;});
    swipe.addEventListener('pointercancel',()=>{start=null;});
  });
}
function installFungus(g,boxId,itemId){
  const devices=owned(g,['fungus_device']);
  if(!devices.length)return g.show('安装设备',g.notice('背包中没有可安装的菌菇设备。'));
  const targets=g.state.data.fungi.map(b=>[b.box_id,'培养箱 '+b.box_id]);
  g.form('安装菌菇设备',(boxId?'':g.field('培养箱',g.select('box',targets)))+
    g.field('设备',g.select('item',choices(devices),itemId)),'install_fungus_device',v=>({box_id:boxId||Number(v.box),item_id:v.item}));
}
export function fungus(g,id){
  const d=g.state.data,b=d.fungi.find(box=>box.box_id===id);
  if(!b)return;
  const loadable=['empty','spent','contaminated'].includes(b.stage);
  const bags=owned(g,['fungus_bag']);
  const products=new Map(d.products.map(p=>[p.id,p.name]));
  const env=b.readings;
  const text=env?[['温度',env.temperature,'°C'],['湿度',env.humidity,'%'],['光照',env.light,''],['通风',env.air,'']]
    .map(([label,value,unit])=>label+' '+g.num(value)+unit).join(' · '):'安装温湿度计后，可查看精确环境读数。';
  const actions=g.button('收起培养箱',()=>g.simple('收起培养箱','store_fungus_box',{box_id:id},{note:'菌包和设备一起保留。收纳中停止生长，成熟的菌菇仍会老化。'}))+
    g.button('移动培养箱',()=>g.place('move_fungus_box',b))+
    g.button('装入菌包',()=>g.form('装入菌包',g.field('选菌包',g.select('bag',choices(bags))),'load_fungus_bag',v=>({box_id:id,species_id:v.bag.replace('fungus_bag_','')})),{disabled:!loadable||!bags.length||b.overflow})+
    g.button('补水',()=>g.form('基质补水',g.field('增加水分百分点',g.number('points',8,1,20)),'mist_fungus_box',v=>({box_id:id,humidity_points:Number(v.points)})),{disabled:b.stage==='empty'})+
    g.button('调节环境',()=>g.form('调节环境',g.field('温度（°C）',g.number('temperature',b.targets?.temperature??22,4,40))+
      g.field('湿度（%）',g.number('humidity',b.targets?.humidity??78,25,99))+
      g.field('光照',g.number('light',b.targets?.light??.25,0,1,.05))+
      g.field('通风',g.number('air',b.targets?.air??.5,0,1,.05)),'configure_fungus_box',v=>({box_id:id,temperature:Number(v.temperature),humidity:Number(v.humidity),light:Number(v.light),air:Number(v.air)})))+
    g.button('安装设备',()=>installFungus(g,id))+g.button('采收',()=>g.simple('采收 '+b.name,'harvest_fungi',{box_id:id},{onSuccess:()=>{g.state.bagGroup='fungi';g.go('bag');}}),{disabled:!b.harvestable,style:'primary'})+
    g.button('清理菌包',()=>g.simple('清理菌包','discard_fungus_bag',{box_id:id,confirm:true},
      {confirm:'确认清理',note:'清理后该菌包、未采收菌菇及剩余批次均无法恢复。'}),{disabled:b.stage==='empty',style:'danger'});
  const deviceIds=[...(b.devices||[]),...(b.fresh_cover?['fungus_fresh_cover']:[])];
  const devices=deviceIds.map(k=>g.button('拆下 '+(products.get(k)||'设备'),()=>g.simple('拆卸设备','remove_fungus_device',{box_id:id,item_id:k},{
    confirm:'确认拆卸',note:k==='fungus_fresh_cover'?'拆下后本批保鲜结束。未到期的罩会返还库存，原有效期继续计时。':''}))).join('');
  g.show('菌菇培养箱 #'+id+(b.name?' · '+b.name:''),growthPicture(g,b,b.stage_label,true)+g.notice(b.stage_label+(b.batch?' · 第 '+b.batch+' 批':'')+' · '+g.num(b.weight_kg)+' kg')+
    (b.overflow?g.notice('超额占用，可继续养护，移回合法区域或扩容后可换菌包。'):'')+
    (b.fresh_cover?g.notice('菌菇低温保鲜罩 · '+b.fresh_cover.status_label+' · 剩余 '+g.num(b.fresh_cover.remaining_hours)+' 花历小时'):'')+
    '<div class="sheet-harvest"><b>当前可采 '+g.num(b.harvestable||0)+' 个</b>'+cropCopies(b,true)+'</div>'+
    (b.preserving?g.notice('本批正在保鲜，品质和数量维持不变。'):'')+
    (b.best_until?g.notice('最佳采收窗口 · '+g.countdown(b.best_until)):'')+
    (b.harvest_until?g.notice('本批可采收时间 · '+g.countdown(b.harvest_until)):'')+g.notice(text)+
    (b.moisture!==undefined?metrics(g,[['基质水分',b.moisture]]):'')+
    (b.stage_progress!==undefined?metrics(g,[['本阶段进度',b.stage_progress]])+g.notice('环境会影响生长速度；后续批次 '+b.batches_left+' 批。'):'')+
    g.notice(b.quality!==undefined?'菌包品质 '+g.num(b.quality)+' · 污染 '+g.num(b.contamination):'')+
    noticesWithHandbook(g,b.warnings)+
    (deviceIds.length?'<div class="row scene-device-list">'+deviceIds.map(k=>'<span title="'+
      g.esc(products.get(k)||'设备')+'">'+devicePicture(k)+'</span>').join('')+'</div>':'')+
    (g.readonly?g.notice((b.devices||[]).map(key=>products.get(key)||'设备').join(' · ')):
      '<div class="row">'+actions+devices+'</div>'),undefined,'culture');
}
export function nursery(g, preferredSeed){
  const d=g.state.data, seeds=owned(g,['seed']);
  const choices=[...seedsFor(seeds),...d.breeding.seeds.filter(seed=>!seed.listing_id).map(seed=>[
    'hybrid:'+seed.id,(seed.cultivar?.name||seed.species+' 杂交种子')+
      (seed.traits?' · '+seed.traits.color:' · 未检测')+' · F1'
  ])];
  const trays=d.trays.map(tray=>{
    if(tray.stored)return card(g,'已收纳育苗盘 '+tray.id,g.button('重新摆放',()=>g.simple('摆放育苗盘','place_stored_seedling_tray',{tray_id:tray.id},{onSuccess:()=>nursery(g)})));
    const active = new Map(d.seedlings.filter(s=>s.tray_id===tray.id&&s.status==='active').map(s=>[s.cell_index,s]));
    const cells=Array.from({length:tray.cell_count},(_,i)=>{
      const index=i+1, seedling=active.get(index);
      const cell=g.button(seedling?'🌱 '+index:String(index),()=>seedling?seedlingPanel(g,seedling):g.form(
        '播种 · 第 '+index+' 格',g.field('种子',g.select('species',choices,preferredSeed?'hybrid:'+preferredSeed:undefined)),'sow_seedling',
        v=>({tray_id:tray.id,cell_index:index,...(v.species.startsWith('hybrid:')?
          {hybrid_seed_id:Number(v.species.split(':')[1])}:{species_id:v.species})}),{onSuccess:()=>nursery(g)}),
        {style:seedling?'seedling-cell':'',disabled:!seedling&&(tray.substrate_l<1||!choices.length)});
      const label=seedling?.transplant_ready?'可移栽':seedling?.can_harden?'可炼苗':seedling?.stage_label;
      return seedling?cell.replace('</button>','<small>'+g.esc(label)+'</small></button>'):cell;
    }).join('');
    const ready=[...active.values()].filter(seedling=>seedling.can_harden).length;
    const movable=[...active.values()].filter(seedling=>seedling.transplant_ready).length;
    return card(g,'育苗盘 '+tray.id,'<div class="tray-state">'+devicePicture('seedling_tray')+
      (tray.dome_installed?devicePicture('seedling_dome'):'')+'<div><b>'+active.size+' / '+tray.cell_count+
      ' 格</b><small>基质 '+g.num(tray.substrate_l)+' L · 可炼苗 '+ready+' 株 · 可移栽 '+movable+' 株</small></div></div>'+
      '<div class="row">'+g.button('补充基质',()=>g.form('育苗盘填土',g.field('土量（升）',g.number('soil',1.5,.1,10,.1)),'fill_seedling_tray',v=>({tray_id:tray.id,soil_l:Number(v.soil)}),{onSuccess:()=>nursery(g)}))+
      g.button(tray.dome_installed?'拆下育苗罩':'装育苗罩',()=>g.simple('育苗罩',tray.dome_installed?'remove_seedling_dome':'install_seedling_dome',{tray_id:tray.id},{onSuccess:()=>nursery(g)}))+
      g.button('收起育苗盘',()=>g.simple('收起育苗盘','store_seedling_tray',{tray_id:tray.id},{onSuccess:()=>nursery(g)}),{disabled:active.size>0})+'</div><div class="tray">'+cells+'</div>');
  }).join('');
  g.show('育苗盘',g.button('摆放育苗盘',()=>g.simple('摆放育苗盘','create_seedling_tray',{},{onSuccess:()=>nursery(g)}))+
    (trays||g.notice('还没有育苗盘。购买育苗盘后可以放在这里。')));
}
function seedlingPanel(g,s){
  const refresh=()=>seedlingPanel(g,g.state.data.seedlings.find(row=>row.id===s.id)||s);
  const note=s.can_harden?'今天可以炼苗':s.hardening_block;
  const targetPots=g.state.data.pots.filter(pot=>pot.soil_batch_id&&pot.soil_l>0&&!pot.overflow&&
    pot.root_space_remaining_l+1e-6>=(g.state.data.products.find(item=>item.seed===s.species_id)?.root_space_l||0));
  const age=s.growth_remaining_hours>0?g.notice('距炼苗阶段还需 '+g.num(s.growth_remaining_hours)+
    ' 小时有效生长，温度、光照和水分会影响实际耗时。'):'';
  const stages=[['萌发',['germinating']],['子叶',['cotyledon']],['真叶',['true_leaves']],
    ['炼苗',['ready_to_harden','hardening']],['移栽',['transplant_ready']]];
  const progress='<ol class="seedling-steps" aria-label="育苗阶段">'+stages.map(([label,keys])=>
    '<li'+(keys.includes(s.stage)?' aria-current="step"':'')+'>'+label+'</li>').join('')+'</ol>';
  g.show(s.label||s.species,'<div class="entry-banner"><b>'+g.esc(s.stage_label)+'</b>'+
    '<small>第 '+s.cell_index+' 格 · 育苗年龄 '+g.num(s.age_days)+' 花历日'+(s.sterile?' · 杂交 F1 不可育':'')+'</small></div>'+progress+
    metrics(g,[['育苗进度',s.growth_percent],['健康',s.health],['水分',s.moisture]])+age+
    '<dl class="entry-grid"><div><dt>已炼苗天数</dt><dd>'+g.num(s.hardening_sessions)+' / '+g.num(s.required_sessions)+
    ' 日</dd></div><div><dt>累计炼苗时长</dt><dd>'+g.num(s.hardening_hours)+' / '+g.num(s.required_exposure_hours)+
    ' 花历小时</dd></div></dl>'+g.notice(note||'')+
    (s.transplant_ready&&!targetPots.length?g.notice('移栽前请准备装了土、根系空间足够的花盆。'):'')+
    '<div class="row">'+g.button('补水',()=>g.form('给幼苗补水',g.field('水量（毫升）',g.number('amount',5,1,50)),
      'water_seedling',v=>({seedling_id:s.id,amount_ml:Number(v.amount)}),{onSuccess:refresh}))+
    g.button('炼苗',()=>g.form('炼苗',g.field('时长（花历小时）',
      g.number('hours',2,s.min_session_hours,s.max_session_hours)),'harden_seedling',
      v=>({seedling_id:s.id,exposure_hours:Number(v.hours)}),{onSuccess:refresh}),{disabled:!s.can_harden})+
    g.button('移栽',()=>g.form('移栽幼苗',g.field('目标花盆',g.select('pot',pots(g).filter(([id])=>
      targetPots.some(pot=>pot.id===id)))),'transplant_seedling',
      v=>({seedling_id:s.id,destination_pot_id:Number(v.pot)}),{onSuccess:()=>nursery(g)}),
      {disabled:!s.transplant_ready||!targetPots.length})+
    g.button('标签',()=>g.form('设置幼苗标签',g.field('标签',g.text('label',s.label||'')),
      'assign_seedling_label',v=>({seedling_id:s.id,label:v.label}),{onSuccess:refresh}))+
    g.button('返回育苗盘',()=>nursery(g))+'</div>');
}

const chosenFlowers = form=>[...form.querySelectorAll('[name=flower]:checked')].map(node=>Number(node.value));
function flowerSelection(g,eligible,initial){
  return '<fieldset><legend>选择花材</legend>'+eligible.map(f=>'<label><input type="checkbox" name="flower" value="'+f.id+'" '+(f.id===initial?'checked':'')+'>'+g.esc(f.name+' · '+(f.color||'')+' · '+g.num(f.score)+' 分')+'</label>').join('')+'</fieldset>';
}
export function bouquet(g,initial){
  const d=g.state.data;
  g.show('选择花束配方','<div class="cards recipe-cards">'+d.recipes.map(recipe=>{
    const required=recipe.required_species||[], alternatives=recipe.required_any||[], colors=recipe.colors||[];
    const speciesNames=keys=>keys.map(key=>d.species.find(s=>s.id===key)?.name||key).join('、');
    const eligible=d.flowers.filter(f=>f.score>0&&
      (!recipe.allowed_species||recipe.allowed_species.includes(f.species_id))&&
      (!colors.length||colors.includes(f.color)));
    const missingFlowers=(flowers,selection=false)=>{
      const species=new Set(flowers.map(f=>f.species_id));
      return [
        ...(flowers.length<recipe.min_flowers?['至少还需 '+(recipe.min_flowers-flowers.length)+' 枝合规鲜花']:[]),
        ...(selection&&flowers.length>recipe.max_flowers?['最多使用 '+recipe.max_flowers+' 枝']:[]),
        ...required.filter(key=>!species.has(key)).map(key=>'缺少主花材 '+speciesNames([key])),
        ...(alternatives.length&&!alternatives.some(key=>species.has(key))?
          ['主花材至少需要一种：'+speciesNames(alternatives)]:[]),
      ];
    };
    const problems=missingFlowers(eligible);
    if(d.coins<recipe.packaging_cost)problems.push('包装费不足');
    const conditions=[
      '需要 '+recipe.min_flowers+'–'+recipe.max_flowers+' 枝鲜花 · 合规库存 '+eligible.length+' 枝',
      recipe.allowed_species?'可用物种：'+speciesNames(recipe.allowed_species):'物种不限',
      required.length?'每种必须包含：'+speciesNames(required):'',
      alternatives.length?'至少包含其中一种：'+speciesNames(alternatives):'',
      colors.length?'可用花色：'+colors.join('、'):'花色不限',
      '包装费 '+g.num(recipe.packaging_cost)+' 花币',
    ].filter(Boolean).map(line=>g.notice(line)).join('');
    return card(g,recipe.name,floralArt('bouquet',recipe)+g.notice(problems.length?'暂不可制作':'可以制作')+
      g.button('选花材',()=>{
        if(problems.length){
          return g.show(recipe.name,floralArt('bouquet',recipe,true)+conditions+g.notice('暂不可制作 · '+problems.join('；'))+
            g.button('返回配方',()=>bouquet(g,initial)));
        }
        return g.form('制作 '+recipe.name,floralArt('bouquet',recipe,true)+conditions+flowerSelection(g,eligible,initial),'make_bouquet',
        (_,form)=>{
          const ids=chosenFlowers(form);
          const missing=missingFlowers(eligible.filter(f=>ids.includes(f.id)),true);
          if(missing.length)throw Error('请调整花材：'+missing.join('；'));
          return {recipe_id:recipe.recipe_id,flower_ids:ids};
        },{confirm:'确认制作'});
      },{style:problems.length?'prospective-action':'primary'}));
  }).join('')+'</div>');
}
function sowHybrid(g,seed){
  const d=g.state.data;
  const required=d.products.find(product=>product.seed===seed.species_id)?.root_space_l||0;
  const options=d.pots.filter(pot=>!pot.overflow&&pot.soil_l&&pot.root_space_remaining_l+1e-6>=required);
  if(!options.length)return g.show('播种杂交种子',g.notice('请先准备有足够根系空间的花盆。'));
  g.form('播种 '+seed.species+' 杂交种子',
    g.notice('F1 不可育 · 首次开花才能查看性状。')+
    g.field('选择花盆',g.select('pot',options.map(p=>[p.id,'花盆 '+p.id+' · 剩余 '+p.root_space_remaining_l+' L']))),
    'sow_hybrid_seed',v=>({seed_id:seed.id,pot_id:Number(v.pot)}),
    {onSuccess:result=>plantDetail(g,result.plant_id)});
}
function podCard(g,pod,reopen){
  return card(g,pod.species+' · '+pod.status_label,
    (pod.status==='growing'?g.notice(pod.progress_percent+'% · '+g.countdown(pod.ready_at)+' · 请继续养护母株'):'')+
    (pod.status==='ripe'?g.button('采收杂交种子',
      ()=>g.simple('采收种子','harvest_hybrid_seeds',{pollination_id:pod.id},
        {onSuccess:result=>g.show('种子已装入背包',g.notice('获得 '+result.seeds_harvested+' 颗不可育 F1 种子。')+
          g.button('返回育种',reopen)+g.button('打开背包',()=>{g.close();g.state.bagGroup='hybrids';g.go('bag');}))})):''));
}
function pollination(g,mother){
  const d=g.state.data;
  const open=d.plants.filter(p=>!p.sterile&&p.alive&&p.stage==='flowering'&&p.flower_count>0);
  const label=p=>p.name+' · 花盆 '+p.pot_id+' · 第 '+(d.plants.filter(other=>other.pot_id===p.pot_id).findIndex(other=>other.id===p.id)+1)+' 株';
  const mothers=open.filter(p=>open.some(f=>f.id!==p.id&&f.species_id===p.species_id));
  if(!d.breeding.has_brush)return g.show('人工授粉',g.notice('没有可用的授粉笔。每支可成功授粉15次。')+
    g.button('去商店',()=>{g.close();g.go('shop');}));
  if(!mother)return g.show('选择母本',mothers.length?'<div class="cards">'+mothers.map(p=>card(g,label(p),
    g.button('选为母本',()=>pollination(g,p)))).join('')+'</div>':
    g.notice('需要两株同种、正在开花的普通植株，同盆也可以。'));
  const fathers=open.filter(p=>p.id!==mother.id&&p.species_id===mother.species_id);
  if(!fathers.length)return g.show('选择父本',g.notice('这株花目前没有可用的同种父本。'));
  g.form('给 '+label(mother)+' 授粉',
    g.notice('成功后耗费1点耐久。母花开始结籽，不能再采花或供蜂采蜜。父花保留。')+
    g.field('选择父本',g.select('father',fathers.map(p=>[p.id,label(p)]))),
    'pollinate_flowers',v=>({father_plant_id:Number(v.father),mother_plant_id:mother.id}),
    {confirm:'确认授粉',onSuccess:()=>breedingPanel(g)});
}
function brushDetails(g){
  const brushes=g.state.data.breeding.brushes||[];
  return brushes.length?'<small class="quiet-meta">'+g.esc(
    '剩余耐久（按使用顺序） · '+brushes.map(brush=>brush.durability).join('、'))+'</small>':'';
}
export function breedingPanel(g){
  const b=g.state.data.breeding;
  g.show('杂交育种','<dl class="entry-grid"><div><dt>杂交种子</dt><dd>'+g.num(b.seeds.length)+
    ' 颗</dd></div><div><dt>首育发现</dt><dd>'+g.num(b.first_discoveries)+' 个</dd></div></dl><div class="row">'+g.button('人工授粉',()=>pollination(g),{style:'primary'})+
    g.button('杂交种子',()=>seedWallet(g))+g.button('品种登记册',()=>registry(g))+
    (g.state.data.mode==='world'?g.button('玩家种子市场',()=>seedMarket(g)):'')+'</div>'+
    g.notice('F1 不可育')+
    brushDetails(g)+
    '<div class="cards">'+b.pods.map(pod=>podCard(g,pod,()=>breedingPanel(g))).join('')+'</div>');
}
function seedWallet(g){
  g.show('杂交种子',g.notice('未检测种子也可以播种。检测消耗一份试剂，已经检测的种子可免费查看。')+
    '<div class="cards">'+g.state.data.breeding.seeds.map(seed=>seedCard(g,seed)).join('')+'</div>');
}
function seedCard(g,seed){
  const d=g.state.data;
  return card(g,seed.cultivar?.name||seed.species+' · 杂交种子',
    g.notice('F1 不可育 · '+(seed.listing_id?'已上架':seed.inspected?'已检测':'未检测'))+
    (seed.traits?g.notice([seed.traits.color,seed.traits.form,seed.traits.scent,'抗性 '+seed.traits.resistance+'%'].join(' · ')):'')+
    rareSeedLabel(seed)+
    (seed.origin?.breeder?g.notice('育种者 '+seed.origin.breeder.name):'')+
    (seed.origin?.gift_from?g.notice('由 '+seed.origin.gift_from.name+' 赠送 · 仅供自己播种')+
      (seed.origin.gift_from.note?g.notice('赠语 '+seed.origin.gift_from.note):''):'')+'<div class="row">'+
    g.button('选盆播种',()=>sowHybrid(g,seed),{disabled:!!seed.listing_id})+
    g.button('用育苗盘播种',()=>nursery(g,seed.id),{disabled:!!seed.listing_id})+
    (!seed.inspected?g.button('检测性状',()=>g.simple('检测性状','inspect_hybrid_seed',{seed_id:seed.id},
      {note:'消耗1份检测试剂。持有 '+(d.stock.seed_trait_reagent||0)+' 份。',onSuccess:()=>seedWallet(g)}),
      {disabled:!d.stock.seed_trait_analyzer||!d.stock.seed_trait_reagent}):'')+
    (seed.cultivar?.can_name?g.button('登记名称',()=>nameEntry(g,seed.cultivar,()=>seedWallet(g))):'')+
    (d.mode==='world'&&seed.inspected&&!seed.listing_id&&!seed.origin?.gift_from?g.button('上架',()=>g.form('上架杂交种子',
      g.notice(seed.traits.color)+rareSeedLabel(seed)+g.notice('成交后扣售价的5%作为手续费。未成交可以免费撤回。')+
      g.field('售价',g.number('price',10,.01,Number.MAX_SAFE_INTEGER/100,.01)),'world_seed_market',
      v=>({command:'list',seed_id:seed.id,price:Number(v.price)}),{confirm:'确认上架',
        note:seed.traits.color+(seed.rare_color?' · 稀有花色':''),onSuccess:()=>seedMarket(g,{command:'mine'})})):'')+'</div>');
}
const rareSeedLabel=seed=>seed.rare_color?'<span class="rare-seed-label">稀有花色</span>':'';
async function readAction(g,action,args){
  return g.api('act',{}, {action,args,nonce:g.nonce()});
}
function nameEntry(g,entry,onSuccess){
  g.form('登记品种名称',g.field('唯一品种名',g.text('name','','24')),'name_registered_cultivar',
    v=>({cultivar_id:entry.id,name:v.name}),{onSuccess});
}
async function registry(g,offset=0){
  const data=await readAction(g,'get_cultivar_registry',{offset});
  g.show('品种登记册',g.notice(g.state.data.mode==='solo'?'单机阳台登记册':'全服登记册')+
    '<div class="cards">'+data.entries.map(entry=>card(g,entry.name||'待命名品种',
      g.notice([g.state.data.species.find(s=>s.id===entry.species_id)?.name,entry.color,entry.form,entry.scent].join(' · '))+
      (entry.discoverer?g.notice('首育 '+entry.discoverer.name+' · '+entry.discoverer.player_id):'')+
      (entry.can_name?g.button('登记名称',()=>nameEntry(g,entry,()=>registry(g,offset))):''))).join('')+'</div>'+
    (offset?g.button('上一页',()=>registry(g,Math.max(0,offset-20))):'')+
    (data.next_offset!==null?g.button('下一页',()=>registry(g,data.next_offset)):''));
}
async function seedMarket(g,filters={}){
  const args={command:'browse',offset:0,sort:'newest',...filters};
  const result=await readAction(g,'world_seed_market',args);
  const kinds=[['browse','所有种子'],['mine','我的上架'],['history','成交记录']];
  const options=result.filters;
  const speciesNames=new Map(g.state.data.species.map(s=>[s.id,s.name]));
  const knownValues=key=>[...new Set([...options[key],...(args[key]?[args[key]]:[])])];
  const choice=(key,label,values,current=args[key]||'')=>g.field(label,'<select name="'+key+'">'+values.map(([value,title])=>
    '<option value="'+g.esc(value)+'"'+(current===value?' selected':'')+'>'+g.esc(title)+'</option>').join('')+'</select>');
  const trait=(key,label)=>choice(key,label,[['','全部'+label],...knownValues(key).map(value=>[value,value])]);
  const controls='<form class="seed-filters">'+
    choice('species_id','品种',[['','全部品种'],...knownValues('species_id').map(id=>[id,speciesNames.get(id)||id])])+
    trait('form','花型')+trait('color','花色')+trait('scent','香气')+
    choice('rare_only','稀有度',[['','全部花色'],['rare','仅稀有花色']],args.rare_only?'rare':'')+
    choice('sort','排序',[['newest','新上架优先'],['price_asc','价格从低到高'],['price_desc','价格从高到低']])+'</form>';
  g.show('玩家种子市场','<div class="filters">'+kinds.map(([key,label])=>
    g.button(label,()=>seedMarket(g,{...args,command:key,offset:0}),{current:args.command===key})).join('')+'</div>'+controls+
    '<div class="seed-stalls">'+result.items.map(item=>'<article class="seed-stall">'+
      '<div class="row spread"><h3>'+g.esc(item.cultivar.name||item.species+' · 待命名')+'</h3>'+
      '<span class="seed-price">'+g.num(item.price)+' 花币</span></div>'+
      '<small class="seed-seller">'+g.esc(item.species+' · 摊主 '+item.seller_name)+'</small>'+
      '<div class="seed-traits">'+[item.traits.color,item.traits.form,item.traits.scent,'抗性 '+item.traits.resistance+'%']
        .map(value=>'<span>'+g.esc(value)+'</span>').join('')+'</div>'+rareSeedLabel(item)+
      '<div class="row spread seed-stall-footer"><details><summary>育种详情</summary><small>'+
      g.esc('F1 不可育 · 生长 '+item.lifespan.growth_game_days+' 花历日 · 寿命 '+(item.lifespan.lifespan_game_days??'—')+
        ' 花历日 · 首育 '+(item.cultivar.discoverer?.name||'—')+' · 育种 '+(item.origin.breeder?.name||'—')+
        ' · 参考价 '+item.reference_price.join('～')+' 花币')+'</small></details>'+
      (item.status==='sold'?'<small>已成交 · 手续费 '+g.num(item.fee)+' 花币</small>':
        item.mine?g.button('撤回',()=>g.simple('撤回上架','world_seed_market',{command:'withdraw',listing_id:item.id},
          {onSuccess:()=>seedMarket(g,args)})):
          g.button('购买',()=>g.simple('购买种子','world_seed_market',{command:'buy',listing_id:item.id},
            {confirm:'确认购买',note:'将支付 '+g.num(item.price)+' 花币。',onSuccess:()=>seedMarket(g,args)})))+
      '</div></article>').join('')+'</div>'+
    (!result.items.length?g.notice('没有符合条件的种子。'):'')+
    (args.offset?g.button('上一页',()=>seedMarket(g,{...args,offset:Math.max(0,args.offset-20)})):'')+
    (result.next_offset!==null?g.button('下一页',()=>seedMarket(g,{...args,offset:result.next_offset})):''),
    sheet=>sheet.querySelector('.seed-filters').addEventListener('change',event=>{
      const form=event.currentTarget;
      const scroll=form.scrollLeft;
      const name=event.target.name;
      const selected=Object.fromEntries(new FormData(form));
      selected.rare_only=selected.rare_only==='rare';
      form.inert=true;
      seedMarket(g,{...args,...selected,offset:0}).then(()=>{
        const next=document.querySelector('.seed-filters');
        next?.elements.namedItem(name)?.focus({preventScroll:true});
        if(next)next.scrollLeft=scroll;
      }).catch(error=>g.show('筛选失败',g.notice(error.message)));
    }));
}
export function workshop(g){
  const d=g.state.data,b=d.board;
  const orders=[...b.orders.map(o=>[o,'deliver_order']),...b.rush_orders.map(o=>[o,'fulfill_rush_order']),...b.shows.map(o=>[o,'enter_weekly_show'])];
  const classic=b.classic_show;
  const classicChoices=d.flowers.filter(f=>!classic.entries.some(entry=>entry.flower_id===f.id));
  g.show('花展与订单',
    '<div class="cards event-cards">'+card(g,classic.title,g.notice('长期开放 · 单枝鲜花 · 报名费 '+classic.fee+' 花币')+
      g.notice('金／银／铜奖分数线 '+classic.thresholds.join(' / ')+'，赛后鲜花仍在库存。')+
      g.button('报名纪念评定',()=>g.form(classic.title,g.field('参展鲜花',g.select('flower',classicChoices
        .map(f=>[f.id,f.name+' · '+f.score+' 分']))),'enter_flower_exhibition',v=>({flower_id:Number(v.flower)}),
        {confirm:'确认支付报名费'}),{disabled:!classicChoices.length}))+orders.map(([o,action])=>{
      const weekly=action==='enter_weekly_show';
      const complete=o.fulfilled||o.entered;
      const eligible=d.flowers.filter(f=>(!weekly||!b.weekly_entered_flower_ids.includes(f.id))&&
        f.score>=(o.min_score||1)&&(!o.species_id||f.species_id===o.species_id)&&(!o.color||o.color===f.color));
      const count=o.count||1;
      const outcome=weekly?b.results.find(row=>row.event===o.id):null;
      return card(g,weekly?o.tier+' · '+o.title:o.title,g.notice(o.requirement||o.rule||'挑选符合品质要求的鲜花。')+
        (weekly?g.notice('金／银／铜奖奖金 '+o.prizes.join(' / ')+' 花币 · 评分线 '+o.thresholds.join(' / ')):'')+
        (outcome?g.notice(outcome.grade+' · '+outcome.score+' 分 · 奖金 '+outcome.prize+' 花币'):'')+
        g.notice(complete?'已完成':eligible.length+'/'+count+' 可选'+(o.bonus?' · 奖金 '+o.bonus+' 花币':'')+
          (o.fee?' · 报名费 '+o.fee+' 花币':''))+
        (o.deadline?g.notice(g.countdown(o.deadline)):'')+
        g.button(action==='enter_weekly_show'?'报名':'交花',()=>g.form(o.title,flowerSelection(g,eligible),action,(_,form)=>{
          const ids=chosenFlowers(form);
          if(ids.length!==count)throw Error('请选择 '+count+' 枝鲜花。');
          if(action==='deliver_order')return {order_id:o.id,flower_id:ids[0]};
          return action==='enter_weekly_show'?{event_id:o.id,flower_ids:ids}:{order_id:o.id,flower_ids:ids};
        },{confirm:action==='enter_weekly_show'?'确认报名':'确认交付'}),{disabled:complete||eligible.length<count}));
    }).join('')+'</div>');
}
function installDrip(g){
  const d=g.state.data;
  const tanks=d.irrigation.tanks.filter(t=>!t.stored);
  if(!tanks.length||!d.pots.length)return g.show('安装滴灌',g.notice('需要先摆放花盆并安装水箱。'));
  g.form('安装滴灌',g.field('花盆',g.select('pot',pots(g)))+
    g.field('连接水箱',g.select('tank',tanks.map(t=>[t.id,t.name+' · '+g.num(t.water_ml/1000)+' L']))),
    'install_drip',v=>({pot_id:Number(v.pot),tank_id:Number(v.tank)}));
}
function feedBees(g,onSuccess){
  const {bees,stock}=g.state.data;
  const hive=bees.hive;
  const owned=stock.bee_sugar||0;
  const capacity=hive?.sugar_feed_capacity||0;
  const max=Math.min(owned,capacity);
  if(!max)return g.show('喂蜜蜂',g.notice(!hive?.active?'需要一个活跃的蜂群。':
    !capacity?'再喂一份会超过 30 花历日的储备上限。':'库存里没有养蜂糖。'));
  g.form('喂蜜蜂',g.notice('库存 '+g.num(owned)+' 份 · 每份续 5 花历日 · 最多储备 30 花历日')+
    g.field('份数',g.number('quantity',1,1,max)), 'feed_bees',v=>({quantity:Number(v.quantity)}),{onSuccess});
}

export function equipment(g,only){
  const d=g.state.data,hive=d.bees.hive;
  const candidates=d.plants.filter(p=>p.alive&&p.stage!=='flowering');
  const wish=()=>{
    g.show('选择许愿植株',g.field('未开花植株',g.select('wishPlant',candidates.map(p=>[p.id,p.name+' · 第 '+p.pot_id+' 盆'])))+
      g.button('查看花色代号',async control=>{
        const choice=control.closest('dialog').querySelector('[name="wishPlant"]').value;
        if(!choice)throw Error('请先选择植株。');
        const plant_id=Number(choice);
        control.disabled=true;
        try {
          const options=await g.api('act',{}, {action:'get_bee_wish_options',args:{plant_id},nonce:g.nonce()});
          g.form('向蜜蜂许愿',g.notice(options.rule)+
            g.field('花色代号',g.select('color',options.color_codes.map(code=>[code,'代号 '+code]))),
            'use_bee',v=>({plant_id,color_code:Number(v.color)}),{onSuccess:()=>equipment(g)});
        } finally {control.disabled=false;}
      }));
  };
  const honey=hive?g.notice('产蜜 '+g.num(hive.honey_multiplier)+' 倍 · '+g.num(hive.open_flowers)+' 朵盛开'+
    ' · 进度 '+g.num(hive.honey_hours)+' / '+g.num(hive.honey_cycle_hours)+
    (hive.hours_to_next_honey===null?' · 暂停采蜜':' · 条件不变时，下一罐约 '+g.num(hive.hours_to_next_honey)+' 花历小时')+
    (d.speed===0?' · 花历已暂停':'')):'';
  const bees=card(g,'蜂箱',(hive?devicePicture('beehive'):'')+g.notice(hive?(hive.stored?'蜂箱已收纳':hive.active?'蜂群在园':'蜂群已离开')+' · 养蜂糖还剩 '+g.num(hive.sugar_remaining_hours)+' 花历小时':'尚未安装蜂箱')+
    honey+noticesWithHandbook(g,hive?.warnings)+
    '<div class="row">'+g.button('喂蜜蜂',()=>feedBees(g,()=>equipment(g)),{disabled:!hive?.active})+
    g.button(hive?.stored?'重新摆放蜂箱':'移动蜂箱',()=>g.place('move_beehive'),{disabled:!hive})+
    g.button('捕捉蜜蜂',()=>g.simple('捕捉蜜蜂','capture_bee',{}))+
    g.button('重新引蜂',()=>g.simple('重新引蜂','restart_beehive',{}),{disabled:!hive||hive.active})+
    g.button('许愿',wish,{disabled:!d.bees.available_bees||!candidates.length})+
    '</div>'+d.bees.honey.filter(item=>item.quantity>0).map(h=>floralArt('honey')+g.notice(h.name+' · '+h.quantity+' 罐')+g.button('出售',()=>sellByQuantity(g,'出售 '+h.name,'quote_honey','sell_honey',{honey_type:h.honey_type},h.quantity))).join(''));
  const tanks=owned(g,['water_tank']);
  const water=card(g,'水箱与滴灌',g.button('安装水箱',()=>g.form('安装水箱',g.field('库存水箱',g.select('tank',choices(tanks))),
    'install_water_tank',v=>({item_id:v.tank}),{onSuccess:()=>equipment(g)}),{disabled:!tanks.length})+
    g.button('安装滴灌',()=>installDrip(g))+
    d.irrigation.tanks.map(t=>'<div class="row">'+devicePicture(t.item_id)+g.notice(t.name+' · '+g.num(t.water_ml/1000)+' / '+g.num(t.capacity_ml/1000)+' L · '+g.num(t.weight_kg)+' kg')+
      (t.stored?g.button('重新摆放',()=>g.simple('摆放水箱','place_stored_water_tank',{tank_id:t.id},{onSuccess:()=>equipment(g)})):
        g.button('补水',()=>g.simple('补充水箱','refill_water_tank',{tank_id:t.id},{onSuccess:()=>equipment(g)}))+
        g.button('排水',()=>g.simple('排空水箱','drain_water_tank',{tank_id:t.id},{confirm:'确认排空',onSuccess:()=>equipment(g)}),{disabled:!t.water_ml})+
        g.button('收起水箱',()=>g.simple('收起水箱','store_water_tank',{tank_id:t.id},{onSuccess:()=>equipment(g)})))+'</div>').join('')+
    d.irrigation.drips.map(line=>'<div class="row">'+g.notice('花盆 '+line.pot_id+' · 水箱 '+line.tank_id+' · '+line.trigger_pct+'% → '+line.target_pct+'%')+
      g.button('调整滴灌',()=>g.form('调整滴灌',g.field('低于多少开始浇水（%）',g.number('trigger',line.trigger_pct,0,99))+
        g.field('浇到多少（%）',g.number('target',line.target_pct,1,100)),'configure_drip',
        v=>({pot_id:line.pot_id,trigger_pct:Number(v.trigger),target_pct:Number(v.target)})))+'</div>').join(''));
  g.show('园艺设备',bees+(hive&&!hive.stored?g.button('收起蜂箱',()=>g.simple('收起蜂箱','store_beehive',{})):'')+(only?'':water),undefined,'culture');
}
export function assets(g){
  const d=g.state.data,w=d.warehouse;
  g.show('场地与仓库','<div class="entry-banner"><b>鲜花仓库 '+g.num(w.used)+' / '+g.num(w.capacity)+
    ' 格</b><progress aria-label="仓位占用" max="'+w.capacity+'" value="'+w.used+'"></progress>'+
    (w.cottage?'<small>永久小屋加 '+g.num(w.cottage_added_slots)+' 格</small>':'')+'</div>'+
    '<div class="row">'+Object.entries(d.storage_plans).map(([cap,price])=>g.button('租 '+cap+' 格 · '+price+' 花币',()=>g.simple('扩充仓库','rent_warehouse',{capacity:Number(cap)},{confirm:'确认租赁',note:'租期 30 个花历日。'}))).join('')+
    '</div><div class="cards">'+d.permanent_shop.map(item=>permanentCard(g,item)).join('')+'</div>'+
    leaseCard(g));
}
function leaseCard(g){
  const d=g.state.data,f=d.facility;
  return card(g,'花房租赁',g.notice(f.terminated_at?'租约已终止':f.name||'免费阳台')+
    g.notice('欠租 '+g.num(f.rent_due)+' 花币'+(f.active?' · 赊账剩 '+g.num(f.remaining_flower_days)+' 花历日':''))+
    (f.rent_reminder?g.notice(f.rent_reminder>=50?'欠租达到 50 花历日，请尽快结清。':'欠租达到 30 花历日，可以先还一部分。'):'')+
    '<details><summary>租赁与退租规则</summary>'+g.notice('租金按现实时间累计。欠租 60 花历日时退租并停止计费；结清后可再租。永久扩容保留，原有花盆和培养箱可正常养护，超额容器不能开始新一轮种植。')+'</details>'+
    '<div class="row">'+Object.entries(d.facility_plans||{}).map(([tier,plan])=>g.button(plan.name+' · '+plan.setup_fee+' 花币',()=>g.simple('租赁 '+plan.name,'lease_flowerhouse',{tier},{confirm:'确认租赁',
      note:'每现实日 '+plan.rent_per_day+' 花币，增加 '+plan.extra_area_m2+' ㎡ 及 '+plan.extra_load_kg+' kg 承重。'}),{disabled:f.active||f.rent_due>0,style:'compact-action'})).join('')+
    g.button('偿还租金',()=>g.form('偿还花房租金',g.field('支付花币',g.number('amount',Math.min(f.rent_due,d.coins),.01,f.rent_due,.01)),
      'pay_facility_rent',v=>({amount:Number(v.amount)}),{confirm:'确认还款'}),{disabled:!f.rent_due||d.coins<.01,style:'compact-action'})+'</div>');
}
