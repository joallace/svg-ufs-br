"""Converte a camada de feições de um GeoPackage (polígonos) em GeoJSON.

Uso: python3 gpkg2geojson.py <entrada.gpkg> <saida.geojson>

Não depende de GDAL: lê o SQLite diretamente e decodifica o cabeçalho
GeoPackageBinary + WKB (Polygon/MultiPolygon, com ou sem Z/M, que são
descartados). Todas as colunas de atributo viram properties.
"""
import json, sqlite3, struct, sys

ENVELOPE = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}

def read_wkb(b, o):
    bo = "<" if b[o] == 1 else ">"
    t, = struct.unpack_from(bo + "I", b, o + 1)
    o += 5
    # ISO (1000/2000/3000) ou EWKB (flags nos bits altos) para Z/M
    dims = 2
    if t & 0x80000000: dims += 1
    if t & 0x40000000: dims += 1
    t &= 0x0FFFFFFF
    if t >= 1000:
        dims = {1: 3, 2: 3, 3: 4}[t // 1000]
        t %= 1000
    if t == 3:
        n, = struct.unpack_from(bo + "I", b, o); o += 4
        rings = []
        for _ in range(n):
            m, = struct.unpack_from(bo + "I", b, o); o += 4
            vals = struct.unpack_from(bo + "d" * (m * dims), b, o); o += 8 * m * dims
            rings.append([[vals[i], vals[i + 1]] for i in range(0, len(vals), dims)])
        return {"type": "Polygon", "coordinates": rings}, o
    if t == 6:
        n, = struct.unpack_from(bo + "I", b, o); o += 4
        polys = []
        for _ in range(n):
            g, o = read_wkb(b, o)
            polys.append(g["coordinates"])
        return {"type": "MultiPolygon", "coordinates": polys}, o
    raise ValueError(f"tipo WKB não suportado: {t}")

def decode(blob):
    if blob[:2] != b"GP":
        raise ValueError("geometria não é GeoPackageBinary")
    flags = blob[3]
    env = ENVELOPE[(flags >> 1) & 7]
    g, _ = read_wkb(blob, 8 + env)
    return g

GEOGRAFICOS = {4326, 4674, 4989}  # WGS 84 e SIRGAS 2000 (lon/lat em graus)


def abrir(src):
    """Retorna (conexão, tabela, coluna de geometria, código EPSG ou None)."""
    con = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    table, = con.execute("select table_name from gpkg_contents where data_type='features'").fetchone()
    gcol, srs = con.execute("select column_name, srs_id from gpkg_geometry_columns where table_name=?",
                            (table,)).fetchone()
    row = con.execute("select organization, organization_coordsys_id from gpkg_spatial_ref_sys where srs_id=?",
                      (srs,)).fetchone()
    epsg = row[1] if row and str(row[0]).upper() == "EPSG" else None
    return con, table, gcol, epsg


def features(src):
    """Itera as feições do GeoPackage como dicts GeoJSON, sem carregar tudo na memória."""
    con, table, gcol, _ = abrir(src)
    cur = con.execute(f'select * from "{table}"')
    cols = [d[0] for d in cur.description]
    for row in cur:
        rec = dict(zip(cols, row))
        blob = rec.pop(gcol)
        rec.pop("id", None); rec.pop("fid", None)
        if blob is None:
            continue
        yield {"type": "Feature", "properties": rec, "geometry": decode(blob)}


if __name__ == "__main__":
    src, dst = sys.argv[1], sys.argv[2]
    feats = list(features(src))
    json.dump({"type": "FeatureCollection", "features": feats},
              open(dst, "w", encoding="utf-8"), ensure_ascii=False)
    print(len(feats), "feições")
