import {badgeCategories,categoryArt} from './award-art.js';
import {catalogIllustration} from './collection-art.js';
import {floralArt} from './florist-art.js';
import {collectionBloom} from './scene-art.js';
import {renderScene} from './scene.js';

const stampPositions={'◆':'0% 0%','✿':'50% 0%','✚':'100% 0%','❧':'0% 100%','✦':'50% 100%','★':'100% 100%'};
const tiers={bronze:'铜',silver:'银',gold:'金',rainbow:'彩色'};

export function wornBadges(g,badges=[]){
  return badges.map(b=>{
    const position=stampPositions[b.symbol];
    const stamp=position?'<span class="badge-stamp" aria-hidden="true" style="background-position:'+position+'"></span>':'';
    return '<span class="neighbor-badge '+(Object.hasOwn(tiers,b.tier)?b.tier:'')+'">'+stamp+g.esc(b.title)+'</span>';
  }).join('');
}

const relationNames={friends:'好友',sent:'已申请',received:'待处理'};
const card=(g,title,body,style='')=>'<article class="card'+(style?' '+style:'')+'"><h3>'+g.esc(title)+'</h3>'+body+'</article>';

function presence(g,friend){
  if(friend?.status!=='friends')return '';
  const minutes=friend.active_minutes_ago;
  const label=minutes===undefined?'暂无活跃记录':
    minutes<5?'刚刚活跃':minutes<60?minutes+' 分钟前':
      minutes<1440?Math.floor(minutes/60)+' 小时前':Math.floor(minutes/1440)+' 天前';
  return '<small class="friend-presence'+(minutes<5?' recently-active':'')+'">'+g.esc(label)+'</small>';
}

const boardVisibility={public:'公开可见',friends:'好友可见',mutual:'共友可见'};
function boardApi(g,action,args={}){
  return g.api('act',{}, {action,args,nonce:g.nonce()});
}
export async function messageBoard(g,target_id=null,offset=0){
  const board=await boardApi(g,'world_message_board',{target_id,offset});
  const reopen=()=>messageBoard(g,target_id,offset);
  const entries=board.messages.map(row=>{
    const args={message_id:row.id};
    const author=row.actor_id===g.state.data.profile.id?g.esc(row.actor):
      g.link(row.actor,'/garden?visit='+encodeURIComponent(row.actor_id));
    const tools=(board.can_manage?
      (row.actor_id===board.owner_id?'':g.button(row.reply?'编辑回复':'回复',()=>g.form('回复留言',g.field('回复',g.textarea('body',300,row.reply||'')),
        'world_reply_message',values=>({...args,body:values.body}),{onSuccess:reopen})))+
      g.button(row.pinned?'取消置顶':'置顶',()=>g.simple('更新置顶','world_pin_message',{...args,pinned:!row.pinned},
        {note:row.pinned?'':'每块留言板最多置顶一条，新置顶会替换原来的置顶。',onSuccess:()=>messageBoard(g,target_id)})): '')+
      (row.can_delete?g.button('删除',()=>g.simple('删除留言','world_delete_message',args,
        {confirm:'确认删除',note:'原留言和对应回复会一并隐藏。',onSuccess:reopen})):'');
    return '<article class="card guest-note'+(row.pinned?' pinned':'')+'"><b>'+author+'</b> <small>#'+g.esc(row.actor_id)+' · '+g.esc(row.flower_date)+'</small>'+
      (row.pinned?' <small>置顶</small>':'')+(row.legacy_private?' <small>历史私人留言</small>':'')+
      '<p class="board-text">'+g.esc(row.body)+'</p>'+
      (row.reply?'<p class="board-text guest-reply"><b>园丁回复</b> · <small>'+g.esc(row.reply_flower_date)+'</small><br>'+g.esc(row.reply)+'</p>':'')+
      (tools?'<div class="row">'+tools+'</div>':'')+'</article>';
  }).join('');
  const visibility=boardVisibility[board.visibility];
  const own=board.can_manage?g.button('写自己的留言',()=>g.form('写自己的留言',
    g.field('留言（最多100字）',g.textarea('body',100)),
    'world_leave_message',v=>({target_id:board.owner_id,body:v.body}),{onSuccess:()=>messageBoard(g,target_id)})):'';
  g.show('阳台留言板','<div class="entry-banner guest-banner"><span class="entry-chip">'+g.esc(visibility)+'</span>'+own+'</div>'+(target_id&&!board.can_manage?g.button('写留言',()=>g.form('写留言',
    g.notice('发送后按阳台主人的权限展示。当前为「'+visibility+'」。')+g.field('留言',g.textarea('body',300)),
    'world_leave_message',v=>({target_id,body:v.body}),{onSuccess:()=>messageBoard(g,target_id)})):'')+
    (entries||g.notice('这里暂无你可以查看的留言。'))+'<div class="row">'+
    (offset?g.button('上一页',()=>messageBoard(g,target_id,Math.max(0,offset-20))):'')+
    (board.next_offset!==null?g.button('下一页',()=>messageBoard(g,target_id,board.next_offset)):'')+'</div>');
}
export async function messageSettings(g){
  const board=await boardApi(g,'world_message_board',{limit:1});
  g.form('留言板权限',g.notice('公开：所有园丁可看。好友：仅自己的好友可看。共友：访客还必须是留言者的好友。自己和留言者始终可看。')+
    g.field('可见范围',g.select('visibility',Object.entries(boardVisibility),board.visibility)),
    'world_set_message_visibility',values=>({visibility:values.visibility}));
}

