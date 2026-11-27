"""Divide uma malha NACIONAL de distritos em arquivos por UF no formato do pipeline.

Uso: python3 -I dividir_distritos.py <entrada.gpkg|.geojson> <pasta_saida>
         [--campo-dist CAMPO] [--campo-mun CAMPO]
         [--campo-nome-dist CAMPO] [--campo-nome-mun CAMPO]

Grava <pasta_saida>/<UF>_bruto.geojson com properties normalizadas para o
padrão do Censo 2022 (CD_DIST, CD_MUN, NM_DIST, NM_MUN), que é o que
gerar_minima_distritos.sh espera. A UF sai dos 2 primeiros dígitos do código.

Os campos são detectados pelo nome (sem diferenciar maiúsculas); use as opções
--campo-* quando a detecção falhar (veja os nomes com inspecionar_distritos.py).
Só o código do distrito (9 dígitos) é obrigatório: sem campo de município, o
código do município é tirado dos 7 primeiros dígitos dele.

Feições sem município (as lagoas do RS no Censo 2022 têm CD_MUN nulo) são
mantidas com CD_MUN nulo e descartadas depois pelo mapshaper, como antes.
Feições cujo código de distrito não tem 9 dígitos são descartadas e contadas.

Ao final, compara os códigos de cada UF com dados/<UF>_distritos.json (API de
localidades) e imprime apenas contagens, nunca nomes ou códigos.
"""
import argparse, json, os, sys

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AQUI)
import gpkg2geojson  # noqa: E402

CANDIDATOS = {
    "dist": ["CD_DIST", "CD_DIST_2022", "CD_DISTRITO", "COD_DIST", "COD_DISTRITO",
             "CD_GEOCODD", "GEOCODIGO", "GEOCOD", "CODIGO"],
    "mun": ["CD_MUN", "CD_MUN_2022", "CD_MUNICIPIO", "COD_MUN", "COD_MUNICIPIO",
            "CD_GEOCODM", "CD_MUNIC"],
    "nome_dist": ["NM_DIST", "NM_DISTRITO", "NOME_DIST", "NOME_DISTRITO", "NOME"],
    "nome_mun": ["NM_MUN", "NM_MUNICIPIO", "NOME_MUN", "NOME_MUNICIPIO", "NM_MUNIC"],
}

ap = argparse.ArgumentParser()
ap.add_argument("src")
ap.add_argument("saida")
for k in CANDIDATOS:
    ap.add_argument("--campo-" + k.replace("_", "-"), dest=k)
args = ap.parse_args()


def codigo(v):
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    if s.endswith(".0"):
        s = s[:-2]
    return s if s.isdigit() else None


def escolher(chaves):
    por_maiusc = {c.upper(): c for c in chaves}
    escolha = {}
    for k, cands in CANDIDATOS.items():
        pedido = getattr(args, k)
        if pedido:
            if pedido not in chaves:
                sys.exit(f"campo '{pedido}' não existe; campos: {', '.join(chaves)}")
            escolha[k] = pedido
        else:
            escolha[k] = next((por_maiusc[c] for c in cands if c in por_maiusc), None)
    if not escolha["dist"]:
        sys.exit(f"não achei o campo do código do distrito; use --campo-dist. Campos: {', '.join(chaves)}")
    return escolha


# --- leitura -----------------------------------------------------------------
if args.src.endswith(".gpkg"):
    _, _, _, epsg = gpkg2geojson.abrir(args.src)
    if epsg not in gpkg2geojson.GEOGRAFICOS:
        sys.exit(f"SRS EPSG:{epsg} não é lon/lat. Reprojete antes, p.ex.:\n"
                 f"  npx -y mapshaper@0.8.12 -i <arq.shp> -proj EPSG:4674 -o <arq.geojson> format=geojson")
    feats = gpkg2geojson.features(args.src)
else:
    feats = iter(json.load(open(args.src, encoding="utf-8"))["features"])

estados = {str(e["id"]): e["sigla"] for e in json.load(open(os.path.join(AQUI, "dados/estados.json"), encoding="utf-8"))}
os.makedirs(args.saida, exist_ok=True)

saidas, codigos = {}, {}
campos = None
descartadas = {"código de distrito inválido": 0, "UF desconhecida": 0}
mun_derivado = 0

for f in feats:
    p = f["properties"]
    if campos is None:
        campos = escolher(list(p))
        print("campos usados: " + ", ".join(f"{k}={v}" for k, v in campos.items()))
    cd = codigo(p.get(campos["dist"]))
    if not cd or len(cd) != 9:
        descartadas["código de distrito inválido"] += 1
        continue
    uf = estados.get(cd[:2])
    if not uf:
        descartadas["UF desconhecida"] += 1
        continue
    if campos["mun"]:
        mun = codigo(p.get(campos["mun"]))  # nulo = sem município (lagoas), filtrado depois
    else:
        mun = cd[:7]
        mun_derivado += 1
    props = {
        "CD_DIST": cd,
        "CD_MUN": mun,
        "NM_DIST": p.get(campos["nome_dist"]) if campos["nome_dist"] else None,
        "NM_MUN": p.get(campos["nome_mun"]) if campos["nome_mun"] else None,
    }
    if uf not in saidas:
        saidas[uf] = open(os.path.join(args.saida, f"{uf}_bruto.geojson"), "w", encoding="utf-8")
        saidas[uf].write('{"type":"FeatureCollection","features":[\n')
    else:
        saidas[uf].write(",\n")
    json.dump({"type": "Feature", "properties": props, "geometry": f["geometry"]},
              saidas[uf], ensure_ascii=False)
    codigos.setdefault(uf, set()).add(cd)

for fh in saidas.values():
    fh.write("\n]}\n")
    fh.close()

# --- relatório (só contagens) --------------------------------------------------
if mun_derivado:
    print(f"código de município derivado do código do distrito em {mun_derivado} feições")
for motivo, q in descartadas.items():
    if q:
        print(f"descartadas ({motivo}): {q}")
print("UF  distritos  na_API  faltando  extras")
for uf in sorted(set(estados.values())):
    tem = codigos.get(uf, set())
    api_path = os.path.join(AQUI, f"dados/{uf}_distritos.json")
    if os.path.exists(api_path):
        api = {str(d["id"]) for d in json.load(open(api_path, encoding="utf-8"))}
        print(f"{uf}  {len(tem):9}  {len(api):6}  {len(api - tem):8}  {len(tem - api):6}")
    else:
        print(f"{uf}  {len(tem):9}  (sem dados/{uf}_distritos.json)")
