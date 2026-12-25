"""Potting-medium health and crop rotation helpers."""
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

def family_for(species_id):
    return FAMILY_BY_SPECIES.get(species_id, "unknown")

def soil_condition(soil):
    """A transparent gameplay score; raw chemistry values remain available."""
    ph = float(soil["ph"])
    ph_score = max(0.0, 100.0-abs(ph-6.2)*18)
    drainage = float(soil["drainage"])
    aeration = float(soil["aeration"])
    salinity = float(soil["salinity"])
    disease = float(soil["disease_load"])
    score = ph_score*.2 + drainage*.18 + aeration*.18 + float(soil["organic_matter"])*.12
    score += (100-salinity)*.16 + (100-disease)*.16
    return round(max(0,min(100,score)),2)

def rotation_advice(conn, pot_id, next_species_id):
    family = family_for(next_species_id)
    previous = conn.execute(
        "SELECT crop_family,created_at FROM soil_history WHERE pot_id=? AND event_type='crop_planted' ORDER BY id DESC LIMIT 3",
        (pot_id,)).fetchall()
    same_family = [dict(row) for row in previous if row["crop_family"] == family]
    if same_family:
        return {"recommended":False,"risk":"high","reason":"该花盆近期连续种植同科植物，病原与养分偏耗风险较高。","next_family":family}
    if previous:
        return {"recommended":True,"risk":"low","reason":"与最近记录的科属不同，可作为轮作选择；仍需检查土壤状态。","next_family":family}
    return {"recommended":True,"risk":"unknown","reason":"暂无轮作历史，首次种植不作风险推断。","next_family":family}

def record_soil_event(conn, pot_id, plant_id, species_id, event_type, detail, volume_l=0):
    conn.execute("""INSERT INTO soil_history(pot_id,plant_id,crop_family,event_type,volume_l,detail,created_at)
                    VALUES(?,?,?,?,?,?,?)""",
                 (pot_id,plant_id,family_for(species_id),event_type,float(volume_l),detail,
                  datetime.now(timezone.utc).isoformat()))
