const colors={
  橙黄:'#e28d25',金黄:'#ebb824',柠檬黄:'#f2d943',乳白:'#f4e9d3',桃红:'#de527f',
  橘红:'#e65b38',白色:'#fcf9ef',紫红:'#9c397f',青柠绿:'#a7c860',粉红:'#db74a3',
  玫红:'#c43f77',淡粉:'#f2b9cd',焦糖橙:'#bd6934',黑樱桃:'#611d39',绯红:'#d64259',
  亮橙:'#ef7f24',杏黄:'#ecb45b',铜红:'#a64d36',鹅黄:'#f5d975',正红:'#c82f40',
  翡翠绿:'#4c9c69',紫色:'#8758ae',淡紫:'#b498cf',珊瑚粉:'#e88080',蓝紫:'#6e66b5',
  墨黑:'#302035',香槟:'#ead0a8',铜橙:'#bd743b',绿玉:'#82af77',深紫:'#59347c',
  紫灰:'#987d9c',黑丝绒:'#482237',杏橙:'#e8a96d',烟紫:'#947291',蓝色:'#668bc5',
  青绿:'#76ad8e',纯白:'#fffdf6',淡黄:'#f8e6a6',青瓷:'#aec9ae',夜皇后:'#4a274d',
  墨蓝:'#384077',奶黄:'#f6df97',橘黄:'#eb9634',蓝雪:'#9ebcdd',深红:'#95253d',
  珊瑚红:'#d95854',琥珀:'#bd722b'
};
const special={
  琥珀镶边:['#edbf52','#a95929','rim'],酒红镶边:['#f5c3d4','#7b2647','rim'],
  草莓雪:['#faf5eb','#d85879','tips'],蜜桃双色:['#f4c785','#d96570','gradient'],
  红白斑:['#cf4968','#fff4e3','spots'],星纹粉:['#df7fa7','#fff3e4','star'],
  夜空斑:['#4b3f94','#f5eaf4','speckles'],鲑粉镶边:['#f4beac','#cf635d','rim'],
  胭脂边:['#efbec7','#bc3556','rim'],双色日落:['#f3c45a','#d64240','gradient'],
  双色渐变:['#f6c397','#c04570','gradient'],奶油镶边:['#dc8bac','#fff4cd','rim'],
  星空渐变:['#565bac','#a4c5e9','gradient'],粉尖:['#fffaf1','#de89ab','tips'],
  火焰纹:['#e8b54b','#c43338','flame'],橘心:['#faf0c6','#e97c34','center'],
  粉冠:['#faeecc','#e48e9b','center'],霜边:['#b84980','#faf0eb','rim']
};
export function flowerPigment(color){
  if(Object.hasOwn(special,color))return special[color];
  if(Object.hasOwn(colors,color))return [colors[color]];
  return [];
}
