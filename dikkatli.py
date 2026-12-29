"""Dikkatli okuma: sayfayı iki farklı biçimde okur, okumaları karşılaştırır.

1. Sayfa okuması  – sayfa bir bütün olarak okunur.
2. Yakın okuma    – sayfa üst üste binen parçalara bölünür, her parça büyütülerek okunur
                    ve okumalar birleştirilir.
3. Karar          – iki okumanın uyuşmadığı yerler modele {seçenek 1 | seçenek 2} olarak
                    gösterilir; model sayfaya tekrar bakıp doğrusunu yazar.

İki okumada aynı çıkmayan kelimeler "şüpheli" işaretlenir; kontrol edilmesi gereken yerler bunlardır.
"""

import difflib
import re

from PIL import Image

from ocr_motor import AZAMI_KENAR, DILLER, ISTEM, YARIDA_UYARISI, tekrar_basi

PARCA_SAYISI = 2
ORTUSME = 0.12  # parçaların üst üste binen kısmı (sayfa yüksekliğine oranla)

PARCA_ISTEMI = ISTEM.replace(
    "- Output only the transcription",
    "- This image is only a part of a page. Skip any line that is cut off at the top or bottom edge.\n"
    "- Output only the transcription",
)

KARAR_ISTEMI = """Below is a transcription of this handwritten page. In the places where two readings disagreed,
both options are shown as {{option 1 | option 2}} (∅ means "nothing").
Look carefully at the handwriting at those places and write the full, final transcription of the page.
At each {{… | …}} choose the correct option, or write the correct text if both are wrong. Keep everything else as it is.
- Keep the original language and script. Do NOT translate.
- Do NOT correct the writer's spelling or grammar.
- If a word is truly unreadable, write [?] in its place.
- Keep the line breaks.
- Output only the final transcription, without any {{ }} or | marks.
{dil}

Transcription:
{metin}"""


def _sor(okuyucu, resim, istem, max_tokens=4000) -> tuple[str, bool]:
    """(metin, yarıda_mı): model döngüye girip durdurulduysa döngü atılır ve yarıda_mı True olur."""
    metin = "".join(okuyucu.sor_akis(resim, istem, max_tokens))
    bas = tekrar_basi(metin)
    return (metin if bas is None else metin[:bas]).strip(), bas is not None


def _parcalar(resim: Image.Image):
    """Sayfayı yatay şeritlere böler; her şerit uzun kenarı AZAMI_KENAR olacak şekilde büyütülür."""
    G, Y = resim.size
    yukseklik = Y / PARCA_SAYISI + ORTUSME * Y
    for i in range(PARCA_SAYISI):
        ust = max(0, round(i * Y / PARCA_SAYISI - ORTUSME * Y / 2))
        alt = min(Y, round(ust + yukseklik))
        parca = resim.crop((0, ust, G, alt))
        oran = AZAMI_KENAR / max(parca.size)
        if oran > 1:
            parca = parca.resize((round(parca.width * oran), round(parca.height * oran)), Image.LANCZOS)
        yield parca


def _jetonlar(metin: str) -> list[str]:
    """Kelimeler ve satır sonları ("\\n") – satır yapısı korunarak karşılaştırma yapılabilsin."""
    return re.findall(r"\n|[^\s]+", metin.strip())


def _anahtar(jeton: str) -> str:
    """Karşılaştırmada noktalama ve büyük/küçük harf farkı sayılmaz."""
    if jeton == "\n":
        return jeton
    return re.sub(r"[^\w\[\]?]", "", jeton).casefold() or jeton


def _anahtarlar(jetonlar):
    return [_anahtar(j) for j in jetonlar]


def _kelime_anahtarlari(jetonlar):
    """Satır sonları ve tek başına duran noktalama atılmış anahtarlar."""
    return [k for j in jetonlar if j != "\n" and (k := re.sub(r"[^\w\[\]?]", "", j).casefold())]


def _birlestir(ust: str, alt: str) -> str:
    """Üst ve alt parçanın okumalarını, ortak (örtüşen) kısımdan birleştirir."""
    u, a = _jetonlar(ust), _jetonlar(alt)
    son, bas = u[-60:], a[:60]
    eslesme = difflib.SequenceMatcher(None, _anahtarlar(son), _anahtarlar(bas), autojunk=False)
    blok = eslesme.find_longest_match(0, len(son), 0, len(bas))
    if blok.size < 3:
        return ust.rstrip() + "\n" + alt.lstrip()
    kesim_ust = len(u) - len(son) + blok.a
    return _metin(u[:kesim_ust] + a[blok.b:])


