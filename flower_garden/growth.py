"""Visual growth descriptions and per-plant viewing snapshots."""
from html import escape
from math import cos, sin, pi

from .catalog import SPECIES

# Broad flower forms determine the illustration.
FORMS = {
    "spike": ("lavender","snapdragon","celosia","hyacinth","freesia","narcissus"),
    "cluster": ("hydrangea","geranium","jasmine"),
    "cup": ("tulip","rose","mini_rose","gardenia","begonia","cyclamen"),
    "daisy": ("marigold","zinnia","cosmos","sunflower_dwarf","daisy","calendula",
              "african_daisy","chrysanthemum"),
}
COLORS = {"粉红":"#df849e","淡粉":"#efbac7","正红":"#c54551","白色":"#f8f1df",
          "纯白":"#f8f1df","乳白":"#f5e6c8","金黄":"#efb938","橙黄":"#e99a38",
          "蓝紫":"#8175bb","淡紫":"#ad91cf","烟紫":"#8e759f","蓝色":"#719fd1",
          "紫色":"#9466b5","紫红":"#a74774","绯红":"#d45060"}


def describe(p, color):
    stage = p["stage"]
    form = next((k for k,v in FORMS.items() if p["species_id"] in v), "cup")
    if not p["alive"]:
        scene = "植株已枯萎"
    elif stage == "dormancy":
        scene = "地上部分生长缓慢，植株正在休眠"
    elif stage == "flowering":
        scene = {"spike":"花穗逐渐展开","cluster":"花团舒展开来","cup":"花瓣向外舒展","daisy":"花心与花瓣舒展开来"}[form]
    else:
        scene = {"germination":"嫩芽正冒出","seedling":"子叶与幼叶舒展","vegetative":"枝叶继续生长",
                 "bud":"花苞正在形成","post_flowering":"花后恢复","senescence":"老叶逐渐泛黄"}.get(stage,"枝叶生长中")
    symptoms = []
    if p["alive"]:
        if p["water"] < 25: symptoms.append("叶片可能因缺水下垂")
        if p["nutrients"] < 25: symptoms.append("营养不足，叶色可能变浅")
        if p["health"] < 60: symptoms.append("植株状态较弱，注意检查病虫害")
    age=float(p["age_hours"]) if "age_hours" in p.keys() else 0
    maturity=24*SPECIES[p["species_id"]]["days_to_maturity"]
    return dict(stage=stage,description=scene,color=color,form=form,
                growth_percent=round(min(100,age/maturity*100),1),
                hours_to_first_bloom=round(max(0,maturity-age),1) if p["alive"] else None,
                height_cm=round(p["height_cm"],2),leaves=p["leaf_count"],
                branches=p["branch_count"],flowers=p["flower_count"],symptoms=symptoms)


def snapshot(c,p,color,now):
    import json
    current=describe(p,color)
    row=c.execute("SELECT data FROM growth_views WHERE plant_id=?",(p["id"],)).fetchone()
    previous=json.loads(row["data"]) if row else None
    changes=[]
    if previous:
        if previous["stage"]!=current["stage"]:
            changes.append(current["description"])
        for key,label,unit in [("height_cm","株高"," cm"),("leaves","叶片","片"),
                               ("branches","枝条","条"),("flowers","留花","朵")]:
            delta=round(current[key]-previous[key],2)
            if delta:
                changes.append(f"{label} {'增加' if delta>0 else '减少'} {abs(delta):g}{unit}")
    c.execute("""INSERT INTO growth_views VALUES(?,?,?) ON CONFLICT(plant_id)
        DO UPDATE SET data=excluded.data, viewed_at=excluded.viewed_at""",
        (p["id"],json.dumps(current,ensure_ascii=False),now.isoformat()))
    return dict(current,changes=changes,first_view=previous is None)


