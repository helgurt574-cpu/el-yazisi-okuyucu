"""El yazısı okuma motoru: tamamen offline çalışan yerel görsel dil modeli.

Model bir kez indirildikten sonra internet bağlantısı gerekmez.
"""

import os

# İnternete hiç çıkmasın: model yalnızca yerel önbellekten yüklenir.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import re
import sys
import threading
from pathlib import Path

import pymupdf as fitz
from PIL import Image, ImageOps

MODEL_ADI = os.environ.get("OCR_MODEL", "Qwen/Qwen3.8-27B")

KLASOR = Path(__file__).parent
MODEL_KLASORU = Path(os.environ.get("OCR_MODELLER", KLASOR / "modeller"))
LLAMA_SUNUCU = Path(os.environ.get("LLAMA_SUNUCU", KLASOR / "llama.cpp/build/bin/llama-server"))
# Kayıtların (sunucu kaydı, süre geçmişi) yazıldığı klasör; Mac uygulamasında program klasörü yazılamaz.
KAYIT_KLASORU = Path(os.environ.get("OCR_KAYITLAR", KLASOR))

# "tam": orijinal model (transformers, ~55 GB). Diğerleri sıkıştırılmış GGUF sürümleri (llama.cpp).
SURUMLER = {
    "tam": None,
    "8bit": "Qwen3.8-27B-Q8_0.gguf",
    "6bit": "Qwen3.8-27B-UD-Q6_K.gguf",
    "5bit": "Qwen3.8-27B-UD-Q5_K_XL.gguf",
    "4bit": "Qwen3.8-27B-UD-Q4_K_XL.gguf",
    # Küçük ekran kartları (6–8 GB) için: 52 sayfada 27B kadar doğru (kucuk_model_testi/rapor.txt).
    # Kendi görüntü kodlayıcısı vardır: (model, görüntü kodlayıcı).
    "9b": ("kucuk/qwen3.5-9b/Qwen3.5-9B-Q4_K_M.gguf", "kucuk/qwen3.5-9b/mmproj-BF16.gguf"),
    # Aynı 9B + kullanıcının el yazısıyla eğitilmiş ek ağırlık (6. tur, 220. adım; egitim_verisi/tur6/sonuc.md).
    # Üçüncü öğe ek ağırlık (LoRA) dosyasıdır.
    "9b-egitimli": ("kucuk/qwen3.5-9b/Qwen3.5-9B-Q4_K_M.gguf", "kucuk/qwen3.5-9b/mmproj-BF16.gguf",
                    "kucuk/qwen3.5-9b/lora-tur6-a220.gguf"),
}
GORUNTU_KODLAYICI = "mmproj-BF16.gguf"  # 27B sürümlerinin görüntü kodlayıcısı
# Penceredeki model listesinde görünen adlar
SURUM_ADLARI = {
    "tam": "27B tam", "8bit": "27B 8-bit", "6bit": "27B 6-bit", "5bit": "27B 5-bit", "4bit": "27B 4-bit",
    "9b": "9B eğitimsiz", "9b-egitimli": "9B eğitilmiş",
}


def model_dosyalari(surum: str) -> tuple[str, str]:
    """(model, görüntü kodlayıcı), MODEL_KLASORU'na göre."""
    deger = SURUMLER[surum]
    return tuple(deger[:2]) if isinstance(deger, tuple) else (deger, GORUNTU_KODLAYICI)


def ek_agirlik_dosyasi(surum: str) -> str | None:
    """Sürümün eğitilmiş ek ağırlığı (LoRA), MODEL_KLASORU'na göre; yoksa None."""
    deger = SURUMLER[surum]
    return deger[2] if isinstance(deger, tuple) and len(deger) > 2 else None


def surum_dosyalari(surum: str) -> list[str]:
    """Sürümün gerektirdiği bütün dosyalar (paket hazırlarken kopyalanacaklar)."""
    return [*model_dosyalari(surum), *filter(None, [ek_agirlik_dosyasi(surum)])]


def kurulu_surumler() -> list[str]:
    """Bu bilgisayarda dosyaları bulunan GGUF sürümleri (penceredeki model listesi için)."""
    def var(d):
        yol = MODEL_KLASORU / d
        return yol.exists() or any(yol.parent.glob(yol.stem + "-00001-of-*.gguf"))
    return [s for s, d in SURUMLER.items() if d is not None and all(var(x) for x in surum_dosyalari(s))]

