#!/usr/bin/env python3
"""Gera componentes Blazor (blazor/MapaAreas<UF>.razor) a partir de svg_areas/<UF>_areas.svg.

Uso:
    python3 make_blazor.py [--entrada svg_areas] [--saida blazor] [--casas 0]

Para cada SVG com pelo menos uma área (<g id="a<código>" class="area"> dentro de
<g id="areas">, como gerado por make_areas.py / make_areas_br.py) escreve
MapaAreas<UF>.razor, que só guarda a geometria (contorno dissolvido de cada área e
posição do rótulo) e repassa tudo ao componente comum MapaAreas.razor. As camadas
de municípios e distritos não são copiadas. UFs sem áreas são puladas.

Também escreve MapaAreasUF.razor, que escolhe o componente da UF em tempo de execução:
    <MapaAreasUF Uf="PB" DadosAcompanhamento="dados" />

Componentes MapaAreas<UF>.razor gerados antes para UFs que hoje não têm áreas são
apagados (só os que têm o cabeçalho de arquivo gerado). Os arquivos escritos à mão
(MapaCalor.razor, MapaAreas.razor, MapaBrasil.razor) não são tocados.

O código da área (CodigoArea em RespostaAcompanhamentoColetaPorArea) é o id do <g>
sem o "a" inicial. As coordenadas são arredondadas para --casas casas decimais
(padrão 0: o viewBox tem 1200 de largura); pontos repetidos após o arredondamento
são removidos.
"""
import argparse
import glob
import os
import re
import sys
import xml.etree.ElementTree as ET

NS = "{http://www.w3.org/2000/svg}"
CABECALHO = "@* Gerado por make_blazor.py a partir de {origem}. Não edite: rode o script de novo. *@"
MARCA = "@* Gerado por make_blazor.py"


def numero(v, casas):
    r = round(float(v), casas)
    s = f"{r:.{casas}f}" if casas else str(int(r))
    return "0" if s in ("-0", "-0." + "0" * casas) else s


def compactar(d, casas):
    """Arredonda um caminho M/L/Z e remove pontos repetidos."""
    partes = []
    for sub in re.findall(r"M[^M]*", d.strip()):
        pontos = []
        for x, y in re.findall(r"(-?[\d.]+),(-?[\d.]+)", sub):
            p = (numero(x, casas), numero(y, casas))
            if not pontos or pontos[-1] != p:
                pontos.append(p)
        fechado = sub.rstrip().endswith("Z")
        if fechado and len(pontos) > 1 and pontos[0] == pontos[-1]:
            pontos.pop()
        if len(pontos) < 3:
            continue  # sumiu com o arredondamento
        s = "M" + "L".join(f"{x},{y}" for x, y in pontos)
        partes.append(s + ("Z" if fechado else ""))
    return "".join(partes)