def _metin(jetonlar) -> str:
    return " ".join(jetonlar).replace(" \n ", "\n").replace("\n ", "\n").replace(" \n", "\n")


def _secenekli_metin(a: list[str], b: list[str]) -> tuple[str, int]:
    """A'yı temel alır; B'den farklı yerleri {A | B} olarak yazar. (metin, anlaşmazlık sayısı)"""
    cikti, sayi = [], 0
    for islem, a1, a2, b1, b2 in difflib.SequenceMatcher(None, _anahtarlar(a), _anahtarlar(b), autojunk=False).get_opcodes():
        pa, pb = a[a1:a2], b[b1:b2]
        # Yalnızca satır sonu ya da noktalama farkı anlaşmazlık sayılmaz.
        if islem == "equal" or _kelime_anahtarlari(pa) == _kelime_anahtarlari(pb):
            cikti += pa
            continue
        # A'nın satır yapısı korunur: baştaki/sondaki satır sonları süslü parantezin dışında kalır.
        bas = 0
        while bas < len(pa) and pa[bas] == "\n":
            bas += 1
        son = len(pa)
        while son > bas and pa[son - 1] == "\n":
            son -= 1
        secenek_a = _metin(pa[bas:son]) or "∅"
        secenek_b = " ".join(j for j in pb if j != "\n") or "∅"
        cikti += pa[:bas] + ["{" + secenek_a + " | " + secenek_b + "}"] + pa[son:]
        sayi += 1
    return _metin(cikti), sayi


def _uyusanlar(sonuc: list[str], aday: list[str]) -> set[int]:
    """sonuc içindeki, adayla birebir uyuşan jetonların sıra numaraları."""
    eslesme = difflib.SequenceMatcher(None, _anahtarlar(sonuc), _anahtarlar(aday), autojunk=False)
    return {blok.a + i for blok in eslesme.get_matching_blocks() for i in range(blok.size)}


def dikkatli_oku(okuyucu, resim: Image.Image, dil: str = "Otomatik"):
    """İlerleme mesajları üretir; son öğe ("bitti", satırlar) olur.

    satırlar: [[(kelime, şüpheli_mi), ...], ...]  – boş liste boş satırı gösterir.
    Okumalardan biri döngüye girip yarıda kaldıysa son satır YARIDA_UYARISI olur.
    """
    dil_ipucu = DILLER.get(dil, "")
    yield "1/3 Sayfa bütün olarak okunuyor…", None
    a_metni, yarida = _sor(okuyucu, resim, ISTEM.format(dil=dil_ipucu))

    b_metni = ""
    for i, parca in enumerate(_parcalar(resim), 1):
        yield f"2/3 Yakın okuma: parça {i}/{PARCA_SAYISI}…", None
        parca_metni, kesildi = _sor(okuyucu, parca, PARCA_ISTEMI.format(dil=dil_ipucu))
        yarida |= kesildi
        b_metni = _birlestir(b_metni, parca_metni) if b_metni else parca_metni

    a, b = _jetonlar(a_metni), _jetonlar(b_metni)
    secenekli, anlasmazlik = _secenekli_metin(a, b)
    if anlasmazlik:
        yield f"3/3 İki okuma {anlasmazlik} yerde farklı; model tekrar bakıyor…", None
        karar, kesildi = _sor(okuyucu, resim, KARAR_ISTEMI.format(dil=dil_ipucu, metin=secenekli))
        yarida |= kesildi
        sonuc = _jetonlar(karar)
        # Model karar verirken ara sıra metnin sonunu atlayabiliyor; o zaman sayfa okumasına dönülür
        # (anlaşmazlık olan kelimeler yine işaretlenir).
        if len(_kelime_anahtarlari(sonuc)) < 0.85 * len(_kelime_anahtarlari(a)):
            sonuc = a
    else:
        sonuc = a

    guvenli = _uyusanlar(sonuc, a) & _uyusanlar(sonuc, b)
    satirlar, satir = [], []
    for i, j in enumerate(sonuc):
        if j == "\n":
            satirlar.append(satir)
            satir = []
        else:
            satir.append((j, i not in guvenli or "[?]" in j))
    satirlar.append(satir)
    if yarida:
        satirlar.append([(YARIDA_UYARISI, False)])
    yield "bitti", satirlar


def duz_metin(satirlar) -> str:
    return "\n".join(" ".join(k for k, _ in s) for s in satirlar)


def supheli_sayisi(satirlar) -> int:
    return sum(s for satir in satirlar for _, s in satir)
