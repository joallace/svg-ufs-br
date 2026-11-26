"""Gera um SVG de uma UF com cada município como <path> separado.

Uso: python3 make_svg.py <malha.geojson> <saida.svg> "<título>" [nomes.json]
                         [--distritos distritos.geojson [--nomes-distritos distritos.json]]

Aceita três formatos de GeoJSON de municípios:
- geodata-br: properties {"id": "2500106", "name": "Água Branca"}
- API de malhas do IBGE (v3): properties {"codarea": "2500106"}, sem nome.
  Nesse caso, passe como 4º argumento o JSON da API de localidades do IBGE
  (/api/v1/localidades/estados/{UF}/municipios), de onde vêm os nomes.
- malhas do Censo 2022 (FTP do IBGE): properties {"CD_MUN", "NM_MUN"}.

Com --distritos, acrescenta a camada <g id="distritos"> por cima dos
municípios, com um <path> por distrito (properties CD_DIST, NM_DIST, CD_MUN,
como na malha de distritos do Censo 2022). --nomes-distritos recebe o JSON de
/api/v1/localidades/estados/{UF}/distritos; os nomes dele têm prioridade sobre
os da malha. O enquadramento é sempre calculado pelos municípios.
"""
import argparse, json, math, html

ap = argparse.ArgumentParser()
ap.add_argument("src")
ap.add_argument("dst")
ap.add_argument("title")
ap.add_argument("names_src", nargs="?")
ap.add_argument("--distritos")
ap.add_argument("--nomes-distritos")
args = ap.parse_args()

W = 1200  # largura alvo em px
PAD = 10

def load_names(path):
    if not path:
        return {}
    return {str(m["id"]): m["nome"] for m in json.load(open(path, encoding="utf-8"))}

feats = json.load(open(args.src, encoding="utf-8"))["features"]
names = load_names(args.names_src)
for f in feats:
    p = f["properties"]
    p["id"] = str(p.get("id") or p.get("codarea") or p.get("CD_MUN"))
    p["name"] = names.get(p["id"]) or p.get("name") or p.get("NM_MUN") or p["id"]

dists = []
if args.distritos:
    dists = json.load(open(args.distritos, encoding="utf-8"))["features"]
    dnames = load_names(args.nomes_distritos)
    for f in dists:
        p = f["properties"]
        p["id"] = str(p["CD_DIST"])
        p["mun"] = str(p["CD_MUN"])
        p["name"] = dnames.get(p["id"]) or p.get("NM_DIST") or p["id"]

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

def path_d(geom):
    d = []
    for poly in rings(geom):
        for ring in poly:
            pts = [pt(x, y) for x, y in ring]
            d.append("M" + "L".join(f"{a:.1f},{b:.1f}" for a, b in pts) + "Z")
    return "".join(d)

style = '.mun{fill:#e8eef3;stroke:#4a5a68;stroke-width:0.6;stroke-linejoin:round}.mun:hover{fill:#9fc1dd}'
if dists:
    style += '.dist{fill:none;stroke:#4a5a68;stroke-width:0.4;stroke-dasharray:2 2;stroke-linejoin:round;pointer-events:none}'

out = [f'<?xml version="1.0" encoding="UTF-8"?>',
       f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">',
       f'<title>{html.escape(args.title)}</title>',
       f'<style>{style}</style>',
       '<g id="municipios">']
for f in sorted(feats, key=lambda f: f["properties"]["name"]):
    p = f["properties"]
    name = html.escape(p["name"])
    out.append(f'<path id="m{p["id"]}" class="mun" data-nome="{name}" d="{path_d(f["geometry"])}"><title>{name}</title></path>')
out.append('</g>')
if dists:
    out.append('<g id="distritos">')
    for f in sorted(dists, key=lambda f: (f["properties"]["name"], f["properties"]["id"])):
        p = f["properties"]
        name = html.escape(p["name"])
        out.append(f'<path id="d{p["id"]}" class="dist" data-nome="{name}" data-municipio="{p["mun"]}" d="{path_d(f["geometry"])}"><title>{name}</title></path>')
    out.append('</g>')
out.append('</svg>')
open(args.dst, "w", encoding="utf-8").write("\n".join(out))
print(len(feats), "municípios;", f"{len(dists)} distritos;" if dists else "", W, "x", H)