def literal(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def ler_svg(caminho, casas):
    raiz = ET.parse(caminho).getroot()
    viewbox = raiz.get("viewBox")
    areas_g = raiz.find(f".//{NS}g[@id='areas']")
    if areas_g is None:
        sys.exit(f"{caminho}: sem <g id=\"areas\"> (gere com make_areas.py)")

    rotulos = {}
    rot_g = raiz.find(f".//{NS}g[@id='areas-rotulos']")
    if rot_g is not None:
        for t in rot_g.findall(f"{NS}text"):
            rotulos[t.get("data-area")] = t

    formas = []
    for g in areas_g.findall(f"{NS}g"):
        if g.get("class") != "area":
            continue
        gid = g.get("id")
        nome = g.get("data-nome") or gid
        caminho_d = "".join(compactar(p.get("d", ""), casas) for p in g.findall(f"{NS}path"))
        if not caminho_d:
            print(f"aviso: {caminho}: área {gid} ({nome}) sem contorno, ignorada", file=sys.stderr)
            continue
        t = rotulos.get(gid)
        if t is None:
            print(f"aviso: {caminho}: área {gid} ({nome}) sem rótulo, ignorada", file=sys.stderr)
            continue
        formas.append({
            "codigo": gid[1:] if gid.startswith("a") else gid,
            "nome": nome,
            "d": caminho_d,
            "x": round(float(t.get("x"))),
            "y": round(float(t.get("y"))),
            "fonte": round(float(t.get("font-size", "14"))),
        })
    return viewbox, formas


def componente_uf(uf, origem, viewbox, formas):
    linhas = [
        CABECALHO.format(origem=origem),
        "",
        f'<MapaAreas Uf="{uf}"',
        f'           ViewBox="{viewbox}"',
        "           Formas=\"formas\"",
        "           DadosAcompanhamento=\"DadosAcompanhamento\"",
        "           QueryAtual=\"@QueryAtual\"",
        "           AreaDestaque=\"@AreaDestaque\"",
        "           @attributes=\"Extras\" />",
        "",
        "@code {",
        "    [Parameter]",
        "    public IList<PM.Coleta.Api.Compartilhado.RespostaAcompanhamentoColetaPorArea>? DadosAcompanhamento { get; set; } = [];",
        "",
        "    [Parameter]",
        "    public string QueryAtual { get; set; } = \"\";",
        "",
        "    [Parameter]",
        "    public string? AreaDestaque { get; set; }",
        "",
        "    /// <summary>Cores, CorMin, CorMax, CorDesativado: repassados a MapaCalor.</summary>",
        "    [Parameter(CaptureUnmatchedValues = true)]",
        "    public Dictionary<string, object>? Extras { get; set; }",
        "",
        "    private static readonly MapaAreas.FormaArea[] formas =",
        "    [",
    ]
    for f in formas:
        linhas.append(
            f"        new({literal(f['codigo'])}, {literal(f['nome'])},\n"
            f"            {literal(f['d'])},\n"
            f"            {f['x']}, {f['y']}, {f['fonte']}),"
        )
    linhas += ["    ];", "}", ""]
    return "\n".join(linhas)


def seletor(ufs):
    casos = "\n".join(f'        "{uf}" => typeof(MapaAreas{uf}),' for uf in ufs)
    return f"""{CABECALHO.format(origem="svg_areas/")}

@* Escolhe MapaAreas<UF> pela sigla. Os demais parâmetros (DadosAcompanhamento,
   QueryAtual, AreaDestaque, Cores...) são repassados ao componente da UF. *@

@if (tipo is not null)
{{
    <DynamicComponent Type="tipo" Parameters="Extras" />
}}

@code {{
    [Parameter, EditorRequired]
    public string Uf {{ get; set; }} = "";

    [Parameter(CaptureUnmatchedValues = true)]
    public Dictionary<string, object>? Extras {{ get; set; }}

    /// <summary>UFs que têm mapa de áreas.</summary>
    public static readonly IReadOnlyList<string> Ufs = [{", ".join(f'"{u}"' for u in ufs)}];

    private Type? tipo => Uf?.ToUpperInvariant() switch
    {{
{casos}
        _ => null,
    }};
}}
"""


def escrever(caminho, conteudo):
    with open(caminho, "w", encoding="utf-8", newline="\n") as f:
        f.write(conteudo)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--entrada", default="svg_areas", help="pasta com <UF>_areas.svg (padrão: svg_areas)")
    ap.add_argument("--saida", default="blazor", help="pasta dos componentes (padrão: blazor)")
    ap.add_argument("--casas", type=int, default=0, help="casas decimais das coordenadas (padrão: 0)")
    a = ap.parse_args()

    arquivos = sorted(glob.glob(os.path.join(a.entrada, "*_areas.svg")))
    if not arquivos:
        sys.exit(f"nenhum *_areas.svg em {a.entrada}")
    os.makedirs(a.saida, exist_ok=True)

    ufs = []
    for arq in arquivos:
        uf = os.path.basename(arq).split("_")[0].upper()
        viewbox, formas = ler_svg(arq, a.casas)
        destino = os.path.join(a.saida, f"MapaAreas{uf}.razor")
        if not formas:
            print(f"{uf}: sem áreas, pulada")
            continue
        origem = f"{os.path.basename(os.path.normpath(a.entrada))}/{os.path.basename(arq)}"
        escrever(destino, componente_uf(uf, origem, viewbox, formas))
        ufs.append(uf)
        print(f"{uf}: {len(formas)} áreas -> {destino} ({os.path.getsize(destino) // 1024} KiB)")

    for antigo in glob.glob(os.path.join(a.saida, "MapaAreas??.razor")):
        uf = os.path.basename(antigo)[len("MapaAreas"):-len(".razor")]
        if uf not in ufs and uf != "UF":
            with open(antigo, encoding="utf-8") as f:
                gerado = f.read().startswith(MARCA)
            if gerado:
                os.remove(antigo)
                print(f"{uf}: {antigo} removido (UF sem áreas)")

    escrever(os.path.join(a.saida, "MapaAreasUF.razor"), seletor(ufs))
    print(f"{len(ufs)} UFs -> {os.path.join(a.saida, 'MapaAreasUF.razor')}")


if __name__ == "__main__":
    main()
