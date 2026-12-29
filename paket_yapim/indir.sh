#!/usr/bin/env bash
# Paket için gereken dosyaları indirir (bir kez; internet gerekir). Sonra paketi hazirla.sh kurar.
# Her işletim sistemi için: taşınabilir Python, llama.cpp (model sunucusu) ve Python kütüphaneleri.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
D=indirilen
mkdir -p $D/python $D/llama $D/tekerlekler

PY=20261026; PYV=3.12.16
for hedef in x86_64-pc-windows-msvc aarch64-apple-darwin x86_64-unknown-linux-gnu; do
    ad=cpython-$PYV+$PY-$hedef-install_only.tar.gz
    [ -f $D/python/$ad ] || { curl -fL --retry 5 -C - -o $D/python/$ad.part \
        "https://github.com/astral-sh/python-build-standalone/releases/download/$PY/$ad" && mv $D/python/$ad.part $D/python/$ad; }
done

# Dizüstü paketinde denenmiş sürüm (Qwen3.8'i destekliyor).
LB=b12023
for ad in llama-$LB-bin-win-cuda-12.4-x64.zip cudart-llama-bin-win-cuda-12.4-x64.zip \
          llama-$LB-bin-win-vulkan-x64.zip llama-$LB-bin-win-cpu-x64.zip \
          llama-$LB-bin-macos-arm64.tar.gz \
          llama-$LB-bin-ubuntu-cuda-13.4-x64.tar.gz cudart-llama-$LB-bin-ubuntu-cuda-13.4-x64.tar.gz \
          llama-$LB-bin-ubuntu-vulkan-x64.tar.gz llama-$LB-bin-ubuntu-x64.tar.gz; do
    [ -f $D/llama/$ad ] || { curl -fL --retry 5 -C - -o $D/llama/$ad.part \
        "https://github.com/ggml-org/llama.cpp/releases/download/$LB/$ad" && mv $D/llama/$ad.part $D/llama/$ad; }
done

# Kütüphaneler: her platform için bağımlılıklar çözülür, yalnızca hazır (derlenmiş) paketler indirilir.
ISTENEN="PySide6-Essentials==$(../.venv/bin/python -c 'import PySide6; print(PySide6.__version__)') pymupdf==2.0 python-docx==1.2.0 pillow==12.3.0 psutil"
PIPENV=$D/.pip
[ -x $PIPENV/bin/python ] || { uv venv -q --python 3.12 $PIPENV && uv pip install -q --python $PIPENV/bin/python pip; }
rm -rf $D/tekerlekler && mkdir -p $D/tekerlekler
for p in "windows x86_64-pc-windows-msvc win_amd64" \
         "mac aarch64-apple-darwin macosx_14_0_arm64" \
         "linux x86_64-manylinux_2_34 manylinux_2_34_x86_64"; do
    set -- $p
    echo "$ISTENEN" | tr ' ' '\n' > $D/istenen.in
    # PySide6 Mac'te macOS 14 ve sonrasını ister
    MACOSX_DEPLOYMENT_TARGET=14.0 uv pip compile -q --python-version 3.12 --python-platform $2 $D/istenen.in \
        -o $D/tekerlekler/$1.txt
    mkdir -p $D/tekerlekler/$1
    platformlar="--platform $3"
    [ $1 = linux ] && for m in manylinux_2_28_x86_64 manylinux2014_x86_64 manylinux_2_17_x86_64; do
        platformlar="$platformlar --platform $m"; done
    [ $1 = mac ] && platformlar="$platformlar --platform macosx_14_0_universal2"
    $PIPENV/bin/python -m pip download -q --no-deps --only-binary=:all: --python-version 3.12 --implementation cp \
        $platformlar -r $D/tekerlekler/$1.txt -d $D/tekerlekler/$1
done
# Linux: Qt penceresinin istediği, her Ubuntu'da kurulu olmayan küçük sistem kütüphaneleri (Ubuntu 24.04, x86-64).
mkdir -p $D/linux-qt
$PIPENV/bin/python - $D/linux-qt <<'EOF'
import gzip, sys, urllib.request
from pathlib import Path
hedef = Path(sys.argv[1])
gerekli = {"libxcb-cursor0", "libxcb-icccm4", "libxcb-image0", "libxcb-keysyms1", "libxcb-render-util0",
           "libxcb-xinerama0", "libxkbcommon-x11-0", "libxcb-xkb1", "libxcb-shape0", "libxcb-util1"}
ana = "http://archive.ubuntu.com/ubuntu/"
for bolum in ("main", "universe"):
    paketler = gzip.decompress(urllib.request.urlopen(f"{ana}dists/noble/{bolum}/binary-amd64/Packages.gz").read())
    for kayit in paketler.decode().split("\n\n"):
        alan = dict(s.split(": ", 1) for s in kayit.splitlines() if ": " in s and not s.startswith(" "))
        if alan.get("Package") in gerekli:
            if not (hedef / Path(alan["Filename"]).name).exists():
                urllib.request.urlretrieve(ana + alan["Filename"], hedef / Path(alan["Filename"]).name)
            gerekli.discard(alan["Package"])
print("bulunamayan:", gerekli or "yok")
EOF
rm -rf $D/linux-qt/lib && mkdir -p $D/linux-qt/acik
for deb in $D/linux-qt/*.deb; do dpkg-deb -x "$deb" $D/linux-qt/acik; done
mkdir -p $D/linux-qt/lib && cp -a $D/linux-qt/acik/usr/lib/x86_64-linux-gnu/*.so* $D/linux-qt/lib/ && rm -rf $D/linux-qt/acik
echo "İndirme tamam."
