"""Linux'ta macOS kurulum paketi (.pkg) oluşturur; Mac'te macOS'un kendi Yükleyici'si açar.

Paket bir xar arşividir: Distribution (Yükleyici ayarları) + bileşen klasörü (PackageInfo, Bom: dosya listesi,
Payload: cpio+gzip dosyalar, Scripts: kurulum sonrası betik). Biçimler Apple'ın pkgbuild/productbuild
çıktısını izler; Bom yapısı bomutils'in (mkbom) yazdığıyla aynıdır. Paket imzasızdır.

Kullanım: python pkg_yap.py <kök klasör> <betik klasörü> <çıktı.pkg> <kimlik> <sürüm> <başlık> <hedef klasör>
  kök klasör: hedef klasöre kurulacak dosyalar (ör. "El Yazısı Okuyucu.app")
  betik klasörü: postinstall vb. (boş olabilir)
"""

import gzip
import hashlib
import os
import stat
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

KOK_SAHIP = (0, 80, 0o40775)  # hedef klasörün kendisi (Uygulamalar: root:admin 775); değiştirilmesin
SAHIP = (0, 0)  # diğer her şey root:wheel


# ---------------------------------------------------------------- dosya listesi

def ogeler(kok: Path) -> list[tuple[str, os.stat_result]]:
    """(". ile başlayan yol", lstat): önce klasör, sonra içi (pkgbuild sırası)."""
    sonuc = [(".", kok.lstat())]
    for ust, klasorler, dosyalar in os.walk(kok):
        klasorler.sort()
        for ad in sorted(klasorler + dosyalar):
            yol = Path(ust) / ad
            sonuc.append(("./" + yol.relative_to(kok).as_posix(), yol.lstat()))
    return sonuc


def sahip_kip(yol: str, st: os.stat_result) -> tuple[int, int, int]:
    if yol == ".":
        return KOK_SAHIP
    return (*SAHIP, st.st_mode)


# ---------------------------------------------------------------- cpio (odc) + gzip

def cpio_gzip(kok: Path, liste, hedef: Path) -> None:
    """Payload/Scripts: "odc" biçiminde cpio, gzip ile sıkıştırılmış."""
    with gzip.open(hedef, "wb", compresslevel=1) as cikti:
        for no, (yol, st) in enumerate(liste, 1):
            uid, gid, kip = sahip_kip(yol, st)
            ad = yol.encode() + b"\0"
            if stat.S_ISREG(st.st_mode):
                boy = st.st_size
            elif stat.S_ISLNK(st.st_mode):
                hedef_yol = os.readlink(kok / yol).encode()
                boy = len(hedef_yol)
            elif stat.S_ISDIR(st.st_mode):
                boy = 0
            else:
                raise SystemExit(f"Desteklenmeyen dosya türü: {yol}")
            if boy >= 8 ** 11:
                raise SystemExit(f"Dosya cpio için çok büyük: {yol}")
            cikti.write(b"070707%06o%06o%06o%06o%06o%06o%06o%011o%06o%011o" % (
                0, no, kip, uid, gid, 2 if stat.S_ISDIR(st.st_mode) else 1, 0, int(st.st_mtime), len(ad), boy))
            cikti.write(ad)
            if stat.S_ISREG(st.st_mode):
                with open(kok / yol, "rb") as f:
                    okunan = 0
                    while parca := f.read(16 * 1024 * 1024):
                        cikti.write(parca)
                        okunan += len(parca)
                if okunan != boy:
                    raise SystemExit(f"Dosya okunurken boyu değişti: {yol}")
            elif stat.S_ISLNK(st.st_mode):
                cikti.write(hedef_yol)
        son = b"TRAILER!!!\0"
        cikti.write(b"070707%06o%06o%06o%06o%06o%06o%06o%011o%06o%011o" % (0, 0, 0, 0, 0, 1, 0, 0, len(son), 0))
        cikti.write(son)


# ---------------------------------------------------------------- Bom

def _crc_tablosu() -> list[int]:
    tablo = []
    for i in range(256):
        c = i << 24
        for _ in range(8):
            c = ((c << 1) ^ 0x04C11DB7) if c & 0x80000000 else (c << 1)
        tablo.append(c & 0xFFFFFFFF)
    return tablo


_TABLO = _crc_tablosu()


