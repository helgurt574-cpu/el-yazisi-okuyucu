"""Aynı sayfaları modelin tam, 8-bit ve 4-bit sürümleriyle okuyup karşılaştırır.

Kullanım:
    .venv/bin/python karsilastir.py test_sayfalari/ [--dil Türkçe] [--surumler tam 8bit 4bit]

Bir sayfanın doğru metni biliniyorsa yanına aynı adla `.dogru.txt` dosyası koyun
(örn. sayfa1.jpg -> sayfa1.dogru.txt); o zaman her sürümün hata oranı hesaplanır.
Doğru metin yoksa sürümler "tam" sürüme göre karşılaştırılır.

Okunmuş sayfalar `karsilastirma/<sürüm>/` içinde saklanır ve tekrar okunmaz;
yeni sayfa ekleyip betiği yeniden çalıştırmak yeterlidir.
Sonuç: karsilastirma/rapor.html
"""

import argparse
import difflib
import html
import json
import os
import re
import time
from pathlib import Path

from ocr_motor import DESTEKLENEN_UZANTILAR, DILLER, SURUMLER, okuyucu_olustur, sayfalari_ac

KLASOR = Path(__file__).parent / "karsilastirma"

_KELIME = re.compile(r"[\w؀-ۿ‌]+(?:[-'’][\w؀-ۿ]+)*")


def kelimeler(metin: str) -> list[str]:
    """Noktalama ve satır sonu tirelerini yok sayarak kelimelere ayırır."""
    metin = re.sub(r"-\s*\n\s*", "", metin)  # satır sonunda bölünmüş kelimeleri birleştir
    return _KELIME.findall(metin)


def hata_orani(dogru: list[str], okunan: list[str]) -> tuple[int, int]:
    """(hatalı kelime sayısı, toplam kelime) – kelime düzeyinde düzenleme uzaklığı."""
    onceki = list(range(len(okunan) + 1))
    for i, d in enumerate(dogru, 1):
        simdiki = [i] + [0] * len(okunan)
        for j, o in enumerate(okunan, 1):
            simdiki[j] = min(onceki[j] + 1, simdiki[j - 1] + 1, onceki[j - 1] + (d != o))
        onceki = simdiki
    return onceki[-1], len(dogru)


def farki_isaretle(temel: str, metin: str) -> str:
    """metni HTML olarak döndürür; temelden farklı kelimeler kırmızı işaretlenir."""
    t, m = re.split(r"(\s+)", temel), re.split(r"(\s+)", metin)
    parcalar = []
    for islem, _, _, j1, j2 in difflib.SequenceMatcher(None, t, m, autojunk=False).get_opcodes():
        parca = html.escape("".join(m[j1:j2]))
        parcalar.append(parca if islem == "equal" else f"<mark>{parca}</mark>" if parca.strip() else parca)
    return "".join(parcalar)


def sayfalari_topla(girdiler):
    for g in map(Path, girdiler):
        dosyalar = sorted(p for p in g.rglob("*") if p.suffix.lower() in DESTEKLENEN_UZANTILAR) if g.is_dir() else [g]
        for dosya in dosyalar:
            for i, (baslik, resim) in enumerate(sayfalari_ac(dosya), 1):
                anahtar = dosya.stem if dosya.suffix.lower() != ".pdf" else f"{dosya.stem}_s{i}"
                dogru = dosya.with_name(f"{anahtar}.dogru.txt")
                yield anahtar, baslik, dosya, resim, dogru.read_text(encoding="utf-8").strip() if dogru.exists() else None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("girdi", nargs="+")
    ap.add_argument("--dil", default="Otomatik", choices=list(DILLER))
    ap.add_argument("--surumler", nargs="+", default=list(SURUMLER), choices=list(SURUMLER))
    args = ap.parse_args()

    sayfalar = list(sayfalari_topla(args.girdi))
    if not sayfalar:
        raise SystemExit("Okunacak sayfa bulunamadı.")

    for surum in args.surumler:
        hedef = KLASOR / surum
        hedef.mkdir(parents=True, exist_ok=True)
        eksik = [s for s in sayfalar if not (hedef / f"{s[0]}.txt").exists()]
        if not eksik:
            continue
        print(f"\n===== {surum} sürümü yükleniyor… =====", flush=True)
        okuyucu = okuyucu_olustur(surum)
        try:
            for anahtar, baslik, _, resim, _ in eksik:
                bas = time.time()
                metin = okuyucu.oku(resim, args.dil)
                sure = time.time() - bas
                (hedef / f"{anahtar}.txt").write_text(metin, encoding="utf-8")
                (hedef / f"{anahtar}.json").write_text(json.dumps({"sure": round(sure)}), encoding="utf-8")
                print(f"[{surum}] {baslik}: {sure:.0f} sn", flush=True)
        finally:
            okuyucu.kapat()

    rapor_yaz(sayfalar, args.surumler)