# Görüntünün uzun kenarı en fazla bu kadar piksel olur; daha büyüğü yavaşlatır, okumayı iyileştirmez.
# 1600: 52 sayfada 2600 kadar doğru (1024'te düşüyor), modele verilen resim ~2,5 kat küçük (boyut_testi/rapor.txt).
AZAMI_KENAR = 1600

DILLER = {
    "Otomatik": "",
    "Kurmancî": "The text is in Kurmanji Kurdish (Latin alphabet with ê, î, û, ç, ş, x, q, w).",
    "Türkçe": "The text is in Turkish (with ç, ğ, ı, İ, ö, ş, ü).",
    "Soranî": "The text is in Sorani Kurdish (Arabic script with ڕ ڵ ۆ ێ ە پ چ ژ گ ڤ).",
    "Farsça": "The text is in Persian (Arabic script with پ چ ژ گ ی ک).",
    "Arapça": "The text is in Arabic.",
}

ISTEM = """Transcribe ALL handwritten and printed text in this image exactly as written.
Rules:
- Keep the original language and script. Do NOT translate.
- Do NOT correct spelling or grammar; write words as the writer wrote them.
- Keep the original line breaks and paragraph order. For right-to-left scripts, keep the natural reading order.
- If a word is truly unreadable, write [?] in its place. If you are unsure about a word, give your best reading followed by [?].
- Ignore crossed-out text unless it is still readable; then put it in ~~double tildes~~.
- Output only the transcription, with no comments, headings or explanations.
{dil}"""

GORUNTU_UZANTILARI = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}
DESTEKLENEN_UZANTILAR = GORUNTU_UZANTILARI | {".pdf"}

# Model ara sıra aynı karakteri ya da parçayı durmadan yazmaya başlar (ör. Farsça sayfalarda "۰۰۰۰…").
# O zaman üretim durdurulur ve o ana kadarki metin bu uyarıyla verilir: sayfanın geri kalanı okunmamış
# olabilir, okuma tamamlanmış sayılmamalı.
YARIDA_UYARISI = "⚠ Okuma yarıda kaldı (model aynı şeyi durmadan tekrarlamaya başladı), kontrol gerekli."
_DONGU_KISA_PARCA = 50  # bu boya kadar: en az 6 tekrar
_DONGU_EN_UZUN_PARCA = 500  # bu boya kadar: en az 3 tekrar (ör. birkaç satırlık bir isim listesinin tekrarı)


def tekrar_basi(metin: str) -> int | None:
    """Metin, durmadan tekrarlanan bir parçayla bitiyorsa döngüden önceki kısmın uzunluğu, yoksa None.

    Döngü: kısa parça (en fazla 50 karakter) art arda en az 6 kez ve toplam en az 40 karakter (ör. 40 kez "۰");
    uzun parça (51-500 karakter, ör. birkaç satır) art arda en az 3 kez.
    Döngüden önceki kısma parçanın bir kopyası dahildir (kâğıtta bir kez yazılmış olabilir).
    Sondaki boşluklar ve yarım kalmış karakter (�) yok sayılır.
    """
    metin = metin.rstrip().rstrip("\ufffd").rstrip()
    for boy in range(1, _DONGU_EN_UZUN_PARCA + 1):
        uzunluk = max(6 * boy, 40) if boy <= _DONGU_KISA_PARCA else 3 * boy
        son = metin[-uzunluk:]
        if len(son) < uzunluk or son[boy:] != son[:-boy]:
            continue
        bas = len(metin) - uzunluk
        while bas > 0 and metin[bas - 1] == metin[bas - 1 + boy]:
            bas -= 1
        return bas + boy
    return None


def okuma_sonu(metin: str) -> str:
    """Okunan metnin son hali: model döngüye girdiyse döngü atılır ve sonuna YARIDA_UYARISI eklenir."""
    bas = tekrar_basi(metin)
    if bas is None:
        return metin.strip()
    return metin[:bas].strip() + "\n" + YARIDA_UYARISI


def _dongu_korumali(akis, durdur):
    """Akışı aynen geçirir; metin döngüye girerse durdur()'u çağırıp akışı keser."""
    son = ""
    for parca in akis:
        yield parca
        son = (son + parca)[-3 * _DONGU_EN_UZUN_PARCA - 50:]
        if tekrar_basi(son) is not None:
            durdur()
            return


_ARAP_HARFI = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_LATIN_HARFI = re.compile(r"[A-Za-zÀ-ɏ]")


def sagdan_sola_mi(metin: str) -> bool:
    """Metnin çoğunluğu Arap harfliyse True."""
    return len(_ARAP_HARFI.findall(metin)) > len(_LATIN_HARFI.findall(metin))


