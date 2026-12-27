"""Draws the birds in docs/screenshots: a feeder that does not exist, so no picture shows anybody's garden."""
import random
KINDS = {
 # body, belly, wing, head, cap/crest, mask, beak, tail, extras
 "Northern Cardinal": dict(body="#c62a26", belly="#d9443a", wing="#a02420", head="#cf2f29", crest="#c62a26", mask="#241615", beak="#f08a3c", big=True),
 "Blue Jay": dict(body="#5f8fd0", belly="#e9edf2", wing="#3f73bd", head="#6f9cd8", crest="#5587cb", mask=None, beak="#2b2d33", bars="#f4f6f8", collar="#23262d"),
 "Black-capped Chickadee": dict(body="#b9b3a6", belly="#eee3cf", wing="#7f8288", head="#f6f4ef", cap="#1f2023", bib="#1f2023", beak="#1c1c1e", small=True),
 "Tufted Titmouse": dict(body="#a5adb6", belly="#ece9e6", wing="#868f9a", head="#b0b8c0", crest="#99a2ac", beak="#33363b", flank="#e2b48d", small=True),
 "House Finch": dict(body="#a58e7c", belly="#e2d6c8", wing="#7c6a5c", head="#c9493f", bib="#cc5147", beak="#7a6a5b", streak="#8d7766", small=True),
 "American Goldfinch": dict(body="#f0c62b", belly="#f7dd6b", wing="#26262a", head="#f2ca30", cap="#1f1f23", beak="#e79a4d", bars="#f7f4ea", small=True),
 "Dark-eyed Junco": dict(body="#55585f", belly="#f1f0ee", wing="#474a51", head="#4a4d54", beak="#efb9a8", small=True),
 "Downy Woodpecker": dict(body="#26272b", belly="#f1ede4", wing="#1f2024", head="#f3f1ea", cap="#26272b", nape="#d2352f", beak="#3a3b40", spots="#f5f3ee"),
 "White-breasted Nuthatch": dict(body="#7d93ab", belly="#f3f1ec", wing="#5f748c", head="#f7f6f2", cap="#25282f", beak="#44484f", small=True),
 "Mourning Dove": dict(body="#c3a88d", belly="#dcc4ac", wing="#a58c74", head="#cdb298", beak="#5a4c42", spots="#4e4238", big=True, dove=True),
}
def bird(kind, x, y, s=1.0, flip=False, lean=0):
    k = KINDS[kind]; s *= .82 if k.get("small") else 1.08 if k.get("big") else 1
    g = [f'<g transform="translate({x},{y}) scale({-s if flip else s},{s}) rotate({lean})">']
    g.append('<path d="M-6 -4 L-10 44 M14 -4 L14 44" stroke="#5b4636" stroke-width="5" stroke-linecap="round"/>')
    g.append(f'<path d="M-92 -52 Q-150 -26 -196 6 L-178 22 Q-126 2 -74 -18 Z" fill="{k["wing"]}"/>')  # tail
    g.append(f'<path d="M-100 -46 C-86 -104 -10 -134 48 -118 C96 -104 96 -40 58 -12 C22 12 -58 8 -100 -46 Z" fill="{k["body"]}"/>')
    g.append(f'<path d="M86 -84 C94 -44 78 -14 40 0 C4 10 -44 4 -66 -16 C-14 -22 46 -38 86 -84 Z" fill="{k["belly"]}"/>')
    if k.get("flank"): g.append(f'<path d="M-40 -22 C-8 -20 24 -28 42 -44 C40 -16 0 -4 -40 -22 Z" fill="{k["flank"]}" opacity=".8"/>')
    if k.get("streak"): g += [f'<path d="M{a} {b} l-6 14" stroke="{k["streak"]}" stroke-width="4" stroke-linecap="round" opacity=".7"/>' for a,b in ((60,-52),(44,-38),(26,-28),(8,-24),(48,-18),(28,-10),(-10,-20))]
    g.append(f'<path d="M-96 -46 C-74 -98 -10 -112 30 -96 C22 -58 -30 -34 -134 -20 Z" fill="{k["wing"]}"/>')
    g += [f'<path d="M{-20-i*22} {-52+i*6} L{-70-i*18} {-32+i*4}" stroke="#000" stroke-opacity=".14" stroke-width="3.5" stroke-linecap="round"/>' for i in range(3)]
    if k.get("bars"): g += [f'<path d="M{a} {b} q-10 14 -26 20" stroke="{k["bars"]}" stroke-width="7" fill="none" stroke-linecap="round"/>' for a,b in ((14,-88),(-14,-80))]
    if k.get("spots"): g += [f'<circle cx="{a}" cy="{b}" r="5" fill="{k["spots"]}"/>' for a,b in ((-8,-80),(-32,-72),(-22,-58),(-52,-58),(-44,-44),(-72,-46))]
    if k.get("crest"): g.append(f'<path d="M46 -150 C34 -186 18 -198 -2 -206 C8 -180 12 -152 26 -122 Z" fill="{k["crest"]}"/>')
    g.append(f'<circle cx="62" cy="-126" r="{36 if k.get("dove") else 43}" fill="{k["head"]}"/>')
    if k.get("cap"): g.append(f'<path d="M20 -132 C20 -178 88 -186 103 -138 C78 -144 48 -142 20 -118 Z" fill="{k["cap"]}"/>')
    if k.get("nape"): g.append(f'<circle cx="28" cy="-146" r="11" fill="{k["nape"]}"/>')
    if k.get("bib"): g.append(f'<path d="M98 -112 C94 -92 74 -84 52 -86 C66 -98 80 -106 98 -112 Z" fill="{k["bib"]}"/>')
    if k.get("collar"): g.append(f'<path d="M24 -110 C40 -84 78 -78 98 -104" stroke="{k["collar"]}" stroke-width="7" fill="none" stroke-linecap="round"/>')
    if k.get("mask"): g.append(f'<path d="M78 -146 C96 -150 108 -138 108 -124 C106 -108 90 -100 78 -106 Z" fill="{k["mask"]}"/>')
    g.append(f'<path d="M100 -136 L{146 if not k.get("small") else 132} -122 L100 -108 Z" fill="{k["beak"]}"/><path d="M100 -122 L{144 if not k.get("small") else 130} -122" stroke="#000" stroke-opacity=".25" stroke-width="2"/>')
    g.append('<circle cx="76" cy="-134" r="6.5" fill="#111"/><circle cx="78" cy="-136.5" r="2" fill="#fff"/></g>')
    return "".join(g)
