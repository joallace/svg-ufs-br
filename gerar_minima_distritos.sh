#!/usr/bin/env bash
# Gera svg_distritos/<UF>_municipios.svg a partir da malha de distritos do Censo 2022.
#
# Uso: ./gerar_minima_distritos.sh [--nacional <arquivo.gpkg|.geojson> [opções de dividir_distritos.py]]
#
# Para cada UF:
#   1. converte dados_distritos/<UF>_distritos_CD2022.gpkg (ou .zip com shapefile) em GeoJSON;
#      com --nacional, divide antes o arquivo nacional por UF (dividir_distritos.py)
#      e usa essas partes no lugar dos arquivos de dados_distritos/;
#   2. remove as ilhas oceânicas (remove_ilhas.py);
#   3. com o mapshaper: descarta feições sem município (lagoas do RS), junta as
#      partes de cada distrito, simplifica preservando as divisas compartilhadas
#      e dissolve os distritos em municípios, de modo que as duas camadas encaixem;
#   4. gera o SVG com make_svg.py (municípios + camada de distritos).
#
# Requer: python3, node/npx (mapshaper), unzip.
# Arquivos intermediários ficam em build/ (ignorado pelo git).
set -euo pipefail
cd "$(dirname "$0")"

INTERVALO=1500   # metros; calibrado para ficar próximo da malha "minima" da API
MAPSHAPER="npx -y mapshaper@0.8.12"
B=build/minima
mkdir -p "$B" svg_distritos

NACIONAL=""
if [ "${1:-}" = "--nacional" ]; then
  NACIONAL="$(realpath "$2")"; shift 2
  rm -rf "$B/nacional"
  python3 -I dividir_distritos.py "$NACIONAL" "$B/nacional" "$@"
fi

python3 -I -c "import json;[print(e['id'],e['sigla'],e['nome'],sep='\t') for e in json.load(open('dados/estados.json'))]" |
while IFS=$'\t' read -r id uf nome; do
  [ -s "dados/${uf}_distritos.json" ] || curl -sS -m 60 -f -o "dados/${uf}_distritos.json" \
    "https://servicodados.ibge.gov.br/api/v1/localidades/estados/$id/distritos"

  if [ -n "$NACIONAL" ]; then
    if [ ! -s "$B/nacional/${uf}_bruto.geojson" ]; then
      echo "$uf: ausente no arquivo nacional, pulando"; continue
    fi
    cp "$B/nacional/${uf}_bruto.geojson" "$B/${uf}_bruto.geojson"
  elif [ -f "dados_distritos/${uf}_distritos_CD2022.gpkg" ]; then
    python3 -I gpkg2geojson.py "dados_distritos/${uf}_distritos_CD2022.gpkg" "$B/${uf}_bruto.geojson" > /dev/null
  else  # GO: no FTP só há shapefile de distritos
    rm -rf "$B/shp_$uf" && mkdir "$B/shp_$uf"
    unzip -q -o "dados_distritos/${uf}_distritos_CD2022.zip" -d "$B/shp_$uf"
    $MAPSHAPER -i "$B/shp_$uf/${uf}_distritos_CD2022.shp" encoding=utf8 \
      -o "$B/${uf}_bruto.geojson" format=geojson > /dev/null 2>&1
  fi

  python3 -I remove_ilhas.py "$B/${uf}_bruto.geojson" "$B/${uf}_sem_ilhas.geojson"

  $MAPSHAPER -i "$B/${uf}_sem_ilhas.geojson" \
    -filter 'CD_MUN != null' \
    -dissolve CD_DIST copy-fields=CD_MUN,NM_MUN,NM_DIST \
    -simplify interval=$INTERVALO keep-shapes \
    -o "$B/${uf}_distritos.geojson" format=geojson precision=0.00001 \
    -dissolve CD_MUN copy-fields=NM_MUN \
    -o "$B/${uf}_municipios.geojson" format=geojson precision=0.00001 > /dev/null 2>&1

  printf '%s: ' "$uf"
  python3 -I make_svg.py "$B/${uf}_municipios.geojson" "svg_distritos/${uf}_municipios.svg" \
    "$nome — municípios" "dados/${uf}_municipios.json" \
    --distritos "$B/${uf}_distritos.geojson" --nomes-distritos "dados/${uf}_distritos.json"
done