def sayfalari_ac(yol: str | Path, dpi: int = 220):
    """Bir görüntü ya da PDF dosyasından (ad, PIL.Image) çiftleri üretir."""
    yol = Path(yol)
    if yol.suffix.lower() == ".pdf":
        with fitz.open(yol) as belge:
            for i, sayfa in enumerate(belge, 1):
                pix = sayfa.get_pixmap(dpi=dpi)
                yield f"{yol.name} – sayfa {i}", Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    else:
        resim = ImageOps.exif_transpose(Image.open(yol)).convert("RGB")
        yield yol.name, resim


def _istem(dil: str) -> str:
    return ISTEM.format(dil=DILLER.get(dil, "")).strip()


def _kucult(resim: Image.Image, kenar: int = AZAMI_KENAR) -> Image.Image:
    uzun = max(resim.size)
    if uzun <= kenar:
        return resim
    oran = kenar / uzun
    return resim.resize((round(resim.width * oran), round(resim.height * oran)), Image.LANCZOS)


# Yan ya da ters çekilmiş sayfayı (EXIF'te yönü yazmıyorsa) düz çevirmek için modele "yazı düz mü?" diye sorulur.
# Yön sorusu için küçük resim yeter. Yönü bilinen 12 sayfanın 4 yönünde (50 deneme) 50'sini de doğru buldu,
# sorgu başına ~0,8 sn. Tesseract'ın yön bulucusu el yazısında düz sayfalara bile "180°" dedi, kullanılamadı.
YON_KENARI = 896
YON_ISTEMI = ("Is the text in this image upright, so that it can be read normally without turning the image? "
              "Answer only yes or no.")


def yon_bul(okuyucu, resim: Image.Image) -> int:
    """Sayfayı düz okumak için gereken döndürme (saat yönünün tersine, derece; resim.rotate(aci, expand=True)).

    Önce sayfa olduğu gibi sorulur; model "düz" derse tek sorguda biter. Demezse dört yön de sorulur, en
    yüksek "evet" olasılığını alan seçilir.
    """
    kucuk = _kucult(resim, YON_KENARI)
    if okuyucu.evet_olasiligi(kucuk, YON_ISTEMI) >= 0.5:
        return 0
    puan = {aci: okuyucu.evet_olasiligi(kucuk.rotate(aci, expand=True), YON_ISTEMI) for aci in (0, 90, 180, 270)}
    return max(puan, key=puan.get)


def duz_cevir(okuyucu, resim: Image.Image) -> tuple[Image.Image, int]:
    """(düz çevrilmiş resim, uygulanan açı)."""
    aci = yon_bul(okuyucu, resim)
    return (resim.rotate(aci, expand=True) if aci else resim), aci