def rapor_yaz(sayfalar, surumler):
    ozet = {s: [0, 0, 0] for s in surumler}  # hata, toplam kelime, süre
    bolumler = []
    for anahtar, baslik, dosya, _, dogru in sayfalar:
        metinler = {s: (KLASOR / s / f"{anahtar}.txt").read_text(encoding="utf-8") for s in surumler}
        sureler = {s: json.loads((KLASOR / s / f"{anahtar}.json").read_text())["sure"] for s in surumler}
        temel = dogru if dogru is not None else metinler[surumler[0]]
        sutunlar = []
        if dogru is not None:
            sutunlar.append(f"<div class=sutun><h3>Doğru metin</h3><pre dir=auto>{html.escape(dogru)}</pre></div>")
        for s in surumler:
            etiket = f"{sureler[s]} sn"
            if dogru is not None:
                hata, toplam = hata_orani(kelimeler(dogru), kelimeler(metinler[s]))
                ozet[s][0] += hata
                ozet[s][1] += toplam
                etiket = f"{hata} hata / {toplam} kelime · {etiket}"
            ozet[s][2] += sureler[s]
            sutunlar.append(
                f"<div class=sutun><h3>{s} <small>{etiket}</small></h3>"
                f"<pre dir=auto>{farki_isaretle(temel, metinler[s])}</pre></div>"
            )
        resim_yolu = os.path.relpath(dosya, KLASOR)
        resim = f"<a href='{html.escape(resim_yolu)}'><img src='{html.escape(resim_yolu)}'></a>" if dosya.suffix.lower() != ".pdf" else ""
        bolumler.append(f"<section><h2>{html.escape(baslik)}</h2><div class=satir>{resim}{''.join(sutunlar)}</div></section>")

    satirlar = []
    for s in surumler:
        hata, toplam, sure = ozet[s]
        dogruluk = f"%{100 * (1 - hata / toplam):.1f}" if toplam else "–"
        satirlar.append(f"<tr><td>{s}</td><td>{dogruluk}</td><td>{hata if toplam else '–'}</td><td>{sure} sn</td></tr>")

    aciklama = ("Kırmızı işaretli kelimeler doğru metinden farklıdır." if any(d for *_, d in sayfalar)
                else f"Kırmızı işaretli kelimeler '{surumler[0]}' sürümünden farklıdır.")
    (KLASOR / "rapor.html").write_text(f"""<!doctype html><meta charset=utf-8><title>Sürüm karşılaştırması</title>
<style>
body{{font-family:'Noto Sans','Noto Naskh Arabic',sans-serif;margin:16px;background:#fafafa;color:#222}}
table{{border-collapse:collapse}} td,th{{border:1px solid #ccc;padding:6px 12px}}
.satir{{display:flex;gap:12px;align-items:flex-start;overflow-x:auto}}
img{{width:340px;border:1px solid #ccc}} .sutun{{flex:1;min-width:260px}}
pre{{white-space:pre-wrap;unicode-bidi:plaintext;font:16px/1.6 inherit;background:#fff;padding:8px;border:1px solid #ddd}}
mark{{background:#ffc9c9}} small{{color:#666;font-weight:normal}}
</style>
<h1>Tam / 8-bit / 4-bit karşılaştırması</h1>
<table><tr><th>Sürüm</th><th>Doğruluk</th><th>Hatalı kelime</th><th>Toplam süre</th></tr>{''.join(satirlar)}</table>
<p>{aciklama} Doğruluk yalnızca yanında <code>.dogru.txt</code> olan sayfalar için hesaplanır.</p>
{''.join(bolumler)}""", encoding="utf-8")
    print(f"\nRapor: {KLASOR / 'rapor.html'}")


if __name__ == "__main__":
    main()
