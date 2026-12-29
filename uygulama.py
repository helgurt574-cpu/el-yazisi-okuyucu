"""El Yazısı Okuyucu – tarayıcıda açılan, tamamen offline çalışan arayüz.

Başlatmak için:  ./baslat.sh   (ya da  .venv/bin/python uygulama.py)
"""

import os

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")

import html
import time
from pathlib import Path

import gradio as gr

from dikkatli import dikkatli_oku, duz_metin, supheli_sayisi
from ocr_motor import (DESTEKLENEN_UZANTILAR, DILLER, TIK, YARIDA_UYARISI, Ilerleme, docx_kaydet, duz_cevir, kelime_sayisi,
                       okuma_ozeti, okuma_sonu, okuyucu_olustur, sayfa_sayisi, sayfalari_ac, sure_yazi, tikli,
                       txt_kaydet)

CIKTI_KLASORU = Path(os.environ.get("OCR_CIKTI", Path(__file__).parent / "ciktilar"))

_okuyucu = None


def okuyucu_al():
    global _okuyucu
    if _okuyucu is None:
        _okuyucu = okuyucu_olustur()
    return _okuyucu


def birlestir(sayfalar):
    return "\n\n".join(f"===== {baslik} =====\n{metin}" for baslik, metin, *_ in sayfalar)


def isaretli_html(sayfalar, sureler=()):
    """Sayfaları HTML olarak gösterir; şüpheli kelimeler sarı vurgulanır.

    sureler: her sayfanın okuma süresi (sn); başlığın altında kelime sayısı ve süre gösterilir.
    """
    bolumler = []
    for i, (baslik, metin, *ek) in enumerate(sayfalar):
        satirlar = ek[0] if ek and ek[0] else [[(k, False) for k in s.split()] for s in metin.splitlines()]
        govde = "".join(
            f"<div class=uyari>{html.escape(YARIDA_UYARISI)}</div>"
            if " ".join(k for k, _ in satir) == YARIDA_UYARISI else
            "<div dir=auto>" + (" ".join(f"<mark>{html.escape(k)}</mark>" if sup else html.escape(k) for k, sup in satir)
                                or "&nbsp;") + "</div>"
            for satir in satirlar
        )
        bilgi = f"<div class=bilgi>{okuma_ozeti(metin, sureler[i])}</div>" if i < len(sureler) and sureler[i] else ""
        bolumler.append(f"<h3>{html.escape(baslik)}</h3>{bilgi}<div class=sayfa>{govde}</div>")
    return "".join(bolumler)


def ilerleme_html(ilerleme: Ilerleme | None, yazi: str = "") -> str:
    """İlerleme çubuğu: tamamlanan oran, geçen ve kalan süre."""
    if ilerleme is None:
        return ""
    oran = ilerleme.durum()[0]
    return (f"<div class=ilerleme><div class=cubuk><div style='width:{oran * 100:.1f}%'></div></div>"
            f"<div class=yazi>{html.escape(yazi)} · {html.escape(ilerleme.yazi())}</div></div>")


def calistir(dosyalar, dil, dikkatli):
    if not dosyalar:
        yield "", "Önce en az bir resim ya da PDF yükleyin.", "", "", None, None
        return

    toplam = sum(sayfa_sayisi(d) for d in dosyalar)
    ilerleme = Ilerleme(toplam, f"{os.environ.get('OCR_SURUM', 'tam')}-{'dikkatli' if dikkatli else 'duz'}")
    if _okuyucu is None:
        def yukle():
            yield okuyucu_al()

        ilerleme.yukleme_basladi()
        for _ in tikli(yukle()):
            yield (ilerleme_html(ilerleme, "Model yükleniyor (ilk seferde birkaç dakika sürebilir)"),
                   "", "", "", None, None)
        ilerleme.yukleme_bitti()
    okuyucu = okuyucu_al()

    sayfalar: list[tuple] = []
    sureler: list[float] = []  # sayfa başına okuma süresi (sn), sayfalar ile aynı sırada
    for dosya in dosyalar:
        yol = Path(dosya)
        if yol.suffix.lower() not in DESTEKLENEN_UZANTILAR:
            sayfalar.append((yol.name, "[Bu dosya türü desteklenmiyor]"))
            sureler.append(0)
            continue
        for baslik, resim in sayfalari_ac(yol):
            sira = f"Sayfa {len(ilerleme.biten) + 1}/{toplam}: {baslik}"
            ilerleme.sayfa_basladi()
            bas = time.time()
            resim, _ = duz_cevir(okuyucu, resim)  # yan/ters çekilmiş sayfa düz okunsun
            if dikkatli:
                mesaj, satirlar = "Okunuyor…", None
                for oge in tikli(dikkatli_oku(okuyucu, resim, dil)):
                    if oge is not TIK:
                        mesaj, satirlar = oge
                    if mesaj != "bitti":
                        yield (ilerleme_html(ilerleme, sira), mesaj,
                               isaretli_html(sayfalar, sureler), birlestir(sayfalar), None, None)
                sayfalar.append((baslik, duz_metin(satirlar), satirlar))
            else:
                metin = ""
                for parca in tikli(okuyucu.oku_akis(resim, dil)):
                    if parca is not TIK:
                        metin += parca
                    gecici = sayfalar + [(baslik, metin + " ▌")]
                    yield (ilerleme_html(ilerleme, sira), "" if metin else "Model sayfayı inceliyor…",
                           isaretli_html(gecici, sureler + [time.time() - bas]), birlestir(gecici), None, None)
                sayfalar.append((baslik, okuma_sonu(metin)))
            sureler.append(time.time() - bas)
            ilerleme.sayfa_bitti()

    CIKTI_KLASORU.mkdir(exist_ok=True)
    ad = time.strftime("okuma_%Y-%m-%d_%H-%M-%S")
    txt = CIKTI_KLASORU / f"{ad}.txt"
    docx = CIKTI_KLASORU / f"{ad}.docx"
    txt_kaydet(sayfalar, txt)
    docx_kaydet(sayfalar, docx)
    supheli = sum(supheli_sayisi(s[2]) for s in sayfalar if len(s) > 2)
    okunan = [(s[1], sn) for s, sn in zip(sayfalar, sureler) if sn]  # desteklenmeyen dosyalar sayılmaz
    toplam = sum(sn for _, sn in okunan)
    durum = (f"Bitti. **{len(okunan)}** sayfa · **{sum(kelime_sayisi(m) for m, _ in okunan)}** kelime · "
             f"toplam **{sure_yazi(toplam)}**"
             + (f" (sayfa başına ortalama {sure_yazi(toplam / len(okunan))})." if okunan else "."))
    yarida = [s[0] for s in sayfalar if YARIDA_UYARISI in s[1]]
    if yarida:
        durum += (f"  \n⚠ **{len(yarida)}** sayfada okuma yarıda kaldı; bu sayfalar eksik olabilir, kontrol edin: "
                  + ", ".join(yarida))
    if dikkatli:
        durum += f"  \n**{supheli}** şüpheli kelime sarıyla işaretlendi; bunları sayfayla karşılaştırın."
    yield (ilerleme_html(ilerleme, "Bitti"), durum, isaretli_html(sayfalar, sureler), birlestir(sayfalar),
           str(txt), str(docx))


