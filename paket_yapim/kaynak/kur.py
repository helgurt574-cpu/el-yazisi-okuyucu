"""El Yazısı Okuyucu – kurulum penceresi (Windows, Mac, Linux). İnternet gerekmez.

Paketteki Kur dosyası (Windows: Kur.bat, Mac: Kur.app, Linux: Kur) bu betiği taşınabilir Python ile açar.
Kurulum:
  1. Dosyaları (Python ve kütüphaneleri, model, program) bilgisayara kopyalar; kopyalarken bozuk olup
     olmadığını denetler (sha256),
  2. Model sunucusunu (llama.cpp) açar,
  3. Masaüstüne ve program menüsüne simge koyar.
Pencere Qt ile çizilir (programın kendisi gibi); kütüphaneler pakette açılmış hâlde durur (veri/site).
Program zaten kuruluysa yeniden kurmayı ya da kaldırmayı sunar. Okunan metinler Belgeler klasörüne kaydedilir.
"""

import hashlib
import json
import os
import platform
import queue
import shlex
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import traceback
import zipfile
from pathlib import Path

AD = "El Yazısı Okuyucu"
VERI = Path(__file__).resolve().parent  # paketin veri klasörü
sys.path.insert(0, str(VERI / "site"))  # Qt ve diğer kütüphaneler (hazirla.sh açar)
AYAR = json.loads((VERI / "program/ayar.json").read_text(encoding="utf-8"))
LLAMA = json.loads((VERI / "llama.json").read_text(encoding="utf-8"))  # kurulu klasör -> açılacak arşivler
GUNLUK = Path(tempfile.gettempdir()) / "el-yazisi-okuyucu-kurulum.log"
ISARET = ".el-yazisi-okuyucu"  # kurulum klasörünü tanır: kaldırırken yalnızca bu dosyanın olduğu klasör silinir
PENCERESIZ = 0x08000000 if sys.platform == "win32" else 0  # Windows: arkada siyah pencere açılmasın

if sys.platform == "win32":
    SISTEM = "windows"
    _YEREL = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    VARSAYILAN, KAYIT = _YEREL / "ElYaziOkuyucu", _YEREL / "ElYaziOkuyucu-kurulum.json"
elif sys.platform == "darwin":
    SISTEM = "mac"
    _DESTEK = Path.home() / "Library/Application Support"
    VARSAYILAN, KAYIT = _DESTEK / "ElYaziOkuyucu", _DESTEK / "ElYaziOkuyucu-kurulum.json"
else:
    SISTEM = "linux"
    _PAYLASIM = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    VARSAYILAN, KAYIT = _PAYLASIM / "el-yazisi-okuyucu", _PAYLASIM / "el-yazisi-okuyucu-kurulum.json"


SITE = ("python/Lib/site-packages" if SISTEM == "windows"
        else f"python/lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages")


def gunluge(*satir):
    with open(GUNLUK, "a", encoding="utf-8") as f:
        print(time.strftime("%F %T"), *satir, file=f)


def sure_yazi(sn: float) -> str:
    sn = int(sn)
    return f"{sn // 60} dk {sn % 60} sn" if sn >= 60 else f"{sn} sn"


# ---------------------------------------------------------------- bilgisayar bilgileri

def _windows_klasoru(csidl: int) -> Path:
    import ctypes
    tampon = ctypes.create_unicode_buffer(1024)
    ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, tampon)
    return Path(tampon.value)


def _xdg_klasoru(ad: str, yedek: str) -> Path:
    try:
        yol = Path(subprocess.run(["xdg-user-dir", ad], capture_output=True, text=True).stdout.strip())
        if yol.is_dir() and yol != Path.home():
            return yol
    except OSError:
        pass
    return Path.home() / yedek


def masaustu() -> Path:
    if SISTEM == "windows":
        return _windows_klasoru(0x10)
    if SISTEM == "linux":
        return _xdg_klasoru("DESKTOP", "Desktop")
    return Path.home() / "Desktop"


