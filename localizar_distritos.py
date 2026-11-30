"""Localiza (lat/lon) distritos que existem na API de localidades do IBGE mas
não têm polígono na malha de distritos usada pelos SVGs (svg_distritos/ usa a
malha do Censo 2022; distritos criados depois dele não aparecem).

Uso como script (pré-preenche o cache, mostra de onde veio cada coordenada):
    python3 localizar_distritos.py <código> [...]      # distritos específicos
    python3 localizar_distritos.py --faltantes         # todos os da API ausentes de svg_distritos/
        [--relocalizar]  ignora o cache e busca de novo

Fontes, em ordem:
  1. API de localidades (/api/v1/localidades/distritos/{id}): nome e município.
  2. Localidades do Brasil 2022 (pontos do IBGE, geoftp; baixado uma vez para
     build/localidades/): mesmo município e mesmo nome (exato, sem prefixos
     como "Vila"/"Distrito de", ou parecido >= 85%).
  3. Nominatim (OpenStreetMap), só o nome público do lugar na consulta; o
     resultado só é aceito se cair dentro do município (malha de dados/, com
     folga de 3 km).
O resultado fica em dados/distritos_localizados.json, que pode ser editado à
mão: para fixar uma posição, ponha "lat", "lon" e "fonte": "manual".
Distritos não encontrados ficam no cache com lat/lon nulos (não são buscados de
novo sem --relocalizar).
"""
import difflib, io, json, math, os, re, sqlite3, sys, time, unicodedata, urllib.parse, \
    urllib.request, zipfile

RAIZ = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(RAIZ, "dados", "distritos_localizados.json")
GPKG_DIR = os.path.join(RAIZ, "build", "localidades")
GPKG = os.path.join(GPKG_DIR, "BR_localidades_2022.gpkg")
GPKG_URL = ("https://geoftp.ibge.gov.br/organizacao_do_territorio/estrutura_territorial/"
            "localidades/Localidades_do_Brasil/2022/Localidades_Brasil_gpkg.zip")
API = "https://servicodados.ibge.gov.br/api/v1/localidades/distritos/"
NOMINATIM = "https://nominatim.openstreetmap.org/search?"
UA = {"User-Agent": "svg-ufs-br/localizar_distritos"}
FOLGA_KM = 3
# categorias preferidas quando há homônimos no mesmo município
CATEGORIAS = ["Cidade", "Vila", "Povoado", "Núcleo Urbano", "Núcleo Rural", "Agrovila do PA",
              "Lugarejo", "Outras Localidades"]


def log(*a):
    print(*a, file=sys.stderr)


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


PREFIXOS = re.compile(r"^(distrito( de| do| da)?|vila|povoado|sede|nucleo|agrovila) ")


def sem_prefixo(s):
    return PREFIXOS.sub("", s)


def get_json(url, timeout=60):
    return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA),
                                            timeout=timeout))


# ---------------------------------------------------------------- UFs e malhas
_ufs = None


def sigla_uf(cod):
    global _ufs
    if _ufs is None:
        _ufs = {str(e["id"]): e["sigla"]
                for e in json.load(open(os.path.join(RAIZ, "dados", "estados.json"), encoding="utf-8"))}
    return _ufs[str(cod)[:2]]


_malhas = {}


def malha(uf):
    """{código do município: [polígonos [anéis [(lon, lat)]]]} da malha da API (dados/)."""
    if uf not in _malhas:
        m = {}
        for f in json.load(open(os.path.join(RAIZ, "dados", f"{uf}_malha.geojson"),
                                encoding="utf-8"))["features"]:
            g = f["geometry"]
            polys = [g["coordinates"]] if g["type"] == "Polygon" else g["coordinates"]
            m[str(f["properties"]["codarea"])] = polys
        _malhas[uf] = m
    return _malhas[uf]


def dist_km_municipio(mun, lon, lat):
    """0 se (lon, lat) está dentro do município; senão a distância aproximada à divisa."""
    polys = malha(sigla_uf(mun)).get(str(mun))
    if not polys:
        return None
    k = math.cos(math.radians(lat))
    dentro, best = False, math.inf
    for poly in polys:
        for ring in poly:
            for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
                if (ay > lat) != (by > lat) and lon < (bx - ax) * (lat - ay) / (by - ay) + ax:
                    dentro = not dentro
                dx, dy = (bx - ax) * k, by - ay
                px, py = (lon - ax) * k, lat - ay
                L2 = dx * dx + dy * dy
                t = 0 if L2 == 0 else max(0, min(1, (px * dx + py * dy) / L2))
                best = min(best, math.hypot(px - t * dx, py - t * dy))
    return 0.0 if dentro else best * 111.32


# ---------------------------------------------------------------- fontes
_pontos = None