CSS = """
.metin textarea { unicode-bidi: plaintext; text-align: start; font-size: 17px; line-height: 1.6;
                  font-family: 'Noto Sans', 'Noto Naskh Arabic', sans-serif; }
.isaretli .sayfa { font-size: 17px; line-height: 1.7; font-family: 'Noto Sans', 'Noto Naskh Arabic', sans-serif; }
.isaretli .sayfa div { unicode-bidi: plaintext; text-align: start; }
.isaretli .bilgi { color: #777; font-size: 14px; margin: -6px 0 8px; }
.isaretli .uyari { color: #c00000; font-weight: bold; margin-top: 6px; }
.ilerleme .cubuk { height: 14px; background: #e3e6ea; border-radius: 7px; overflow: hidden; }
.ilerleme .cubuk div { height: 100%; background: #3b82f6; transition: width 0.8s linear; }
.ilerleme .yazi { font-size: 15px; margin-top: 6px; }
mark { background: #ffe066; color: #000; border-radius: 3px; padding: 0 2px; }
"""

with gr.Blocks(title="El Yazısı Okuyucu") as arayuz:
    gr.Markdown(
        "# El Yazısı Okuyucu\n"
        "Taranmış sayfaları ya da fotoğrafları yükleyin; yazı bilgisayar metnine dönüştürülür. "
        "**Tamamen offline çalışır, hiçbir şey internete gönderilmez.**  \n"
        "Kurmancî · Türkçe · Soranî · Farsça · Arapça · ve diğer diller. "
        "Okunamayan kelimeler **[?]** ile işaretlenir. "
        "**Dikkatli okuma** açıkken sayfa iki farklı biçimde okunur; iki okumanın uyuşmadığı kelimeler "
        "<mark>sarıyla</mark> işaretlenir (yaklaşık 3-4 kat daha uzun sürer)."
    )
    with gr.Row():
        with gr.Column(scale=1):
            dosyalar = gr.File(
                label="Resimler ya da PDF (birden fazla seçebilirsiniz)",
                file_count="multiple",
                file_types=sorted(DESTEKLENEN_UZANTILAR),
            )
            dil = gr.Dropdown(list(DILLER), value="Otomatik", label="Sayfanın dili")
            dikkatli = gr.Checkbox(value=True, label="Dikkatli okuma (daha yavaş, şüpheli kelimeleri işaretler)")
            dugme = gr.Button("Yazıya dök", variant="primary", size="lg")
            txt_dosyasi = gr.File(label="Metin dosyası (.txt)")
            docx_dosyasi = gr.File(label="Word dosyası (.docx)")
        with gr.Column(scale=2):
            cubuk = gr.HTML()
            durum = gr.Markdown()
            with gr.Tabs():
                with gr.Tab("İşaretli görünüm"):
                    isaretli = gr.HTML(elem_classes="isaretli")
                with gr.Tab("Düz metin (kopyalamak için)"):
                    sonuc = gr.Textbox(
                        label="Okunan metin", lines=28, max_lines=60, elem_classes="metin",
                        buttons=["copy"], autoscroll=True,
                    )

    dugme.click(calistir, [dosyalar, dil, dikkatli], [cubuk, durum, isaretli, sonuc, txt_dosyasi, docx_dosyasi])


if __name__ == "__main__":
    arayuz.queue().launch(
        server_name="127.0.0.1", inbrowser=True, css=CSS,
        allowed_paths=[str(CIKTI_KLASORU)], theme=gr.themes.Soft(),
    )