class Okuyucu:
    def __init__(self, model_adi: str = MODEL_ADI):
        import torch
        from transformers import AutoModelForImageTextToText, AutoProcessor

        self._torch = torch
        self.isleyici = AutoProcessor.from_pretrained(model_adi)
        self.model = AutoModelForImageTextToText.from_pretrained(
            model_adi, dtype=torch.bfloat16, device_map="cuda"
        ).eval()
        self._kilit = threading.Lock()

    def oku_akis(self, resim: Image.Image, dil: str = "Otomatik"):
        """Okunan metni parça parça üretir (ekranda canlı göstermek için)."""
        yield from self.sor_akis(resim, _istem(dil))

    def sor_akis(self, resim: Image.Image, istem: str, max_tokens: int = 3000):
        """Resimle birlikte serbest bir istem gönderir; yanıtı parça parça üretir."""
        from transformers import StoppingCriteria, StoppingCriteriaList, TextIteratorStreamer

        torch = self._torch
        cozucu = self.isleyici.tokenizer
        dur = threading.Event()

        class Durdurucu(StoppingCriteria):
            # Akış metni boşluk gelene kadar bekletir; boşluksuz bir döngüyü (ör. "۰۰۰…") ancak burada,
            # üretilen her jetondan sonra son jetonlara bakarak yakalayabiliriz.
            def __call__(self, input_ids, scores, **kwargs):
                if not dur.is_set():
                    son = cozucu.decode(input_ids[0, max(istem_uzunlugu, input_ids.shape[1] - 800):],
                                        skip_special_tokens=True)
                    if tekrar_basi(son) is not None:
                        dur.set()
                return torch.full((input_ids.shape[0],), dur.is_set(), dtype=torch.bool, device=input_ids.device)

        mesajlar = [{"role": "user", "content": [
            {"type": "image", "image": _kucult(resim)},
            {"type": "text", "text": istem},
        ]}]
        girdi = self.isleyici.apply_chat_template(
            mesajlar, add_generation_prompt=True, tokenize=True, return_dict=True,
            return_tensors="pt", enable_thinking=False,
        ).to(self.model.device)
        istem_uzunlugu = girdi["input_ids"].shape[1]

        akis = TextIteratorStreamer(self.isleyici.tokenizer, skip_prompt=True, skip_special_tokens=True)
        ayar = dict(**girdi, streamer=akis, max_new_tokens=max_tokens, do_sample=False, repetition_penalty=1.05,
                    stopping_criteria=StoppingCriteriaList([Durdurucu()]))

        with self._kilit:
            is_parcacigi = threading.Thread(target=self._uret, kwargs=ayar)
            is_parcacigi.start()
            try:
                yield from _dongu_korumali(akis, dur.set)
            finally:
                dur.set()  # okuyan taraf erken bırakırsa üretim de dursun
                is_parcacigi.join()

    def _uret(self, **ayar):
        with self._torch.inference_mode():
            self.model.generate(**ayar)

    def evet_olasiligi(self, resim: Image.Image, soru: str) -> float:
        """Evet/hayır sorusunda modelin ilk kelimesinin "yes" olma olasılığı (yes + no = 1)."""
        torch = self._torch
        mesajlar = [{"role": "user", "content": [{"type": "image", "image": resim}, {"type": "text", "text": soru}]}]
        girdi = self.isleyici.apply_chat_template(
            mesajlar, add_generation_prompt=True, tokenize=True, return_dict=True,
            return_tensors="pt", enable_thinking=False,
        ).to(self.model.device)
        with self._kilit, torch.inference_mode():
            olasilik = self.model(**girdi).logits[0, -1].float().softmax(-1)
        cozucu = self.isleyici.tokenizer

        def toplam(*kelimeler):
            return sum(olasilik[cozucu.encode(k, add_special_tokens=False)[0]].item() for k in kelimeler)

        evet, hayir = toplam("yes", "Yes"), toplam("no", "No")
        return evet / max(1e-9, evet + hayir)

    def oku(self, resim: Image.Image, dil: str = "Otomatik") -> str:
        return okuma_sonu("".join(self.oku_akis(resim, dil)))

    def kapat(self):
        del self.model
        self._torch.cuda.empty_cache()


def _cocuk_sureci_hazirla():
    """llama.cpp sunucusu düşük öncelikle çalışsın ve ana program ölünce (Linux'ta) kendisi de kapansın."""
    os.nice(10)  # bilgisayarın geri kalanını yormasın
    if sys.platform.startswith("linux"):
        import ctypes
        import signal
        ctypes.CDLL("libc.so.6").prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG


_baslatici = None


def _sunucu_baslat(*arguman, **ayar):
    """subprocess.Popen'i program boyunca yaşayan tek bir iş parçacığında çalıştırır.

    Linux'ta "ana süreç ölünce kapan" ayarı (PR_SET_PDEATHSIG) süreci başlatan İŞ PARÇACIĞINA bağlıdır: sunucu bir
    okuma iş parçacığından başlatılırsa o iş parçacığı bitince sunucu da kapanır. Bu iş parçacığı ise hiç bitmez.
    """
    global _baslatici
    import concurrent.futures
    import subprocess

    if _baslatici is None:
        _baslatici = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="sunucu-baslatici")
    return _baslatici.submit(subprocess.Popen, *arguman, **ayar).result()


def _surec_ayarlari() -> dict:
    """Popen ayarları: Windows'ta düşük öncelik ve ayrı pencere açmama; diğerlerinde _cocuk_sureci_hazirla."""
    import subprocess

    if sys.platform == "win32":
        return {"creationflags": subprocess.BELOW_NORMAL_PRIORITY_CLASS | subprocess.CREATE_NO_WINDOW}
    return {"preexec_fn": _cocuk_sureci_hazirla}


