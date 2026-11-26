# svg-ufs-br
Ferramenta de geração de SVGs das UFs do Brasil a partir de dados divulgados pelo IBGE.

## Conteúdo

| Pasta | Origem da geometria | Distritos |
|---|---|---|
| `svg/` | API de malhas v3, `qualidade=maxima` (malha 2022) | não |
| `svg_intermediaria/` | API de malhas v3, `qualidade=intermediaria` | não |
| `svg_minima/` | API de malhas v3, `qualidade=minima` | não |
| `svg_minima/distritos/` | malha de distritos do Censo 2022 (FTP do IBGE), simplificada com mapshaper (`interval=1500` m) | sim |

Em todas as versões as ilhas oceânicas (Fernando de Noronha, Trindade e Martim Vaz) são removidas por `remove_ilhas.py`.
Nomes de municípios e distritos vêm da API de localidades (`dados/<UF>_municipios.json`, `dados/<UF>_distritos.json`).

## Scripts

- `make_svg.py <malha.geojson> <saida.svg> "<título>" [nomes.json] [--distritos distritos.geojson [--nomes-distritos distritos.json]]`
- `remove_ilhas.py <entrada.geojson> <saida.geojson>`
- `gpkg2geojson.py <entrada.gpkg> <saida.geojson>` (sem GDAL)
- `gerar_minima_distritos.sh` regenera `svg_minima/` a partir de `dados_distritos/` (requer `npx`/mapshaper; intermediários em `build/`).
- `make_areas.py <entrada.svg> <areas.json|areas.csv> <saida.svg> [--fonte 14] [--sem-rotulos] [--area-minima 0.5] [--manter-internas]`
  acrescenta a um SVG uma camada de áreas: cada área junta municípios (`m<código>`) e/ou distritos (`d<código>`, só nos SVGs com camada de distritos) num único contorno dissolvido, com o nome no centro visual (polo de inacessibilidade). Ex. de `areas.json`:
  ```json
  [{"nome": "Entorno de Campina", "ids": ["m2500403", "m2501104", "d250400920"], "cor": "#fdb462"}]
  ```
  ou `{"Nome": ["m...", ...]}`, ou CSV com colunas `nome,id[,cor]`. Formato de saída no docstring do script.
