#!/usr/bin/env bash
# Baixa as malhas municipais da API de malhas v4 do IBGE e gera os SVGs.
#
#   qualidade=maxima        -> dados/              -> svg/
#   qualidade=intermediaria -> dados_intermediaria/ -> svg_intermediaria/
#   qualidade=minima        -> dados_minima/        -> svg_minima/
#
# Para cada UF: baixa <pasta>/<UF>_malha.geojson; se remove_ilhas.py descartar
# algum polígono (ilhas oceânicas), grava <UF>_malha_sem_ilhas.geojson e usa-o;
# gera o SVG com make_svg.py usando os nomes de dados/<UF>_municipios.json
# (API de localidades v1, baixado se ausente).
#
# A v4 não aceita o parâmetro periodo (devolve sempre a malha vigente), por isso
# os GeoJSON baixados ficam versionados como registro da edição usada.
# Use --forcar para baixar de novo malhas já presentes.
#
# Requer: python3, curl.
set -euo pipefail
cd "$(dirname "$0")"

API=https://servicodados.ibge.gov.br/api
FORCAR=${1:-}
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

baixar() {  # url destino
  curl -sS -f -m 300 --retry 3 --retry-delay 5 -o "$2.part" "$1" && mv "$2.part" "$2"
}

[ -s dados/estados.json ] || baixar "$API/v1/localidades/estados" dados/estados.json

for par in maxima:dados:svg intermediaria:dados_intermediaria:svg_intermediaria minima:dados_minima:svg_minima; do
  IFS=: read -r qualidade dados svg <<< "$par"
  mkdir -p "$dados" "$svg"
  echo "## qualidade=$qualidade"

  python3 -I -c "import json;[print(e['id'],e['sigla'],e['nome'],sep='\t') for e in json.load(open('dados/estados.json'))]" |
  while IFS=$'\t' read -r id uf nome; do
    nomes="dados/${uf}_municipios.json"
    [ -s "$nomes" ] || baixar "$API/v1/localidades/estados/$id/municipios" "$nomes"

    malha="$dados/${uf}_malha.geojson"
    if [ "$FORCAR" = --forcar ] || [ ! -s "$malha" ]; then
      baixar "$API/v4/malhas/estados/$id?intrarregiao=municipio&qualidade=$qualidade&formato=application/vnd.geo%2Bjson" "$malha"
    fi

    sem_ilhas="$dados/${uf}_malha_sem_ilhas.geojson"
    python3 -I remove_ilhas.py "$malha" "$TMP/sem_ilhas.geojson" 2> "$TMP/log"
    if [ -s "$TMP/log" ]; then
      mv "$TMP/sem_ilhas.geojson" "$sem_ilhas"; fonte="$sem_ilhas"
    else
      rm -f "$sem_ilhas"; fonte="$malha"
    fi

    printf '%s: ' "$uf"
    python3 -I make_svg.py "$fonte" "$svg/${uf}_municipios.svg" "$nome — municípios" "$nomes"
  done
done
