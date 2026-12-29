"""Bir klasördeki bütün resim/PDF dosyalarını toplu olarak yazıya döker.

Kullanım:
    .venv/bin/python toplu.py <dosya-veya-klasör> [--dil Kurmancî] [--cikti ciktilar]

Her dosya için aynı adla bir .txt ve bir .docx oluşturulur.
"""

import argparse
import os
import sys
import time
from pathlib import Path

from dikkatli import dikkatli_oku, duz_metin, supheli_sayisi
from ocr_motor import (DESTEKLENEN_UZANTILAR, DILLER, SURUMLER, YARIDA_UYARISI, Ilerleme, docx_kaydet,
                       duz_cevir, kelime_sayisi, okuma_ozeti, okuma_sonu, okuyucu_olustur, sayfa_sayisi, sayfalari_ac,
                       sure_yazi, txt_kaydet)


def cubuk_yazi(ilerleme: Ilerleme, genislik: int = 30) -> str:
    """Örn. "[█████████·····················] %30 · geçen 4 dk 10 sn · kalan ~9 dk"."""
    dolu = round(ilerleme.durum()[0] * genislik)
    return f"[{'█' * dolu}{'·' * (genislik - dolu)}] {ilerleme.yazi()}"


def main():
    ap = argparse.ArgumentParser(description="El yazısı sayfaları offline olarak yazıya döker.")
    ap.add_argument("girdi", nargs="+", help="Resim/PDF dosyaları ya da klasörler")
    ap.add_argument("--dil", default="Otomatik", choices=list(DILLER))
    ap.add_argument("--surum", default=os.environ.get("OCR_SURUM", "8bit"), choices=list(SURUMLER), help="Model sürümü (tam / 8bit / 6bit / 5bit / 4bit / 9b / 9b-egitimli)")
    ap.add_argument("--dikkatli", action="store_true",
                    help="Sayfayı iki biçimde okuyup karşılaştırır; kaydedilen dosyalar renksizdir")
    ap.add_argument("--yon-bakma", action="store_true",
                    help="Sayfanın yönüne bakılmaz (yan/ters çekilmiş sayfa düz çevrilmez)")
    ap.add_argument("--cikti", default=os.environ.get("OCR_CIKTI", str(Path(__file__).parent / "ciktilar")), help="Çıktı klasörü")
    args = ap.parse_args()

    dosyalar: list[Path] = []
    for g in map(Path, args.girdi):
        if g.is_dir():
            dosyalar += sorted(p for p in g.rglob("*") if p.suffix.lower() in DESTEKLENEN_UZANTILAR)
        elif g.suffix.lower() in DESTEKLENEN_UZANTILAR:
            dosyalar.append(g)
        else:
            print(f"Atlandı (desteklenmeyen): {g}", file=sys.stderr)
    if not dosyalar:
        sys.exit("Okunacak dosya bulunamadı.")

    cikti = Path(args.cikti)
    cikti.mkdir(parents=True, exist_ok=True)

    toplam = sum(sayfa_sayisi(d) for d in dosyalar)
    ilerleme = Ilerleme(toplam, f"{args.surum}-{'dikkatli' if args.dikkatli else 'duz'}")
    print(f"{len(dosyalar)} dosya, {toplam} sayfa. Model yükleniyor…", flush=True)
    ilerleme.yukleme_basladi()
    okuyucu = okuyucu_olustur(args.surum)
    ilerleme.yukleme_bitti()

    sayfa_say = kelime_top = sure_top = 0
    yarida = []  # okuması yarıda kalan sayfalar
    for dosya in dosyalar:
        sayfalar = []
        for baslik, resim in sayfalari_ac(dosya):
            bas = time.time()
            print(f"\n{cubuk_yazi(ilerleme)}\n----- Sayfa {sayfa_say + 1}/{toplam}: {baslik} -----", flush=True)
            ilerleme.sayfa_basladi()
            if not args.yon_bakma:
                resim, aci = duz_cevir(okuyucu, resim)
                if aci:
                    print(f"Sayfa yan/ters çekilmiş, {aci}° çevrilerek okunuyor", flush=True)
            if args.dikkatli:
                for mesaj, satirlar in dikkatli_oku(okuyucu, resim, args.dil):
                    if mesaj != "bitti":
                        print(mesaj, flush=True)
                metin = duz_metin(satirlar)
                print(metin + f"\n[{supheli_sayisi(satirlar)} şüpheli kelime]", flush=True)
                sayfalar.append((baslik, metin, satirlar))
            else:
                metin = ""
                for parca in okuyucu.oku_akis(resim, args.dil):
                    metin += parca
                    print(parca, end="", flush=True)
                metin = okuma_sonu(metin)
                if metin.endswith(YARIDA_UYARISI):
                    print("\n" + YARIDA_UYARISI, flush=True)
                sayfalar.append((baslik, metin))
            sure = time.time() - bas
            ilerleme.sayfa_bitti()
            print(f"\n({okuma_ozeti(metin, sure)})", flush=True)
            sayfa_say += 1
            if YARIDA_UYARISI in metin:
                yarida.append(f"{dosya.name}: {baslik}")
            kelime_top += kelime_sayisi(metin)
            sure_top += sure
        txt_kaydet(sayfalar, cikti / f"{dosya.stem}.txt")
        docx_kaydet(sayfalar, cikti / f"{dosya.stem}.docx")
        print(f"Kaydedildi: {cikti / dosya.stem}.txt / .docx")

    print(f"\n{cubuk_yazi(ilerleme)}")
    if sayfa_say:
        print(f"Toplam: {sayfa_say} sayfa · {kelime_top} kelime · {sure_yazi(sure_top)} "
              f"(sayfa başına ortalama {sure_yazi(sure_top / sayfa_say)})")
    if yarida:
        print(f"\n⚠ {len(yarida)} sayfada okuma yarıda kaldı; bu sayfalar eksik olabilir, kontrol edin:")
        for s in yarida:
            print(f"  - {s}")


if __name__ == "__main__":
    main()
