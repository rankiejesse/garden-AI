import {deviceArt, plantArt, culturePicture, cropCopies, soilArt, hiveBees, potAnchor, potRim} from './scene-art.js';
import {care, fungus, equipment, plantStage} from './panels.js';

const symbols={pot:'🪴',fungus:'🍄',hive:'🐝'};
const sceneModels={pot:'pot_medium',fungus:'fungus_box',hive:'beehive'};
const baseArt=object=>deviceArt(object.item_id||sceneModels[object.type]);
function position(object, side) {
  const pct = value=>100*Number(value)/side+'%';
  return 'left:'+pct(object.x)+';top:'+pct(object.y)+';width:'+pct(object.width)+';height:'+pct(object.width);
}
function boundaries(layout) {
  if(layout.display_side>layout.side){
    const ratio=100*layout.side/layout.display_side+'%';
    return '<span class="plot-edge legal-edge" aria-hidden="true" style="width:'+ratio+';height:'+ratio+'"></span>';
  }
  if(!layout.bands?.length)return "";
  const edges=[{tier:0,side:layout.base_side},...layout.bands];
  return edges.map(edge=>{
    const ratio=100*edge.side/layout.side;
    return '<span class="plot-edge edge-'+edge.tier+'" aria-hidden="true" style="width:'+ratio+'%;height:'+ratio+'%"></span>';
  }).join("");
}
function icon(object, plants){
  if(object.type!=='pot')return symbols[object.type];
  const occupants=plants.filter(plant=>plant.pot_id===object.id&&plant.alive!==0);
  if(occupants.some(plant=>plant.flower_count>0))return '🌸';
  if(occupants.some(plant=>!['seed','germinating'].includes(plant.stage)))return '🌿';
  return occupants.length?'🌱':'🪴';
}
export function renderScene(g, visitor=null, shortcuts=''){
  const d=visitor||g.state.data;
  if(!d.layout)return g.notice('此阳台暂时没有可展示的平面图。');
  const targets=visitor?d.plants:g.state.data.plants;
  const scene=(d.layout.objects||[]).map(object=>{
    const heading={pot:'花盆',fungus:'菌菇培养箱',hive:'蜂箱'}[object.type];
    const label=heading+(object.type!=='hive'?' '+object.id:'');
    let controls=g.button(icon(object,targets),()=>visitor?visitorObject(g,d,object):object.type==='pot'?care(g,object.id):object.type==='fungus'?fungus(g,object.id):equipment(g,'hive'));
    const side=d.layout.display_side||d.layout.side;
    const layer=2+Math.round(((object.y+object.width)/side)*100)+(object.height?101:0);
    controls=controls.replace('class=""','class="plot-object '+object.type+(object.height?' hanging':'')+(object.item_id==='pot_hanging'?' hanging-model':'')+'" style="'+position(object,side)+';z-index:'+layer+'" aria-label="'+g.esc(label)+'"');
    const inhabitants=object.type==='pot'?targets.filter(plant=>plant.pot_id===object.id):[];
    const culture=object.type==='fungus'?(d.fungi||[]).find(box=>box.box_id===object.id):null;
    const base=object.type==='fungus'?'':baseArt(object);
    const rim=potRim(object.item_id);
    const picture=plant=>plantArt(plant)||(plant.icon?'<img alt="" src="data:image/svg+xml;base64,'+g.esc(plant.icon)+'">':'');
    const plants=inhabitants.length?'<span class="pot-canopy">'+inhabitants.map((plant,i)=>{
      const left=inhabitants.length===1?rim.x:rim.x+(i/(inhabitants.length-1)-.5)*rim.width*.72;
      const depth=inhabitants.length>2&&i%2?2:0;
      const spread=Math.max(.5,1-.12*(inhabitants.length-1));
      return '<span class="scene-plant" style="--plant-x:'+left+'%;--plant-depth:'+depth+
        '%;--plant-width:'+Math.round(spread*96)+'%">'+picture(plant)+'</span>';
    }).join('')+'</span>':'';
    const soil=object.type==='pot'?soilArt(object.substrate):'';
    const bees=object.type==='hive'?hiveBees(visitor?d.bees_active:d.bees.hive?.active,
      visitor?d.raised_bees:d.bees.raised_bees):'';
    const hour=Number((d.flower_date||g.state.data.flower_date||'').match(/ (\d{2}):\d{2}$/)?.[1]);
    const crop=object.type==='fungus'?culturePicture(culture,Number.isFinite(hour)&&(hour<6||hour>=18)):'';
    const fixtures=(object.equipment||[]).filter(item=>['trellis_small','trellis_large','plant_stakes',
      'shade_cloth','frost_cover','insect_net'].includes(item)).slice(0,2);
    const backdrop=fixtures.map(item=>'<span class="scene-fixture">'+deviceArt(item)+'</span>').join('');
    if(base||plants||crop){
      controls=controls.replace('>'+icon(object,targets)+'</button>','><span class="scene-object-art'+(object.type==='pot'?' pot-assembly" style="'+potAnchor(object.item_id):'')+'">' +backdrop+base+soil+plants+crop+bees+'</span>'+
        (inhabitants.length>1?'<small class="pot-count" aria-label="'+inhabitants.length+' 株">'+inhabitants.length+'</small>':'')+'</button>');
    }
    if(object.type==='fungus'){
      controls=controls.replace('</button>','<small class="fungus-box-id" aria-hidden="true">#'+g.esc(object.id)+'</small></button>');
    }
    if(!visitor){
      const occupants=targets.filter(plant=>plant.pot_id===object.id);
      const crop=object.type==='pot' ? [
        occupants.some(plant=>plant.alive&&plant.stage==='flowering'&&plant.flower_count>0)?'鲜花':'',
        (d.breeding?.pods||[]).some(pod=>pod.status==='ripe'&&occupants.some(plant=>plant.id===pod.mother_id))?'杂交种子':'',
      ].filter(Boolean).join('、') : culture?.harvestable>0?'菌菇':'';
      if(crop){
        const marker='harvest-'+object.type+'-'+object.id;
        const hint='可采收'+crop;
        controls=controls.replace('<button','<button aria-describedby="'+marker+'"').replace('</button>',
          '<span id="'+marker+'" class="harvest-ready" title="'+g.esc(hint)+'"><span class="harvest-ready-text">'+g.esc(hint)+'</span><span aria-hidden="true">!</span></span></button>');
      }
    }
    return controls;
  }).join('');
  const zoom=g.button('放大',button=>{const plot=button.closest('.scene').querySelector('.plot');const k=Math.min(3,Number(plot.dataset.zoom||1)+.25);plot.dataset.zoom=k;plot.style.width=(100*k)+'%';})+
    g.button('缩小',button=>{const plot=button.closest('.scene').querySelector('.plot');const k=Math.max(1,Number(plot.dataset.zoom||1)-.25);plot.dataset.zoom=k;plot.style.width=(100*k)+'%';});
  const capacity = !visitor && d.balcony_expansion
    ? '<p class="subtle">使用面积 '+g.num(d.balcony_expansion.floor_area_m2)+' ㎡ · 承重 '+g.num(d.balcony_load.used_kg)+' / '+g.num(d.balcony_load.limit_kg)+' kg · 剩余 '+g.num(d.balcony_load.remaining_kg)+' kg</p>' : '';
  const empty=visitor&&!scene?g.notice('对方的阳台还没有摆放物品。'):'';
  const build=visitor||g.readonly?'':g.button('摆放物品',()=>placementChooser(g),{style:'primary'});
  const finalBlooms=targets.map(plant=>visitor?plant.final_bloom_note:plant.warnings?.find(warning=>warning.id==='final_bloom')?.message).filter(Boolean);
  const blooming=finalBlooms.filter(note=>note==='最后一次开花').length;
  const finished=finalBlooms.length-blooming;
  const bloomNotice=(blooming?g.notice('有 '+g.num(blooming)+' 株植物正在最后一次开花。'):'')+
    (finished?g.notice('有 '+g.num(finished)+' 株植物已结束最后一轮花期。'):'');
  const header=visitor?'<div class="row spread"><h2 class="section-title">'+g.esc(visitor.name+'的阳台')+
    '</h2><div class="row">'+zoom+'</div></div>':
    '<div class="balcony-mast"><div class="balcony-mast-content"><h2 class="section-title">我的阳台</h2><div class="row balcony-tools">'+
    zoom+build+'</div></div></div>';
  return '<section class="scene stack">'+header+shortcuts+capacity+bloomNotice+
    '<div class="plot-scroll" tabindex="0" aria-label="可滚动的阳台平面图"><div class="plot">'+boundaries(d.layout)+scene+'</div></div>'+empty+'</section>';
}
function placementChooser(g){
  const d=g.state.data;
  const objects=d.products.filter(p=>p.owned>0&&['pot','fungus_box','beehive'].includes(p.kind));
  const packed=d.stored_pots||[];
  const tile=(label,model,choose)=>g.button(label,choose,{style:'place-tile'}).replace('</button>',
    deviceArt(model)+'</button>');
  const options=objects.map(p=>tile(p.name,p.id,()=>place(g,p.kind==='pot'?'create_pot':
    p.kind==='fungus_box'?'create_fungus_box':'install_beehive',p))).join('')+
    packed.map(p=>tile('摆回 '+(p.label||p.name)+' · '+g.num(p.soil_l)+' L 土',p.item_id,
      ()=>place(g,'place_stored_pot',p))).join('')+
    (d.stored_fungus_boxes||[]).map(box=>tile('摆回培养箱 · '+(box.name||'空箱'),'fungus_box',
      ()=>place(g,'place_stored_fungus_box',box))).join('');
  g.show('摆放物品',options?'<div class="placement-choices">'+options+'</div>':
    g.notice('背包里还没有可摆放的物品。')+g.button('去商店',()=>{g.close();g.go('shop');},{style:'primary'}));
}

