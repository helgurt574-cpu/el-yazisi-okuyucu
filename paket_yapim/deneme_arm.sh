#!/usr/bin/env bash
# YALNIZCA DENEME: Linux paketinin kurulumunu bu (ARM, aarch64) bilgisayarda baştan sona sınar.
# Paketin x86-64 dosyalarının yerine aynı sürümlerin ARM karşılıkları konur; kur.py, calistir.py, masaustu.py aynen kalır.
# Kullanım: ./deneme_arm.sh   (önce hazirla.sh çalışmış olmalı). Deneme paketi: deneme/ElYaziOkuyucu-Linux
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
D=indirilen/arm
mkdir -p $D/tekerlekler
PY=20261026; PYV=3.12.16; LB=b12023
ad=cpython-$PYV+$PY-aarch64-unknown-linux-gnu-install_only.tar.gz
[ -f $D/$ad ] || curl -fsL --retry 5 -o $D/$ad "https://github.com/astral-sh/python-build-standalone/releases/download/$PY/$ad"
for ad in llama-$LB-bin-ubuntu-arm64.tar.gz llama-$LB-bin-ubuntu-cuda-13.4-arm64.tar.gz \
          cudart-llama-$LB-bin-ubuntu-cuda-13.4-arm64.tar.gz llama-$LB-bin-ubuntu-vulkan-arm64.tar.gz; do
    [ -f $D/$ad ] || curl -fsL --retry 5 -o $D/$ad "https://github.com/ggml-org/llama.cpp/releases/download/$LB/$ad"
done
if [ ! -f $D/tekerlekler/linux.txt ]; then
    uv pip compile -q --python-version 3.12 --python-platform aarch64-manylinux_2_39 indirilen/istenen.in -o $D/tekerlekler/linux.txt
    mkdir -p $D/tekerlekler/linux
    indirilen/.pip/bin/python -m pip download -q --no-deps --only-binary=:all: --python-version 3.12 --implementation cp \
        --platform manylinux_2_28_aarch64 --platform manylinux2014_aarch64 --platform manylinux_2_17_aarch64 \
        --platform manylinux_2_39_aarch64 -r $D/tekerlekler/linux.txt -d $D/tekerlekler/linux
fi

T=deneme/ElYaziOkuyucu-Linux
rm -rf deneme && mkdir deneme
cp -al ../paket/ElYaziOkuyucu-Linux $T  # sabit bağlantılarla kopya (yer kaplamaz)
V=$T/veri
# Değiştirilecek dosyalar önce silinir: sabit bağlantılı dosyaya yazmak asıl paketi de değiştirir.
rm -rf $V/llama.json $V/site $V/linux-qt/* $V/python/* $V/llama/* $V/sha256.txt $T/Kur
../.venv/bin/python tekerlek_ac.py $V/site $D/tekerlekler/linux/*.whl
cp $D/cpython-*.tar.gz $V/python/
cp $D/llama-*.tar.gz $D/cudart-*.tar.gz $V/llama/
cat > $V/llama.json <<EOF
{"llama-cuda": ["llama-$LB-bin-ubuntu-cuda-13.4-arm64.tar.gz", "cudart-llama-$LB-bin-ubuntu-cuda-13.4-arm64.tar.gz"],
 "llama-vulkan": ["llama-$LB-bin-ubuntu-vulkan-arm64.tar.gz"], "llama-cpu": ["llama-$LB-bin-ubuntu-arm64.tar.gz"]}
EOF
cp yapim/Kur-aarch64 $T/Kur
(cd $V && find . -type f ! -name sha256.txt -printf '%P\0' | sort -z | xargs -0 sha256sum > sha256.txt)
echo "Deneme paketi hazır: $T"