class LlamaOkuyucu:
    """Sıkıştırılmış (GGUF) modeli llama.cpp sunucusuyla çalıştırır.

    Sunucu yalnızca 127.0.0.1 üzerinde dinler; dışarıya bağlantı yoktur.
    Mac'te LM Studio / Ollama'nın kullandığı motor da budur, kalite aynıdır.
    """

    def __init__(self, model_dosyasi: str | Path, port: int = 8765, goruntu_kodlayici: str | Path | None = None,
                 ek_agirlik: str | Path | None = None):
        import subprocess
        import time
        import urllib.request

        model_dosyasi = MODEL_KLASORU / model_dosyasi  # mutlak yol verilirse olduğu gibi kalır
        if not model_dosyasi.exists():  # parçalara bölünmüş model (Mac paketi 4 GB'tan büyük dosya taşımaz)
            model_dosyasi = next(model_dosyasi.parent.glob(model_dosyasi.stem + "-00001-of-*.gguf"), model_dosyasi)
        goruntu = MODEL_KLASORU / (goruntu_kodlayici or GORUNTU_KODLAYICI)
        for dosya in (LLAMA_SUNUCU, model_dosyasi, goruntu):
            if not dosya.exists():
                raise FileNotFoundError(f"Bulunamadı: {dosya}")

        self.adres = f"http://127.0.0.1:{port}"
        self._kilit = threading.Lock()
        self._kayit = open(KAYIT_KLASORU / "llama-sunucu.log", "w")
        # Ekran kartı sürümü açılamazsa (sürücü yok, bellek yetmedi…) LLAMA_SUNUCU_YEDEK (işlemci sürümü) denenir.
        # Birden fazla yedek os.pathsep ile ayrılır; klasör adında "cpu" geçen yalnızca işlemciyle çalışır.
        adaylar = [(LLAMA_SUNUCU, os.environ.get("OCR_NGL", "999"))]
        for yedek in filter(None, os.environ.get("LLAMA_SUNUCU_YEDEK", "").split(os.pathsep)):
            yedek = Path(yedek)
            adaylar.append((yedek, "0" if "cpu" in yedek.parent.name else os.environ.get("OCR_NGL", "999")))
        islemci = os.environ.get("OCR_ISLEMCI", "4")  # "auto": llama.cpp çekirdek sayısını kendisi seçer
        islemci = [] if islemci == "auto" else ["-t", islemci]
        # Eğitilmiş ek ağırlık (egitim_verisi'nden GGUF'a çevrilmiş LoRA); yalnızca eğitildiği modelle kullanılır.
        # Sürümünkü (9b-egitimli) ya da elle verilen OCR_LORA; OCR_LORA öncelikli.
        ek_agirlik = os.environ.get("OCR_LORA") or (ek_agirlik and MODEL_KLASORU / ek_agirlik)
        if ek_agirlik and not Path(ek_agirlik).exists():
            raise FileNotFoundError(f"Bulunamadı: {ek_agirlik}")
        ek_agirlik = ["--lora", str(ek_agirlik)] if ek_agirlik else []
        # Program nasıl biterse bitsin sunucu arkada açık kalmasın.
        import atexit
        atexit.register(self.kapat)
        for sunucu, katman in adaylar:
            self._surec = _sunucu_baslat(
                [str(sunucu), "-m", str(model_dosyasi), "--mmproj", str(goruntu),
                 "--host", "127.0.0.1", "--port", str(port), "-c", "16384",
                 # Ekran kartına sığmayan katmanlar ana bellekte kalır (OCR_NGL=auto, ör. dizüstünde).
                 "-ngl", katman, *islemci, *ek_agirlik,
                 "--image-max-tokens", "8192", "--temp", "0", "--jinja", "--no-webui"],
                stdout=self._kayit, stderr=subprocess.STDOUT, **_surec_ayarlari(),
            )
            while self._surec.poll() is None:
                try:
                    with urllib.request.urlopen(self.adres + "/health", timeout=2) as yanit:
                        if yanit.status == 200:
                            return
                except OSError:
                    pass
                time.sleep(1)
            self._kayit.write(f"\n*** {sunucu} açılamadı (çıkış kodu {self._surec.returncode}) ***\n\n")
            self._kayit.flush()
        raise RuntimeError(f"llama.cpp sunucusu açılamadı, ayrıntı: {KAYIT_KLASORU / 'llama-sunucu.log'}")

    def oku_akis(self, resim: Image.Image, dil: str = "Otomatik"):
        yield from self.sor_akis(resim, _istem(dil))

    def sor_akis(self, resim: Image.Image, istem: str, max_tokens: int = 3000):
        """Resimle birlikte serbest bir istem gönderir; yanıtı parça parça üretir."""
        ham = self._sor_ham(resim, istem, max_tokens)
        # Bağlantı kapanınca llama.cpp sunucusu üretimi bırakır.
        yield from _dongu_korumali(ham, ham.close)

    def _sor_ham(self, resim: Image.Image, istem: str, max_tokens: int):
        import base64
        import io
        import json
        import urllib.request

        tampon = io.BytesIO()
        _kucult(resim).save(tampon, format="PNG")
        resim_url = "data:image/png;base64," + base64.b64encode(tampon.getvalue()).decode()
        istek = {
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": resim_url}},
                {"type": "text", "text": istem},
            ]}],
            "stream": True, "max_tokens": max_tokens, "temperature": 0, "repeat_penalty": 1.05,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        talep = urllib.request.Request(
            self.adres + "/v1/chat/completions", data=json.dumps(istek).encode(),
            headers={"Content-Type": "application/json"},
        )
        with self._kilit, urllib.request.urlopen(talep) as yanit:
            for satir in yanit:
                satir = satir.decode().strip()
                if not satir.startswith("data: ") or satir == "data: [DONE]":
                    continue
                parca = json.loads(satir[6:])["choices"][0]["delta"].get("content")
                if parca:
                    yield parca

    def evet_olasiligi(self, resim: Image.Image, soru: str) -> float:
        """Evet/hayır sorusunda modelin ilk kelimesinin "yes" olma olasılığı (yes + no = 1)."""
        import base64
        import io
        import json
        import math
        import urllib.request

        tampon = io.BytesIO()
        resim.save(tampon, format="PNG")
        istek = {
            "messages": [{"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(tampon.getvalue()).decode()}},
                {"type": "text", "text": soru},
            ]}],
            "max_tokens": 1, "temperature": 0, "logprobs": True, "top_logprobs": 10,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        talep = urllib.request.Request(
            self.adres + "/v1/chat/completions", data=json.dumps(istek).encode(),
            headers={"Content-Type": "application/json"},
        )
        with self._kilit, urllib.request.urlopen(talep) as yanit:
            adaylar = json.load(yanit)["choices"][0]["logprobs"]["content"][0]["top_logprobs"]

        def toplam(kelime):
            return sum(math.exp(a["logprob"]) for a in adaylar if a["token"].strip().lower() == kelime)

        evet, hayir = toplam("yes"), toplam("no")
        return evet / max(1e-9, evet + hayir)

    def oku(self, resim: Image.Image, dil: str = "Otomatik") -> str:
        return okuma_sonu("".join(self.oku_akis(resim, dil)))

    def kapat(self):
        surec = getattr(self, "_surec", None)
        if surec is not None and surec.poll() is None:
            surec.terminate()
            surec.wait()
        if not self._kayit.closed:
            self._kayit.close()