export function place(g,action,item=null){
  const {layout}=g.state.data;
  const size=item?.width||(item?.footprint_cm2?Math.sqrt(item.footprint_cm2):40);
  let chosen=null;
  const params={};
  if(action==='create_pot')params.item_id=item.id;
  if(action==='place_stored_pot')params.pot_id=item.pot_id;
  if(action==='move_pot')params.pot_id=item.id;
  if(['move_fungus_box','place_stored_fungus_box'].includes(action))params.box_id=item.box_id;
  const height=item?.hang_height_cm||0;
  const movable=layout.objects.filter(object=>!(action==='move_beehive'&&object.type==='hive')&&
    !(action==='move_pot'&&object.type==='pot'&&object.id===item.id)&&
    !(action==='move_fungus_box'&&object.type==='fungus'&&object.id===item.box_id));
  const markers=movable.map(object=>'<span class="plot-object '+object.type+'" style="'+position(object,layout.side)+'" aria-hidden="true">'+(baseArt(object)||symbols[object.type])+'</span>').join('');
  const ghostItem=action.endsWith('beehive')?'beehive':action.includes('fungus_box')?'fungus_box':
    item?.item_id||(action==='create_pot'?item?.id:'pot_medium');
  let busy=false;
  let request=g.nonce();
  g.show('选择放置位置','<div class="placement-guide"><span class="device-picture">'+deviceArt(ghostItem)+'</span>'+
    '<div><b>'+g.esc(item?.name||item?.label||'阳台摆放')+'</b><small>点选空位或拖动。绿色表示位置可用。</small></div></div>'+
    '<div class="plot-scroll"><div class="plot placement-plot" tabindex="0" aria-label="选择位置">'+boundaries({...layout,display_side:layout.side})+markers+'<span class="ghost" hidden>'+deviceArt(ghostItem)+'</span></div></div>'+
    '<p class="feedback" role="status">尚未选择位置</p>'+
    g.button('放在这里',async control=>{
      if(!chosen||busy)return;
      busy=true;control.disabled=true;
      try{await g.perform(action,{...params,x_cm:chosen.x,y_cm:chosen.y},request);}
      catch(error){control.closest('dialog').querySelector('.feedback').textContent=error.message;control.disabled=false;busy=false;}
    },{style:'primary',disabled:true}),sheet=>{
      const plot=sheet.querySelector('.plot');
      const ghost=plot.querySelector('.ghost');
      const status=sheet.querySelector('.feedback');
      const submit=sheet.querySelector('.dialog-body button');
      const update=(x,y)=>{
        const inside=x>=0&&y>=0&&x+size<=layout.side&&y+size<=layout.side;
        const hit=movable.some(ob=>(ob.type==="pot"?Math.abs((ob.height||0)-height)<100:!height)&&x<ob.x+ob.width&&x+size>ob.x&&y<ob.y+ob.width&&y+size>ob.y);
        if(chosen?.x!==x||chosen?.y!==y)request=g.nonce();
        chosen=inside&&!hit?{x,y}:null;
        status.textContent=chosen?'位置可用':inside?'这里有别的物品，请换个空位。':'这个位置超出阳台边界。';
        ghost.hidden=false;ghost.classList.toggle('blocked',!chosen);
        ghost.style.cssText=position({x,y,width:size},layout.side);
        submit.disabled=!chosen;
      };
      let x=0,y=0,pointer=null;
      const drag=event=>{
        const r=plot.getBoundingClientRect();
        const limit=layout.side-size;
        x=Math.min(limit,Math.max(0,Math.round((event.clientX-r.left)*layout.side/r.width-size/2)));
        y=Math.min(limit,Math.max(0,Math.round((event.clientY-r.top)*layout.side/r.height-size/2)));
        update(x,y);
      };
      plot.addEventListener("pointerdown",event=>{
        if(busy||pointer!==null||event.button!==0)return;
        pointer=event.pointerId;plot.setPointerCapture(pointer);drag(event);
      });
      plot.addEventListener("pointermove",event=>{if(event.pointerId===pointer)drag(event);});
      for(const type of ["pointerup","pointercancel","lostpointercapture"]){
        plot.addEventListener(type,event=>{
          if(event.pointerId!==pointer)return;
          if(type==="pointerup")drag(event);
          pointer=null;
        });
      }
      plot.addEventListener('keydown',event=>{
        const steps={ArrowLeft:[-5,0],ArrowRight:[5,0],ArrowUp:[0,-5],ArrowDown:[0,5]};
        if(!steps[event.key]&&event.key!=='Enter')return;
        event.preventDefault();const [dx,dy]=steps[event.key]||[0,0];
        x=Math.max(0,x+dx);y=Math.max(0,y+dy);update(x,y);
      });
    });
}
function visitorObject(g,d,object){
  const target_id=d.player_id;
  const relation=d.relationship;
  const friends=d.interaction?.friend??(relation==='friends');
  const limits=d.interaction||{};
  if(object.type==='pot'){
    const rows=d.plants.filter(plant=>plant.pot_id===object.id);
    g.show('邻居的花盆',!rows.length?g.notice('这个花盆还没有种植。'):rows.map(plant=>'<article class="card"><h3>'+g.esc(plant.name)+'</h3><p>'+g.esc(plantStage(plant))+' · 水分 '+g.num(plant.water)+'% · '+plant.flower_count+' 朵花</p>'+cropCopies(plant)+
      (plant.problems?.length?g.notice('病虫害：'+plant.problems.map(problem=>problem.name).join('、')):'')+
      (plant.final_bloom_note?g.notice(plant.final_bloom_note):'')+
      (plant.seed_pods?.length?g.notice('结籽中 '+plant.ripening_pod_count+' 个 · 可采种 '+plant.ripe_pod_count+' 个')+
        plant.seed_pods.map((pod,i)=>g.notice('种荚 '+(i+1)+' · '+pod.status_label+' · '+pod.progress_percent+'%')).join(''):'')+
      (g.readonly?'':'<div class="row">'+
      g.button(limits.watered?.includes(plant.id)?'今天已浇过':plant.water>=75?'水分充足':'帮忙浇水',()=>g.simple('帮忙浇水','world_water_friend',{target_id,plant_id:plant.id},{note:'同一株每天最多一次。'}),{disabled:!friends||plant.water>=75||limits.watered?.includes(plant.id)})+
      g.button(limits.already_picked?'摘花冷却中':'摘一朵花',()=>g.simple('摘一朵花','world_steal_flower',{target_id,plant_id:plant.id},{confirm:'确认摘花',note:'每两花历日可摘一朵花，和摘菌分别计次。'}),{disabled:!friends||!plant.flower_count||limits.already_picked})+'</div>')+'</article>').join('')+
      (!friends?g.notice('成为好友后可以互助。'):''));
  }else if(object.type==='fungus'){
    const box=d.fungi.find(item=>item.box_id===object.id);
    const active=['mycelium','primordia','fruiting'].includes(box?.stage);
    const moisture=box?.moisture;
    const caption=box?.misted_today?'今天已补过水':active&&moisture!==undefined&&!box.can_mist?'水分充足':'帮忙补水';
    g.show('菌菇培养箱 #'+object.id+(box?.name?' · '+box.name:''),g.notice(box?.stage_label||'空箱')+g.notice('当前可采 '+g.num(box?.harvestable||0)+' 个')+cropCopies(box,true)+
      (moisture===undefined?'':g.notice('基质水分 '+g.num(moisture)+'%'))+
      g.button(caption,()=>g.simple('帮忙补水','world_mist_fungus_friend',{target_id,box_id:object.id},
        {note:'当前基质水分 '+g.num(moisture)+'%，帮忙补水最多补至 '+g.num(box.friend_mist_ceiling)+'%。每个培养箱每天最多帮忙一次。',
         onSuccess:()=>visitorObject(g,d,object)}),{disabled:!friends||!box?.can_mist})+
      g.button(limits.already_picked_fungus?'摘菌冷却中':'摘一个菌菇',()=>g.simple('摘一个菌菇','world_steal_fungus',{target_id,box_id:object.id},{confirm:'确认摘菌',note:'每两花历日可摘一个菌菇，和摘花分别计次。'}),{disabled:!friends||!box?.harvestable||limits.already_picked_fungus})+
      (!friends?g.notice('成为好友后可以互助。'):''));
  }else{
    const canTopUp=d.bee_sugar_feed_capacity>0;
    g.show('邻居的蜂箱',g.button(d.bees_active&&!canTopUp?'续糖会超过上限':'帮忙喂蜂',
      ()=>g.simple('帮忙喂蜂','world_feed_friend',{target_id},{note:'消耗自己背包中 1 份养蜂糖，给好友续 5 花历日。最多储备 30 花历日。'}),
      {disabled:!friends||!d.bees_active||!canTopUp}));
  }
}
