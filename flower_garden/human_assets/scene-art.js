import {growthAnchors} from './growth-anchors.js';
import {flowerPigment} from './flower-colors.js';
import {productSprites} from './shop-art.js';

const flowers=[
  'marigold','zinnia','cosmos','sunflower_dwarf','daisy','calendula',
  'snapdragon','celosia','balsam','impatiens','petunia','geranium',
  'begonia','african_daisy','chrysanthemum','lavender','rose','mini_rose',
  'hydrangea','jasmine','gardenia','tulip','hyacinth','narcissus','freesia','cyclamen'
];
// Stem tips for the more spread-out flower sprays in the bloom atlas.
const flowerSprays={
  mini_rose:[[39,25],[60,29]],geranium:[[40,26],[61,30]],cyclamen:[[40,22],[61,26]],
  freesia:[[45,29],[62,24]],jasmine:[[41,24],[61,26]],hydrangea:[[39,31],[60,32]],
};
const fungi=['fly_agaric','glow_mycena','blue_pinkgill','hairy_cup','violet_coral'];
const gear=['pot_small','pot_medium','pot_large','pot_hanging','fungus_box','beehive'];
const issues=['powdery_mildew','gray_mold','leaf_spot','root_rot','damping_off','aphids','spider_mites',
  'whiteflies','thrips','fungus_gnats'];
const part=['leaf','head','leaf','root','base','head','leaf','leaf','head','soil'];
const bodyScale={seed:0,germination:.27,germinating:.27,seedling:.5,vegetative:.92,bud:1,
  flowering:1,post_flowering:.96,dormancy:.42,senescence:.75,dead:.46};
