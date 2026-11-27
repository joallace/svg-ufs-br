"""Mostra a ESTRUTURA de um arquivo de distritos, sem revelar o conteúdo.

Uso: python3 -I inspecionar_distritos.py <arquivo.gpkg|.geojson|.json>

Imprime apenas metadados: camadas, nomes e tipos dos campos, tipo de
geometria, SRS, número de feições e, para cada campo, o "formato" dos valores
(quantos são nulos, só dígitos e com quantos dígitos, ou texto). Nenhum valor
de atributo nem coordenada é impresso, então a saída pode ser compartilhada.

Para shapefile (.shp/.zip), converta antes para GeoJSON com o mapshaper:
  npx -y mapshaper@0.8.12 -i arq.shp encoding=utf8 -o arq.geojson format=geojson
"""
import collections, json, sqlite3, sys

src = sys.argv[1]


def formato(v):
    if v is None or v == "":
        return "nulo"
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    if s.isdigit():
        return f"{len(s)} dígitos"
    if isinstance(v, (int, float)):
        return "número"
    return "texto"


def resumo(props_iter):
    n = 0
    fmts = collections.defaultdict(collections.Counter)
    for props in props_iter:
        n += 1
        for k, v in props.items():
            fmts[k][formato(v)] += 1
    print(f"feições: {n}")
    print("campos (formato dos valores → quantidade):")
    for k, c in fmts.items():
        print(f"  {k}: " + ", ".join(f"{f} → {q}" for f, q in c.most_common(4)))


if src.endswith(".gpkg"):
    con = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    for table, dtype in con.execute("select table_name, data_type from gpkg_contents"):
        print(f"camada: {table} ({dtype})")
        if dtype != "features":
            continue
        gcol, gtype, srs = con.execute(
            "select column_name, geometry_type_name, srs_id from gpkg_geometry_columns where table_name=?",
            (table,)).fetchone()
        org, code = con.execute(
            "select organization, organization_coordsys_id from gpkg_spatial_ref_sys where srs_id=?",
            (srs,)).fetchone() or ("?", "?")
        print(f"geometria: coluna {gcol}, tipo {gtype}, SRS {org}:{code}")
        cols = [(r[1], r[2]) for r in con.execute(f'pragma table_info("{table}")')]
        print("tipos SQL: " + ", ".join(f"{c} {t}" for c, t in cols if c != gcol))
        names = [c for c, _ in cols if c != gcol]
        cur = con.execute("select " + ",".join(f'"{c}"' for c in names) + f' from "{table}"')
        resumo(dict(zip(names, row)) for row in cur)
else:
    data = json.load(open(src, encoding="utf-8"))
    print(f"GeoJSON: {data.get('type')}")
    if "crs" in data:
        print(f"crs declarado: {data['crs'].get('properties', {}).get('name')}")
    feats = data.get("features", [])
    gt = collections.Counter((f.get("geometry") or {}).get("type") for f in feats)
    print("geometrias: " + ", ".join(f"{t} → {q}" for t, q in gt.items()))
    def primeiro_ponto(g):
        c = g["coordinates"]
        while isinstance(c[0], list):
            c = c[0]
        return c
    pts = [primeiro_ponto(f["geometry"]) for f in feats[:200] if f.get("geometry")]
    if pts:
        graus = all(-80 <= x <= -25 and -40 <= y <= 10 for x, y, *_ in pts)
        print("coordenadas: " + ("parecem lon/lat em graus" if graus else "NÃO parecem lon/lat (projetadas?)"))
    resumo(f.get("properties") or {} for f in feats)
