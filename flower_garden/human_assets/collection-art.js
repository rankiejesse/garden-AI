import {medalArt} from './award-art.js';
import {collectionBloom,fungusArt,diagnosisArt} from './scene-art.js';
import {floralArt} from './florist-art.js';

const motifs={'单瓣':0,'半重瓣':1,'重瓣':2,'无香':3,'淡香':4,'清甜':5,'浓香':6};
const seasonal={
  春信:['daisy','淡粉'],晴昼:['zinnia','珊瑚红'],桂月:['marigold','琥珀'],初雪:['calendula','乳白']
};
const motif=slot=>'<span class="catalog-motif" style="--catalog-tile:'+(slot%4)*100/3+'% '+Math.floor(slot/4)*100+'%"></span>';

export function catalogIllustration(key,item,data,large=false){
  const source=()=>{
    if(key==='flowers')return collectionBloom(item.species_id,item.colors?.entries?.[0]?.color);
    if(key==='colors'||key==='rare_colors')return collectionBloom(item.species_id,item.color);
    if(key==='fungi')return fungusArt({...item,stage:'ripe'});
    if(key==='issues')return diagnosisArt(item.id);
    if(key==='bouquets')return floralArt('bouquet',data.recipes.find(recipe=>recipe.name===item),large);
    if(key==='seasonal_cultivars'&&Object.hasOwn(seasonal,item))return collectionBloom(...seasonal[item]);
    if((key==='forms'||key==='scents')&&Object.hasOwn(motifs,item))return motif(motifs[item]);
    if(key==='orders')return motif(7);
    if(key==='shows')return '<img src="/garden-assets/balcony-workshop.webp" alt="">';
    if(key==='medals')return medalArt(item);
    return '';
  };
  const art=source();
  return art?'<span class="catalog-illustration'+(large?' large':'')+'" aria-hidden="true">'+art+'</span>':'';
}