def okuyucu_olustur(surum: str | None = None):
    """surum: SURUMLER'den biri ("tam", "8bit", …, "9b", "9b-egitimli"); verilmezse OCR_SURUM (o anki değeri)."""
    surum = surum or os.environ.get("OCR_SURUM", "tam")
    if SURUMLER[surum] is None:
        return Okuyucu()
    model, goruntu = model_dosyalari(surum)
    return LlamaOkuyucu(model, goruntu_kodlayici=goruntu, ek_agirlik=ek_agirlik_dosyasi(surum))


def docx_kaydet(sayfalar: list[tuple], hedef: str | Path):
    """(başlık, metin[, satırlar]) listesini Word dosyasına yazar.

    Arap harfli paragraflar sağdan sola dizilir. `satırlar` ([[(kelime, şüpheli_mi), ...], ...]) verilmişse
    metin ondan yazılır; şüpheli işaretleri dosyaya geçmez (kullanıcı isteği: kayıtlar renksiz).
    """
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
    from docx.shared import RGBColor

    belge = Document()
    for baslik, metin, *ek in sayfalar:
        satirlar = ek[0] if ek and ek[0] else [[(k, False) for k in s.split()] for s in metin.splitlines()]
        belge.add_heading(baslik, level=2)
        for satir in satirlar:
            p = belge.add_paragraph()
            if " ".join(k for k, _ in satir) == YARIDA_UYARISI:
                run = p.add_run(YARIDA_UYARISI)
                run.bold = True
                run.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
                continue
            rtl = sagdan_sola_mi(" ".join(k for k, _ in satir))
            if rtl:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                p._p.get_or_add_pPr().append(OxmlElement("w:bidi"))
            for i, (kelime, _) in enumerate(satir):
                run = p.add_run(kelime + (" " if i < len(satir) - 1 else ""))
                if rtl:
                    rpr = run._r.get_or_add_rPr()
                    rpr.append(OxmlElement("w:rtl"))
                    rpr.get_or_add_rFonts().set(qn("w:cs"), "Noto Naskh Arabic")
        belge.add_page_break()
    belge.save(hedef)


def kelime_sayisi(metin: str) -> int:
    """Okunamayan yer işaretleri ([?]), yalnızca noktalamadan oluşan parçalar ve yarıda kalma uyarısı sayılmaz."""
    return sum(1 for k in metin.replace(YARIDA_UYARISI, "").split() if any(h.isalnum() for h in k.replace("[?]", "")))


