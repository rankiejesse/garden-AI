// Each row lists the nine products in its matching 3×3 shop-items WebP atlas.
const sheets = [
  ["seed_marigold", "seed_zinnia", "seed_cosmos", "seed_sunflower_dwarf", "seed_daisy", "seed_calendula", "seed_snapdragon", "seed_celosia", "seed_balsam"],
  ["seed_impatiens", "seed_petunia", "seed_begonia", "seed_african_daisy", "seed_lavender", "seed_geranium", "seed_chrysanthemum", "seed_rose", "seed_mini_rose"],
  ["seed_hydrangea", "seed_jasmine", "seed_gardenia", "seed_tulip", "seed_hyacinth", "seed_narcissus", "seed_freesia", "seed_cyclamen", "plant_labels"],
  ["pot_small", "pot_medium", "pot_large", "pot_hanging", "soil_basic", "soil_seedling", "soil_acid", "soil_cactus", "perlite"],
  ["shears", "pollination_brush", "seed_trait_analyzer", "seed_trait_reagent", "watering_can", "spray_bottle", "soil_meter", "seedling_tray", "seedling_dome"],
  ["nutrient_balanced", "nutrient_bloom", "fertilizer_slow", "fertilizer_bloom", "fertilizer_iron", "fungicide_sulfur", "fungicide_bio", "fungicide_copper", "biofungicide_trichoderma"],
  ["insecticidal_soap", "miticide_soap", "preventive_horticultural_oil", "preventive_soil_bio", "sticky_traps", "trellis_small", "trellis_large", "plant_stakes", "shade_cloth"],
  ["frost_cover", "insect_net", "water_tank_3l", "water_tank_8l", "water_tank_20l", "water_tank_50l", "drip_kit", "beehive", "bee_sugar"],
  ["bee_queen", "fungus_box", "fungus_bag_fly_agaric", "fungus_bag_glow_mycena", "fungus_bag_blue_pinkgill", "fungus_bag_hairy_cup", "fungus_bag_violet_coral", "fungus_fresh_cover", "fungus_meter"],
  ["fungus_humidifier", "fungus_thermostat", "fungus_fan", "fungus_shade", "sketch_album", "sketch_frame", "permanent_cottage", "balcony_expansion_1", "balcony_expansion_2"],
];

export const productSprites = new Map(sheets.flatMap((items,sheet)=>
  items.map((id,index)=>[id,{sheet,x:index%3*50,y:Math.floor(index/3)*50}])));
