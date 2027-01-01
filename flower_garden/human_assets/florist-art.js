import {collectionBloom, fungusArt} from './scene-art.js';

const designs=[
  'single_statement','spring_meadow','sunny_day','pink_cloud','rose_classic','lavender_dream',
  'white_moonlight','summer_breeze','autumn_gold','winter_fragrance','hydrangea_cloud','florist_mix'
];
const motif=index=>'<span class="florist-motif" style="--florist-tile:'+
  ((index%4)*100/3)+'% '+(Math.floor(index/4)*100/3)+'%"></span>';

export function floralArt(kind,item={},large=false){
  const flower=()=>collectionBloom(item.species_id,item.color);
  const images={
    bouquet:()=>motif(Math.max(0,designs.includes(item.recipe_id)?designs.indexOf(item.recipe_id):11)),
    flower,
    dried:()=>motif(12)+flower(),
    keepsake:()=>motif(13),
    honey:()=>motif(14),
    specimen:()=>motif(15)+fungusArt({...item,stage:'ripe'}),
  };
  if(!Object.hasOwn(images,kind))return '';
  return '<span class="floral-art floral-'+kind+(large?' large':'')+'" aria-hidden="true">'+images[kind]()+'</span>';
}