SQUIRREL = lambda x, y, s=1: f'''<g transform="translate({x},{y}) scale({s})"><path d="M-70 20 C-190 0 -190 -190 -90 -210 C-20 -220 -10 -150 -60 -140 C-100 -130 -90 -60 -40 -30 Z" fill="#8f8478"/><path d="M-70 24 C-90 -60 -20 -120 40 -100 C80 -80 70 10 40 24 Z" fill="#9d8f80"/><path d="M30 20 C60 0 62 -60 40 -84 C10 -60 0 0 6 22 Z" fill="#e8ddcd"/><path d="M8 -112 C10 -160 60 -176 96 -140 C112 -124 100 -100 72 -96 C44 -92 12 -88 8 -112 Z" fill="#9d8f80"/><path d="M26 -152 L22 -186 L48 -162 Z" fill="#8a7d70"/><circle cx="66" cy="-136" r="6.5" fill="#111"/><path d="M40 -60 L78 -70" stroke="#8a7d70" stroke-width="15" stroke-linecap="round"/><ellipse cx="86" cy="-72" rx="10" ry="13" fill="#5b3f27"/></g>'''
def scene(seed, inside, hour=10):
    r = random.Random(seed); w, h = 1280, 720
    dawn = max(0, 1 - abs(hour - 12) / 6)
    sky = ("#f3d9b8", "#cfd9cf") if dawn < .45 else ("#cfe3ea", "#dfe9d6")
    blobs = "".join(f'<circle cx="{r.randrange(-50,1330)}" cy="{r.randrange(-40,560)}" r="{r.randrange(50,190)}" fill="{r.choice(["#7fa06a","#95b27c","#6b8f62","#a9bf8c","#58805a","#c3cf9e"])}" opacity="{r.uniform(.35,.8):.2f}"/>' for _ in range(34))
    seeds = "".join(f'<ellipse rx="{r.randrange(6,10)}" ry="{r.randrange(3,6)}" fill="{r.choice(["#2f2a26","#d9b87a","#e6cf9b","#6a5237","#c79a58"])}" transform="translate({r.randrange(170,1110)},{r.randrange(592,622)}) rotate({r.randrange(-30,30)})"/>' for _ in range(150))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}"><defs><linearGradient id="s" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{sky[0]}"/><stop offset="1" stop-color="{sky[1]}"/></linearGradient><filter id="b" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="26"/></filter><linearGradient id="w" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#c89a63"/><stop offset="1" stop-color="#9a6d3f"/></linearGradient></defs>
<rect width="{w}" height="{h}" fill="url(#s)"/><g filter="url(#b)">{blobs}<rect y="520" width="{w}" height="220" fill="#7c9a63"/></g>
<path d="M90 580 H1190 L1240 660 H40 Z" fill="url(#w)"/><path d="M150 588 H1130 L1150 628 H130 Z" fill="#8a6238"/>{seeds}{inside}<rect x="30" y="652" width="1220" height="40" rx="8" fill="#b5854f"/><rect x="30" y="652" width="1220" height="9" rx="4" fill="#d9ae78"/></svg>'''
