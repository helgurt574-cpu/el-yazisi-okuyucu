#!/usr/bin/env bash
# Mac kurulum paketini (.pkg) oluşturur. Çift tıklanınca macOS'un kendi Yükleyici'si açılır ve
# "El Yazısı Okuyucu.app"i Uygulamalar klasörüne kurar. Uygulama her şeyi içinde taşır (Python, kütüphaneler,
# llama.cpp, model), açılmak için paketteki başka bir dosyaya gerek duymaz; kayıtlarını
# ~/Library/Application Support'a, okunan metinleri Belgeler'e yazar.
# hazirla.sh çağırır. Kullanım: mac_paketi.sh <hedef.pkg> <model dosyaları (modeller klasörüne göre)...>
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
HEDEF=$(readlink -f "$1"); shift
OCR=..
D=indirilen
Y=yapim/mac
AD="El Yazısı Okuyucu"
SURUM=$(date +%Y.%m.%d)
PY=$(cd $D/python && ls *aarch64-apple-darwin*.tar.gz)
PYS=$(echo "$PY" | sed -n 's/^cpython-\([0-9]*\.[0-9]*\)\..*/\1/p')  # ör. 3.12

rm -rf $Y && mkdir -p $Y/kok $Y/betik
A="$Y/kok/$AD.app/Contents"
R="$A/Resources"
mkdir -p "$A/MacOS" "$R/python" "$R/program" "$R/modeller" "$R/llama-mac"

# Uygulamanın asıl programı (Apple işlemcisi için derlenmiş, imzalı; içerdeki Python'u açar)
${ZIG:-$D/.pip/bin/python -m ziglang} cc -target aarch64-macos.14.0 -Os -o "$A/MacOS/baslat" kaynak/mac/baslat.c
sed "s/SURUM/$SURUM/g" kaynak/mac/Info.plist > "$A/Info.plist"
[ -f yapim/simge/simge.icns ] || { mkdir -p yapim/simge && ${PYTHON:-$OCR/.venv/bin/python} simge_yap.py yapim/simge >/dev/null; }
cp yapim/simge/simge.icns yapim/simge/simge.png "$R/"

# Python ve kütüphaneler
tar -xzf "$D/python/$PY" -C "$R/python" --strip-components=1
${PYTHON:-$OCR/.venv/bin/python} tekerlek_ac.py "$R/python/lib/python$PYS/site-packages" $D/tekerlekler/mac/*.whl >/dev/null

# Model sunucusu (llama.cpp)
tar -xzf $D/llama/*macos-arm64*.tar.gz -C "$R/llama-mac" --strip-components=1

# Program
cp kaynak/program/calistir.py $OCR/ocr_motor.py $OCR/masaustu.py $OCR/dikkatli.py $OCR/toplu.py "$R/program/"
cat > "$R/program/ayar.json" <<EOF
{"en_az_bellek_gb": 16, "cikti": "~/Documents/$AD", "kayitlar": "~/Library/Application Support/$AD"}
EOF

# Model: Bom (paketin dosya listesi) 4 GB'tan büyük dosya taşıyamaz; büyük dosya llama.cpp'nin okuduğu
# parçalara bölünür (Model-00001-of-00002.gguf …; ocr_motor ilk parçayı kendisi bulur).
for d in "$@"; do
    mkdir -p "$R/modeller/$(dirname "$d")"
    if [ "$(stat -c %s "$OCR/modeller/$d")" -gt $((3500 * 1024 * 1024)) ]; then
        araclar/llama-gguf-split --split --split-max-size 3G "$OCR/modeller/$d" "$R/modeller/${d%.gguf}" >/dev/null
    else
        cp "$OCR/modeller/$d" "$R/modeller/$d"
    fi
done

# Python dosyaları önceden derlenir: Uygulamalar klasörüne yazılamadığı için her açılışta derlenmesin.
python3 -m compileall -q -j 0 --invalidation-mode checked-hash "$R/python/lib/python$PYS" "$R/program" >/dev/null || true
chmod -R u+w,go-w,a+rX "$Y/kok"

cp kaynak/mac/postinstall $Y/betik/ && chmod 755 $Y/betik/postinstall
${PYTHON:-$OCR/.venv/bin/python} pkg_yap.py "$Y/kok" $Y/betik "$HEDEF" yerel.el-yazisi-okuyucu "$SURUM" "$AD" /Applications