def pontos():
    """{CD_MUN: [(nome, categoria, lat, lon)]} da base Localidades do Brasil 2022."""
    global _pontos
    if _pontos is None:
        if not os.path.exists(GPKG):
            log(f"baixando {GPKG_URL} ...")
            os.makedirs(GPKG_DIR, exist_ok=True)
            data = urllib.request.urlopen(urllib.request.Request(GPKG_URL, headers=UA), timeout=600).read()
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                nome = next(n for n in z.namelist() if n.endswith(".gpkg"))
                with z.open(nome) as src, open(GPKG + ".part", "wb") as dst:
                    dst.write(src.read())
            os.replace(GPKG + ".part", GPKG)
        c = sqlite3.connect(f"file:{GPKG}?mode=ro", uri=True)
        _pontos = {}
        for mun, nm, ct, la, lo in c.execute(
                "select CD_MUN, NM_LOCALIDADE, CT_LOCALIDADE, LAT_LOCALIDADE, LONG_LOCALIDADE "
                "from BR_localidades_2022"):
            _pontos.setdefault(str(mun), []).append((nm, ct or "", la, lo))
        c.close()
    return _pontos


def pela_base_ibge(cod, nome, mun):
    cand = pontos().get(mun, [])
    rank = lambda p: CATEGORIAS.index(p[1]) if p[1] in CATEGORIAS else len(CATEGORIAS)
    if cod.endswith("05"):  # distrito-sede: o ponto da sede municipal
        sede = [p for p in cand if p[1] == "Cidade"]
        if sede:
            return sede[0], "ibge-localidades-2022:sede"
    n = norm(nome)
    for chave, rotulo in ((norm, "nome"), (lambda s: sem_prefixo(norm(s)), "nome-sem-prefixo")):
        alvo = chave(nome) if rotulo == "nome" else sem_prefixo(n)
        ok = sorted((p for p in cand if chave(p[0]) == alvo), key=rank)
        if ok:
            return ok[0], f"ibge-localidades-2022:{rotulo}"
    nomes = {}
    for p in cand:
        nomes.setdefault(sem_prefixo(norm(p[0])), []).append(p)
    m = difflib.get_close_matches(sem_prefixo(n), list(nomes), 1, 0.85)
    if m:
        p = sorted(nomes[m[0]], key=rank)[0]
        return p, f"ibge-localidades-2022:parecido({p[0]})"
    return None, None


_ultimo_nominatim = 0.0


def nominatim(params):
    global _ultimo_nominatim
    time.sleep(max(0, 1.1 - (time.time() - _ultimo_nominatim)))  # política de uso: 1 req/s
    _ultimo_nominatim = time.time()
    params = {**params, "format": "jsonv2", "countrycodes": "br", "limit": 5}
    return get_json(NOMINATIM + urllib.parse.urlencode(params))


def pelo_nominatim(nome, mun, mun_nome, uf):
    polys = malha(uf).get(mun)
    consultas = [{"q": f"{nome}, {mun_nome}, {uf}, Brasil"}]
    if polys:  # só o nome, restrito ao retângulo do município
        xs = [x for p in polys for r in p for x, _ in r]
        ys = [y for p in polys for r in p for _, y in r]
        consultas.append({"q": nome, "viewbox": f"{min(xs)},{max(ys)},{max(xs)},{min(ys)}",
                          "bounded": 1})
    for q in consultas:
        try:
            res = nominatim(q)
        except Exception as e:  # rede fora do ar etc.: segue sem esta fonte
            log(f"  nominatim falhou: {e}")
            return None, None
        for r in res:
            lat, lon = float(r["lat"]), float(r["lon"])
            if norm(r.get("name") or "") not in (norm(nome), sem_prefixo(norm(nome))):
                continue
            d = dist_km_municipio(mun, lon, lat)
            if d is not None and d <= FOLGA_KM:
                return (r["name"], r.get("addresstype", ""), lat, lon), \
                    f"nominatim:{r['osm_type']}/{r['osm_id']}"
    return None, None


# ---------------------------------------------------------------- cache
def carregar_cache():
    if os.path.exists(CACHE):
        return json.load(open(CACHE, encoding="utf-8"))
    return {}


def salvar_cache(cache):
    with open(CACHE, "w", encoding="utf-8") as f:
        json.dump(dict(sorted(cache.items())), f, ensure_ascii=False, indent=1)
        f.write("\n")