def belgeler() -> Path:
    if SISTEM == "windows":
        return _windows_klasoru(0x05)
    if SISTEM == "linux":
        return _xdg_klasoru("DOCUMENTS", "Documents")
    return Path.home() / "Documents"


def bellek_gb() -> float:
    try:
        if SISTEM == "windows":
            import ctypes

            class Durum(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + [
                    (ad, ctypes.c_ulonglong) for ad in ("toplam", "bos", "s1", "s2", "s3", "s4", "s5")]

            d = Durum()
            d.dwLength = ctypes.sizeof(Durum)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(d))
            return d.toplam / 1024 ** 3
        if SISTEM == "mac":
            return int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout) / 1024 ** 3
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3
    except Exception:  # noqa: BLE001 – yalnızca bilgi amaçlı
        return 0.0


def engel() -> str | None:
    """Bu bilgisayarda program çalışamayacaksa nedenini döndürür."""
    if SISTEM == "mac":
        if platform.machine() != "arm64":
            return "Bu paket yalnızca Apple işlemcili (M1, M2, M3, M4…) Mac'lerde çalışır."
        surum = platform.mac_ver()[0]
        if surum and int(surum.split(".")[0]) < 14:
            return f"macOS {surum} çok eski; en az macOS 14 (Sonoma) gerekli."
    if SISTEM == "linux":
        glibc = platform.libc_ver()[1]
        if glibc and tuple(map(int, glibc.split(".")[:2])) < (2, 38):
            return f"Bu Linux sürümü çok eski (glibc {glibc}); Ubuntu 24.04 ya da sonrası gerekli."
    if SISTEM == "windows" and sys.getwindowsversion().build < 17763:
        return "Windows sürümü çok eski; Windows 10 (1809 ya da sonrası) veya Windows 11 gerekli."
    return None


def ozetler() -> list[tuple[str, str]]:
    """sha256.txt: (özet, veri klasörüne göre yol)."""
    return [tuple(s.split(maxsplit=1)) for s in (VERI / "sha256.txt").read_text(encoding="utf-8").splitlines() if s]


def gereken_bayt() -> int:
    """Kurulumun kaplayacağı yer (kopyalanan dosyalar + açılan arşivler + kütüphaneler) ve biraz pay."""
    return sum((VERI / y).stat().st_size for _, y in ozetler() if (VERI / y).exists()) + 3 * 1024 ** 3


def kurulu_yer() -> Path | None:
    try:
        yer = Path(json.loads(KAYIT.read_text(encoding="utf-8"))["yer"])
    except (OSError, ValueError, KeyError):
        return VARSAYILAN if (VARSAYILAN / ISARET).exists() else None
    return yer if (yer / ISARET).exists() else None


def bos_yer(yer: Path) -> int:
    while not yer.exists() and yer != yer.parent:
        yer = yer.parent
    return shutil.disk_usage(yer).free


# ---------------------------------------------------------------- simgeler

def _windows_kisayolu(kisayol: Path, hedef: Path):
    komut = ("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:KISAYOL);"
             "$s.TargetPath=$env:HEDEF;$s.Arguments=$env:ARGUMAN;$s.WorkingDirectory=$env:KLASOR;"
             "$s.IconLocation=$env:SIMGE;$s.Save()")
    kisayol.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", komut], check=False,
                   creationflags=PENCERESIZ, env={
                       **os.environ, "KISAYOL": str(kisayol), "HEDEF": str(hedef / "python/pythonw.exe"),
                       "ARGUMAN": f'"{hedef / "program/calistir.py"}"', "KLASOR": str(hedef),
                       "SIMGE": str(hedef / "simge.ico")})


