"""Persistent potting-medium chemistry, species suitability and crop rotation."""
from datetime import datetime, timezone

FAMILY_BY_SPECIES = {
    "marigold":"asteraceae","zinnia":"asteraceae","cosmos":"asteraceae",
    "sunflower_dwarf":"asteraceae","daisy":"asteraceae","calendula":"asteraceae",
    "snapdragon":"plantaginaceae","celosia":"amaranthaceae",
    "balsam":"balsaminaceae","impatiens":"balsaminaceae",
    "petunia":"solanaceae","geranium":"geraniaceae","begonia":"begoniaceae",
    "african_daisy":"asteraceae","chrysanthemum":"asteraceae",
    "lavender":"lamiaceae","rose":"rosaceae","mini_rose":"rosaceae",
    "hydrangea":"hydrangeaceae","jasmine":"oleaceae","gardenia":"rubiaceae",
    "tulip":"liliaceae","hyacinth":"asparagaceae","narcissus":"amaryllidaceae",
    "freesia":"iridaceae","cyclamen":"primulaceae"
}

# Gameplay targets; species-level exceptions are explicit rather than inferred from family.
PH_TARGETS = {
    "lavender":(6.5,7.5),"hydrangea":(5.2,6.2),"gardenia":(5.0,6.0),
    "azalea":(4.8,5.8),"cyclamen":(5.8,6.8),"tulip":(6.0,7.0),
    "rose":(6.0,6.8),"mini_rose":(6.0,6.8)
}
DRAINAGE_TARGETS = {"lavender":(75,95),"hydrangea":(45,70),"gardenia":(55,75),
                    "balsam":(45,70),"impatiens":(45,70),"cyclamen":(60,80)}
NUTRIENT_WEIGHTS = {
    "marigold":(.35,.25,.40),"zinnia":(.35,.25,.40),"cosmos":(.30,.25,.45),
    "sunflower_dwarf":(.40,.25,.35),"rose":(.35,.25,.40),"mini_rose":(.35,.25,.40),
    "hydrangea":(.30,.25,.45),"lavender":(.25,.30,.45)
}

SOIL_PROFILES = {
    "soil_basic":{"name":"通用营养土","ph":6.5,"organic_matter":35,"drainage":65,"aeration":65,
                  "nitrogen":65,"phosphorus":55,"potassium":60,"salinity":5,"disease_load":0},
    "soil_acid":{"name":"酸性植物基质","ph":5.4,"organic_matter":42,"drainage":60,"aeration":62,
                 "nitrogen":48,"phosphorus":52,"potassium":48,"salinity":4,"disease_load":0},
    "soil_cactus":{"name":"高排水颗粒基质","ph":6.3,"organic_matter":12,"drainage":92,"aeration":90,
                   "nitrogen":22,"phosphorus":28,"potassium":30,"salinity":2,"disease_load":0}
}

def family_for(species_id):
    return FAMILY_BY_SPECIES.get(species_id, "unknown")

def species_ph_range(species_id):
    return PH_TARGETS.get(species_id,(5.8,6.8))

def species_drainage_range(species_id):
    return DRAINAGE_TARGETS.get(species_id,(55,80))

def soil_condition(soil):
    """Overall soil quality score, including chemistry and nutrient reserves."""
    ph=float(soil["ph"])
    ph_score=max(0.0,100.0-abs(ph-6.3)*20)
    drainage=float(soil["drainage"])
    aeration=float(soil["aeration"])
    organic=float(soil["organic_matter"])
    salinity=float(soil["salinity"])
    disease=float(soil["disease_load"])
    n_avg=sum(float(soil[k]) if k in soil.keys() else 50 for k in ("nitrogen","phosphorus","potassium"))/3
    score=ph_score*.16+drainage*.14+aeration*.14+organic*.10
    score+=(100-salinity)*.14+(100-disease)*.14+n_avg*.18
    return round(max(0,min(100,score)),2)

def iron_risk(batch, species_id):
    available = (float(dict(batch).get("iron", 0)) or 2.0) * max(.1, 1-max(0, float(batch["ph"])-6.2)*.35)
    need = 2.5 if species_id in {"gardenia", "hydrangea"} else 1.4
    return max(0.0, 1-available/need)


