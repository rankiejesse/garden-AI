"""Inert scene illustrations driven by each cultivation stage."""
from base64 import b64encode

from .fungi_catalog import FUNGI


def fungus_art(box, now):
    stage = box["stage"]
    spec = FUNGI.get(box.get("species"))
    night = (now.hour + 8) % 24 < 6 or (now.hour + 8) % 24 >= 19
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 100">',
        '<rect x="6" y="9" width="108" height="86" rx="11" fill="#eee6d5" stroke="#837559" stroke-width="3"/>',
        '<rect x="12" y="17" width="96" height="66" rx="6" fill="#7d6350"/>',
        '<path d="M12 71Q32 63 49 70T80 69T108 70V83H12Z" fill="#9e7c61"/>',
    ]
    if stage in {"mycelium", "rest", "spent", "contaminated"}:
        color = {"contaminated":"#527c59","spent":"#9b9482","rest":"#cec2a7"}.get(stage,"#ece6c9")
        for x, y in ((18,37),(45,49),(68,32),(86,54),(24,65)):
            parts.append(f'<path d="M{x} {y}l12 -8 9 5m-14 -2 2 -9m6 10 8 2" '
                         f'fill="none" stroke="{color}" stroke-width="2"/>')
    elif stage == "primordia":
        for x,y in ((31,50),(53,57),(72,44),(85,65)):
            parts.append(f'<ellipse cx="{x}" cy="{y}" rx="4" ry="6" fill="#d7cbb5"/>')
    elif spec and stage in {"fruiting","ripe","spores","decay"}:
        cap = min(21, max(5, box.get("cap_mm", 25) * .28))
        stem = min(46, max(10, box.get("stem_mm", 35) * .46))
        color = "#776559" if stage == "decay" else spec.color
        for x,y,scale in ((34,76,.65),(63,72,1),(89,76,.48)):
            width, height = cap * scale, stem * scale
            top = y - height
            if night and box.get("glow") and stage != "decay":
                parts.append(f'<circle cx="{x}" cy="{top:g}" r="{width+7:g}" fill="#b9ee88" opacity=".25"/>')
            if box.get("species") == "violet_coral":
                parts.append(f'<path d="M{x} {y}V{top:g}m0 7l-7 -12m7 14l7 -15m-7 20l-9 -8" '
                             f'stroke="{color}" stroke-width="4" fill="none" stroke-linecap="round"/>')
            else:
                parts.append(f'<path d="M{x} {y}Q{x-3} {top+9:g} {x} {top:g}" '
                             'fill="none" stroke="#e7dcc0" stroke-width="4"/>')
                if box.get("species") == "hairy_cup":
                    parts.append(f'<path d="M{x-width:g} {top-5:g}Q{x} {top+13:g} {x+width:g} {top-5:g}Z" fill="{color}"/>')
                else:
                    parts.append(f'<path d="M{x-width:g} {top:g}Q{x} {top-width*1.65:g} {x+width:g} {top:g}Z" fill="{color}"/>')
                if box.get("species") == "fly_agaric" and stage != "decay":
                    parts.append(f'<circle cx="{x-2}" cy="{top-3:g}" r="1.6" fill="#fff4de"/>')
        if stage == "spores":
            parts.extend(f'<circle cx="{x}" cy="{y}" r="1.35" fill="#f4e2b5" opacity=".66"/>'
                         for x,y in ((22,23),(47,29),(67,20),(92,27),(98,39),(42,38)))
    parts.append('</svg>')
    return b64encode("".join(parts).encode()).decode("ascii")
