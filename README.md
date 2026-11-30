# svg-ufs-br
Ferramenta de geração de SVGs das UFs do Brasil a partir de dados divulgados pelo IBGE.

## Conteúdo

| Pasta | Origem da geometria | Distritos |
|---|---|---|
| `svg/` | API de malhas v4, `qualidade=maxima` | não |
| `svg_intermediaria/` | API de malhas v4, `qualidade=intermediaria` | não |
| `svg_minima/` | API de malhas v4, `qualidade=minima` | não |
| `svg_distritos/` | malha de distritos do Censo 2022 (FTP do IBGE), simplificada com mapshaper (`interval=1500` m) | sim |

Em todas as versões as ilhas oceânicas (Fernando de Noronha, Trindade e Martim Vaz) são removidas por `remove_ilhas.py`.
Nomes de municípios e distritos vêm da API de localidades (`dados/<UF>_municipios.json`, `dados/<UF>_distritos.json`).

## Scripts

- `gerar_malhas_api.sh [--forcar]` baixa as malhas municipais da API de malhas v4 (`dados/`, `dados_intermediaria/`, `dados_minima/`) e regenera `svg/`, `svg_intermediaria/` e `svg_minima/`. A v4 ignora `periodo` e sempre serve a malha vigente; os GeoJSON versionados registram a edição usada. `--forcar` baixa de novo as malhas já presentes.
- `make_svg.py <malha.geojson> <saida.svg> "<título>" [nomes.json] [--distritos distritos.geojson [--nomes-distritos distritos.json]]`
- `remove_ilhas.py <entrada.geojson> <saida.geojson>`
- `gpkg2geojson.py <entrada.gpkg> <saida.geojson>` (sem GDAL)
- `gerar_minima_distritos.sh` regenera `svg_distritos/` a partir de `dados_distritos/` (requer `npx`/mapshaper; intermediários em `build/`).
  Com `--nacional <arquivo.gpkg|.geojson> [--campo-dist X ...]` usa um único arquivo nacional de distritos, dividido por UF por `dividir_distritos.py`.
- `inspecionar_distritos.py <arquivo>` mostra só a estrutura de um arquivo de distritos (camadas, campos, tipos, SRS, formato dos valores), sem imprimir nomes, códigos ou coordenadas — a saída pode ser compartilhada.
- `dividir_distritos.py <entrada> <pasta> [--campo-dist X] [--campo-mun X] [--campo-nome-dist X] [--campo-nome-mun X]`
  divide uma malha nacional em `<UF>_bruto.geojson` com campos normalizados (`CD_DIST`, `CD_MUN`, `NM_DIST`, `NM_MUN`) e compara os códigos com a API de localidades, imprimindo só contagens.
- `make_areas.py <entrada.svg> <areas.json|areas.csv> <saida.svg> [--fonte 14] [--sem-rotulos] [--area-minima 0.5] [--manter-internas]`
  acrescenta a um SVG uma camada de áreas: cada área junta municípios (`m<código>`) e/ou distritos (`d<código>`, só nos SVGs com camada de distritos) num único contorno dissolvido, com o nome no centro visual (polo de inacessibilidade). Ex. de `areas.json`:
  ```json
  [{"nome": "Entorno de Campina", "ids": ["m2500403", "m2501104", "d250400920"], "cor": "#fdb462"}]
  ```
  ou `{"Nome": ["m...", ...]}`, ou `{"<id da área>": {"nome": "Nome", "ids": ["m...", ...], "cor": "#..."}}`, ou CSV com colunas `nome,id[,cor]`. Cada área vira `<g id="a<id da área>" data-nome="<nome>">` (sem id: `a<nome sem acentos>`), com o `nome` como rótulo. Formato de saída no docstring do script.
  Distritos que existem na API de localidades mas não na malha do Censo 2022 (criados depois dele) são aproximados: a posição da sede vem de `localizar_distritos.py` e o distrito que a contém é dividido por Voronoi entre as sedes (detalhes no docstring). `--sem-aproximar` trata-os como erro; `--offline` usa só o cache.
  Ids que não podem ser desenhados (ausentes do SVG e da API, sem coordenada, fora do mapa) interrompem a execução listando cada um com o motivo; `--ignore-not-found` gera o SVG mesmo assim, descartando-os com aviso (áreas que ficarem vazias são omitidas).
- `make_areas_br.py <areas.json|areas.csv> [--base svg_distritos] [--saida svg_areas] [--todas-ufs] [-- <opções do make_areas.py>]`
  recebe áreas do Brasil inteiro (mesmo formato do `make_areas.py`) e gera `svg_areas/<UF>_areas.svg` para cada UF que tenha alguma área, com as partes da área no território da UF (a UF vem dos dois primeiros dígitos do código IBGE). Áreas que atravessam divisas aparecem em cada UF com o mesmo nome e a mesma cor. Ex.: `python3 make_areas_br.py areas.json -- --ignore-not-found`.
- `make_blazor.py [--entrada svg_areas] [--saida blazor] [--casas 0]` gera `blazor/MapaAreas<UF>.razor` (só a geometria das áreas, coordenadas arredondadas) e `blazor/MapaAreasUF.razor` (escolhe o componente pela sigla) a partir de `svg_areas/`. Rode de novo sempre que `svg_areas/` mudar.
  Os componentes escritos à mão ficam na mesma pasta: `MapaCalor.razor` (legenda, gráfico, seletor Emitidos/Informados e cores, comum a todos), `MapaAreas.razor` (desenha as áreas de uma UF a partir de `RespostaAcompanhamentoColetaPorArea`, com `CodigoArea` = id da área sem o `a`) e `MapaBrasil.razor` (mapa das UFs). Ex.: `<MapaAreasUF Uf="PB" DadosAcompanhamento="dados" QueryAtual="@query" />`; o link de cada área é `/coleta/<UF>/<CodigoArea><QueryAtual>`.
- `localizar_distritos.py <código> ... | --faltantes [--relocalizar]` localiza (lat/lon) distritos pela API de localidades + base Localidades do Brasil 2022 do IBGE + Nominatim/OpenStreetMap (validado contra a malha do município) e guarda em `dados/distritos_localizados.json`. Para corrigir ou completar uma posição, edite o arquivo com `"lat"`, `"lon"` e `"fonte": "manual"`.