const atlas=(sheet,index,columns,rows,kind,style='')=>{
  if(index<0)return '';
  const pos=(count,value)=>count>1?value*100/(count-1):0;
  return '<span aria-hidden="true" class="art-layer '+kind+'" style="--sheet:url(/garden-assets/scene-'+sheet+
    '.webp);--sheet-size:'+(columns*100)+'% '+(rows*100)+'%;--tile:'+pos(columns,index%columns)+'% '+
    pos(rows,Math.floor(index/columns))+'%;'+style+'"></span>';
};
export function diagnosisArt(id){
  return atlas('symptoms',issues.indexOf(id),4,3,'catalog-symptom');
}
const rims={
  pot_small:{x:50,y:35,width:39,height:11},
  pot_medium:{x:50,y:31,width:46,height:12},
  pot_large:{x:49,y:28,width:62,height:12},
  pot_hanging:{x:50,y:63,width:40,height:9},
};
export const potRim=item=>rims[item]||rims.pot_medium;
export function potAnchor(item){
  const {x,y,width,height}=potRim(item);
  return '--rim-x:'+x+'%;--rim-y:'+y+'%;--rim-width:'+width+'%;--rim-height:'+height+'%';
}
export function soilArt(substrate){
  const index=['loam','gritty','peat'].indexOf(substrate);
  return atlas('soil',index,3,2,'art-soil-surface');
}
export function hiveBees(active,raised){
  if(!active)return '';
  const count=Math.max(1,Math.min(5,Math.ceil(Number(raised||0)/2)));
  return Array.from({length:count},(_,i)=>atlas('soil',3+i%3,3,2,'art-bee',
    '--flight:'+i+';--angle:'+(i*137%360)+'deg')).join('');
}
export function deviceArt(item){
  if(item==='fungus_box')return atlas('fungi',5,3,2,'art-device');
  const model=gear.indexOf(item);
  if(model>=0)return atlas('gear',model,3,2,'art-device');
  if(item==='trellis_small')return atlas('extras',3,3,2,'art-device');
  if(item==='seedling_dome')return atlas('extras',4,3,2,'art-device');
  const sprite=productSprites.get(item);
  if(!sprite)return '';
  return '<span class="art-layer art-device" aria-hidden="true" style="--sheet:url(/garden-assets/shop-items-'+
    sprite.sheet+'.webp);--sheet-size:300% 300%;--tile:'+sprite.x+'% '+sprite.y+'%"></span>';
}
export function devicePicture(item){
  const art=deviceArt(item);
  return art?'<span class="device-picture" aria-hidden="true">'+art+'</span>':'';
}
function flowerHead(species,color,bud=false){
  const i=flowers.indexOf(species);
  if(i<0)return '';
  const core=i<24, columns=core?6:3, rows=core?4:2;
  const index=core?i:i-24+(bud?3:0);
  const sheet=bud?(core?'buds':'extras-growth'):(core?'blooms':'late');
  const path='/garden-assets/scene-'+sheet;
  const tile=(index%columns)*100/(columns-1)+'% '+Math.floor(index/columns)*100/(rows-1)+'%';
  const [primary,accent,pattern]=flowerPigment(color);
  const tone=primary?(
    Number.parseInt(primary.slice(1,3),16)+Number.parseInt(primary.slice(3,5),16)+Number.parseInt(primary.slice(5,7),16)
  )/3:127;
  return '<span aria-hidden="true" class="flower-head'+(bud?' closed':'')+'" style="'+
    '--head:url('+path+'.webp);--petals:url('+path+'-petals.webp);--core:url('+path+'-core.webp);'+
    (pattern==='rim'?'--rim:url('+path+'-rim.webp);':'')+
    '--head-size:'+columns*100+'% '+rows*100+'%;--head-tile:'+tile+';'+
    (primary?'--primary:'+primary+';--tone:'+(tone>193?'#fff':tone<95?'#21172a':'transparent')+
      ';--tone-mode:'+(tone>193?'screen':'multiply')+';--tone-strength:'+(tone>193?(tone-190)/175:tone<95?(95-tone)/150:0)+';':'')+
    (accent?'--accent:'+accent+';':'')+'">'+
    '<span class="bloom-core"></span><span class="bloom-petals"></span>'+
    (primary?'<span class="bloom-ink"></span><span class="bloom-tone"></span>':'')+
    (pattern?'<span class="bloom-pattern '+pattern+'"></span>':'')+'</span>';
}
export function cropCopies(item, fungus=false, night=false){
  const quantity=Math.max(0,Math.trunc(Number(fungus?item?.harvestable:item?.flower_count)||0));
  if(!quantity)return '';
  const graphic=fungus?fungusArt({...item,stage:'ripe'},night):flowerHead(item.species_id,item.color);
  if(!graphic)return '';
  return '<span class="crop-copies" role="img" aria-label="'+quantity+(fungus?' 个可采菌菇':' 朵鲜花')+'">'+
    ('<span class="crop-unit">'+graphic+'</span>').repeat(quantity)+'</span>';
}
export function collectionBloom(species,color){
  const head=flowerHead(species,color);
  return head?'<span class="collection-bloom" aria-hidden="true">'+head+'</span>':'';
}
export function plantArt(plant){
  const i=flowers.indexOf(plant.species_id);
  if(i<0)return '';
  const alive=plant.alive!==false&&plant.alive!==0;
  const stage=alive?plant.stage:'dead';
  const scale=bodyScale[stage]??.85;
  const condition=!alive?' dry':stage==='dormancy'||stage==='senescence'?' fading':
    plant.water<25?' wilt':plant.nutrients<25?' pale':'';
  const head=stage==='bud'||(stage==='flowering'&&plant.flower_count>0);
  const disease=(plant.problems||[]).map(problem=>{
    const id=issues.indexOf(problem.id);
    if(id<0)return '';
    const organ=part[id], location=organ==='head'&&!head?'leaf':organ;
    const strength=Math.max(.35,Math.min(1,Number(problem.severity||50)/85));
    return atlas('symptoms',id,4,3,'symptom at-'+location,'--strength:'+strength);
  }).join('');
  const stress=alive?(plant.water<25?atlas('symptoms',10,4,3,'symptom at-leaf','--strength:.72'):
    plant.water>85?atlas('symptoms',11,4,3,'symptom at-soil','--strength:.72'):''):'';
  const core=i<24, slot=core?i:i-24, columns=core?6:3, rows=core?4:2;
  const emerging=stage==='germination'||stage==='germinating';
  const sowing=(stage==='seed'||emerging)?
    atlas(core?'seeds':'extras-growth',slot,columns,rows,'art-sowing'):'';
  const juvenile=emerging||stage==='seedling';
  const leafSheet=core?(juvenile?'seedlings':'foliage'):'extras';
  const [rootX,rootGap]=growthAnchors[leafSheet][slot];
  const foliage=stage==='seed'?'':atlas(leafSheet,slot,columns,rows,'art-foliage',
    '--leaf-root-x:'+rootX+'%;--leaf-gap:'+rootGap+'%');
  const bloom=head?flowerHead(plant.species_id,plant.color,stage==='bud'):'';
  const tip=head?30:Math.max(63,100-32*scale);
  const branches=head&&stage==='flowering'?(flowerSprays[plant.species_id]||[]):[];
  const stem=stage==='seed'?'':'<svg aria-hidden="true" class="plant-connector" viewBox="0 0 100 100" preserveAspectRatio="none">'+
    '<path vector-effect="non-scaling-stroke" d="M50 100 Q'+(condition===' wilt'?39:53)+' 74 50 '+tip+'"/>'+
    branches.map(([x,y])=>'<path vector-effect="non-scaling-stroke" d="M50 83 Q'+x+' 55 '+x+' '+y+'"/>').join('')+'</svg>';
  return '<span class="plant-art'+condition+'" style="--plant-scale:'+scale+'">'+sowing+stem+foliage+bloom+stress+disease+'</span>';
}
export function fungusArt(box,night=false){
  const index=fungi.indexOf(box?.species);
  if(index<0||box.stage==='empty')return '';
  const stage=box.stage;
  const row={mycelium:0,primordia:1,fruiting:2,spores:3,decay:3,rest:0,spent:0,contaminated:0}[stage];
  const dim=['decay','rest','spent','contaminated'].includes(stage);
  const width=Math.min(1.25,Math.max(.62,Math.sqrt(Number(box.cap_mm||35)/35)));
  const height=Math.min(1.2,Math.max(.68,Math.sqrt(Number(box.stem_mm||42)/42)));
  const sheet=row===undefined?'fungi':'fungi-stages';
  const slot=row===undefined?index:row*5+index;
  const [rootX,gap]=growthAnchors[sheet][slot];
  const crop=atlas(sheet,slot,row===undefined?3:5,row===undefined?2:4,'art-mushroom');
  const glow=index===1&&night&&['fruiting','ripe','spores'].includes(stage);
  return '<span class="fungus-art'+(dim?' faded':'')+(glow?' luminous':'')+
    (stage==='contaminated'||box.contamination>=50?' contaminated':'')+'" style="--mushroom-width:'+width+';--mushroom-height:'+height+';--fungus-root-x:'+rootX+'%;--fungus-gap:'+gap+'%">'+crop+'</span>';
}
export function culturePicture(box,night=false){
  const crop=fungusArt(box,night);
  return '<span class="culture-assembly">'+deviceArt('fungus_box')+
    (crop?'<span class="culture-canopy">'+crop+'</span><span class="culture-lip">'+deviceArt('fungus_box')+'</span>':'')+'</span>';
}