def soil_suitability(soil,species_id):
    """Species-aware 0..1 suitability from pH, drainage, air, NPK, salt and disease."""
    low,high=species_ph_range(species_id)
    ph=float(soil["ph"])
    ph_score=1.0 if low<=ph<=high else max(.15,1- min(abs(ph-low),abs(ph-high))*.22)
    dlow,dhigh=species_drainage_range(species_id)
    drainage=float(soil["drainage"])
    drainage_score=1.0 if dlow<=drainage<=dhigh else max(.2,1- min(abs(drainage-dlow),abs(drainage-dhigh))*.012)
    aeration_score=max(.2,min(1.0,float(soil["aeration"])/75))
    weights=NUTRIENT_WEIGHTS.get(species_id,(.34,.28,.38))
    npk=[float(soil[k]) for k in ("nitrogen","phosphorus","potassium")]
    nutrient_score=sum(v*w for v,w in zip(npk,weights))/100
    salt_score=max(.1,1-float(soil["salinity"])/115)
    disease_score=max(.1,1-float(soil["disease_load"])/110)
    return round(max(.05,min(1.0,ph_score*.22+drainage_score*.16+
        aeration_score*.12+nutrient_score*.25+salt_score*.12+disease_score*.13-iron_risk(soil,species_id)*.10)),4)

def rotation_advice(conn,pot_id,next_species_id):
    family=family_for(next_species_id)
    previous=conn.execute(
        "SELECT crop_family,created_at FROM soil_history WHERE pot_id=? AND event_type='crop_planted' ORDER BY id DESC LIMIT 3",
        (pot_id,)).fetchall()
    same=[dict(row) for row in previous if row["crop_family"]==family]
    if same:
        return {"recommended":False,"risk":"high","reason":"该花盆近期连续种植同科植物，病原与养分偏耗风险较高。","next_family":family}
    if previous:
        return {"recommended":True,"risk":"low","reason":"与最近记录的科属不同，可作为轮作选择；仍需检查土壤状态。","next_family":family}
    return {"recommended":True,"risk":"unknown","reason":"暂无轮作历史，首次种植不作风险推断。","next_family":family}

def record_soil_event(conn,pot_id,plant_id,species_id,event_type,detail,volume_l=0):
    conn.execute("""INSERT INTO soil_history(pot_id,plant_id,crop_family,event_type,volume_l,detail,created_at)
                    VALUES(?,?,?,?,?,?,?)""",
                 (pot_id,plant_id,family_for(species_id),event_type,float(volume_l),
                  detail,datetime.now(timezone.utc).isoformat()))

def blend_soil_batch(conn,pot,soil_item_id,volume_l):
    """Add a purchased substrate to a pot and volume-weight its measurable properties."""
    profile=dict(SOIL_PROFILES[soil_item_id])
    old_volume=float(pot["soil_l"])
    new_volume=float(volume_l)
    total=old_volume+new_volume
    if total<=0:
        raise ValueError("土壤总体积必须大于零")
    batch=conn.execute("SELECT * FROM soil_batches WHERE id=?",(pot["soil_batch_id"],)).fetchone() if pot["soil_batch_id"] else None
    if batch:
        for key in ("ph","organic_matter","drainage","aeration","nitrogen","phosphorus","potassium","salinity","disease_load"):
            profile[key]=(float(batch[key])*old_volume+profile[key]*new_volume)/total
        conn.execute("""UPDATE soil_batches SET name=?,volume_l=?,ph=?,organic_matter=?,drainage=?,aeration=?,
            nitrogen=?,phosphorus=?,potassium=?,salinity=?,disease_load=?,iron=? WHERE id=?""",
            (f"{batch['name']} + {profile['name']}",total,profile["ph"],profile["organic_matter"],
             profile["drainage"],profile["aeration"],profile["nitrogen"],profile["phosphorus"],
             profile["potassium"],profile["salinity"],profile["disease_load"],
             ((batch["iron"] or 2)*old_volume+2*new_volume)/total,batch["id"]))
        batch_id=batch["id"]
    else:
        cur=conn.execute("""INSERT INTO soil_batches(name,volume_l,ph,organic_matter,drainage,aeration,
            nitrogen,phosphorus,potassium,salinity,disease_load,created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (profile["name"],new_volume,profile["ph"],profile["organic_matter"],profile["drainage"],
             profile["aeration"],profile["nitrogen"],profile["phosphorus"],profile["potassium"],
             profile["salinity"],profile["disease_load"],datetime.now(timezone.utc).isoformat()))
        batch_id=cur.lastrowid
    return batch_id