def sure_yazi(saniye: float) -> str:
    dk, sn = divmod(round(saniye), 60)
    return f"{dk} dk {sn} sn" if dk else f"{sn} sn"


def sayfa_sayisi(yol: str | Path) -> int:
    """Dosyadaki sayfa sayısı (resim: 1, PDF: sayfa sayısı, desteklenmeyen: 0)."""
    yol = Path(yol)
    if yol.suffix.lower() not in DESTEKLENEN_UZANTILAR:
        return 0
    if yol.suffix.lower() == ".pdf":
        with fitz.open(yol) as belge:
            return belge.page_count
    return 1


TIK = object()  # tikli() bunu, akıştan yeni bir şey gelmeden geçen her saniye için verir


def tikli(akis, aralik: float = 1.0):
    """akis'ı ayrı iş parçacığında çalıştırır; öğelerini aynen, araya her `aralik` saniyede bir TIK verir.

    Model sayfayı incelerken (ilk kelimeden önce) ya da yüklenirken ilerleme çubuğu donmasın diye.
    """
    import queue

    kuyruk = queue.Queue()
    bitti = object()

    def calis():
        try:
            for oge in akis:
                kuyruk.put((oge, None))
        except BaseException as hata:  # noqa: BLE001 – hata çağıranda yeniden fırlatılır
            kuyruk.put((bitti, hata))
            return
        kuyruk.put((bitti, None))

    threading.Thread(target=calis, daemon=True).start()
    while True:
        try:
            oge, hata = kuyruk.get(timeout=aralik)
        except queue.Empty:
            yield TIK
            continue
        if oge is bitti:
            if hata:
                raise hata
            return
        yield oge


SURE_KAYDI = KAYIT_KLASORU / "sure_gecmisi.json"