def _mac_uygulamasi(uyg: Path, hedef: Path):
    """Terminal açmayan küçük uygulama paketi (.app)."""
    shutil.rmtree(uyg, ignore_errors=True)
    (uyg / "Contents/MacOS").mkdir(parents=True)
    (uyg / "Contents/Resources").mkdir()
    shutil.copy2(hedef / "simge.icns", uyg / "Contents/Resources/simge.icns")
    (uyg / "Contents/Info.plist").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
        '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n<plist version="1.0"><dict>'
        f"<key>CFBundleName</key><string>{AD}</string><key>CFBundleExecutable</key><string>baslat</string>"
        "<key>CFBundleIconFile</key><string>simge</string>"
        "<key>CFBundleIdentifier</key><string>yerel.el-yazisi-okuyucu</string>"
        "<key>CFBundlePackageType</key><string>APPL</string></dict></plist>\n", encoding="utf-8")
    betik = uyg / "Contents/MacOS/baslat"
    betik.write_text(f"#!/bin/bash\nexec {shlex.quote(str(hedef / 'python/bin/python3'))} "
                     f"{shlex.quote(str(hedef / 'program/calistir.py'))}\n", encoding="utf-8")
    betik.chmod(0o755)


def simge_yerleri() -> list[Path]:
    """Kurulumun koyduğu simgeler (kaldırırken silinir)."""
    if SISTEM == "windows":
        return [masaustu() / f"{AD}.lnk", _windows_klasoru(0x02) / f"{AD}.lnk"]
    if SISTEM == "mac":
        return [masaustu() / f"{AD}.app", Path.home() / "Applications" / f"{AD}.app"]
    return [masaustu() / "el-yazisi-okuyucu.desktop",
            Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "applications/el-yazisi-okuyucu.desktop"]