export async function neighbors(g){
  const d=g.state.data;
  if(g.state.visit){
    const visit=g.state.visit;
    const isFriend=visit.interaction?.friend;
    visit.relationship=g.state.relations?.find(row=>row.player_id===visit.player_id)?.status;
    return '<div class="visit-tools"><div class="row spread">'+g.button('返回园丁名录',()=>g.go('neighbors'))+
      '<small class="visit-state">'+(isFriend?'好友阳台':'访客')+'</small></div><div class="row">'+
      (g.readonly?'':g.button('留言板',()=>messageBoard(g,visit.player_id)))+
      (g.readonly?'':isFriend?g.button('送礼',()=>gift(g,visit.player_id,visit.name)):
        g.button('添加好友',()=>g.simple('添加 '+visit.name+' 为好友','world_friend',{target_id:visit.player_id,action:'request'}),
          {disabled:['sent','received'].includes(visit.relationship)}))+
      g.link('欣赏画廊','/gallery/'+visit.player_id)+'</div>'+
      (!isFriend?g.notice('访客可以欣赏阳台和留言；成为好友后可以互助。'):'')+'</div>'+renderScene(g,visit)+galleryStrip(g,visit);
  }
  let lookup=await g.api('neighbors',g.state.neighbors);
  if(g.state.neighbors.offset && g.state.neighbors.offset>=lookup.total){
    g.state.neighbors.offset=Math.max(0,Math.floor((lookup.total-1)/20)*20);
    lookup=await g.api('neighbors',g.state.neighbors);
  }
  g.state.relations=lookup.relations;
  const directories=lookup.gardens;
  const relationMap=new Map(lookup.relations.map(person=>[person.player_id,person.status]));
  const friendDetails=new Map(lookup.relations.map(person=>[person.player_id,person]));
  const incoming=lookup.relations.filter(person=>person.status==='received');
  const actions=person=>{
    const status=person.status||relationMap.get(person.player_id);
    const target_id=person.player_id;
    if(status==='received')return g.button('接受',()=>g.simple('接受好友申请','world_friend',{target_id,action:'accept'}),{style:'primary'})+
      g.button('拒绝',()=>g.simple('拒绝好友申请','world_friend',{target_id,action:'reject'},{confirm:'确认拒绝'}));
    if(status==='friends')return g.button('解除好友',()=>g.simple('解除好友','world_friend',{target_id,action:'remove'},{confirm:'确认解除'}))+
      g.button('送礼',()=>gift(g,target_id,person.name));
    if(status==='sent')return g.button('撤回申请',()=>g.simple('撤回好友申请','world_friend',{target_id,action:'withdraw'},{confirm:'确认撤回'}));
    return g.button('添加好友',()=>g.simple('添加 '+person.name+' 为好友','world_friend',{target_id,action:'request'}));
  };
  const people=directories.map(person=>{
    const id=person.player_id;
    const self=id===d.profile.id;
    const status=relationMap.get(id);
    const metadata='#'+id+' · '+(person.kind==='human'?'人类':'AI')+
      ' · '+(self?'自己':relationNames[status]||'非好友');
    const badges=wornBadges(g,person.badges);
    const controls=self?'':g.button(g.readonly?'看阳台':'串门',async control=>{
      control.disabled=true;
      try{await g.perform('world_visit',{target_id:id});}finally{control.disabled=false;}
    })+(g.readonly?g.link('欣赏画廊','/gallery/'+id):actions(person));
    return '<article class="card gardener-card gardener-directory-card"><h3>'+g.esc(person.name)+'</h3>'+
      '<small class="quiet-meta gardener-meta">'+g.esc(metadata)+'</small>'+
      presence(g,friendDetails.get(id))+
      (badges?'<div class="gardener-badges" aria-label="佩戴徽章">'+badges+'</div>':'')+
      (controls?'<div class="row neighbor-actions">'+controls+'</div>':'')+'</article>';
  }).join('');
  const page=(key,title,opts={})=>g.button(title,()=>{g.state.neighbors.offset=key;return g.update();},opts);
  const current=Math.floor(g.state.neighbors.offset/20)+1;
  const total=Math.max(1,Math.ceil(lookup.total/20));
  const radius=matchMedia('(max-width: 520px)').matches?1:2;
  const numbers=new Set(total<=7?Array.from({length:total},(_,i)=>i+1):[1,total,
    ...Array.from({length:radius*2+1},(_,i)=>current+i-radius).filter(i=>i>0&&i<=total)]);
  let last=0;
  const pages=[...numbers].sort((a,b)=>a-b).map(n=>{
    const gap=n-last>1?'<span aria-hidden="true">…</span>':'';last=n;
    return gap+page((n-1)*20,String(n),{current:n===current});
  }).join('');
  const recommend=async()=>{
    const result=await g.api('act',{}, {action:'world_random_neighbor',args:{previous_id:g.state.lastNeighbor||null},nonce:g.nonce()});
    const who=result.neighbor;
    if(!who)return g.show('随机推荐',g.notice('暂时没有其他园丁。'));
    g.state.lastNeighbor=who.player_id;
    g.show('随机推荐','<div class="recommend-card">'+card(g,who.name,'<small class="gardener-meta">#'+g.esc(who.player_id)+
      (who.kind?' · '+(who.kind==='human'?'人类园丁':'AI 园丁'):'')+'</small><div class="row neighbor-actions">'+
      g.button('串门',()=>g.perform('world_visit',{target_id:who.player_id}))+actions(who)+'</div>','gardener-card')+'</div>');
  };
  return '<div class="row spread"><h2 class="section-title">邻居</h2>'+g.link('访客簿','/visitors')+g.button('市场行情',()=>market(g))+
    (g.readonly?'':g.button('随机推荐',recommend))+'</div>'+
    '<details '+(incoming.length?'open':'')+'><summary>好友申请 · '+incoming.length+'</summary><div class="cards">'+
    (incoming.map(person=>card(g,person.name,'<small class="gardener-meta">#'+g.esc(person.player_id)+'</small><div class="row neighbor-actions">'+
      (g.readonly?g.notice('可通过 MCP 处理。'):actions(person))+'</div>','gardener-card')).join('')||g.notice('没有待处理的申请。'))+'</div></details>'+
    '<form class="row" data-live-search><input aria-label="搜索昵称或编号" placeholder="搜索昵称或编号" value="'+g.esc(g.state.neighbors.q)+'"><button>搜索</button></form>'+
    '<div class="filters neighbor-actions" data-scroll-key="friend-filters">'+[['all','全部'],['friends','好友'],['nonfriends','非好友']].map(([key,title])=>
      g.button(title,()=>{g.state.neighbors.relationship=key;return g.update();},{current:g.state.neighbors.relationship===key})).join('')+'</div>'+
    '<div class="cards gardener-directory">'+people+'</div><div class="row">'+
    page(Math.max(0,(current-2)*20),'上一页',{disabled:current===1})+pages+
    page(current*20,'下一页',{disabled:current>=total})+'</div>';
}
async function gift(g,target_id,name){
  const data=await g.api('act',{}, {action:'world_gift_items',args:{},nonce:g.nonce()});
  const kinds={flower:'鲜花',dried_flower:'干花',bouquet:'鲜花束',dried_bouquet:'干花束',honey:'蜂蜜',hybrid_seed:'杂交种子'};
  const giftKinds=Object.entries(kinds).filter(([kind])=>data.items.some(item=>item.kind===kind));
  if(!giftKinds.length){g.show('赠送礼物',g.notice('目前没有可以送出的礼物。'));return;}
  const panel=kind=>{
    const items=data.items.filter(item=>item.kind===kind);
    const filters='<div class="filters">'+giftKinds.map(([key,title])=>
      g.button(title,()=>panel(key),{current:kind===key})).join('')+'</div>';
    if(kind==='hybrid_seed'&&!data.hybrid_seed_gift.can_gift){
      return g.show('送给 '+name,filters+g.notice('赠种冷却中 · '+g.countdown(data.hybrid_seed_gift.next_at)),undefined,'neighbors');
    }
    g.form('送给 '+name,'<div class="entry-banner gift-banner"><b>'+g.esc(kinds[kind])+
      '</b><small>送给 '+g.esc(name)+'</small></div>'+filters+
      (kind==='hybrid_seed'?g.notice('每两花历日可赠送一颗。获赠种子只能自己播种。'):'')+
      g.field('挑选礼物',g.select('item',items.map(item=>[item.item_id,item.name+(kind==='honey'?' · '+item.quantity+' 罐':' · #'+item.item_id)])))+
      (kind==='honey'?g.field('数量（罐）',g.number('quantity',1,1,Math.max(...items.map(item=>item.quantity)))):'')+
      g.field('赠语（选填）',g.textarea('note',300))+g.notice('收到的礼物不可转赠。'),
      'world_gift_item',v=>({target_id,item_kind:kind,item_id:v.item,quantity:Number(v.quantity||1),note:v.note}),
      {theme:'neighbors',confirm:'确认赠送',setup:form=>{
        if(kind!=='honey')return;
        const choice=form.elements.namedItem('item');
        const quantity=form.elements.namedItem('quantity');
        choice.addEventListener('change',()=>{
          const item=items.find(item=>item.item_id===choice.value);
          if(item){quantity.max=item.quantity;quantity.value=1;}
        });
      }});
  };
  panel(giftKinds[0][0]);
}
export async function market(g){
  const solo=g.state.data.mode==='solo';
  const info=await g.api('act',{}, {action:solo?'get_market_prices':'world_market',args:{},nonce:g.nonce()});
  const types=[['','全部'],['flower','鲜花'],['fungus','菌菇'],['honey','蜂蜜']];
  const panel=(kind,query='')=>g.show(solo?'单机行情':'世界市场','<div class="filters">'+types.map(([key,title])=>
    g.button(title,()=>panel(key,query),{current:kind===key})).join('')+'</div>'+
    (solo?'':g.notice('近7现实日活跃园丁 '+g.num(info.active_gardeners)+' 位 · 每种需求至少 '+
      g.num(info.minimum_demand_capacity)+' 件。鲜花需求系数 '+g.num(info.demand_factors.flower)+
      '，菌菇和蜂蜜 '+g.num(info.demand_factors.fungus)+'。价格为基价的55%至130%，售出半数需求时为115%。'))+
    '<form class="row market-search"><input aria-label="搜索行情" placeholder="搜索行情" value="'+g.esc(query)+'"><button>搜索</button></form>'+
    '<div class="cards">'+(info.items.filter(p=>(!kind||p.item_id.startsWith(kind+':'))&&p.name.includes(query))
      .map(p=>card(g,p.name,'<small class="compact-price">'+g.num(p.market_price)+' 花币</small>'+
        '<small class="quiet-meta">基础 '+g.num(p.base_price)+' · 涨跌 '+(p.change_pct>0?'+':'')+g.num(p.change_pct)+'%</small>'+
        '<small class="quiet-meta">近'+(solo?7:info.window_flower_days)+'花历日售出 '+g.num(solo?p.sold_last_7_days:p.sold_last_15_days)+' · 需求 '+g.num(p.demand_capacity)+'</small>')).join('')||g.notice('没有符合条件的商品。'))+'</div>',sheet=>{
    sheet.querySelector('.market-search').addEventListener('submit',event=>{
      event.preventDefault();panel(kind,event.currentTarget.querySelector('input').value.trim());
    });
  });
  panel('');
}
function artUrl(art){
  if(art.mime_type==='image/webp'&&art.image_base64)return 'data:image/webp;base64,'+art.image_base64;
  return URL.createObjectURL(new Blob([art.svg||''],{type:'image/svg+xml'}));
}
async function artwork(g,work){
  const art=await g.api('art',{id:work.id});
  const source=artUrl(art);
  const frames=g.state.data.frames;
  const placed=frames.find(frame=>frame.sketch_id===work.id);
  g.show(work.title,'<div class="art"><img src="'+g.esc(source)+'" alt="'+g.esc(work.title)+'"></div>'+g.notice(work.note)+
    (placed?'<small class="art-mounted">已装裱 · 画框 '+placed.frame_id+'</small>':'')+
    '<div class="row">'+g.button(placed?'换个画框':'装裱',()=>g.form('选择画框',g.field('画框',g.select('frame',frames.map(f=>[f.frame_id,'画框 '+f.frame_id+' · '+(f.title||'空框')]),placed?.frame_id)),'mount_garden_sketch',
      v=>({frame_id:Number(v.frame),sketch_id:work.id}),{confirm:'确认装裱'}))+
    (placed?g.button('卸下',()=>g.simple('卸下画作','unmount_garden_sketch',{frame_id:placed.frame_id},{confirm:'确认卸下'})):'')+
    g.button('删除',()=>g.simple('删除画作','delete_garden_sketch',{sketch_id:work.id,confirm:true},{confirm:'确认删除',note:'删除后不能恢复。'}),{style:'danger'})+'</div>',
    sheet=>sheet.querySelector('img').addEventListener('load',()=>{if(source.startsWith('blob:'))URL.revokeObjectURL(source);},{once:true}));
}
function artTile(g,title,suffix,attrs,open){
  const name=g.esc(title);
  return g.button(title,open,{style:'art-tile'}).replace('>'+name+'</button>',
    '><img '+attrs+' alt=""><span>'+name+'</span><small>'+g.esc(suffix)+'</small></button>');
}
export function galleryStrip(g,visit=null){
  const frames=(visit?.gallery||g.state.data.frames).filter(frame=>frame.sketch_id);
  if(!frames.length)return '';
  return '<section><h3>写生画廊</h3><div class="art-strip">'+frames.map((frame,index)=>{
    const work={id:frame.sketch_id,title:frame.title,note:frame.note};
    const suffix=(index+1)+'/'+frames.length;
    if(!visit)return artTile(g,work.title,suffix,'data-art="'+work.id+'"',()=>artwork(g,work));
    const player=visit.player_id;
    return artTile(g,work.title,suffix,'data-public-art="'+g.esc(player)+'" data-frame="'+frame.frame_id+'"',async()=>{
      const art=await g.api('public-art',{player,frame:frame.frame_id});
      const url=artUrl(art);
      g.show(work.title,'<div class="art"><img src="'+g.esc(url)+'" alt="'+g.esc(work.title)+'"></div>'+g.notice(work.note),sheet=>{
        if(url.startsWith('blob:'))sheet.querySelector('img').addEventListener('load',()=>URL.revokeObjectURL(url),{once:true});
      });
    });
  }).join('')+'</div></section>';
}
async function photoData(file){
  if(!['image/jpeg','image/png','image/webp'].includes(file.type))throw Error('请选择 JPG、PNG 或 WebP 图片。');
  if(file.size>20_000_000)throw Error('原图不能超过 20 MB。');
  const image=await createImageBitmap(file);
  const factor=Math.min(1,1080/Math.max(image.width,image.height));
  const canvas=document.createElement('canvas');
  canvas.width=Math.max(1,Math.round(image.width*factor));canvas.height=Math.max(1,Math.round(image.height*factor));
  canvas.getContext('2d').drawImage(image,0,0,canvas.width,canvas.height);image.close();
  for(const quality of [.85,.72,.60,.46,.32]){
    const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/webp',quality));
    if(!blob)break;
    if(blob.size<=200000)return await new Promise((resolve,reject)=>{
      const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(Error('图片读取失败。'));reader.readAsDataURL(blob);
    });
  }
  throw Error('压缩后仍大于 200 KB，请裁剪图片。');
}
function upload(g){
  g.show('上传写生照片','<form class="stack sheet-form"><div class="photo-well">'+
    g.field('照片（JPG、PNG、WebP）','<input type="file" accept="image/jpeg,image/png,image/webp" required>')+
    '<div class="art"><img alt="照片预览" hidden></div></div>'+g.field('标题','<input name="title" maxlength="80" required>')+
    g.field('题记',g.textarea('note'))+'<p class="feedback" role="alert"></p><button class="primary" type="submit" disabled>保存到画册</button></form>',sheet=>{
      const form=sheet.querySelector('form');
      const status=form.querySelector('.feedback');
      const submit=form.querySelector('button');
      const photo=form.querySelector('input[type=file]');
      const preview=form.querySelector('img');
      let data=null, revision=0, request=g.nonce();
      photo.addEventListener('change',async()=>{
        const current=++revision;
        request=g.nonce();data=null;submit.disabled=true;preview.hidden=true;status.textContent='';
        try{
          if(!photo.files.length)return;
          const encoded=await photoData(photo.files[0]);
          if(current!==revision)return;
          data=encoded;preview.src=encoded;preview.hidden=false;submit.disabled=false;
        }catch(error){if(current===revision)status.textContent=error.message||'无法读取该图片。';}
      });
      form.addEventListener('submit',async event=>{
        event.preventDefault();if(!data||submit.disabled)return;
        submit.disabled=true;const values=Object.fromEntries(new FormData(form));
        try{
          await g.api('photo',{}, {image:data.split(',')[1],title:values.title,note:values.note,nonce:request});
          g.close();await g.refresh();g.toast('已保存到画册');
        }catch(error){status.textContent=error.message;submit.disabled=false;}
      });
    });
}
function draw(g) {
  const strokes = [];
  let pointer = null;
  let totalPoints = 0;
  const maxPoints = 1350;
  const colors = ["#315f45", "#895a43", "#be5865", "#427caa", "#292929"];
  const ink = colors.map((color, index) =>
    '<option value="'+color+'">'+["松绿","棕色","粉红","浅蓝","墨黑"][index]+'</option>').join("");
  const controls = '<canvas class="drawing-pad" width="520" height="320" aria-label="写生画板"></canvas>'+
    '<div class="row drawing-tools">'+g.field("画笔",'<select data-ink>'+ink+'</select>')+
    '<button type="button" data-undo>撤销一笔</button><button type="button" data-clear>清空</button></div>'+
    g.field("标题",'<input name="title" maxlength="80" required>')+g.field("题记",g.textarea("note"));
  g.form("画一张写生",controls,"upload_garden_sketch",values=>{
    if(!strokes.length) throw Error("先在画板上画一笔。");
    const paths=strokes.map(({color,points})=>{
      if(points.length===1){
        return '<circle cx="'+points[0][0]+'" cy="'+points[0][1]+'" r="1.5" fill="'+color+'"/>';
      }
      const parts=[];
      for(let i=0;i<points.length-1;i+=300){
        const segment=points.slice(i,i+301).map(point=>point.join(",")).join(" ");
        parts.push('<polyline fill="none" stroke="'+color+'" stroke-width="3" stroke-linecap="round" stroke-linejoin="round" points="'+segment+'"/>');
      }
      return parts.join("");
    });
    const svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 520 320"><rect width="520" height="320" fill="#fffdf4"/>'+paths.join("")+'</svg>';
    if(new TextEncoder().encode(svg).length>15800) throw Error("这张画笔画过多，请撤销几笔后再保存。");
    return {title:values.title,note:values.note,svg};
  },{submit:"保存写生",setup:form=>{
    const canvas=form.querySelector("canvas");
    const context=canvas.getContext("2d");
    function point(event){
      const rect=canvas.getBoundingClientRect();
      return [Math.max(0,Math.min(canvas.width,Math.round((event.clientX-rect.left)*canvas.width/rect.width))),
        Math.max(0,Math.min(canvas.height,Math.round((event.clientY-rect.top)*canvas.height/rect.height)))];
    }
    function repaint(){
      context.clearRect(0,0,canvas.width,canvas.height);
      for(const {points,color} of strokes){
        context.strokeStyle=context.fillStyle=color;
        context.lineWidth=3;context.lineCap=context.lineJoin="round";
        context.beginPath();
        if(points.length===1){
          context.arc(...points[0],1.5,0,Math.PI*2);context.fill();
        } else {
          context.moveTo(...points[0]);
          for(const xy of points.slice(1))context.lineTo(...xy);
          context.stroke();
        }
      }
    }
    canvas.addEventListener("pointerdown",event=>{
      if(pointer!==null||totalPoints>=maxPoints||strokes.length>=150)return;
      canvas.setPointerCapture(event.pointerId);pointer=event.pointerId;
      strokes.push({color:form.querySelector("[data-ink]").value,points:[point(event)]});
      totalPoints++;repaint();
    });
    canvas.addEventListener("pointermove",event=>{
      if(pointer!==event.pointerId||totalPoints>=maxPoints)return;
      const points=strokes.at(-1).points, next=point(event), last=points.at(-1);
      if(Math.hypot(next[0]-last[0],next[1]-last[1])<2)return;
      points.push(next);totalPoints++;repaint();
    });
    for(const type of ["pointerup","pointercancel","lostpointercapture"]){
      canvas.addEventListener(type,event=>{
        if(pointer===event.pointerId){
          pointer=null;form.dispatchEvent(new Event("input",{bubbles:true}));
        }
      });
    }
    form.querySelector("[data-undo]").addEventListener("click",()=>{
      if(pointer!==null)return;
      totalPoints-=strokes.pop()?.points.length||0;
      repaint();form.dispatchEvent(new Event("input",{bubbles:true}));
    });
    form.querySelector("[data-clear]").addEventListener("click",()=>{
      if(pointer!==null)return;
      strokes.length=0;totalPoints=0;repaint();form.dispatchEvent(new Event("input",{bubbles:true}));
    });
  }});
}