def _sure_gecmisi() -> dict:
    import json

    try:
        return json.loads(SURE_KAYDI.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _sure_gecmisine_yaz(anahtar: str, saniye: float):
    """Bu bilgisayardaki ortalama süreyi günceller (yeni ölçüm yarı ağırlıkla)."""
    import json

    gecmis = _sure_gecmisi()
    eski = gecmis.get(anahtar)
    gecmis[anahtar] = round(saniye if eski is None else (eski + saniye) / 2, 1)
    try:
        SURE_KAYDI.write_text(json.dumps(gecmis, indent=1), encoding="utf-8")
    except OSError:
        pass


class Ilerleme:
    """Geçen ve kalan süreyi tahmin eder.

    Kalan süre bu okumada biten sayfaların ortalamasından hesaplanır; ilk sayfa bitene kadar bu bilgisayardaki
    önceki okumaların ortalaması (sure_gecmisi.json) kullanılır, o da yoksa kalan süre "hesaplanıyor" olur.
    tur: okuma biçimi, ör. "8bit-duz" ya da "8bit-dikkatli" (sayfa süreleri biçime göre çok değişir).
    """

    def __init__(self, toplam_sayfa: int, tur: str):
        import time

        self._saat = time.time
        self.toplam = max(1, toplam_sayfa)
        self.tur = tur
        self.bas = self._saat()
        self.biten: list[float] = []
        self.sayfa_bas = None
        self.yukleme_bas = None

    def yukleme_basladi(self):
        self.yukleme_bas = self._saat()

    def yukleme_bitti(self):
        _sure_gecmisine_yaz(f"{self.tur.split('-')[0]}-yukleme", self._saat() - self.yukleme_bas)
        self.yukleme_bas = None

    def sayfa_basladi(self):
        self.sayfa_bas = self._saat()

    def sayfa_bitti(self):
        sure = self._saat() - self.sayfa_bas
        self.biten.append(sure)
        self.sayfa_bas = None
        _sure_gecmisine_yaz(self.tur, sure)

    def durum(self) -> tuple[float, float, float | None]:
        """(tamamlanan oran 0-1, geçen sn, kalan sn ya da bilinmiyorsa None)."""
        simdi = self._saat()
        gecmis = _sure_gecmisi()
        ort = sum(self.biten) / len(self.biten) if self.biten else gecmis.get(self.tur)
        if ort is None:  # bu biçimde hiç okunmadıysa diğer biçimden kaba tahmin (dikkatli ≈ düz × 3,5)
            surum, bicim = self.tur.rsplit("-", 1)
            if bicim == "dikkatli" and f"{surum}-duz" in gecmis:
                ort = gecmis[f"{surum}-duz"] * 3.5
            elif bicim == "duz" and f"{surum}-dikkatli" in gecmis:
                ort = gecmis[f"{surum}-dikkatli"] / 3.5
        kalan = None
        if self.yukleme_bas is not None:
            yukleme = gecmis.get(f"{self.tur.split('-')[0]}-yukleme")
            if yukleme is not None and ort is not None:
                kalan = max(yukleme - (simdi - self.yukleme_bas), 5) + ort * self.toplam
            return 0.0, simdi - self.bas, kalan
        bu = simdi - self.sayfa_bas if self.sayfa_bas is not None else 0
        oran = len(self.biten) / self.toplam
        if ort is not None:
            if self.sayfa_bas is not None:
                oran += min(bu / ort, 0.95) / self.toplam
            kalan_sayfa = self.toplam - len(self.biten) - (self.sayfa_bas is not None)
            kalan = (max(ort - bu, 5) if self.sayfa_bas is not None else 0) + ort * kalan_sayfa
        return min(oran, 1.0), simdi - self.bas, kalan

    def yazi(self) -> str:
        """Örn. "%40 · geçen 4 dk 10 sn · kalan ~6 dk"."""
        oran, gecen, kalan = self.durum()
        if oran >= 1:
            return f"%100 · toplam {sure_yazi(gecen)}"
        if kalan is None:
            kalan_yazi = "kalan süre ilk sayfadan sonra hesaplanacak"
        elif kalan < 60:
            kalan_yazi = "kalan ~1 dk'dan az"
        else:
            kalan_yazi = f"kalan ~{round(kalan / 60)} dk"
        return f"%{oran * 100:.0f} · geçen {sure_yazi(gecen)} · {kalan_yazi}"


def okuma_ozeti(metin: str, saniye: float) -> str:
    """Örn. "212 kelime · 3 dk 5 sn · dakikada 69 kelime"."""
    k = kelime_sayisi(metin)
    hiz = f" · dakikada {k * 60 / saniye:.0f} kelime" if k and saniye >= 1 else ""
    return f"{k} kelime · {sure_yazi(saniye)}{hiz}"


def txt_kaydet(sayfalar: list[tuple], hedef: str | Path):
    with open(hedef, "w", encoding="utf-8") as f:
        for baslik, metin, *_ in sayfalar:
            f.write(f"===== {baslik} =====\n{metin}\n\n")


def _rtf_yazi(yazi: str) -> str:
    """RTF'de yazı: ASCII dışı her harf \\uN? (UTF-16; RTF'nin sayısı işaretli 16 bit)."""
    parca = []
    for h in yazi:
        if h in "\\{}":
            parca.append("\\" + h)
        elif ord(h) < 128:
            parca.append(h)
        else:
            b = h.encode("utf-16-le")
            parca += [f"\\u{int.from_bytes(b[i:i + 2], 'little', signed=True)}?" for i in range(0, len(b), 2)]
    return "".join(parca)


def rtf_kaydet(sayfalar: list[tuple], hedef: str | Path):
    """docx_kaydet'in RTF karşılığı (Word, LibreOffice, WordPad açar): renksiz, Arap harfli paragraflar
    sağdan sola. Eski Word biçimi (.doc) istendiğinde de bu yazılır; Word .doc uzantılı RTF'yi açar."""
    govde = []
    for no, (baslik, metin, *ek) in enumerate(sayfalar):
        satirlar = ek[0] if ek and ek[0] else [[(k, False) for k in s.split()] for s in metin.splitlines()]
        if no:
            govde.append("\\page")
        govde.append(f"{{\\pard\\sb240\\sa120\\b\\fs28 {_rtf_yazi(baslik)}\\par}}")
        for satir in satirlar:
            duz = " ".join(k for k, _ in satir)
            if duz == YARIDA_UYARISI:
                govde.append(f"{{\\pard\\sa60\\b\\cf2 {_rtf_yazi(duz)}\\par}}")
                continue
            kelimeler = " ".join(_rtf_yazi(k) for k, _ in satir)
            if sagdan_sola_mi(duz):
                govde.append(f"{{\\pard\\rtlpar\\qr\\sa60{{\\rtlch {kelimeler}}}\\par}}")
            else:
                govde.append(f"{{\\pard\\ltrpar\\ql\\sa60 {kelimeler}\\par}}")
    with open(hedef, "w", encoding="ascii", newline="\r\n") as f:
        f.write("{\\rtf1\\ansi\\ansicpg1252\\deff0\\uc1{\\fonttbl{\\f0\\fswiss Calibri;}}"
                "{\\colortbl;\\red0\\green0\\blue0;\\red192\\green0\\blue0;}\\fs24\n")
        f.write("\n".join(govde) + "\n}\n")
