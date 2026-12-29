#!/bin/sh
# Mac ve Linux: taşınabilir Python'u geçici bir klasöre açıp kurulum penceresini (kur.py) başlatır.
# Kur.app (Mac) ya da Kur (Linux) çift tıklanınca çalışır; internet gerekmez.
VERI=$(cd "$(dirname "$0")" && pwd)

uyari() {
    if [ "$(uname)" = Darwin ]; then
        osascript -e "display alert \"El Yazısı Okuyucu\" message \"$1\"" >/dev/null 2>&1
    elif command -v zenity >/dev/null 2>&1; then
        zenity --error --title "El Yazısı Okuyucu" --text "$1" 2>/dev/null
    else
        notify-send "El Yazısı Okuyucu" "$1" 2>/dev/null
    fi
    echo "$1" >&2
}

if [ "$(uname)" = Darwin ]; then
    [ "$(uname -m)" = arm64 ] || { uyari "Bu paket yalnızca Apple işlemcili (M1, M2, M3, M4…) Mac'lerde çalışır."; exit 1; }
    xattr -dr com.apple.quarantine "$VERI/.." 2>/dev/null
fi
GECICI=$(mktemp -d "${TMPDIR:-/tmp}/el-yazisi-kur.XXXXXX") || { uyari "Geçici klasör açılamadı."; exit 1; }
trap 'rm -rf "$GECICI"' EXIT INT TERM
if ! tar -xzf "$VERI"/python/*.tar.gz -C "$GECICI" --strip-components=1; then
    uyari "Kurulum dosyaları açılamadı; paket eksik ya da bozuk kopyalanmış olabilir. Paketi yeniden kopyalayın."
    exit 1
fi
if [ "$(uname)" = Linux ]; then
    # Qt'nin her Ubuntu'da kurulu olmayan kütüphaneleri; Wayland oturumunda doğrudan Wayland kullanılır.
    export LD_LIBRARY_PATH="$VERI/linux-qt${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    [ -n "$WAYLAND_DISPLAY" ] && export QT_QPA_PLATFORM="${QT_QPA_PLATFORM:-wayland;xcb}"
fi
"$GECICI/bin/python3" -B "$VERI/kur.py"  # -B: paketin içine .pyc yazılmaz (denetim bozulmasın)
case $? in
    0|3) ;;  # 3: kur.py hatayı kendisi gösterdi
    *) uyari "Kurulum penceresi açılamadı. Ayrıntı: ${TMPDIR:-/tmp}/el-yazisi-okuyucu-kurulum.log" ;;
esac
