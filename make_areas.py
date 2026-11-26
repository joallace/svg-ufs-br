"""Acrescenta a um SVG gerado por make_svg.py uma camada de "áreas": grupos de
municípios e/ou distritos dissolvidos num único contorno, com o nome da área
escrito no centro visual.

Uso: python3 make_areas.py <entrada.svg> <areas.json|areas.csv> <saida.svg>
                           [--fonte 14] [--sem-rotulos] [--area-minima 0.5]
                           [--manter-internas]

Formato das áreas
-----------------
JSON, lista de objetos:
    [{"nome": "Sertão", "ids": ["m2500106", "d250020505"], "cor": "#f4d58d"}, ...]
("cor" é opcional) ou um objeto {"Sertão": ["m2500106", ...], ...}.

CSV com cabeçalho "nome,id" (e opcionalmente "cor"), uma linha por parte.

Os ids são os dos <path> do SVG: "m" + código do município (7 dígitos) ou
"d" + código do distrito (9 dígitos). Códigos sem prefixo também são aceitos
(7 dígitos = município, 9 = distrito). Distritos só existem nos SVGs com a
camada de distritos (svg_minima/distritos/).

Resultado
---------
Antes de </svg> é inserido:
    <g id="areas">
      <g id="area-sertao" class="area" data-nome="Sertão" data-ids="m... d...">
        <path class="area-forma" fill="#..." fill-rule="evenodd" d="..."><title>Sertão</title></path>
      </g>
      ...
    </g>
    <g id="areas-rotulos">
      <text class="area-rotulo" data-area="area-sertao" x=".." y="..">Sertão</text>
      ...
    </g>
Os rótulos ficam numa camada à parte, acima de todas as formas, para que uma
área não cubra o nome de outra. Rodar de novo sobre um SVG de saída substitui
a camada de áreas anterior.
O contorno é a união das partes: as arestas compartilhadas entre partes da
mesma área são removidas (as malhas do make_svg.py são topologicamente
consistentes, então as divisas coincidem vértice a vértice). Divisas que não
coincidem exatamente (vértice de uma parte no meio da aresta da outra) também
são tratadas; frestas minúsculas entre vizinhos (malha máxima) viram anéis
de poucos décimos de px², descartados por --area-minima. O rótulo fica no polo de inacessibilidade (algoritmo polylabel),
o ponto interno mais distante da borda — ao contrário do centroide, ele
sempre cai dentro da área, mesmo em formas côncavas ou com várias partes.
"""
import argparse, csv, heapq, html, json, math, re, sys, unicodedata
from collections import defaultdict

ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
ap.add_argument("svg")
ap.add_argument("areas")
ap.add_argument("dst")
ap.add_argument("--fonte", type=float, default=14, help="tamanho da fonte dos rótulos (px)")
ap.add_argument("--sem-rotulos", action="store_true", help="não escreve os nomes")
ap.add_argument("--area-minima", type=float, default=0.5,
                help="descarta anéis menores que isso (px²): frestas entre vizinhos na malha máxima")
ap.add_argument("--manter-internas", action="store_true",
                help="não dissolve: o path da área é só a concatenação das partes")
args = ap.parse_args()

PALETA = ["#8dd3c7", "#ffffb3", "#bebada", "#fb8072", "#80b1d3", "#fdb462",
          "#b3de69", "#fccde5", "#d9d9d9", "#bc80bd", "#ccebc5", "#ffed6f"]


# ---------------------------------------------------------------- entrada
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
    else:
        data = json.load(open(path, encoding="utf-8"))
        if isinstance(data, dict):
            data = [{"nome": k, "ids": v} for k, v in data.items()]
        areas = data
    for a in areas:
        a["ids"] = list(dict.fromkeys(norm_id(i) for i in a["ids"]))
    return areas


svg = open(args.svg, encoding="utf-8").read()
areas = load_areas(args.areas)

paths = {}  # id -> (d, municipio do distrito ou None)
for m in re.finditer(r'<path id="([md]\d+)"([^>]*?) d="([^"]*)"', svg):
    mun = re.search(r'data-municipio="(\d+)"', m.group(2))
    paths[m.group(1)] = (m.group(3), mun.group(1) if mun else None)

erros = []
for a in areas:
    falta = [i for i in a["ids"] if i not in paths]
    if falta:
        erros.append(f'  {a["nome"]}: {" ".join(falta)}')
if erros:
    dica = "" if any(k.startswith("d") for k in paths) else \
        " (este SVG não tem camada de distritos)"
    sys.exit("ids não encontrados no SVG" + dica + ":\n" + "\n".join(erros))