async function badges(g){
  const response=await g.api('badges');
  const sections=[['world','联机'],['solo','单机']].map(([scope,title])=>{
    const items=response.badges.filter(item=>item.scope===scope&&!item.hidden);
    const groups=badgeCategories.map(([group,,style])=>{
      const candidates=items.filter(item=>item.group===group);
      if(!candidates.length)return '';
      const earned=candidates.filter(item=>item.earned);
      const badgeCard=item=>{
        const tier=Object.hasOwn(tiers,item.tier)?item.tier:'';
        const heading='<span class="badge-tier '+tier+'">'+g.esc(tiers[tier]||'徽章')+'</span><b>'+
          g.esc(item.title)+'</b>';
        return item.earned?
          '<label class="earned-badge"><input type="checkbox" name="badge" value="'+g.esc(item.id)+'" '+
          (item.slot?'checked':'')+'><span>'+heading+'</span></label>':
          '<article class="locked-badge">'+heading+g.notice(item.condition)+
          '<div class="badge-progress"><progress aria-label="'+g.esc(item.title)+'" max="'+item.total+
          '" value="'+item.unlocked+'"></progress><small>'+item.unlocked+' / '+item.total+'</small></div></article>';
      };
      return '<details class="badge-category" data-category="'+style+'"'+(earned.length?' open':'')+
        '><summary>'+categoryArt(group)+'<b>'+g.esc(group)+'</b><small>'+earned.length+' / '+candidates.length+
        '</small></summary><div class="badge-category-cards">'+candidates.map(badgeCard).join('')+'</div></details>';
    }).join('');
    return '<section class="badge-section"><h3>'+title+'</h3>'+groups+'</section>';
  }).join('');
  g.form('成就与徽章',g.notice('最多佩戴五枚徽章。')+sections,
    'equip_badges',(_,form)=>({badge_ids:[...form.querySelectorAll('input:checked')].map(node=>node.value)}),{submit:'保存佩戴'});
}
export function collections(g){
  const d=g.state.data;
  const mounted=new Set(d.frames.map(frame=>frame.sketch_id));
  const collectionNames={flowers:'花卉',fungi:'菌菇',colors:'花色',rare_colors:'稀有花色',seasonal_cultivars:'限定品种',forms:'花型',scents:'香气',bouquets:'花束',orders:'订单',shows:'花展',medals:'奖章',issues:'病虫害'};
  const art='<section class="stack"><div class="row spread"><h3>写生画册 · '+d.art.length+' / '+d.albums*100+'</h3>'+
    (g.readonly?'':'<div class="row">'+g.button('画一张写生',()=>draw(g),{style:'primary'})+g.button('上传照片',()=>upload(g))+'</div>')+'</div>'+
    Array.from({length:d.albums},(_,i)=>i+1).map(album=>{
      const works=d.art.filter(work=>work.album===album).reverse();
      return '<div><small>第 '+album+' 本 · '+works.length+' / 100 张</small><div class="art-strip">'+works.map((work,index)=>
        artTile(g,work.title,(index+1)+'/'+works.length+(mounted.has(work.id)?' · 已装裱':''),'data-art="'+work.id+'"',()=>artwork(g,work))
      ).join('')+'</div></div>';
    }).join('')+'</section>';
  const hybrids=d.collection.achievements.hybrids;
  const hybridBook='<details class="panel"><summary>杂交图鉴 · '+hybrids.length+' 株已开花</summary><div class="cards">'+
    hybrids.map(item=>card(g,item.name,collectionBloom(item.species_id,item.color)+g.notice([item.color,item.form,item.scent,'F1 不可育'].join(' · '))+
      (item.breeding?g.notice('父株 '+item.breeding.father_id+' · 母株 '+item.breeding.mother_id):''))).join('')+
    (hybrids.length?'':g.notice('杂交后代首次开花时会在这里解锁。'))+'</div></details>';
  const books=Object.entries(collectionNames).map(([key,title])=>{
    const book=d.collection[key];if(!book)return '';
    const cards=book.entries.map(item=>{
      const name=typeof item==='string'?item:item.name||item.color||'已发现';
      const description=key==='fungi'?
        '菌盖 '+g.num(item.cap_mm)+' mm · 单批最高 '+g.num(item.best_yield):
        key==='flowers'?'已发现 '+item.colors.unlocked+' / '+item.colors.total+' 种花色':
        item.species&&item.color?item.species:key==='issues'?(item.cured?'已成功治疗':'已发现'):
        key==='shows'?item.best_grade+' · '+g.num(item.best_score)+' 分':'';
      const detail=()=>{
        const variants=key==='flowers'?
          '<div class="catalog-variants">'+item.colors.entries.map(color=>'<div>'+
            collectionBloom(item.species_id,color.color)+'<small>'+g.esc(color.color)+'</small></div>').join('')+'</div>':'';
        const records=key==='fungi'?g.notice('菌柄 '+g.num(item.stem_mm)+' mm')+
          g.notice(item.forms.join('、')+(item.unknown_forms?' · 其余形态未知':'')):'';
        g.show(name,catalogIllustration(key,item,d,true)+g.notice(description)+variants+records,undefined,'collections');
      };
      return '<article class="card catalog-card">'+g.button(name,detail,{style:'catalog-open'}).replace(
        '</button>',catalogIllustration(key,item,d)+'</button>')+(description?'<small>'+g.esc(description)+'</small>':'')+'</article>';
    }).join('');
    return '<details class="panel catalog-book"><summary><b>'+g.esc(title)+'</b><small>'+book.unlocked+' / '+book.total+
      '</small></summary><div class="cards catalog-cards">'+cards+
      (book.locked?'<article class="catalog-locked">未知 · '+book.locked+' 项</article>':'')+'</div></details>';
  }).join('');
  const collectionItem=(kind,item,title,caption,action='')=>{
    const color=kind==='dried'&&item.color?g.notice(item.color):'';
    const materials=kind==='keepsake'&&item.materials?.length?
      '<div class="floral-parts">'+item.materials.map(stem=>collectionBloom(stem.species_id,stem.color)).join('')+'</div>':'';
    return card(g,title,floralArt(kind,item)+g.notice(caption)+
      g.button('查看收藏',()=>g.show(title,floralArt(kind,item,true)+g.notice(caption)+color+materials+
        (action?'<div class="row">'+action+'</div>':''),undefined,'collections'),{style:'compact-action'}));
  };
  const kept='<details class="panel"><summary>标本与干花 · '+(d.specimens.length+d.dried.length+d.keepsakes.length)+'</summary><div class="cards">'+
    d.specimens.map(s=>collectionItem('specimen',s,d.fungus_species.find(p=>p.id===s.species)?.name||'菌菇标本',s.dedication,
      g.readonly?'':g.button(s.displayed?'撤下陈列':'陈列标本',()=>g.simple('标本陈列','display_fungus_specimen',{specimen_id:s.id,displayed:!s.displayed})))).join('')+
    d.dried.map(s=>collectionItem('dried',s,(d.species.find(p=>p.id===s.species_id)?.name||'')+'干花',s.dedication)).join('')+
    d.keepsakes.map(s=>collectionItem('keepsake',s,s.name,'干花束 · '+s.stems+' 份干花',
      !g.readonly&&d.warehouse.cottage?g.button(s.displayed?'撤下陈列':'在小屋陈列',()=>g.simple('干花束陈列',
        'display_keepsake',{keepsake_id:s.id,displayed:!s.displayed})):'' )).join('')+'</div></details>';
  return '<div class="row spread"><h2 class="section-title">收藏</h2>'+g.button('成就与徽章',()=>badges(g))+'</div>'+(d.preview_collection?g.notice('本地预览 · 图鉴展示样本'):'')+art+kept+hybridBook+books;
}
