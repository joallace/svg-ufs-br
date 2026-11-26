"""Remove de uma malha GeoJSON os polígonos das ilhas oceânicas.

Uso: python3 remove_ilhas.py <entrada.geojson> <saida.geojson>

Descarta todo polígono inteiramente a leste de LON_LIMITE (Fernando de Noronha,
Atol das Rocas, Trindade e Martim Vaz, São Pedro e São Paulo). O ponto mais
oriental do continente (Ponta do Seixas, PB) fica em ~-34,79°, então nenhum
polígono continental ou ilha costeira é afetado. Um município que fique sem
polígonos (Fernando de Noronha) é removido inteiro.
"""
import json, sys

LON_LIMITE = -34.5

src, dst = sys.argv[1], sys.argv[2]
data = json.load(open(src, encoding="utf-8"))

def oceanica(poly):
    return all(x > LON_LIMITE for x, _ in poly[0])

feats = []
for f in data["features"]:
    g = f["geometry"]
    polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
    keep = [p for p in polys if not oceanica(p)]
    if len(keep) < len(polys):
        p = f["properties"]
        print(f"{p.get('codarea') or p.get('CD_DIST')}: removidos {len(polys) - len(keep)} polígono(s)",
              file=sys.stderr)
    if not keep:
        continue
    f["geometry"] = ({"type": "Polygon", "coordinates": keep[0]} if len(keep) == 1
                     else {"type": "MultiPolygon", "coordinates": keep})
    feats.append(f)
data["features"] = feats
json.dump(data, open(dst, "w", encoding="utf-8"), ensure_ascii=False)