def localizar(cod, cache, rede=True, relocalizar=False):
    """Devolve o registro do cache para o distrito `cod` (str de 9 dígitos), buscando-o
    se preciso: {"nome", "municipio", "uf", "lat", "lon", "fonte"}; lat/lon None se
    nenhuma fonte achou. Devolve None se o código não existe na API (ou sem rede)."""
    cod = str(cod)
    r = cache.get(cod)
    if r and not (relocalizar and r.get("fonte") != "manual"):
        return r
    if not rede:
        return None
    try:
        info = get_json(API + cod)
    except Exception as e:
        log(f"  {cod}: API de localidades falhou: {e}")
        return None
    if not info:
        return None
    info = info[0] if isinstance(info, list) else info
    mun, mun_nome = str(info["municipio"]["id"]), info["municipio"]["nome"]
    uf = sigla_uf(mun)
    p, fonte = pela_base_ibge(cod, info["nome"], mun)
    if not p:
        p, fonte = pelo_nominatim(info["nome"], mun, mun_nome, uf)
    r = {"nome": info["nome"], "municipio": mun, "municipio_nome": mun_nome, "uf": uf,
         "lat": round(p[2], 6) if p else None, "lon": round(p[3], 6) if p else None,
         "fonte": fonte or "nao-encontrado"}
    cache[cod] = r
    return r


# ---------------------------------------------------------------- projeção
def _centroide(rings):
    A = Cx = Cy = 0.0
    for r in rings:
        for (x0, y0), (x1, y1) in zip(r[-1:] + r[:-1], r):
            c = x0 * y1 - x1 * y0
            A += c; Cx += (x0 + x1) * c; Cy += (y0 + y1) * c
    return (Cx / (3 * A), Cy / (3 * A), abs(A) / 2) if A else None


def _ajuste(p, q):  # q ~ a*p + b por mínimos quadrados
    n = len(p); mp = sum(p) / n; mq = sum(q) / n
    a = sum((x - mp) * (y - mq) for x, y in zip(p, q)) / sum((x - mp) ** 2 for x in p)
    return a, mq - a * mp


def projecao(svg, uf):
    """(lon, lat) -> (x, y) em px do SVG. O make_svg.py usa uma projeção
    equirretangular (x linear na longitude, y na latitude) sem gravá-la no
    arquivo; aqui ela é recuperada ajustando os centroides dos municípios do SVG
    aos da malha da API (dados/<UF>_malha.geojson). Erro típico < 0.3 px."""
    sv = {}
    for m in re.finditer(r'<path id="m(\d+)"[^>]*? d="([^"]*)"', svg):
        cs = [_centroide([[tuple(map(float, p.split(","))) for p in sub.split("L") if p.strip()]])
              for sub in re.findall(r"M([^MZ]*)Z?", m.group(2))]
        cs = [c for c in cs if c]
        if cs:
            sv[m.group(1)] = max(cs, key=lambda c: c[2])
    geo = {}
    for mun, polys in malha(uf).items():
        cs = [c for c in (_centroide([p[0]]) for p in polys) if c]
        if cs:
            geo[mun] = max(cs, key=lambda c: c[2])
    ks = [k for k in sv if k in geo]
    if len(ks) < 3:
        raise ValueError(f"municípios insuficientes para ajustar a projeção ({uf})")
    for _ in range(3):  # descarta municípios cuja geometria difere entre as malhas
        ax = _ajuste([geo[k][0] for k in ks], [sv[k][0] for k in ks])
        ay = _ajuste([geo[k][1] for k in ks], [sv[k][1] for k in ks])
        res = {k: math.dist((ax[0] * geo[k][0] + ax[1], ay[0] * geo[k][1] + ay[1]), sv[k][:2])
               for k in ks}
        med = sorted(res.values())[len(res) // 2]
        ks2 = [k for k in ks if res[k] <= max(3 * med, 2)]
        if len(ks2) == len(ks) or len(ks2) < 3:
            break
        ks = ks2
    return lambda lon, lat: (ax[0] * lon + ax[1], ay[0] * lat + ay[1])


# ---------------------------------------------------------------- CLI
def faltantes():
    out = []
    for e in json.load(open(os.path.join(RAIZ, "dados", "estados.json"), encoding="utf-8")):
        uf = e["sigla"]
        svgp = os.path.join(RAIZ, "svg_distritos", f"{uf}_municipios.svg")
        if not os.path.exists(svgp):
            continue
        tem = set(re.findall(r'id="d(\d+)"', open(svgp, encoding="utf-8").read()))
        out += [str(d["id"]) for d in json.load(open(os.path.join(RAIZ, "dados", f"{uf}_distritos.json"),
                                                     encoding="utf-8")) if str(d["id"]) not in tem]
    return out


if __name__ == "__main__":
    a = sys.argv[1:]
    relocalizar = "--relocalizar" in a
    cods = faltantes() if "--faltantes" in a else [x for x in a if not x.startswith("--")]
    if not cods:
        sys.exit(__doc__)
    cache = carregar_cache()
    try:
        for cod in cods:
            r = localizar(cod, cache, relocalizar=relocalizar)
            if r is None:
                print(f"{cod}\t(não existe na API de localidades)")
            else:
                pos = f'{r["lat"]:.4f},{r["lon"]:.4f}' if r["lat"] is not None else "-"
                print(f'{cod}\t{r["uf"]}\t{r["nome"]} ({r["municipio_nome"]})\t{pos}\t{r["fonte"]}')
    finally:
        salvar_cache(cache)