def cksum_yazi(veri: bytes) -> int:
    """POSIX cksum (bomutils calc_str_crc32 ile aynı); bağlantı hedefleri için."""
    crc = 0
    for b in veri:
        crc = _TABLO[b ^ (crc >> 24)] ^ ((crc << 8) & 0xFFFFFFFF)
    boy = len(veri)
    while boy:
        crc = _TABLO[(boy & 0xFF) ^ (crc >> 24)] ^ ((crc << 8) & 0xFFFFFFFF)
        boy >>= 8
    return ~crc & 0xFFFFFFFF


def cksum_dosyalar(kok: Path, yollar: list[str]) -> dict[str, int]:
    """Dosyaların POSIX cksum'u (coreutils cksum ile; büyük dosyalarda hızlı)."""
    sonuc = {}
    for i in range(0, len(yollar), 500):
        grup = yollar[i:i + 500]
        cikti = subprocess.run(["cksum", "--", *grup], cwd=kok, capture_output=True, check=True).stdout
        satirlar = cikti.splitlines()
        if len(satirlar) != len(grup):
            raise SystemExit("cksum çıktısı beklenmedik")
        for yol, satir in zip(grup, satirlar):
            sonuc[yol] = int(satir.split(b" ", 2)[0])
    return sonuc


class BomDeposu:
    """bomutils BOMStorage: 512 baytlık başlık, değişkenler, bloklar, blok tablosu, boş liste."""

    def __init__(self):
        self.bloklar: list[bytearray] = []  # 0. blok boş (adres 0, uzunluk 0)
        self.degiskenler: list[tuple[str, int]] = []

    def blok(self, veri: bytes) -> int:
        self.bloklar.append(bytearray(veri))
        return len(self.bloklar)

    def degisken(self, ad: str, veri: bytes):
        self.degiskenler.append((ad, self.blok(veri)))

    def yaz(self) -> bytes:
        dk = struct.pack(">I", len(self.degiskenler)) + b"".join(
            struct.pack(">IB", no, len(ad)) + ad.encode() for ad, no in self.degiskenler)
        govde = bytearray()
        isaretci = [(0, 0)]
        for b in self.bloklar:
            isaretci.append((512 + len(dk) + len(govde), len(b)))
            govde += b
        tablo = struct.pack(">I", len(isaretci)) + b"".join(struct.pack(">II", a, u) for a, u in isaretci)
        bos = struct.pack(">I", 0) + bytes(16)
        baslik = struct.pack(">8sIIIIII", b"BOMStore", 1, len(self.bloklar), 512 + len(dk) + len(govde),
                             len(tablo) + len(bos), 512, len(dk)).ljust(512, b"\0")
        return baslik + dk + bytes(govde) + tablo + bos


def _agac(cocuk: int, yol_sayisi: int, blok_boyu: int = 4096) -> bytes:
    return b"tree" + struct.pack(">IIIIB", 1, cocuk, blok_boyu, yol_sayisi, 0)


def _yollar(yaprak: bool, ogeler_: list[tuple[int, int]], ileri: int = 0, geri: int = 0) -> bytes:
    return struct.pack(">HHII", 1 if yaprak else 0, len(ogeler_), ileri, geri) + b"".join(
        struct.pack(">II", a, b) for a, b in ogeler_)


