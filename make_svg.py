"""Gera um SVG de uma UF com cada município como <path> separado.

Uso: python3 make_svg.py <malha.geojson> <saida.svg> "<título>" [nomes.json]

Aceita dois formatos de GeoJSON:
- geodata-br: properties {"id": "2500106", "name": "Água Branca"}
- API de malhas do IBGE (v3): properties {"codarea": "2500106"}, sem nome.
  Nesse caso, passe como 4º argumento o JSON da API de localidades do IBGE
  (/api/v1/localidades/estados/{UF}/municipios), de onde vêm os nomes.
"""
import json, math, sys, html

src, dst, title = sys.argv[1], sys.argv[2], sys.argv[3]
names_src = sys.argv[4] if len(sys.argv) > 4 else None
W = 1200  # largura alvo em px
PAD = 10

data = json.load(open(src, encoding="utf-8"))
feats = data["features"]

names = {}
if names_src:
    names = {str(m["id"]): m["nome"] for m in json.load(open(names_src, encoding="utf-8"))}
for f in feats:
    p = f["properties"]
    p["id"] = str(p.get("id") or p.get("codarea"))
    p["name"] = names.get(p["id"]) or p.get("name") or p["id"]

def rings(geom):
    if geom["type"] == "Polygon":
        return [geom["coordinates"]]
    return geom["coordinates"]

lons, lats = [], []
for f in feats:
    for poly in rings(f["geometry"]):
        for ring in poly:
            for x, y in ring:
                lons.append(x); lats.append(y)
minx, maxx, miny, maxy = min(lons), max(lons), min(lats), max(lats)
k = math.cos(math.radians((miny + maxy) / 2))  # correção de aspecto
sx = (W - 2 * PAD) / ((maxx - minx) * k)
H = round((maxy - miny) * sx + 2 * PAD)

def pt(x, y):
    return ((x - minx) * k * sx + PAD, (maxy - y) * sx + PAD)

out = [f'<?xml version="1.0" encoding="UTF-8"?>',
       f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
       f'<title>{html.escape(title)}</title>',
       '<style>.mun{fill:#e8eef3;stroke:#4a5a68;stroke-width:0.6;stroke-linejoin:round}.mun:hover{fill:#9fc1dd}</style>',
       '<g id="municipios">']
for f in sorted(feats, key=lambda f: f["properties"]["name"]):
    p = f["properties"]
    d = []
    for poly in rings(f["geometry"]):
        for ring in poly:
            pts = [pt(x, y) for x, y in ring]
            d.append("M" + "L".join(f"{a:.1f},{b:.1f}" for a, b in pts) + "Z")
    name = html.escape(p["name"])
    out.append(f'<path id="m{p["id"]}" class="mun" data-nome="{name}" d="{"".join(d)}"><title>{name}</title></path>')
out += ['</g>', '</svg>']
open(dst, "w", encoding="utf-8").write("\n".join(out))
print(len(feats), "municípios;", W, "x", H)
