#!/bin/sh
# Receta del modelo de percusión del motor estándar (src/partituras/models/drums_id.npz, etapa 6 de la 2.0).
#
#     sh tools/instrument-training/receta_drums.sh CARPETA_DE_TRABAJO
#
# Genera 12 000 clips sintéticos en cuatro tandas de 3000 (12 bloques de 250), saca sus rasgos, prepara seis
# conjuntos de prueba con un SoundFont que el modelo no oye al entrenar, entrena y mide. Reanudable: si se corta,
# al relanzarla salta los bloques ya hechos. Solo datos sintéticos: ninguna obra con derechos.
#   t: banda alineada con la batería (60 %)            k: además, kits al azar
#   v: además, bandas de viento y mezcla procesada     w: además, mano derecha en ride o crash
#
# Variables (con valores por defecto de Arch/CachyOS): SF_TRAIN (SoundFonts de entrenamiento, separados por comas;
# el modelo de la app usó FluidR3_GM.sf2 y GeneralUser-GS.sf2; FluidR3_GS.sf2 no sirve: es un complemento y sale
# mudo), SF_TEST (SoundFont de las pruebas), PY (Python con
# scikit-learn). Tarda en torno a hora y media con 24 hilos; el entrenamiento, unos 25 minutos.
set -e
W=${1:?falta la carpeta de trabajo}
R=$(cd "$(dirname "$0")/../.." && pwd)
PY=${PY:-$R/.venv/bin/python}
SF_TRAIN=${SF_TRAIN:-/usr/share/soundfonts/FluidR3_GM.sf2}
SF_TEST=${SF_TEST:-$W/sf/MuseScore_General.sf3}
T=$R/tools/instrument-training
mkdir -p "$W/feats" "$W/modelos"
[ -f "$SF_TEST" ] || { echo "falta el SoundFont de las pruebas: $SF_TEST"; exit 1; }
cd "$R"

lote() {  # nombre semilla opciones...
  n=$1; s=$2; shift 2
  [ -s "$W/feats/$n.npz" ] && return 0
  rm -rf "$W/train/$n"
  "$PY" "$T/gen_drums.py" "$W/train/$n" 250 --soundfonts "$SF_TRAIN" --seed "$s" "$@" > /dev/null 2>&1 &&
  OMP_NUM_THREADS=2 "$PY" "$T/train_drums.py" feats "$W/train/$n" "$W/feats/$n.tmp.npz" > "$W/feats/$n.log" 2>&1 &&
  mv "$W/feats/$n.tmp.npz" "$W/feats/$n.npz" && rm -rf "$W/train/$n"
}
prueba() {  # nombre clips semilla opciones...
  n=$1; c=$2; s=$3; shift 3
  [ -f "$W/$n/.hecho" ] && return 0
  rm -rf "$W/$n"
  "$PY" "$T/gen_drums.py" "$W/$n" "$c" --soundfonts "$SF_TEST" --seed "$s" "$@" > /dev/null 2>&1 && touch "$W/$n/.hecho"
}

for i in $(seq 1 12); do lote t$i $((100 + i)) --alineado 0.6 & done; wait
for i in $(seq 1 12); do lote k$i $((300 + i)) --alineado 0.6 --kits & done
prueba test_banda 200 901 --alineado 1 &
prueba test_antes 150 902 &
prueba test_kits 150 903 --alineado 0.7 --kits &
wait
for i in $(seq 1 12); do lote v$i $((500 + i)) --alineado 0.7 --kits --vientos 0.5 --mezcla 0.6 & done
prueba test_vientos 150 904 --alineado 1 --kits --vientos 1 --mezcla 0.5 &
prueba test_mezcla 150 905 --alineado 0.7 --kits --mezcla 1 &
wait
for i in $(seq 1 12); do lote w$i $((700 + i)) --alineado 0.7 --kits --vientos 0.3 --mezcla 0.5 --platos 0.5 & done
prueba test_platos 150 906 --alineado 0.7 --kits --mezcla 0.5 --platos 1 &
wait
echo "rasgos: $(ls "$W"/feats/[tkvw]*.npz | wc -l)/48 bloques"

[ -s "$W/modelos/drums_id.npz" ] ||
  OMP_NUM_THREADS=12 "$PY" "$T/train_drums.py" train "$W"/feats/[tkvw]*.npz --out "$W/modelos/drums_id.npz" \
    > "$W/modelos/drums_id.log" 2>&1
OMP_NUM_THREADS=1 "$PY" "$T/bench_drums.py" sinteticos "$W/modelos/drums_id.npz" "$W/test_banda" "$W/test_antes" \
  "$W/test_kits" "$W/test_vientos" "$W/test_mezcla" "$W/test_platos" | tee "$W/modelos/drums_id.txt"