dono, sobrepostos = {}, defaultdict(list)
for a in areas:
    for i in a["ids"]:
        if i in dono and dono[i] != a["nome"]:
            sobrepostos[(dono[i], a["nome"])].append(i)
        dono.setdefault(i, a["nome"])
for (x, y), ids in sobrepostos.items():
    print(f"aviso: {len(ids)} parte(s) em '{x}' e em '{y}': {' '.join(ids[:5])}"
          + (" ..." if len(ids) > 5 else ""), file=sys.stderr)


# ---------------------------------------------------------------- geometria
def parse_d(d):
    """Path só com M/L/Z (como os do make_svg.py) -> lista de anéis."""
    rings = []
    for sub in re.findall(r"M([^MZ]*)Z?", d):
        pts = [tuple(round(float(v) * 10) for v in p.split(","))
               for p in sub.split("L") if p.strip()]  # inteiros em décimos de px
        if pts and pts[0] == pts[-1]:
            pts.pop()
        if len(pts) >= 3:
            rings.append(pts)
    return rings


def split_t_junctions(edges, verts):
    """Quebra arestas que têm vértices de outras partes no seu interior."""
    cell = 50  # 5 px
    grid = defaultdict(list)
    for v in verts:
        grid[(v[0] // cell, v[1] // cell)].append(v)
    out = []
    for a, b in edges:
        x0, x1 = sorted((a[0], b[0])); y0, y1 = sorted((a[1], b[1]))
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        mids = []
        for gx in range(x0 // cell, x1 // cell + 1):
            for gy in range(y0 // cell, y1 // cell + 1):
                for v in grid.get((gx, gy), ()):
                    if v == a or v == b or not (x0 <= v[0] <= x1 and y0 <= v[1] <= y1):
                        continue
                    cross = (v[0] - a[0]) * dy - (v[1] - a[1]) * dx
                    if cross * cross <= L2 * 1.0:  # até ~0.1 px da reta
                        t = ((v[0] - a[0]) * dx + (v[1] - a[1]) * dy) / L2
                        if 0 < t < 1:
                            mids.append((t, v))
        chain = [a] + [v for _, v in sorted(mids)] + [b]
        out.extend(zip(chain, chain[1:]))
    return out


def dissolve(rings):
    """União de polígonos que não se sobrepõem: remove arestas que aparecem um
    número par de vezes e reencadeia as restantes em anéis. Com
    fill-rule=evenodd o preenchimento depende só do conjunto de arestas, então
    a forma como os anéis são reencadeados nos vértices de grau > 2 é indiferente."""
    def cancel(edges):
        cnt = defaultdict(int)
        for a, b in edges:
            if a != b:
                cnt[(a, b) if a < b else (b, a)] ^= 1
        return [e for e, c in cnt.items() if c]

    edges = cancel((r[i], r[(i + 1) % len(r)]) for r in rings for i in range(len(r)))
    leftover_verts = {v for e in edges for v in e}
    edges = cancel(split_t_junctions(edges, leftover_verts))

    adj = defaultdict(list)
    for a, b in edges:
        adj[a].append(b); adj[b].append(a)
    used = set()
    out = []
    for a, b in edges:
        if (a, b) in used:
            continue
        ring, prev, cur = [a], a, b
        used.add((a, b)); used.add((b, a))
        while cur != a:
            ring.append(cur)
            nxt = next((n for n in adj[cur] if (cur, n) not in used), None)
            if nxt is None:
                break  # aresta solta (não deveria acontecer); fecha assim mesmo
            used.add((cur, nxt)); used.add((nxt, cur))
            prev, cur = cur, nxt
        if len(ring) >= 3:
            out.append(ring)
    return out


def ring_area(r):  # em décimos de px ao quadrado
    return abs(sum(r[i - 1][0] * r[i][1] - r[i][0] * r[i - 1][1] for i in range(len(r)))) / 2


def to_d(rings):
    f = lambda p: f"{p[0] / 10:.1f},{p[1] / 10:.1f}"
    return "".join("M" + "L".join(map(f, r)) + "Z" for r in rings)


def seg_dist2(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / L2))
    ex, ey = ax + t * dx - px, ay + t * dy - py
    return ex * ex + ey * ey


def thin(r, tol=15):
    """Simplificação por distância radial (só para o cálculo do rótulo)."""
    out = [r[0]]
    for p in r[1:]:
        if (p[0] - out[-1][0]) ** 2 + (p[1] - out[-1][1]) ** 2 >= tol * tol:
            out.append(p)
    return out if len(out) >= 3 else r


def polylabel(rings, precision=10):
    """Polo de inacessibilidade (Mapbox polylabel), regra par-ímpar.
    Unidades em décimos de px: precision=10 -> 1 px."""
    rings = [thin(r) for r in rings]
    segs = [(r[i][0], r[i][1], r[(i + 1) % len(r)][0], r[(i + 1) % len(r)][1])
            for r in rings for i in range(len(r))]

    def sdist(x, y):
        inside, best = False, math.inf
        for ax, ay, bx, by in segs:
            if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                inside = not inside
            best = min(best, seg_dist2(x, y, ax, ay, bx, by))
        return (1 if inside else -1) * math.sqrt(best)

    xs = [p[0] for r in rings for p in r]; ys = [p[1] for r in rings for p in r]
    minx, miny, maxx, maxy = min(xs), min(ys), max(xs), max(ys)
    size = min(maxx - minx, maxy - miny)
    if size == 0:
        return minx, miny
    h = size / 2
    heap = []

    def push(x, y, h):
        d = sdist(x, y)
        heapq.heappush(heap, (-(d + h * math.sqrt(2)), d, x, y, h))

    x = minx
    while x < maxx:
        y = miny
        while y < maxy:
            push(x + h, y + h, h)
            y += size
        x += size
    # chute inicial: centroide da caixa
    best = (sdist((minx + maxx) / 2, (miny + maxy) / 2), (minx + maxx) / 2, (miny + maxy) / 2)
    while heap:
        neg_max, d, x, y, h = heapq.heappop(heap)
        if d > best[0]:
            best = (d, x, y)
        if -neg_max - best[0] <= precision:
            continue
        h /= 2
        for ox in (-h, h):
            for oy in (-h, h):
                push(x + ox, y + oy, h)
    return best[1], best[2]


# ---------------------------------------------------------------- saída
def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "area"


MARCA = "<!-- make_areas.py -->"
style = ('.area-forma{fill-opacity:.55;stroke:#1d2731;stroke-width:1.4;stroke-linejoin:round}'
         '.area:hover .area-forma{fill-opacity:.8}'
         '.area-rotulo{font-family:system-ui,sans-serif;font-weight:600;fill:#1d2731;'
         'text-anchor:middle;dominant-baseline:central;paint-order:stroke;'
         'stroke:#fff;stroke-width:3px;stroke-linejoin:round;pointer-events:none}')
formas, rotulos, slugs = [], [], set()
for n, a in enumerate(areas):
    ids = a["ids"]
    muns = {i[1:] for i in ids if i[0] == "m"}
    # distritos de municípios já incluídos inteiros são redundantes
    partes = [i for i in ids if not (i[0] == "d" and paths[i][1] in muns)]
    rings = [r for i in partes for r in parse_d(paths[i][0])]
    if not args.manter_internas:
        rings = [r for r in dissolve(rings) if ring_area(r) >= args.area_minima * 100]
    s = base = "area-" + slug(a["nome"])
    k = 2
    while s in slugs:
        s, k = f"{base}-{k}", k + 1
    slugs.add(s)
    nome = html.escape(a["nome"])
    cor = html.escape(a.get("cor") or PALETA[n % len(PALETA)])
    formas.append(f'<g id="{s}" class="area" data-nome="{nome}" data-ids="{" ".join(ids)}">'
                  f'<path class="area-forma" fill="{cor}" fill-rule="evenodd" d="{to_d(rings)}">'
                  f'<title>{nome}</title></path></g>')
    if not args.sem_rotulos and rings:
        x, y = polylabel(rings)
        rotulos.append(f'<text class="area-rotulo" data-area="{s}" x="{x / 10:.1f}" '
                       f'y="{y / 10:.1f}" font-size="{args.fonte:g}">{nome}</text>')
    print(f'{a["nome"]}: {len(partes)} partes -> {len(rings)} anel(is)')

# rótulos numa camada própria, acima de todas as formas, para nenhuma área cobrir o
# nome de outra; data-area liga cada rótulo ao <g> da sua área
out = [MARCA, f'<style>{style}</style>', '<g id="areas">', *formas, '</g>']
if rotulos:
    out += ['<g id="areas-rotulos">', *rotulos, '</g>']

i = svg.find(MARCA)  # substitui camada de áreas anterior, se houver
if i < 0:
    i = svg.rstrip().rfind("</svg>")
svg = svg[:i] + "\n".join(out) + "\n</svg>\n"
open(args.dst, "w", encoding="utf-8").write(svg)
