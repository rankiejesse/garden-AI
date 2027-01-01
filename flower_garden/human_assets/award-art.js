const medalSlots={'金奖':0,'银奖':1,'铜奖':2};
const entries=[
  ['经营',3,'enterprise'],['种植',4,'growing'],['技术',5,'making'],
  ['社交',6,'friends'],['江湖',7,'mischief'],['纪念与隐藏',8,'memorial'],['图鉴',null,'catalog'],
];
export const badgeCategories=entries;
const icon=(index,style='')=>'<span aria-hidden="true" class="award-art '+style+'" style="--award-tile:'+
  (index%3)*50+'% '+Math.floor(index/3)*50+'%"></span>';
export const medalArt=name=>Object.hasOwn(medalSlots,name)?icon(medalSlots[name],'medal-art'):'';
export const categoryArt=group=>{
  const entry=entries.find(row=>row[0]===group);
  if(!entry)return '';
  return entry[1]===null?'<img class="award-art" src="/garden-assets/balcony-breeding.webp" alt="">':icon(entry[1]);
};