def bom_yaz(kok: Path, liste, hedef: Path) -> None:
    dosyalar = [y for y, st in liste if stat.S_ISREG(st.st_mode)]
    crc = cksum_dosyalar(kok, dosyalar)
    # Ağaç: her düğümün çocukları ada göre sıralı; dolaşma enine (bomutils write_bom)
    cocuklar: dict[str, list[str]] = {}
    bilgi = dict(liste)
    for yol, _ in liste:
        if yol != ".":
            cocuklar.setdefault(yol.rsplit("/", 1)[0], []).append(yol)
    for c in cocuklar.values():
        c.sort(key=lambda y: y.rsplit("/", 1)[1].encode())
    sayi = len(liste)

    bom = BomDeposu()
    bom.degisken("BomInfo", struct.pack(">III", 1, sayi + 1, 1) + bytes(16))

    yaprak_sayisi = -(-sayi // 256)
    kok_ogeler: list[tuple[int, int]] = []
    yapraklar: list[int] = []  # eklenen yaprak blokları (ileri bağlantı için)
    yaprak: list[tuple[int, int]] = []
    geri = 0
    son_dosya = 0
    j = 0
    sira = [(0, None)]  # (üst kimlik, yol) – None: kökün üstü (".")
    while sira:
        ust_no, ust = sira.pop(0)
        for yol in ([".",] if ust is None else cocuklar.get(ust, [])):
            if len(yaprak) == 256:
                yeni = bom.blok(_yollar(True, yaprak, 0, geri))
                if yapraklar:
                    bom.bloklar[yapraklar[-1] - 1][4:8] = struct.pack(">I", yeni)
                yapraklar.append(yeni)
                kok_ogeler.append((yeni, son_dosya))
                geri = yeni
                yaprak = []
            st = bilgi[yol]
            uid, gid, kip = sahip_kip(yol, st)
            bag = b""
            if stat.S_ISDIR(st.st_mode):
                tur, boy, ozet = 2, 0, 0
            elif stat.S_ISREG(st.st_mode):
                tur, boy, ozet = 1, st.st_size, crc[yol]
                if boy >= 2 ** 32:
                    raise SystemExit(f"Bom 4 GB'tan büyük dosya taşıyamaz (parçalara bölün): {yol}")
            else:
                hedef_yol = os.readlink(kok / yol).encode()
                tur, boy, ozet, bag = 3, len(hedef_yol), cksum_yazi(hedef_yol), hedef_yol + b"\0"
            bilgi2 = struct.pack(">BBHHIIIIBII", tur, 1, 3, kip & 0xFFFF, uid, gid, int(st.st_mtime) & 0xFFFFFFFF,
                                 boy, 1, ozet, len(bag)) + bag
            bilgi1 = bom.blok(struct.pack(">II", j + 1, bom.blok(bilgi2)))
            ad = yol.rsplit("/", 1)[-1].encode()
            son_dosya = bom.blok(struct.pack(">I", ust_no) + ad + b"\0")
            yaprak.append((bilgi1, son_dosya))
            sira.append((j + 1, yol))
            j += 1
    if yaprak_sayisi > 1:
        yeni = bom.blok(_yollar(True, yaprak, 0, geri))
        bom.bloklar[yapraklar[-1] - 1][4:8] = struct.pack(">I", yeni)
        kok_ogeler.append((yeni, son_dosya))
        cocuk = bom.blok(_yollar(False, kok_ogeler))
    else:
        cocuk = bom.blok(_yollar(True, yaprak, 0, geri))
    bom.degisken("Paths", _agac(cocuk, sayi))

    bos = _yollar(True, [])
    bom.degisken("HLIndex", _agac(bom.blok(bos), 0))
    v_agac = bom.blok(_agac(bom.blok(bos), 0, 128))
    bom.degisken("VIndex", struct.pack(">IIIB", 1, v_agac, 0, 0))
    bom.degisken("Size64", _agac(bom.blok(bos), 0))
    hedef.write_bytes(bom.yaz())


# ---------------------------------------------------------------- xar

def xar_yaz(hedef: Path, girdiler: list[tuple[str, Path | None]]) -> None:
    """girdiler: (arşivdeki yol, dosya | None=klasör), üst klasör önce. Veriler sıkıştırılmadan saklanır."""
    simdi = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    konum = 20  # yığının ilk 20 baytı içindekiler (TOC) özeti
    veriler: list[Path] = []
    no = 0

    def oge(ad: str, yol: Path | None, ust: str = "") -> str:
        nonlocal konum, no
        no += 1
        kimlik = no
        ortak = (f"<mode>{'0755' if yol is None else '0644'}</mode><uid>0</uid><gid>0</gid>"
                 f"<user>root</user><group>wheel</group><mtime>{simdi}</mtime>")
        if yol is None:
            return f'<file id="{kimlik}"><name>{ad}</name><type>directory</type>{ortak}{dal(ust)}</file>'
        h = hashlib.sha1()
        with open(yol, "rb") as f:
            while parca := f.read(16 * 1024 * 1024):
                h.update(parca)
        boy = yol.stat().st_size
        ozet = h.hexdigest()
        veri = (f"<data><length>{boy}</length><offset>{konum}</offset><size>{boy}</size>"
                '<encoding style="application/octet-stream"/>'
                f'<extracted-checksum style="sha1">{ozet}</extracted-checksum>'
                f'<archived-checksum style="sha1">{ozet}</archived-checksum></data>')
        konum += boy
        veriler.append(yol)
        return f'<file id="{kimlik}"><name>{ad}</name><type>file</type>{veri}{ortak}</file>'

    agac: dict[str, list[tuple[str, Path | None]]] = {}
    for ad, yol in girdiler:
        agac.setdefault(ad.rpartition("/")[0], []).append((ad, yol))

    def dal(ust: str) -> str:
        return "".join(oge(ad.rpartition("/")[2], yol, ad) for ad, yol in agac.get(ust, []))

    icerik = ('<?xml version="1.0" encoding="UTF-8"?>\n<xar><toc>'
              '<checksum style="sha1"><offset>0</offset><size>20</size></checksum>'
              f"<creation-time>{simdi}</creation-time>{dal('')}</toc></xar>\n").encode()
    sikisik = zlib.compress(icerik, 9)
    with open(hedef, "wb") as f:
        f.write(struct.pack(">IHHQQI", 0x78617221, 28, 1, len(sikisik), len(icerik), 1))
        f.write(sikisik)
        f.write(hashlib.sha1(sikisik).digest())
        for yol in veriler:
            with open(yol, "rb") as g:
                while parca := g.read(16 * 1024 * 1024):
                    f.write(parca)


# ---------------------------------------------------------------- paket

def main():
    kok, betikler, cikti, kimlik, surum, baslik, yer = sys.argv[1:8]
    kok, betikler, cikti = Path(kok), Path(betikler), Path(cikti)
    calisma = kok.parent / "pkg_yapim"  # ara dosyalar (paket klasöründe yalnızca paketler dursun)
    bilesen = calisma / "bilesen"
    bilesen.mkdir(parents=True, exist_ok=True)

    liste = ogeler(kok)
    kb = sum(-(-st.st_size // 4096) * 4 for _, st in liste if stat.S_ISREG(st.st_mode)) + 4 * len(liste)
    print(f"{len(liste)} öğe, {kb // 1024} MB", flush=True)
    bom_yaz(kok, liste, bilesen / "Bom")
    print("Bom yazıldı", flush=True)
    cpio_gzip(kok, liste, bilesen / "Payload")
    print("Payload yazıldı", flush=True)
    betik_listesi = ogeler(betikler)
    cpio_gzip(betikler, betik_listesi, bilesen / "Scripts")
    betik_xml = "".join(f'<{y[2:]} file="{y}"/>' for y, st in betik_listesi
                        if y[2:] in ("preinstall", "postinstall") and stat.S_ISREG(st.st_mode))
    (bilesen / "PackageInfo").write_text(
        '<?xml version="1.0" encoding="utf-8"?>\n'
        f'<pkg-info overwrite-permissions="false" relocatable="false" identifier="{kimlik}" '
        f'postinstall-action="none" version="{surum}" format-version="2" install-location="{yer}" auth="root">\n'
        f'    <payload numberOfFiles="{len(liste)}" installKBytes="{kb}"/>\n'
        "    <bundle-version/>\n    <upgrade-bundle/>\n    <update-bundle/>\n    <atomic-update-bundle/>\n"
        "    <strict-identifier/>\n    <relocate/>\n"
        f"    <scripts>{betik_xml}</scripts>\n</pkg-info>\n", encoding="utf-8")
    bilesen_adi = kimlik.rsplit(".", 1)[-1] + ".pkg"
    en_az_gb = 15  # 16 GB'lık Mac'ler geçsin
    (calisma / "Distribution").write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2">
    <title>{baslik}</title>
    <options customize="never" require-scripts="false" hostArchitectures="arm64"/>
    <domains enable_anywhere="false" enable_currentUserHome="false" enable_localSystem="true"/>
    <volume-check><allowed-os-versions><os-version min="14.0"/></allowed-os-versions></volume-check>
    <installation-check script="kontrol()"/>
    <script><![CDATA[
function kontrol() {{
    if (system.sysctl('hw.memsize') < {en_az_gb} * 1024 * 1024 * 1024) {{
        my.result.type = 'Fatal';
        my.result.title = 'Bellek yetersiz';
        my.result.message = 'El Yazısı Okuyucu en az 16 GB bellek (RAM) ister.';
        return false;
    }}
    return true;
}}
    ]]></script>
    <choices-outline><line choice="default"><line choice="{kimlik}"/></line></choices-outline>
    <choice id="default"/>
    <choice id="{kimlik}" visible="false"><pkg-ref id="{kimlik}"/></choice>
    <pkg-ref id="{kimlik}" version="{surum}" onConclusion="none" installKBytes="{kb}">#{bilesen_adi}</pkg-ref>
</installer-gui-script>
""", encoding="utf-8")
    xar_yaz(cikti, [("Distribution", calisma / "Distribution"), (bilesen_adi, None)] + [
        (f"{bilesen_adi}/{ad}", bilesen / ad) for ad in ("Bom", "PackageInfo", "Payload", "Scripts")])
    for d in bilesen.iterdir():
        d.unlink()
    bilesen.rmdir()
    (calisma / "Distribution").unlink()
    calisma.rmdir()
    print(f"Paket hazır: {cikti} ({cikti.stat().st_size / 1024 ** 3:.1f} GB)")


if __name__ == "__main__":
    main()
