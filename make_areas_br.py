"""Gera, a partir de um arquivo de áreas do Brasil inteiro, um SVG por UF com as
áreas (ou as partes delas) que caem no território da UF.

Uso: python3 make_areas_br.py <areas.json|areas.csv> [--base svg_distritos]
                              [--saida svg_areas] [--todas-ufs]
                              [-- <opções repassadas ao make_areas.py>]

O formato das áreas é o mesmo do make_areas.py (lista de {"nome", "ids", "cor",
"id"}, objeto {"Nome": [ids]}, objeto {"id_da_area": {"nome", "ids", "cor"}} ou
CSV nome,id[,cor]); o id da área vira id="a<id>" no SVG de cada UF. A UF de cada id vem dos dois
primeiros dígitos do código IBGE (m<7 dígitos> ou d<9 dígitos>), então uma área
pode misturar municípios/distritos de várias UFs: cada UF recebe só a sua parte,
com o mesmo nome e a mesma cor. Áreas sem "cor" recebem uma da paleta pela
posição no arquivo nacional, e não por UF, para que a mesma área tenha a mesma
cor em todos os mapas.

Para cada UF com alguma área, roda
    make_areas.py <base>/<UF>_municipios.svg <áreas da UF> <saida>/<UF>_areas.svg
O padrão de --base é svg_distritos/ (aceita ids de municípios e de distritos);
use --base svg (ou svg_intermediaria, svg_minima) se só houver municípios.
--todas-ufs gera também as UFs sem nenhuma área (o SVG base com a camada de
áreas vazia). Opções depois de "--" vão direto ao make_areas.py
(ex.: -- --fonte 12 --ignore-not-found). Se a geração de uma UF falha, as
seguintes ainda são geradas; o código de saída é 1 e as UFs com erro são
listadas no final.
"""
import argparse, csv, json, os, re, subprocess, sys, tempfile

UFS = {"11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
       "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL",
       "28": "SE", "29": "BA", "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR",
       "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF"}
# mesma paleta do make_areas.py
PALETA = ["#8dd3c7", "#ffffb3", "#bebada", "#fb8072", "#80b1d3", "#fdb462",
          "#b3de69", "#fccde5", "#d9d9d9", "#bc80bd", "#ccebc5", "#ffed6f"]
AQUI = os.path.dirname(os.path.abspath(__file__))

argv = sys.argv[1:]
extra = []
if "--" in argv:
    k = argv.index("--")
    argv, extra = argv[:k], argv[k + 1:]
ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("areas")
ap.add_argument("--base", default=os.path.join(AQUI, "svg_distritos"),
                help="pasta com os <UF>_municipios.svg de entrada (padrão: svg_distritos)")
ap.add_argument("--saida", default=os.path.join(AQUI, "svg_areas"),
                help="pasta de saída (padrão: svg_areas)")
ap.add_argument("--todas-ufs", action="store_true",
                help="gera também as UFs sem nenhuma área")
args = ap.parse_args(argv)


def norm_id(i):
    i = str(i).strip()
    if re.fullmatch(r"[md]\d+", i):
        return i
    if re.fullmatch(r"\d{7}", i):
        return "m" + i
    if re.fullmatch(r"\d{9}", i):
        return "d" + i
    sys.exit(f"id inválido: {i!r} (use m<7 dígitos> ou d<9 dígitos>)")


def load_areas(path):
    if path.lower().endswith(".csv"):
        areas, idx = [], {}
        for row in csv.DictReader(open(path, encoding="utf-8-sig", newline="")):
            nome = row["nome"].strip()
            if nome not in idx:
                idx[nome] = len(areas)
                areas.append({"nome": nome, "ids": []})
            a = areas[idx[nome]]
            a["ids"].append(row["id"])
            if row.get("cor"):
                a["cor"] = row["cor"].strip()
        return areas
    data = json.load(open(path, encoding="utf-8"))
    if isinstance(data, dict):
        # {"Nome": [ids]} ou {"id_da_area": {"nome": ..., "ids": [...], "cor": ...}}
        data = [dict(v, id=v.get("id", k)) if isinstance(v, dict) else {"nome": k, "ids": v}
                for k, v in data.items()]
    return data


areas = load_areas(args.areas)
por_uf = {}  # UF -> lista de áreas (só com os ids daquela UF)
invalidos = []
for n, a in enumerate(areas):
    cor = a.get("cor") or PALETA[n % len(PALETA)]
    partes = {}
    for i in dict.fromkeys(norm_id(i) for i in a["ids"]):
        uf = UFS.get(i[1:3])
        if uf is None:
            invalidos.append(f'{a["nome"]}: {i}')
            continue
        partes.setdefault(uf, []).append(i)
    for uf, ids in partes.items():
        parte = {"nome": a["nome"], "ids": ids, "cor": cor}
        if a.get("id") is not None:
            parte["id"] = a["id"]
        por_uf.setdefault(uf, []).append(parte)
if invalidos:
    sys.exit("ids com código de UF desconhecido:\n  " + "\n  ".join(invalidos))

ufs = sorted(UFS.values()) if args.todas_ufs else sorted(por_uf)
if not ufs:
    sys.exit("nenhuma área com ids")
os.makedirs(args.saida, exist_ok=True)
erros = []
with tempfile.TemporaryDirectory() as tmp:
    for uf in ufs:
        src = os.path.join(args.base, f"{uf}_municipios.svg")
        dst = os.path.join(args.saida, f"{uf}_areas.svg")
        if not os.path.exists(src):
            print(f"== {uf}: {src} não existe", file=sys.stderr)
            erros.append(uf)
            continue
        js = os.path.join(tmp, f"{uf}.json")
        json.dump(por_uf.get(uf, []), open(js, "w", encoding="utf-8"), ensure_ascii=False)
        print(f"== {uf}: {len(por_uf.get(uf, []))} área(s) -> {dst}", flush=True)
        r = subprocess.run([sys.executable, os.path.join(AQUI, "make_areas.py"),
                            src, js, dst, *extra])
        if r.returncode:
            erros.append(uf)

print(f"\n{len(ufs) - len(erros)}/{len(ufs)} UF(s) geradas em {args.saida}/")
if erros:
    sys.exit("falharam: " + ", ".join(erros))
