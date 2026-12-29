#!/usr/bin/env bash
# Kurulum paketlerini oluşturur: ElYaziOkuyucu-Windows, ElYaziOkuyucu-Mac, ElYaziOkuyucu-Linux
# (her biri tek başına, internetsiz kurulur: içindeki Kur dosyasına, Mac'te .pkg dosyasına çift tıklanır).
# Önce indir.sh çalıştırılmış olmalı.  Paketler ../paket içine yazılır. Kullanım: ./hazirla.sh [sürüm...]
# (varsayılan: 9b ve 9b-egitimli; ikisi de girer, pencerede "Model" listesinden seçilir. "5bit 9b" verilirse ikisi de girer, program bilgisayara göre seçer: kaynak/program/calistir.py)
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
SURUMLER=${*:-9b 9b-egitimli}
OCR=..
# Programın Python'u. .venv kısayolları NTFS kopyasında bozuk olabilir: PYTHON="/usr/bin/python3.12 -S" ve
# PYTHONPATH=../.venv/lib/python3.12/site-packages ile çalıştırılabilir.
PYTHON=${PYTHON:-$OCR/.venv/bin/python}
# Model dosyaları (modeller klasörüne göre yollar): her sürümün modeli ve görüntü kodlayıcısı
DOSYALAR=$(cd $OCR && $PYTHON -c "import ocr_motor, sys; print(*sorted({d for s in sys.argv[1:] for d in ocr_motor.surum_dosyalari(s)}))" $SURUMLER)
D=indirilen
Y=yapim
C=../paket  # paket klasöründe yalnızca paketler durur, bütünü USB'ye kopyalanabilsin
LB=$(ls $D/llama | sed -n 's/^llama-\(b[0-9]*\)-bin-.*/\1/p' | head -1)

# Simge ve Linux'un Kur programı (dosya yöneticisi betikleri çift tıklamayla çalıştırmadığı için)
rm -rf $Y && mkdir -p $Y/simge
$PYTHON simge_yap.py $Y/simge >/dev/null
for a in x86_64 aarch64; do
    ${ZIG:-$D/.pip/bin/python -m ziglang} cc -target $a-linux-musl -Os -s -static -o $Y/Kur-$a kaynak/kur_linux.c
done

ortak() {  # $1: paket klasörü, $2: sistem (windows/mac/linux)
    local V=$1/veri
    mkdir -p $V/program $V/modeller $V/llama
    cp kaynak/kur.py $Y/simge/simge.* $V/
    cp kaynak/program/calistir.py $OCR/ocr_motor.py $OCR/masaustu.py $OCR/dikkatli.py $OCR/toplu.py $V/program/
    echo '{"en_az_bellek_gb": 16}' > $V/program/ayar.json  # sürüm yazılmaz: program kendisi seçer
    # Model dosyaları büyük: kopyalamak yerine sabit bağlantı (aynı diskte yer kaplamaz).
    for d in $DOSYALAR; do mkdir -p $V/modeller/$(dirname $d) && ln $OCR/modeller/$d $V/modeller/$d; done
    # Kütüphaneler açılmış hâlde (kurulumda pip gerekmez; kurulum penceresi de Qt'yi buradan kullanır)
    $PYTHON tekerlek_ac.py $V/site $D/tekerlekler/$2/*.whl >/dev/null
}

ozet() {  # sha256.txt: kurulum, kopyalanan her dosyayı bununla denetler
    (cd $1/veri && find . -type f ! -name sha256.txt -printf '%P\0' | sort -z | xargs -0 sha256sum > sha256.txt)
    echo "$(du -sh $1 | cut -f1)  $1"
}

mkdir -p $C && rm -rf $C/ElYaziOkuyucu-Windows $C/ElYaziOkuyucu-Mac $C/ElYaziOkuyucu-Linux

# ---- Windows: Kur.bat -> veri\python\pythonw.exe veri\kur.py (Python açılmış hâlde: Windows'ta kurulum aracı gerekmez)
P=$C/ElYaziOkuyucu-Windows
ortak $P windows
tar -xzf $D/python/*x86_64-pc-windows-msvc*.tar.gz -C $P/veri  # -> veri/python
cp $D/llama/*win-* $P/veri/llama/
cat > $P/veri/llama.json <<EOF
{"llama-cuda": ["llama-$LB-bin-win-cuda-12.4-x64.zip", "cudart-llama-bin-win-cuda-12.4-x64.zip"],
 "llama-vulkan": ["llama-$LB-bin-win-vulkan-x64.zip"], "llama-cpu": ["llama-$LB-bin-win-cpu-x64.zip"]}
EOF
cp kaynak/Kur.bat $P/ && cp BENIOKU-Windows.txt $P/BENIOKU.txt
for f in $P/Kur.bat $P/BENIOKU.txt; do sed -i 's/\r\?$/\r/' "$f"; done
ozet $P

# ---- Mac: tek dosyalık kurulum paketi (.pkg): macOS'un kendi Yükleyici'si programı Uygulamalar klasörüne kurar
# (eski Kur.app paketin yanındaki veri klasörünü arıyordu; macOS uygulamayı başka yerden açınca bulamıyordu)
P=$C/ElYaziOkuyucu-Mac
mkdir -p $P
./mac_paketi.sh "$P/El Yazısı Okuyucu.pkg" $DOSYALAR
cp BENIOKU-Mac.txt $P/BENIOKU.txt
echo "$(du -sh $P | cut -f1)  $P"

# ---- Linux: Kur (küçük program) -> veri/kur.sh -> veri/kur.py
P=$C/ElYaziOkuyucu-Linux
ortak $P linux
mkdir -p $P/veri/python $P/veri/linux-qt && cp $D/python/*x86_64-unknown-linux-gnu*.tar.gz $P/veri/python/
cp $D/llama/*ubuntu-* $P/veri/llama/
cat > $P/veri/llama.json <<EOF
{"llama-cuda": ["llama-$LB-bin-ubuntu-cuda-13.4-x64.tar.gz", "cudart-llama-$LB-bin-ubuntu-cuda-13.4-x64.tar.gz"],
 "llama-vulkan": ["llama-$LB-bin-ubuntu-vulkan-x64.tar.gz"], "llama-cpu": ["llama-$LB-bin-ubuntu-x64.tar.gz"]}
EOF
# Qt'nin her Ubuntu'da bulunmayan kütüphaneleri; bağlantılar gerçek dosyaya çevrilir (exFAT bağlantı taşıyamaz)
for l in $D/linux-qt/lib/*; do [ -L "$l" ] && cp -L "$l" $P/veri/linux-qt/; done
cp kaynak/kur.sh kaynak/baslat.sh $P/veri/ && cp $Y/Kur-x86_64 $P/Kur
chmod +x $P/Kur $P/veri/kur.sh $P/veri/baslat.sh
cp BENIOKU-Linux.txt $P/BENIOKU.txt
ozet $P

echo "Paketler hazır (sürümler: $SURUMLER)."