def illustration(p,color, *, include_pot=True, pot_item=None):
    """Small SVG, generated from saved state. No scripts or external assets."""
    form=describe(p,color)["form"]
    stage=p["stage"]; alive=p["alive"]
    height=max(12,min(91,20+float(p["height_cm"])*1.2))
    top=126-height
    wilt=p["water"]<25
    leaf="#b4a16b" if not alive or stage=="senescence" else "#77934f"
    petal=COLORS.get(color,"#d998af")
    young = alive and stage in {"seed","germination","germinating","seedling"}
    viewport = "27 65 86 90" if pot_item and young else "12 9 116 146" if pot_item else "0 0 140 155"
    parts=[f'<svg viewBox="{viewport}" role="img" aria-label="植株生长示意图" xmlns="http://www.w3.org/2000/svg">']
    if include_pot:
        body, rim = {"pot_small":("#82977a","#566f55"),"pot_large":("#bab0a3","#84796e"),
                     "pot_hanging":("#bfa074","#91704c")}.get(pot_item,("#bf7959","#a9644a"))
        parts.extend([f'<path d="M45 119L51 146Q70 156 89 146L95 119Z" fill="{body}"/>',
                      f'<ellipse cx="70" cy="119" rx="27" ry="7" fill="{rim}"/>',
                      '<ellipse cx="70" cy="118" rx="22" ry="4.6" fill="#775642"/>',
                      f'<path d="M44 120Q70 131 96 120Q94 130 70 130Q46 130 44 120Z" fill="{rim}"/>'])
    if stage == "seed":
        parts.append('<ellipse cx="70" cy="118" rx="16" ry="5" fill="#8f6e55"/>'
                     '<ellipse cx="70" cy="115" rx="5" ry="2.5" fill="#d9b678"/>')
        return "".join(parts) + "</svg>"
    if alive and stage in {"germination", "germinating", "seedling"}:
        top = min(113, max(81, top))
        if pot_item:
            top = 117 - (15 if stage != "seedling" else min(33,22 + float(p["height_cm"])*2))
        parts.append(f'<path d="M70 122Q68 110 70 {top:g}" fill="none" stroke="#52734a" stroke-width="3"/>'
                     f'<ellipse cx="62" cy="{top+3:g}" rx="8" ry="4" fill="#8baa66"/>'
                     f'<ellipse cx="77" cy="{top:g}" rx="8" ry="4" fill="#779b55"/>')
        if pot_item and stage == "seedling" and p["leaf_count"] > 2:
            parts.append(f'<path d="M70 {top+6:g}Q75 {top-12:g} 87 {top-10:g}Q83 {top+2:g} 70 {top+6:g}Z" fill="#527e4c"/>')
        return "".join(parts) + "</svg>"
    if stage == "dormancy":
        leaf = "#aa875f"
    if not alive:
        top = max(77, top)
    parts.append(f'<path d="M70 123 Q{60 if wilt else 72} {(top+123)/2:g} 70 {top:g}" fill="none" stroke="#52734a" stroke-width="3"/>')
    leaves = min(3, int(p["leaf_count"])) if not alive or stage=="dormancy" else min(10,max(1,int(p["leaf_count"])))
    for i in range(leaves):
        y=119-(i+1)*max(1,(119-top)/12)
        side=-1 if i%2 else 1
        parts.append(f'<ellipse cx="{70+side*11}" cy="{y:g}" rx="13" ry="5" fill="{leaf}" transform="rotate({side*(-25 if not wilt else 35)} {70+side*11} {y:g})"/>')
    if alive and stage=="bud":
        parts.append(f'<ellipse cx="70" cy="{top:g}" rx="6" ry="9" fill="#8caa65"/>')
    elif alive and stage=="flowering" and p["flower_count"]:
        if form=="spike":
            for i in range(7):
                parts.append(f'<ellipse cx="{70+(-1 if i%2 else 1)*4}" cy="{top-13+i*4:g}" rx="6" ry="5" fill="{petal}"/>')
        elif form=="cluster":
            for i in range(9):
                x=70+12*cos(i*2*pi/9);y=top+9*sin(i*2*pi/9)
                parts.append(f'<circle cx="{x:g}" cy="{y:g}" r="7" fill="{petal}" stroke="#fff" stroke-width=".6"/>')
        elif form=="cup":
            parts.append(f'<path d="M54 {top-12:g} Q70 {top+23:g} 86 {top-12:g} Q77 {top-18:g} 70 {top-9:g} Q62 {top-18:g} 54 {top-12:g}" fill="{petal}"/>')
        else:
            for i in range(8):
                x=70+11*cos(i*pi/4);y=top+11*sin(i*pi/4)
                parts.append(f'<ellipse cx="{x:g}" cy="{y:g}" rx="6" ry="6" fill="{petal}"/>')
            parts.append(f'<circle cx="70" cy="{top:g}" r="6" fill="#d39b38"/>')
    parts.append('</svg>')
    return ''.join(parts)


def organ_limits(species):
    """Maximum branches, leaves and minimum days between growth increments."""
    if species in ("lavender","hyacinth","freesia"):
        return 16, 96, 10
    if species in ("rose","mini_rose","gardenia","jasmine","hydrangea"):
        return 24, 160, 12
    if species in ("tulip","narcissus","sunflower_dwarf"):
        return 4, 32, 10
    if SPECIES[species]["growth_type"]=="annual":
        return 8, 48, 5
    return 12, 80, 8