def simgeleri_koy(hedef: Path):
    yerler = simge_yerleri()
    if SISTEM == "windows":
        for kisayol in yerler:
            _windows_kisayolu(kisayol, hedef)
    elif SISTEM == "mac":
        for uyg in yerler:
            _mac_uygulamasi(uyg, hedef)
    else:
        girdi = (f"[Desktop Entry]\nType=Application\nName={AD}\n"
                 "Comment=El yazısı sayfaları offline olarak yazıya döker\n"
                 f'Exec="{hedef / "baslat.sh"}"\nIcon={hedef / "simge.png"}\n'
                 "Terminal=false\nCategories=Office;Utility;\n")
        for kisayol in reversed(yerler):  # önce program menüsü
            if not kisayol.parent.is_dir() and kisayol.parent.name != "applications":
                continue  # masaüstü klasörü yoksa
            kisayol.parent.mkdir(parents=True, exist_ok=True)
            kisayol.write_text(girdi, encoding="utf-8")
            kisayol.chmod(0o755)
            subprocess.run(["gio", "set", str(kisayol), "metadata::trusted", "true"], check=False,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def programi_ac(hedef: Path):
    if SISTEM == "windows":
        subprocess.Popen([str(hedef / "python/pythonw.exe"), str(hedef / "program/calistir.py")], cwd=hedef,
                         creationflags=0x00000008 | 0x00000200)  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    elif SISTEM == "mac":
        subprocess.Popen(["open", str(simge_yerleri()[1])])
    else:
        subprocess.Popen([str(hedef / "baslat.sh")], cwd=hedef, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def kaldir(yer: Path):
    for s in simge_yerleri():
        if s.is_dir():
            shutil.rmtree(s, ignore_errors=True)
        elif s.exists():
            s.unlink()
    if (yer / ISARET).exists():
        shutil.rmtree(yer)
    KAYIT.unlink(missing_ok=True)


# ---------------------------------------------------------------- kurulum işi

class Vazgecildi(Exception):
    pass


class KurulumHatasi(Exception):
    pass


class Kurulum(threading.Thread):
    """Asıl iş; pencereye kuyruktan haber verir (adim, ayrinti, oran)."""

    ADIMLAR = 3

    def __init__(self, hedef: Path, eski: Path | None, kuyruk: queue.Queue):
        super().__init__(daemon=True)
        self.hedef, self.eski, self.kuyruk = hedef, eski, kuyruk
        self.dur = threading.Event()
        self.oran = 0.0

    def haber(self, **bilgi):
        self.kuyruk.put(bilgi)

    def run(self):
        try:
            self.kur()
            self.haber(bitti=True)
        except Vazgecildi:
            self.temizle()
            self.haber(vazgecildi=True)
        except KurulumHatasi as h:
            gunluge("HATA", h)
            self.temizle()
            self.haber(hata=str(h))
        except Exception:  # noqa: BLE001
            gunluge(traceback.format_exc())
            self.temizle()
            self.haber(hata=f"Beklenmeyen bir hata oldu. Ayrıntı: {GUNLUK}")

    def temizle(self):
        if (self.hedef / ISARET).exists():
            shutil.rmtree(self.hedef, ignore_errors=True)

    # Kopyalanan dosyalar: veri klasöründeki yol -> kurulum klasöründeki yol (diğerleri yalnızca denetlenir)
    def kopya_yeri(self, yol: str) -> Path | None:
        ilk, _, kalan = yol.partition("/")
        if ilk in ("program", "modeller") or yol.startswith("simge.") or yol == "baslat.sh":
            return self.hedef / yol
        if ilk == "python" and SISTEM == "windows":
            return self.hedef / yol
        if ilk == "site":  # kütüphaneler -> kurulan Python'un site-packages klasörü
            return self.hedef / SITE / kalan
        if ilk == "linux-qt":
            return self.hedef / "qtlib" / kalan
        return None

    def kur(self):
        gunluge("kurulum:", VERI, "->", self.hedef)
        if self.eski:
            self.haber(adim="Eski kurulum kaldırılıyor…", oran=0)
            try:
                kaldir(self.eski)
            except OSError as h:
                raise KurulumHatasi(f"Eski kurulum silinemedi ({h}). Program açıksa kapatıp yeniden deneyin.")
        if self.hedef.exists() and any(self.hedef.iterdir()) and not (self.hedef / ISARET).exists():
            raise KurulumHatasi(f"{self.hedef} klasörü boş değil; başka bir yer seçin.")
        shutil.rmtree(self.hedef, ignore_errors=True)
        self.hedef.mkdir(parents=True)
        (self.hedef / ISARET).write_text(AD, encoding="utf-8")

        # 1. kopyala ve denetle (işin büyük kısmı: ilerlemenin %95'i)
        liste = ozetler()
        toplam = sum((VERI / y).stat().st_size for _, y in liste if (VERI / y).exists()) or 1
        islenen, bozuk = 0, []
        for no, (ozet, yol) in enumerate(liste):
            kaynak, hedef = VERI / yol, self.kopya_yeri(yol)
            if not kaynak.exists():
                bozuk.append(yol)
                continue
            if no % 50 == 0 or kaynak.stat().st_size > 10 ** 8:
                self.haber(adim=f"1/{self.ADIMLAR} · Dosyalar kopyalanıyor ve denetleniyor", ayrinti=Path(yol).name)
            h = hashlib.sha256()
            if hedef:
                hedef.parent.mkdir(parents=True, exist_ok=True)
            gecici = hedef.with_name(hedef.name + ".yarim") if hedef else None
            with open(kaynak, "rb") as f, (open(gecici, "wb") if gecici else open(os.devnull, "wb")) as y:
                while parca := f.read(8 * 1024 * 1024):
                    if self.dur.is_set():
                        raise Vazgecildi
                    h.update(parca)
                    y.write(parca)
                    islenen += len(parca)
                    self.haber(oran=0.95 * islenen / toplam)
            if h.hexdigest() != ozet:
                bozuk.append(yol)
                if gecici:
                    gecici.unlink(missing_ok=True)
            elif gecici:
                os.replace(gecici, hedef)
        if bozuk:
            gunluge("bozuk:", *bozuk)
            ornek = "\n".join("  " + b for b in bozuk[:6]) + ("\n  …" if len(bozuk) > 6 else "")
            raise KurulumHatasi("Şu dosyalar eksik ya da bozuk (kopyalama yarım kalmış olabilir):\n"
                                f"{ornek}\n\nPaketi yeniden kopyalayıp kurulumu tekrarlayın.")
        if SISTEM != "windows":  # Mac/Linux: Kur dosyasının geçici klasöre açtığı Python
            shutil.copytree(sys.base_prefix, self.hedef / "python", symlinks=True, dirs_exist_ok=True)
        if SISTEM == "linux":
            (self.hedef / "baslat.sh").chmod(0o755)

        # 2. model sunucusu
        self.haber(adim=f"2/{self.ADIMLAR} · Model sunucusu hazırlanıyor", ayrinti="llama.cpp")
        for klasor, arsivler in LLAMA.items():
            for arsiv in arsivler:
                ac(VERI / "llama" / arsiv, self.hedef / klasor)
            if SISTEM != "windows":
                for dosya in (self.hedef / klasor).iterdir():
                    if dosya.is_file() and not dosya.suffix:
                        dosya.chmod(0o755)
            if not list((self.hedef / klasor).glob("llama-server*")):
                raise KurulumHatasi(f"Model sunucusu açılamadı: {klasor}")
        self.haber(oran=0.98)

        # 3. ayarlar ve simgeler
        self.haber(adim=f"3/{self.ADIMLAR} · Masaüstü simgesi ekleniyor", ayrinti="")
        cikti = belgeler() / AD
        cikti.mkdir(parents=True, exist_ok=True)
        ayar_yolu = self.hedef / "program/ayar.json"
        ayar_yolu.write_text(json.dumps({**AYAR, "cikti": str(cikti)}, ensure_ascii=False), encoding="utf-8")
        simgeleri_koy(self.hedef)
        KAYIT.parent.mkdir(parents=True, exist_ok=True)
        KAYIT.write_text(json.dumps({"yer": str(self.hedef), "surum": AYAR.get("surum", "otomatik"),
                                     "tarih": time.strftime("%F %T")}, ensure_ascii=False), encoding="utf-8")
        self.haber(oran=1.0)
        gunluge("kurulum tamam")


def ac(arsiv: Path, hedef: Path):
    """Arşivi hedefe açar; arşivin içinde tek bir üst klasör varsa onu atlar."""
    gecici = hedef.with_name(hedef.name + ".gecici")
    shutil.rmtree(gecici, ignore_errors=True)
    gecici.mkdir(parents=True)
    if arsiv.name.endswith(".zip"):
        with zipfile.ZipFile(arsiv) as z:
            z.extractall(gecici)
    else:
        with tarfile.open(arsiv) as t:
            t.extractall(gecici, filter="tar")
    icerik = list(gecici.iterdir())
    kaynak = icerik[0] if len(icerik) == 1 and icerik[0].is_dir() else gecici
    hedef.mkdir(parents=True, exist_ok=True)
    for oge in kaynak.iterdir():
        shutil.move(str(oge), hedef / oge.name)
    shutil.rmtree(gecici, ignore_errors=True)


# ---------------------------------------------------------------- pencere

def hata_kutusu(mesaj: str):
    """Qt açılamazsa sistemin kendi uyarı kutusu."""
    gunluge("HATA:", mesaj)
    try:
        if SISTEM == "windows":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, mesaj, AD, 0x10)
        elif SISTEM == "mac":
            subprocess.run(["osascript", "-e", f"display alert {json.dumps(AD)} message {json.dumps(mesaj)}"])
        elif shutil.which("zenity"):
            subprocess.run(["zenity", "--error", "--title", AD, "--text", mesaj])
    except Exception:  # noqa: BLE001
        pass


try:
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QColor, QFont, QIcon, QPalette
    from PySide6.QtWidgets import (QApplication, QFileDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar,
                                   QPushButton, QVBoxLayout, QWidget)
except ImportError:
    gunluge(traceback.format_exc())
    hata_kutusu("Kurulum penceresi açılamadı: paket eksik ya da bozuk kopyalanmış olabilir. "
                f"Paketi yeniden kopyalayın.\n\nAyrıntı: {GUNLUK}")
    sys.exit(3)  # kur.sh ikinci bir uyarı göstermesin

SOLUK, KIRMIZI, YESIL = "#a0a3a8", "#ff6b6b", "#6fcf7f"


def tema(uygulama: QApplication):
    """Programın karanlık temasıyla aynı (masaustu.tema_uygula)."""
    uygulama.setStyle("Fusion")
    renk = QPalette()
    for rol, deger in ((QPalette.Window, "#2b2d30"), (QPalette.WindowText, "#e6e6e6"), (QPalette.Base, "#1e1f22"),
                       (QPalette.Text, "#e6e6e6"), (QPalette.Button, "#3c3f41"), (QPalette.ButtonText, "#e6e6e6"),
                       (QPalette.Highlight, "#3b82f6"), (QPalette.HighlightedText, "#ffffff"),
                       (QPalette.ToolTipBase, "#3c3f41"), (QPalette.ToolTipText, "#e6e6e6")):
        renk.setColor(rol, QColor(deger))
    for rol in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        renk.setColor(QPalette.Disabled, rol, QColor("#6f7276"))
    renk.setColor(QPalette.Disabled, QPalette.Button, QColor("#323437"))
    uygulama.setPalette(renk)


class Pencere(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{AD} – Kurulum")
        self.setWindowIcon(QIcon(str(VERI / "simge.png")))
        self.setMinimumSize(640, 380)
        self.duzen = QVBoxLayout(self)
        self.duzen.setContentsMargins(30, 26, 30, 22)
        self.is_ = None
        self.kuyruk = queue.Queue()
        self.zamanlayici = QTimer(self)
        self.zamanlayici.timeout.connect(self.dinle)
        self.eski = kurulu_yer()
        self.hedef = self.eski or VARSAYILAN
        self.karsilama()

    # yardımcılar
    def yeni_ekran(self, baslik: str):
        while self.duzen.count():
            oge = self.duzen.takeAt(0)
            if oge.widget():
                oge.widget().deleteLater()
            elif oge.layout():
                self._bosalt(oge.layout())
        etiket = QLabel(baslik)
        yazi = QFont(etiket.font())
        yazi.setPointSizeF(yazi.pointSizeF() * 1.6)
        yazi.setBold(True)
        etiket.setFont(yazi)
        self.duzen.addWidget(etiket)
        self.duzen.addSpacing(10)

    def _bosalt(self, duzen):
        while duzen.count():
            oge = duzen.takeAt(0)
            if oge.widget():
                oge.widget().deleteLater()

    def yazi(self, metin: str, renk: str | None = None) -> QLabel:
        etiket = QLabel(metin)
        etiket.setWordWrap(True)
        etiket.setTextInteractionFlags(Qt.TextSelectableByMouse)
        if renk:
            etiket.setStyleSheet(f"color: {renk}")
        self.duzen.addWidget(etiket)
        return etiket

    def dugmeler(self, *liste) -> list[QPushButton]:
        self.duzen.addStretch(1)
        satir = QHBoxLayout()
        satir.addStretch(1)
        sonuc = []
        for metin, komut, ana in liste:
            d = QPushButton(metin)
            d.setMinimumWidth(110)
            d.setMinimumHeight(34)
            d.clicked.connect(komut)
            if ana:
                d.setDefault(True)
                yazi = QFont(d.font())
                yazi.setBold(True)
                d.setFont(yazi)
            satir.addWidget(d)
            sonuc.append(d)
        self.duzen.addLayout(satir)
        return sonuc

    # ekranlar
    def karsilama(self):
        self.yeni_ekran(AD)
        if self.eski:
            self.yazi(f"Program bu bilgisayarda zaten kurulu:\n{self.eski}")
            self.yazi("Yeniden kurabilir ya da kaldırabilirsiniz. Okunmuş metinleriniz silinmez.", SOLUK)
        else:
            self.yazi("El yazısı sayfaları yazıya döken program bu bilgisayara kurulacak. İnternet gerekmez.")
            satir = QHBoxLayout()
            yer = QLabel(f"Kurulacağı yer:  {self.hedef}")
            yer.setWordWrap(True)
            satir.addWidget(yer, 1)
            degistir = QPushButton("Değiştir…")
            degistir.clicked.connect(self.yer_sec)
            satir.addWidget(degistir, 0, Qt.AlignTop)
            self.duzen.addLayout(satir)
        gereken, bos = gereken_bayt(), bos_yer(self.hedef)
        if self.eski and self.eski == self.hedef:  # yeniden kurulumda eskisinin yeri de boşalır
            bos += sum(f.stat().st_size for f in self.eski.rglob("*") if f.is_file())
        sorun, yer_yetmez = engel(), bos < gereken
        self.yazi(f"Gereken boş yer: {gereken / 1024 ** 3:.0f} GB  ·  şu an boş: {bos / 1024 ** 3:.0f} GB",
                  KIRMIZI if yer_yetmez else SOLUK)
        bellek = bellek_gb()
        if bellek and bellek < AYAR["en_az_bellek_gb"]:
            self.yazi(f"Bellek: {bellek:.0f} GB. En az {AYAR['en_az_bellek_gb']} GB önerilir; okuma çok yavaş olabilir ya da hiç "
                      "açılmayabilir.", KIRMIZI)
        elif bellek:
            self.yazi(f"Bellek: {bellek:.0f} GB", SOLUK)
        if sorun:
            self.yazi(sorun, KIRMIZI)
        elif yer_yetmez:
            self.yazi("Diskte yeterli boş yer yok. Yer açın ya da başka bir yer seçin.", KIRMIZI)
        if self.eski:
            kur = self.dugmeler(("Yeniden kur", self.baslat, True), ("Kaldır", self.kaldir_sor, False),
                                ("Vazgeç", self.close, False))[0]
        else:
            kur = self.dugmeler(("Kur", self.baslat, True), ("Vazgeç", self.close, False))[0]
        kur.setEnabled(not (sorun or yer_yetmez))

    def yer_sec(self):
        secilen = QFileDialog.getExistingDirectory(self, "Programın kurulacağı klasörü seçin", str(self.hedef.parent))
        if secilen:
            self.hedef = Path(secilen) / "ElYaziOkuyucu"
            self.karsilama()

    def baslat(self):
        self.yeni_ekran("Kuruluyor…")
        self.adim_etiket = self.yazi("Hazırlanıyor…")
        self.ayrinti_etiket = self.yazi("", SOLUK)
        self.cubuk = QProgressBar()
        self.cubuk.setRange(0, 1000)
        self.cubuk.setTextVisible(False)
        self.cubuk.setMinimumHeight(22)
        self.duzen.addSpacing(6)
        self.duzen.addWidget(self.cubuk)
        self.sure_etiket = self.yazi("", SOLUK)
        self.duzen.addSpacing(10)
        self.yazi("Kurulum bitene kadar bu pencereyi ve USB belleği açık tutun.", SOLUK)
        self.vazgec_d = self.dugmeler(("Vazgeç", self.vazgec, False))[0]
        self.basla_zamani, self.oran = time.time(), 0.0
        self.is_ = Kurulum(self.hedef, self.eski, self.kuyruk)
        self.is_.start()
        self.zamanlayici.start(200)

    def dinle(self):
        son = None
        while not self.kuyruk.empty():
            bilgi = self.kuyruk.get_nowait()
            if "adim" in bilgi:
                self.adim_etiket.setText(bilgi["adim"])
            if "ayrinti" in bilgi:
                self.ayrinti_etiket.setText(bilgi["ayrinti"])
            if "oran" in bilgi:
                self.oran = bilgi["oran"]
            if {"bitti", "hata", "vazgecildi"} & bilgi.keys():
                son = bilgi
        self.cubuk.setValue(int(1000 * self.oran))
        gecen = time.time() - self.basla_zamani
        metin = f"%{100 * self.oran:.0f}  ·  geçen {sure_yazi(gecen)}"
        if 0.02 < self.oran < 1 and gecen > 5:
            kalan = gecen * (1 - self.oran) / self.oran
            metin += "  ·  kalan ~1 dk'dan az" if kalan < 60 else f"  ·  kalan ~{round(kalan / 60)} dk"
        self.sure_etiket.setText(metin)
        if son is None:
            return
        self.zamanlayici.stop()
        self.is_ = None
        if "bitti" in son:
            self.bitti(gecen)
        elif "hata" in son:
            self.hata(son["hata"])
        else:
            self.close()

    def bitti(self, gecen):
        self.yeni_ekran("Kurulum tamam ✓")
        self.yazi(f"Masaüstüne ve program menüsüne “{AD}” simgesi kondu. Programı her zaman oradan açabilirsiniz.")
        self.yazi(f"Okunan metinler (Word ve txt) şu klasöre kaydedilir:\n{belgeler() / AD}")
        self.yazi(f"Kurulum {sure_yazi(gecen)} sürdü. USB belleği artık çıkarabilirsiniz.", SOLUK)
        self.dugmeler(("Programı aç", self.ac_ve_kapat, True), ("Kapat", self.close, False))

    def hata(self, mesaj):
        self.yeni_ekran("Kurulum tamamlanamadı")
        self.yazi(mesaj, KIRMIZI)
        self.yazi(f"Ayrıntılı kayıt: {GUNLUK}", SOLUK)
        self.dugmeler(("Kapat", self.close, False))

    def ac_ve_kapat(self):
        programi_ac(self.hedef)
        QTimer.singleShot(1500, self.close)

    def kaldir_sor(self):
        if QMessageBox.question(self, f"{AD} – Kaldır", f"Program bu bilgisayardan kaldırılsın mı?\n\n{self.eski}\n\n"
                                f"Okunmuş metinleriniz ({belgeler() / AD}) silinmez.") != QMessageBox.Yes:
            return
        try:
            kaldir(self.eski)
        except OSError as h:
            self.hata(f"Kaldırılamadı ({h}). Program açıksa kapatıp yeniden deneyin.")
            return
        self.yeni_ekran("Program kaldırıldı")
        self.yazi(f"Okunmuş metinleriniz yerinde duruyor: {belgeler() / AD}")
        self.dugmeler(("Kapat", self.close, True))

    def vazgec(self) -> bool:
        if not self.is_:
            return True
        if QMessageBox.question(self, f"{AD} – Kurulum", "Kurulum yarıda bırakılsın mı?") == QMessageBox.Yes:
            self.vazgec_d.setEnabled(False)
            self.adim_etiket.setText("Durduruluyor, kopyalanan dosyalar siliniyor…")
            self.is_.dur.set()
        return False

    def closeEvent(self, olay):
        if self.is_:  # kurulum sürerken: önce durdur, iş bitince pencere kendisi kapanır
            self.vazgec()
            olay.ignore()
        else:
            olay.accept()


def main():
    gunluge("başladı", sys.platform, platform.machine(), sys.version.split()[0], VERI)
    uygulama = QApplication(sys.argv)
    uygulama.setApplicationName(f"{AD} – Kurulum")
    tema(uygulama)
    pencere = Pencere()
    pencere.show()
    sys.exit(uygulama.exec())


if __name__ == "__main__":
    main()
