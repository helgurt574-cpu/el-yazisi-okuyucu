"""El Yazısı Okuyucu – kendi penceresinde açılan masaüstü programı (tarayıcı gerekmez; Windows, Mac, Linux).

Okunan her sayfanın fotoğrafı ile okunan metni yan yana gösterilir; metin düzeltilip kaydedilebilir.
Tamamen offline çalışır. Başlatmak için:  ./baslat.sh   (ya da  .venv/bin/python masaustu.py)
"""

import html
import io
import os
import re
import sys
import threading
import time
import traceback
from pathlib import Path

from PySide6.QtCore import QMarginsF, QSettings, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QGuiApplication, QIcon, QKeySequence, QPageLayout,
                           QPageSize, QPainter, QPalette, QPdfWriter, QPixmap, QShortcut, QTextCharFormat, QTextCursor,
                           QTextDocument, QTransform)
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QFileDialog, QFrame, QGraphicsScene,
                               QGraphicsView, QHBoxLayout, QLabel, QListView, QListWidget, QListWidgetItem,
                               QMainWindow, QMenu, QMessageBox, QProgressBar, QPushButton, QSizePolicy, QSplitter, QStackedWidget,
                               QTextEdit, QToolButton, QVBoxLayout, QWidget)

from dikkatli import dikkatli_oku
from ocr_motor import (DESTEKLENEN_UZANTILAR, DILLER, KAYIT_KLASORU, SURUM_ADLARI, YARIDA_UYARISI, Ilerleme, docx_kaydet,
                       kurulu_surumler,
                       duz_cevir, kelime_sayisi, okuma_ozeti, okuma_sonu, okuyucu_olustur, rtf_kaydet, sagdan_sola_mi, sayfa_sayisi, sayfalari_ac,
                       sure_yazi, txt_kaydet)

CIKTI_KLASORU = Path(os.environ.get("OCR_CIKTI", Path(__file__).parent / "ciktilar"))
AYARLAR = QSettings("ElYaziOkuyucu", "program")  # tema ve bölme oranı hatırlanır
DURDURULDU = "[Okuma durduruldu; bu sayfanın kalanı okunmadı]"
SARI = "#ffe066"  # şüpheli kelimelerin pencerede rengi (iki temada da okunur; kaydedilen dosyalar renksiz)
ONIZLEME_KENARI = 2400  # pencerede gösterilen sayfa resminin uzun kenarı (yakınlaştırınca el yazısı seçilsin)
KUCUK_RESIM = QSize(84, 112)  # sayfa şeridindeki küçük resimler
SERIT_OGESI = QSize(118, 150)  # küçük resim ve altındaki yazı
BASLIK = "El Yazısı Okuyucu"

RENKLER = {
    "koyu": dict(zemin="#17181b", yuzey="#1f2125", dugme="#2a2c31", dugme_ustu="#33363c", cizgi="#34373d",
                 cizgi_guclu="#4a4e56", yazi="#e7e8ea", soluk="#9aa0a8", pasif="#5d626a", vurgu="#4f8cff",
                 vurgu_ustu="#6a9eff", vurgu_zemin="#22324f", vurgu_cizgi="#34518a", vurgu_yazi="#cfe0ff",
                 kagit="#1b1c20", resim_zemin="#131417", kirmizi="#e5484d", sari_zemin="#4a3c10",
                 sari_yazi="#ffd866", yesil="#4cc38a", turuncu="#f0b44c"),
    "aydinlik": dict(zemin="#eef0f3", yuzey="#ffffff", dugme="#ffffff", dugme_ustu="#f1f3f6", cizgi="#dde1e6",
                     cizgi_guclu="#c3c9d1", yazi="#1c1f24", soluk="#687079", pasif="#b0b6be", vurgu="#2563eb",
                     vurgu_ustu="#1d4fd8", vurgu_zemin="#e6eeff", vurgu_cizgi="#b9cdfb", vurgu_yazi="#1d4ed8",
                     kagit="#ffffff", resim_zemin="#e4e7eb", kirmizi="#dc2626", sari_zemin="#fff1b8",
                     sari_yazi="#7a5a00", yesil="#15803d", turuncu="#b45309"),
}

_okuyucu = None


def duz_satirlar(metin: str):
    return [[(k, False) for k in s.split()] for s in metin.splitlines()]


def sayfa_html(satirlar) -> str:
    """Bir sayfanın metni: şüpheli kelimeler sarı, uyarılar kırmızı; Arap harfli satırlar sağdan sola."""
    govde = []
    for satir in satirlar:
        duz = " ".join(k for k, _ in satir)
        if duz in (YARIDA_UYARISI, DURDURULDU):
            govde.append(f"<p style='color:#e04040; font-weight:bold'>{html.escape(duz)}</p>")
            continue
        yon = "dir='rtl' align='right'" if sagdan_sola_mi(duz) else ""
        kelimeler = " ".join(f"<span style='background-color:{SARI}; color:#000'>{html.escape(k)}</span>"
                             if sup else html.escape(k) for k, sup in satir)
        govde.append(f"<p {yon} style='margin:0; line-height:150%'>{kelimeler}</p>")
    return "".join(govde)


def pdf_kaydet(sayfalar: list[tuple], hedef: str | Path):
    """Word dosyasındaki gibi: her okunan sayfa yeni PDF sayfasında, renksiz, Arap harfli satırlar sağdan sola.
    Yazı tipleri bilgisayarınkilerdir; PDF'e gömülür."""
    govde = []
    for no, (baslik, _, satirlar) in enumerate(sayfalar):
        ara = " style='page-break-before:always'" if no else ""
        renksiz = [[(k, False) for k, _ in satir] for satir in satirlar]
        govde.append(f"<h2{ara}>{html.escape(baslik)}</h2>{sayfa_html(renksiz)}")
    belge = QTextDocument()
    belge.setDefaultFont(QFont(QApplication.font().family(), 12))
    belge.setHtml("".join(govde))
    yazici = QPdfWriter(str(hedef))
    yazici.setTitle(Path(hedef).stem)
    yazici.setCreator(BASLIK)
    yazici.setPageSize(QPageSize(QPageSize.A4))
    yazici.setPageMargins(QMarginsF(20, 20, 20, 20), QPageLayout.Millimeter)
    belge.print_(yazici)
    del yazici  # dosya burada kapanır
    if not Path(hedef).is_file():
        raise OSError(f"PDF yazılamadı: {hedef}")


# Farklı kaydet: dosya penceresindeki seçenek -> uzantı, yazan işlev
BICIMLER = {
    "Word (*.docx)": (".docx", docx_kaydet),
    "PDF (*.pdf)": (".pdf", pdf_kaydet),
    "Metin (*.txt)": (".txt", txt_kaydet),
    "RTF (*.rtf)": (".rtf", rtf_kaydet),
    "Eski Word 97-2003 (*.doc)": (".doc", rtf_kaydet),
}


def bekleme_html(mesaj: str) -> str:
    return f"<p style='color:#8a8a8a'><i>{html.escape(mesaj or 'Okunuyor…')}</i></p>"


def onizleme(resim) -> bytes:
    """Sayfanın pencerede gösterilecek küçültülmüş kopyası (JPEG); çok sayfada bellek dolmasın."""
    kopya = resim.copy()
    kopya.thumbnail((ONIZLEME_KENARI, ONIZLEME_KENARI))
    tampon = io.BytesIO()
    kopya.save(tampon, "JPEG", quality=90)
    return tampon.getvalue()


def kucuk_resim(veri: bytes | None, aci: int = 0) -> QIcon:
    """aci: saat yönünde döndürme (derece)."""
    resim = QPixmap()
    if veri:
        resim.loadFromData(veri)
    if resim.isNull():
        return QIcon()
    if aci:
        resim = resim.transformed(QTransform().rotate(aci), Qt.SmoothTransformation)
    simge = QIcon()
    for kip in (QIcon.Normal, QIcon.Selected):  # seçilince resim maviye boyanmasın
        simge.addPixmap(resim.scaled(KUCUK_RESIM, Qt.KeepAspectRatio, Qt.SmoothTransformation), kip)
    return simge


def dosya_kucuk_resmi(yol: str) -> bytes | None:
    """Dosyanın ilk sayfasının küçük resmi; hızlı olsun diye düşük çözünürlükte açılır."""
    try:
        if yol.lower().endswith(".pdf"):
            import fitz

            with fitz.open(yol) as belge:
                return belge[0].get_pixmap(dpi=30).tobytes("png")
        from PIL import Image, ImageOps

        with Image.open(yol) as resim:
            resim.draft("RGB", (KUCUK_RESIM.width() * 2, KUCUK_RESIM.height() * 2))
            kucuk = ImageOps.exif_transpose(resim).convert("RGB")
        kucuk.thumbnail((KUCUK_RESIM.width() * 2, KUCUK_RESIM.height() * 2))
        tampon = io.BytesIO()
        kucuk.save(tampon, "JPEG", quality=85)
        return tampon.getvalue()
    except Exception:  # noqa: BLE001 – açılamayan dosya okunurken bildirilir
        return None


def sari_mi(bicim) -> bool:
    return bicim.background().style() != Qt.NoBrush and bicim.background().color().name() == SARI


def parcalar(belge):
    """Belgedeki biçim parçaları (QTextFragment), baştan sona."""
    blok = belge.begin()
    while blok.isValid():
        it = blok.begin()
        while not it.atEnd():
            if it.fragment().isValid():
                yield it.fragment()
            it += 1
        blok = blok.next()


def sari_araliklar(belge) -> list[tuple[int, int]]:
    """Sarıyla işaretli (şüpheli) yerlerin (başlangıç, bitiş) konumları."""
    araliklar = []
    for parca in parcalar(belge):
        if sari_mi(parca.charFormat()):
            bas, son = parca.position(), parca.position() + parca.length()
            if araliklar and araliklar[-1][1] == bas:
                araliklar[-1] = (araliklar[-1][0], son)
            else:
                araliklar.append((bas, son))
    return araliklar


def belge_satirlari(belge):
    """Düzenlenmiş metin, kaydetmek için: [[(kelime, şüpheli_mi), ...], ...] (satır satır)."""
    sari = [False] * belge.characterCount()
    for bas, son in sari_araliklar(belge):
        sari[bas:son] = [True] * (son - bas)
    satirlar = []
    blok = belge.begin()
    while blok.isValid():
        p = blok.position()
        satirlar.append([(m.group(), any(sari[p + m.start():p + m.end()]))
                         for m in re.finditer(r"\S+", blok.text())])
        blok = blok.next()
    while satirlar and not satirlar[-1]:
        satirlar.pop()
    return satirlar


class Sayfa:
    """Okunan (ya da okunmakta olan) bir sayfa: resmi, düzenlenebilir metni, okuma süresi."""

    def __init__(self, baslik: str, resim: bytes, belge: QTextDocument):
        self.baslik, self.resim, self.belge = baslik, resim, belge
        self.sure = 0.0
        self.bitti = False
        self.son_metin = ""  # biçim değişikliğini yazı değişikliğinden ayırmak için
        self.donus = 0  # okunduktan sonra yalnızca görünüm için döndürme (saat yönünde, derece)

    def metin(self) -> str:
        return self.belge.toPlainText().rstrip()


class Okuma(QThread):
    """Sayfaları arka planda okur; pencere donmaz."""

    sayfa_basladi = Signal(str, object)  # başlık, resmin JPEG verisi
    sayfa_akis = Signal(str)  # okunmakta olan sayfanın HTML'i (metin geldikçe)
    mesaj = Signal(str)  # durum yazısı
    sayfa_bitti = Signal(str, float)  # sayfanın son HTML'i, süre (sn)
    hata = Signal(str)

    def __init__(self, dosyalar, dil, dikkatli, donusler=None):
        super().__init__()
        self.dosyalar, self.dil, self.dikkatli = dosyalar, dil, dikkatli
        self.donusler = donusler or {}  # dosya -> okumadan önce döndürme (saat yönünde, derece)
        self.toplam = sum(sayfa_sayisi(d) for d in dosyalar)
        self.ilerleme = Ilerleme(self.toplam, f"{os.environ.get('OCR_SURUM', 'tam')}-"
                                              f"{'dikkatli' if dikkatli else 'duz'}")
        self.sira = ""  # durum çubuğundaki "Sayfa 2/5" yazısı
        self.dur = threading.Event()

    def run(self):
        try:
            self._oku()
        except Exception:  # noqa: BLE001 – hata pencerede gösterilir
            self.hata.emit(traceback.format_exc())

    def _oku(self):
        global _okuyucu
        if _okuyucu is None:
            self.sira = "Model yükleniyor (ilk seferde birkaç dakika sürebilir)"
            self.ilerleme.yukleme_basladi()
            _okuyucu = okuyucu_olustur()
            self.ilerleme.yukleme_bitti()
        son_gonderim = 0.0
        for dosya in self.dosyalar:
            for baslik, resim in sayfalari_ac(dosya):
                if self.dur.is_set():
                    break
                self.sira = f"Sayfa {len(self.ilerleme.biten) + 1}/{self.toplam} okunuyor"
                self.ilerleme.sayfa_basladi()
                if self.donusler.get(dosya):  # yan çekilmiş sayfa düz okunsun
                    resim = resim.rotate(-self.donusler[dosya], expand=True)
                else:  # elle döndürülmediyse yönüne model bakar
                    self.mesaj.emit("Sayfanın yönüne bakılıyor…")
                    resim, _ = duz_cevir(_okuyucu, resim)
                self.sayfa_basladi.emit(baslik, onizleme(resim))
                bas = time.time()
                if self.dikkatli:
                    satirlar = None
                    akis = dikkatli_oku(_okuyucu, resim, self.dil)
                    for mesaj, satirlar in akis:
                        if self.dur.is_set():
                            akis.close()
                            break
                        if mesaj != "bitti":
                            self.mesaj.emit(mesaj)
                            self.sayfa_akis.emit(bekleme_html(mesaj))
                    if satirlar is None:  # durduruldu, sayfanın hiçbir okuması bitmedi
                        satirlar = duz_satirlar(DURDURULDU)
                else:
                    metin = ""
                    akis = _okuyucu.oku_akis(resim, self.dil)
                    self.mesaj.emit("Model sayfayı inceliyor…")
                    self.sayfa_akis.emit(bekleme_html("Model sayfayı inceliyor…"))
                    for parca in akis:
                        if self.dur.is_set():
                            akis.close()
                            break
                        metin += parca
                        if time.time() - son_gonderim > 0.3:  # uzun belgelerde pencere yavaşlamasın
                            son_gonderim = time.time()
                            self.sayfa_akis.emit(sayfa_html(duz_satirlar(metin + " ▌")))
                    metin = okuma_sonu(metin)
                    if self.dur.is_set():
                        metin = (metin + "\n" + DURDURULDU).strip()
                    satirlar = duz_satirlar(metin)
                self.ilerleme.sayfa_bitti()
                self.mesaj.emit("")
                self.sayfa_bitti.emit(sayfa_html(satirlar), time.time() - bas)


class ResimGorunumu(QGraphicsView):
    """Sayfanın fotoğrafı: tekerlekle kaydırılır, Ctrl+tekerlekle yakınlaşır, fareyle sürüklenir."""

    yakinlik_degisti = Signal(int)  # yüzde

    def __init__(self):
        super().__init__()
        self.setObjectName("resim")
        self.setScene(QGraphicsScene(self))
        self.oge = self.scene().addPixmap(QPixmap())
        self.oge.setTransformationMode(Qt.SmoothTransformation)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.setFrameShape(QFrame.NoFrame)
        self.sigdir = "genislik"  # "genislik", "sayfa" ya da None (elle yakınlaştırıldı)

    def resim_koy(self, veri: bytes | None, aci: int = 0):
        """aci: saat yönünde döndürme (derece)."""
        resim = QPixmap()
        if veri:
            resim.loadFromData(veri)
        self.oge.setPixmap(resim)
        self.oge.setTransformOriginPoint(self.oge.boundingRect().center())
        self.oge.setRotation(aci)
        self.scene().setSceneRect(self.oge.sceneBoundingRect())
        self.sigdir_uygula(self.sigdir or "genislik")
        self.verticalScrollBar().setValue(self.verticalScrollBar().minimum())  # döndürülünce 0 en üst değil

    def sigdir_uygula(self, tur: str):
        self.sigdir = tur
        if self.oge.pixmap().isNull():
            return
        resim = self.oge.sceneBoundingRect()  # döndürülmüşse yan çevrilmiş boyutlar
        alan = self.viewport().size()
        oran = (alan.width() - 16) / resim.width()
        if tur == "sayfa":
            oran = min(oran, (alan.height() - 16) / resim.height())
        self.resetTransform()
        self.scale(oran, oran)
        self.yakinlik_degisti.emit(round(oran * 100))

    def yakinlas(self, carpan: float):
        self.sigdir = None
        self.scale(carpan, carpan)
        self.yakinlik_degisti.emit(round(self.transform().m11() * 100))

    def resizeEvent(self, olay):  # noqa: N802 (Qt adı)
        super().resizeEvent(olay)
        if self.sigdir:
            self.sigdir_uygula(self.sigdir)

    def wheelEvent(self, olay):  # noqa: N802
        if olay.modifiers() & Qt.ControlModifier:
            self.yakinlas(1.15 if olay.angleDelta().y() > 0 else 1 / 1.15)
        else:
            super().wheelEvent(olay)


class Duzenleyici(QTextEdit):
    """Okunan metin. Geri al / yinele sırasında sarı işaretler kendiliğinden kaldırılmasın diye bunu bildirir."""

    def __init__(self):
        super().__init__()
        self.setObjectName("kagit")
        self.geri_aliniyor = False

    def keyPressEvent(self, olay):  # noqa: N802
        self.geri_aliniyor = olay.matches(QKeySequence.Undo) or olay.matches(QKeySequence.Redo)
        try:
            super().keyPressEvent(olay)
        finally:
            self.geri_aliniyor = False


def dugme(yazi: str, islem, ipucu: str = "", tur: str = "") -> QPushButton:
    d = QPushButton(yazi)
    d.clicked.connect(islem)
    d.setCursor(Qt.PointingHandCursor)
    if ipucu:
        d.setToolTip(ipucu)
    if tur:
        d.setProperty("tur", tur)
    return d


def etiket(yazi: str = "", ad: str = "") -> QLabel:
    e = QLabel(yazi)
    if ad:
        e.setObjectName(ad)
    return e


def cerceve(ad: str, duzen) -> QFrame:
    c = QFrame()
    c.setObjectName(ad)
    c.setLayout(duzen)
    return c


def yatay(*ogeler, bosluk: int = 8, kenar=(0, 0, 0, 0)) -> QHBoxLayout:
    """Öğeleri yan yana dizer; None araya esneyen boşluk koyar."""
    d = QHBoxLayout()
    d.setSpacing(bosluk)
    d.setContentsMargins(*kenar)
    for o in ogeler:
        if o is None:
            d.addStretch(1)
        else:
            d.addWidget(o)
    return d


def tur_degistir(d: QWidget, tur: str):
    d.setProperty("tur", tur)
    d.style().unpolish(d)
    d.style().polish(d)


class Pencere(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(BASLIK)
        self.resize(1400, 860)
        self.setMinimumSize(900, 560)
        self.setAcceptDrops(True)
        yazi = QApplication.font()
        yazi.setPointSize(10)
        QApplication.setFont(yazi)
        self.renk = RENKLER["aydinlik" if AYARLAR.value("tema", "koyu") == "aydinlik" else "koyu"]
        self.dosyalar: list[str] = []
        self.donusler: dict[str, int] = {}  # dosya -> okumadan önce döndürme (saat yönünde, derece)
        self.onizleme_verisi: bytes | None = None  # okumadan önce gösterilen dosyanın resmi
        self.okuma: Okuma | None = None
        self.sayfalar: list[Sayfa] = []
        self.gorunen: int | None = None  # gösterilen sayfanın sırası
        self.takip = True  # okuma sürerken okunan sayfa kendiliğinden gösterilir (kullanıcı başka sayfaya geçmediyse)
        self.dikkatli_okuma = False
        self.hedef: Path | None = None  # kaydedilen Word dosyası (.txt yanında)
        self.degisti = False  # kaydedilmemiş düzeltme var
        self.hata_oldu = False
        self.son_mesaj = ""  # dikkatli okumanın adımı ("2/3 Yakın okuma…")
        self.kayit_zamani = ""

        # Üst çubuk: dosya ekleme, dil, okuma
        simge = etiket()
        if os.environ.get("OCR_SIMGE"):
            simge.setPixmap(QPixmap(os.environ["OCR_SIMGE"]).scaled(24, 24, Qt.KeepAspectRatio,
                                                                    Qt.SmoothTransformation))
        else:
            simge.setText("✎")
        self.ekle = dugme("＋  Sayfa ekle", self.dosya_sec, "Resim ya da PDF ekleyin (sürükleyip de bırakabilirsiniz)")
        self.dil = QComboBox()
        self.dil.addItems(list(DILLER))
        self.dil.setToolTip("Sayfanın dili; bilmiyorsanız Otomatik")
        self.dil.setCursor(Qt.PointingHandCursor)
        # Model seçimi: bu bilgisayarda birden fazla model sürümü kuruluysa görünür (ör. 9B eğitilmiş / eğitimsiz).
        # Seçim hatırlanır; değiştirilince yeni model bir sonraki okumada yüklenir.
        self.model = QComboBox()
        self.model.setToolTip("Okuyan model.\n«9B eğitilmiş»: kullanıcının el yazısıyla eğitildi (önerilen).\n"
                              "«9B eğitimsiz»: modelin ilk hâli.\nDeğiştirince bir sonraki okumada model yeniden yüklenir.")
        self.model.setCursor(Qt.PointingHandCursor)
        surumler = kurulu_surumler()
        simdiki = os.environ.get("OCR_SURUM", "tam")
        if simdiki not in surumler:
            surumler.insert(0, simdiki)
        if AYARLAR.value("model") in surumler:
            simdiki = AYARLAR.value("model")
            os.environ["OCR_SURUM"] = simdiki
        for s in surumler:
            self.model.addItem(SURUM_ADLARI.get(s, s), s)
        self.model.setCurrentIndex(surumler.index(simdiki))
        self.model.currentIndexChanged.connect(self.model_degisti)
        model_etiketi = etiket("Model", "ikincil")
        model_etiketi.setVisible(len(surumler) > 1)
        self.model.setVisible(len(surumler) > 1)
        self.dikkatli = dugme("Dikkatli okuma", lambda: None,
                              "Açıkken sayfa iki kez okunup karşılaştırılır; şüpheli kelimeler sarıyla işaretlenir.\n"
                              "3-4 kat daha uzun sürer.")
        self.dikkatli.setCheckable(True)
        self.dikkatli.setChecked(True)
        self.tema = dugme("", self.tema_degistir, tur="duz")
        self.tema.setObjectName("tema")
        self.basla = dugme("▶  Yazıya dök", self.basla_tikla, tur="birincil")
        self.basla.setMinimumWidth(150)
        self.ust = cerceve("ust", yatay(simge, etiket(BASLIK, "baslik"), None, self.ekle, etiket("Dil", "ikincil"),
                                        self.dil, model_etiketi, self.model, self.dikkatli, self.tema, self.basla, bosluk=10,
                                        kenar=(16, 10, 16, 10)))

        # Okuma bitince çıkan özet bandı
        self.bant_yazi = etiket()
        self.bant_yazi.setWordWrap(True)
        self.bant_yazi.setTextFormat(Qt.RichText)
        self.bant_yazi.setMinimumWidth(500)
        self.bant_yazi.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        kapat = dugme("✕", lambda: self.bant.hide(), "Kapat", tur="duz")
        self.bant = cerceve("bant", yatay(self.bant_yazi, kapat, bosluk=12, kenar=(14, 10, 8, 10)))
        self.bant.hide()

        # Sol: sayfa şeridi (okumadan önce dosyalar, sonra okunan sayfalar)
        self.serit_baslik = etiket("Sayfalar", "ikincil")
        self.serit = QListWidget()
        self.serit.setObjectName("serit")
        self.serit.setViewMode(QListView.IconMode)
        self.serit.setFlow(QListView.TopToBottom)
        self.serit.setWrapping(False)
        self.serit.setMovement(QListView.Static)
        self.serit.setResizeMode(QListView.Adjust)
        self.serit.setIconSize(KUCUK_RESIM)
        self.serit.setSpacing(4)
        self.serit.setWordWrap(True)
        self.serit.setTextElideMode(Qt.ElideMiddle)
        self.serit.setSelectionMode(QAbstractItemView.SingleSelection)
        self.serit.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.serit.setContextMenuPolicy(Qt.CustomContextMenu)
        self.serit.customContextMenuRequested.connect(self.serit_menusu)
        self.serit.currentRowChanged.connect(self.serit_secildi)
        serit_duzen = QVBoxLayout()
        serit_duzen.setContentsMargins(8, 10, 4, 8)
        serit_duzen.addWidget(self.serit_baslik)
        serit_duzen.addWidget(self.serit, 1)
        serit_kutu = cerceve("serit_kutu", serit_duzen)
        serit_kutu.setFixedWidth(146)

        # Orta sol: sayfanın fotoğrafı
        self.resim = ResimGorunumu()
        self.resim_baslik = etiket("", "panel_baslik")
        self.yakinlik = etiket("", "ikincil")
        self.resim.yakinlik_degisti.connect(lambda y: self.yakinlik.setText(f"%{y}"))
        resim_ust = yatay(self.resim_baslik, None,
                          dugme("−", lambda: self.resim.yakinlas(1 / 1.25), "Uzaklaş (Ctrl+tekerlek)", "duz"),
                          self.yakinlik,
                          dugme("+", lambda: self.resim.yakinlas(1.25), "Yakınlaş (Ctrl+tekerlek)", "duz"),
                          dugme("Genişliğe sığdır", lambda: self.resim.sigdir_uygula("genislik"), tur="duz"),
                          dugme("Tüm sayfa", lambda: self.resim.sigdir_uygula("sayfa"), tur="duz"),
                          dugme("↺", lambda: self.dondur(-90), "Sola döndür (Ctrl+L)", "duz"),
                          dugme("↻", lambda: self.dondur(90), "Sağa döndür (Ctrl+R)", "duz"), bosluk=4)
        resim_duzen = QVBoxLayout()
        resim_duzen.setContentsMargins(12, 10, 12, 12)
        resim_duzen.setSpacing(8)
        resim_duzen.addLayout(resim_ust)
        resim_duzen.addWidget(self.resim, 1)

        # Orta sağ: okunan metin (düzenlenebilir)
        self.supheli_cip = etiket("", "cip")
        self.supheli_cip.hide()
        self.onceki_supheli = dugme("↑ Önceki", lambda: self.supheliye_git(-1), "Önceki şüpheli kelime (Shift+F3)",
                                    "duz")
        self.sonraki_supheli = dugme("↓ Sonraki", lambda: self.supheliye_git(1), "Sonraki şüpheli kelime (F3)", "duz")
        self.dogru = dugme("✓ Doğru", self.dogru_say,
                           "Seçili şüpheli kelime doğruysa sarı işaretini kaldırır ve sonrakine geçer (F4).\n"
                           "Kelimeyi düzelttiğinizde işaret kendiliğinden kalkar.")
        metin_ust = yatay(etiket("Okunan metin", "panel_baslik"), self.supheli_cip, None, self.onceki_supheli,
                          self.sonraki_supheli, self.dogru, bosluk=4)
        self.duzenleyici = Duzenleyici()
        self.duzenleyici.setPlaceholderText("Okunan metin burada görünecek.")
        self.duzenleyici.setAcceptRichText(False)  # yapıştırılan metin düz yazı olarak girsin
        yazi_tipi = QFont()
        yazi_tipi.setPointSize(14)
        self.duzenleyici.setFont(yazi_tipi)
        # Boş belge pencereye ait olmalı: düzenleyicinin kendi belgesi, yerine sayfa belgesi konunca Qt tarafından
        # silinir ve okumadan sonra yeni sayfa eklenince program çöküyordu.
        self.bos_belge = QTextDocument(self)
        self.bos_belge.setDocumentMargin(18)
        self.duzenleyici.setDocument(self.bos_belge)
        self.sayfa_bilgi = etiket("", "ikincil")
        metin_duzen = QVBoxLayout()
        metin_duzen.setContentsMargins(12, 10, 12, 10)
        metin_duzen.setSpacing(8)
        metin_duzen.addLayout(metin_ust)
        metin_duzen.addWidget(self.duzenleyici, 1)
        metin_duzen.addWidget(self.sayfa_bilgi)

        self.bolme = QSplitter(Qt.Horizontal)
        self.bolme.addWidget(cerceve("panel", resim_duzen))
        self.bolme.addWidget(cerceve("panel", metin_duzen))
        self.bolme.setChildrenCollapsible(False)
        self.bolme.setHandleWidth(10)
        if AYARLAR.value("bolme2"):
            self.bolme.restoreState(AYARLAR.value("bolme2"))
        else:
            self.bolme.setSizes([1, 1])
        calisma = QHBoxLayout()
        calisma.setContentsMargins(0, 0, 12, 0)
        calisma.setSpacing(10)
        calisma.addWidget(serit_kutu)
        calisma.addWidget(self.bolme, 1)

        # Boş hâl: henüz sayfa eklenmedi
        bos_baslik = etiket("Sayfaları buraya sürükleyin", "bos_baslik")
        bos_alt = etiket("Taranmış sayfalar ya da fotoğraflar (jpg, png…) ve PDF. Yazı bilgisayar metnine "
                         "dönüştürülür.<br>Tamamen offline çalışır; hiçbir şey internete gönderilmez.", "ikincil")
        bos_alt.setAlignment(Qt.AlignCenter)
        bos_dugme = dugme("＋  Sayfa ekle", self.dosya_sec, tur="birincil")
        bos_duzen = QVBoxLayout()
        bos_duzen.addStretch(1)
        for o in (bos_baslik, bos_alt):
            bos_duzen.addWidget(o, 0, Qt.AlignCenter)
        bos_duzen.addSpacing(10)
        bos_duzen.addWidget(bos_dugme, 0, Qt.AlignCenter)
        bos_duzen.addStretch(1)
        bos = cerceve("bos", bos_duzen)
        bos_dis = QVBoxLayout()
        bos_dis.setContentsMargins(24, 12, 24, 12)
        bos_dis.addWidget(bos)

        self.yigin = QStackedWidget()
        self.yigin.addWidget(cerceve("kok", bos_dis))
        self.yigin.addWidget(cerceve("kok", calisma))

        # Alt çubuk: ilerleme ve kaydetme
        self.cubuk = QProgressBar()
        self.cubuk.setRange(0, 1000)
        self.cubuk.setTextVisible(False)
        self.cubuk.setFixedSize(160, 6)
        self.cubuk.hide()
        self.cubuk_yazi = etiket("Sayfaları ekleyip \"Yazıya dök\" düğmesine basın.", "ikincil")
        self.kayit_yazi = etiket()
        self.kaydet_dugmesi = dugme("Kaydet", self.kaydet, "Düzeltmeleri Word ve txt dosyasına kaydeder (Ctrl+S)")
        self.word_ac = dugme("Word'de aç", self.word_dosyasini_ac)
        # Biçim önce menüden seçilir; dosya penceresinde biçim değiştirmek dosya adının uzantısını değiştirmiyor.
        self.farkli = QPushButton("Farklı kaydet  ▾")
        self.farkli.setCursor(Qt.PointingHandCursor)
        self.farkli.setToolTip("Word, PDF, txt, RTF ya da eski Word (.doc) olarak ayrı bir dosyaya kaydeder")
        bicim_menusu = QMenu(self)
        for secim in BICIMLER:
            bicim_menusu.addAction(secim.replace("*", ""), lambda _=False, s=secim: self.farkli_kaydet(s))
        self.farkli.setMenu(bicim_menusu)
        self.diger = QToolButton()
        self.diger.setText("⋯")
        self.diger.setToolTip("Diğer")
        self.diger.setPopupMode(QToolButton.InstantPopup)
        self.diger.setCursor(Qt.PointingHandCursor)
        menu = QMenu(self)
        self.kopyala = menu.addAction("Metnin tamamını kopyala",
                                      lambda: QGuiApplication.clipboard().setText(self.tum_metin()))
        menu.addAction("Çıktı klasörünü aç", lambda: self.ac(CIKTI_KLASORU))
        self.diger.setMenu(menu)
        self.alt = cerceve("alt", yatay(self.cubuk, self.cubuk_yazi, None, self.kayit_yazi, self.kaydet_dugmesi,
                                        self.farkli, self.word_ac, self.diger, bosluk=10, kenar=(16, 7, 12, 7)))

        govde = QVBoxLayout()
        govde.setContentsMargins(0, 0, 0, 0)
        govde.setSpacing(10)
        govde.addWidget(self.ust)
        bant_kutu = QHBoxLayout()
        bant_kutu.setContentsMargins(12, 0, 12, 0)
        bant_kutu.addWidget(self.bant)
        govde.addLayout(bant_kutu)
        govde.addWidget(self.yigin, 1)
        govde.addWidget(self.alt)
        merkez = cerceve("kok", govde)
        self.setCentralWidget(merkez)

        for tus, islem in ((QKeySequence.Save, self.kaydet), ("Ctrl+PgUp", lambda: self.sayfa_kaydir(-1)),
                           ("Ctrl+PgDown", lambda: self.sayfa_kaydir(1)),
                           ("F3", lambda: self.supheliye_git(1)), ("Shift+F3", lambda: self.supheliye_git(-1)),
                           ("F4", self.dogru_say), ("Ctrl+L", lambda: self.dondur(-90)),
                           ("Ctrl+R", lambda: self.dondur(90))):
            QShortcut(QKeySequence(tus), self, activated=islem)
        QShortcut(QKeySequence.Delete, self.serit, activated=self.secili_dosyayi_kaldir)

        self.saat = QTimer(self)  # okuma sürerken geçen/kalan süre her saniye yenilenir
        self.saat.timeout.connect(self.ilerleme_yenile)
        self.tema_uygula()
        self.dugmeleri_guncelle()

    # Dosyalar
    def dosya_sec(self):
        desen = " ".join(f"*{u}" for u in sorted(DESTEKLENEN_UZANTILAR))
        yollar, _ = QFileDialog.getOpenFileNames(self, "Sayfaları seçin", str(Path.home()),
                                                 f"Resim ve PDF ({desen})")
        self.dosya_ekle(yollar)

    def dosya_ekle(self, yollar):
        yeni = []
        for yol in map(Path, yollar):
            adaylar = sorted(p for p in yol.rglob("*") if p.is_file()) if yol.is_dir() else [yol]
            yeni += [str(p) for p in adaylar if p.suffix.lower() in DESTEKLENEN_UZANTILAR]
        if not yeni or self.okuyor():
            return
        if self.sayfalar:  # önceki okumanın sonucu ekrandaysa yeni sayfalarla yeni okuma başlar
            if not self.degisiklikleri_sor("Yeni sayfalara geçmeden önce"):
                return
            self.sayfalari_temizle()
            self.dosyalar = []
            self.donusler = {}
            self.bant.hide()
        self.dosyalar += yeni
        self.dosya_seridini_doldur()
        self.serit.setCurrentRow(len(self.dosyalar) - len(yeni))

    def dosya_seridini_doldur(self):
        self.serit.blockSignals(True)
        self.serit.clear()
        for yol in self.dosyalar:
            oge = QListWidgetItem(Path(yol).name)
            oge.setSizeHint(SERIT_OGESI)
            oge.setToolTip(f"{yol}\n(Kaldırmak için sağ tıklayın ya da Delete'e basın)")
            self.serit.addItem(oge)
        self.serit.blockSignals(False)
        self.serit_baslik.setText(f"Dosyalar ({len(self.dosyalar)})")
        self.yigin.setCurrentIndex(1 if self.dosyalar else 0)
        if not self.dosyalar:
            self.resim.resim_koy(None)
            self.resim_baslik.setText("")
        self.dugmeleri_guncelle()
        QTimer.singleShot(0, lambda: self.kucuk_resimleri_yukle(0))

    def kucuk_resimleri_yukle(self, i: int):
        """Dosyaların küçük resimleri birer birer yüklenir; çok dosyada pencere donmasın."""
        if self.sayfalar or i >= len(self.dosyalar) or i >= self.serit.count():
            self.serit.scrollToItem(self.serit.currentItem() or self.serit.item(0))
            return
        yol = self.dosyalar[i]
        self.serit.item(i).setIcon(kucuk_resim(dosya_kucuk_resmi(yol), self.donusler.get(yol, 0)))
        QTimer.singleShot(0, lambda: self.kucuk_resimleri_yukle(i + 1))

    def serit_menusu(self, nokta):
        if self.sayfalar or self.okuyor() or not self.dosyalar:
            return
        menu = QMenu(self)
        if self.serit.itemAt(nokta):
            menu.addAction("Kaldır", self.secili_dosyayi_kaldir)
        menu.addAction("Hepsini kaldır", self.dosyalari_temizle)
        menu.exec(self.serit.mapToGlobal(nokta))

    def secili_dosyayi_kaldir(self):
        satir = self.serit.currentRow()
        if self.sayfalar or self.okuyor() or not 0 <= satir < len(self.dosyalar):
            return
        del self.dosyalar[satir]
        self.dosya_seridini_doldur()
        if self.dosyalar:
            self.serit.setCurrentRow(min(satir, len(self.dosyalar) - 1))

    def dosyalari_temizle(self):
        self.dosyalar = []
        self.donusler = {}
        self.dosya_seridini_doldur()

    def serit_secildi(self, satir: int):
        if satir < 0:
            return
        if self.sayfalar:
            self.sayfa_sec(satir)
            return
        # Okumadan önce: seçilen dosyanın ilk sayfası gösterilir
        try:
            baslik, resim = next(sayfalari_ac(self.dosyalar[satir]))
            self.onizleme_verisi = onizleme(resim)
            self.resim.resim_koy(self.onizleme_verisi, self.donusler.get(self.dosyalar[satir], 0))
            self.resim_baslik.setText(baslik)
        except Exception:  # noqa: BLE001 – açılamayan dosya okunurken bildirilir
            self.onizleme_verisi = None
            self.resim.resim_koy(None)
            self.resim_baslik.setText(f"{Path(self.dosyalar[satir]).name} açılamadı")

    def dondur(self, adim: int):
        """Okumadan önce: dosya döndürülür ve öyle okunur (PDF'te bütün sayfaları). Okunduktan sonra: yalnızca
        gösterilen sayfanın resmi, karşılaştırmak için."""
        if self.sayfalar:
            if self.gorunen is None:
                return
            s = self.sayfalar[self.gorunen]
            s.donus = (s.donus + adim) % 360
            self.resim.resim_koy(s.resim, s.donus)
            self.serit.item(self.gorunen).setIcon(kucuk_resim(s.resim, s.donus))
            return
        satir = self.serit.currentRow()
        if self.okuyor() or not 0 <= satir < len(self.dosyalar) or self.onizleme_verisi is None:
            return
        yol = self.dosyalar[satir]
        self.donusler[yol] = (self.donusler.get(yol, 0) + adim) % 360
        self.resim.resim_koy(self.onizleme_verisi, self.donusler[yol])
        self.serit.item(satir).setIcon(kucuk_resim(dosya_kucuk_resmi(yol), self.donusler[yol]))

    def dragEnterEvent(self, olay):  # noqa: N802 (Qt adı)
        if olay.mimeData().hasUrls():
            olay.acceptProposedAction()

    def dropEvent(self, olay):  # noqa: N802
        self.dosya_ekle([u.toLocalFile() for u in olay.mimeData().urls() if u.isLocalFile()])

    # Okuma
    def basla_tikla(self):
        if self.okuyor():
            self.okuma.dur.set()
            self.dugmeleri_guncelle()
        else:
            self.baslat()

    def baslat(self):
        if not self.dosyalar:
            self.dosya_sec()
            return
        if not self.degisiklikleri_sor("Yeni okumaya başlamadan önce"):
            return
        self.sayfalari_temizle()
        self.serit.clear()
        self.serit_baslik.setText(f"Sayfalar (0/{sum(sayfa_sayisi(d) for d in self.dosyalar)})")
        self.hedef = CIKTI_KLASORU / time.strftime("okuma_%Y-%m-%d_%H-%M-%S.docx")
        self.dikkatli_okuma = self.dikkatli.isChecked()
        self.okuma = Okuma(list(self.dosyalar), self.dil.currentText(), self.dikkatli_okuma, dict(self.donusler))
        self.okuma.sayfa_basladi.connect(self.sayfa_basladi)
        self.okuma.sayfa_akis.connect(self.sayfa_akis)
        self.okuma.mesaj.connect(self.mesaj_geldi)
        self.okuma.sayfa_bitti.connect(self.sayfa_bitti)
        self.okuma.finished.connect(self.okuma_bitti)
        self.okuma.hata.connect(self.okuma_hatasi)
        self.bant.hide()
        self.kayit_zamani = ""
        self.hata_oldu = False
        self.son_mesaj = ""
        self.cubuk.show()
        self.okuma.start()
        self.saat.start(1000)
        self.ilerleme_yenile()
        self.dugmeleri_guncelle()

    def okuyor(self) -> bool:
        return bool(self.okuma and self.okuma.isRunning())

    def mesaj_geldi(self, mesaj: str):
        self.son_mesaj = mesaj
        self.ilerleme_yenile()

    def ilerleme_yenile(self):
        if not self.okuma:
            return
        oran, _, kalan = self.okuma.ilerleme.durum()
        if kalan is None and oran == 0:
            self.cubuk.setRange(0, 0)  # süre tahmini yokken "çalışıyor" animasyonu
        else:
            self.cubuk.setRange(0, 1000)
            self.cubuk.setValue(round(oran * 1000))
        parcalar_ = [self.okuma.sira, self.son_mesaj.split(" ", 1)[-1].rstrip("…") if self.son_mesaj else "",
                     self.okuma.ilerleme.yazi()]
        if self.okuma.dur.is_set():
            parcalar_[0] = "Durduruluyor (okunan kısım kaydedilecek)"
        self.cubuk_yazi.setText(" · ".join(p for p in parcalar_ if p))

    def sayfa_basladi(self, baslik, resim):
        belge = QTextDocument(self)
        belge.setDocumentMargin(18)
        belge.setUndoRedoEnabled(False)  # okunurken; bitince açılır
        belge.setHtml(bekleme_html(""))
        self.sayfalar.append(Sayfa(baslik, resim, belge))
        oge = QListWidgetItem(kucuk_resim(resim), "")
        oge.setSizeHint(SERIT_OGESI)
        oge.setToolTip(baslik)
        self.serit.addItem(oge)
        self.sayfa_adini_yaz(len(self.sayfalar) - 1)
        self.serit_baslik.setText(f"Sayfalar ({len(self.sayfalar)}/{self.okuma.toplam})")
        if self.takip or self.gorunen is None:
            self.sayfa_goster(len(self.sayfalar) - 1)
        self.dugmeleri_guncelle()

    def sayfa_akis(self, sayfa_html_):
        sayfa = self.sayfalar[-1]
        sayfa.belge.setHtml(sayfa_html_)
        if self.gorunen == len(self.sayfalar) - 1:
            kaydirma = self.duzenleyici.verticalScrollBar()
            kaydirma.setValue(kaydirma.maximum())  # okunan son satır görünsün

    def sayfa_bitti(self, sayfa_html_, sure):
        no = len(self.sayfalar) - 1
        sayfa = self.sayfalar[no]
        sayfa.belge.setHtml(sayfa_html_)
        sayfa.sure, sayfa.bitti, sayfa.son_metin = sure, True, sayfa.belge.toPlainText()
        sayfa.belge.setUndoRedoEnabled(True)
        sayfa.belge.contentsChange.connect(lambda konum, silinen, eklenen, s=sayfa:
                                           self.belge_degisti(s, konum, silinen, eklenen))
        self.sayfa_adini_yaz(no)
        if self.gorunen == no:
            self.duzenleyici.setReadOnly(False)
            self.duzenleyici.verticalScrollBar().setValue(0)
            self.sayfa_bilgisi_yaz()
        self.dugmeleri_guncelle()

    def okuma_bitti(self):
        self.saat.stop()
        self.ilerleme_yenile()
        self.cubuk.setRange(0, 1000)
        self.son_mesaj = ""
        biten = [s for s in self.sayfalar if s.bitti]
        durduruldu = self.okuma.dur.is_set()
        sure = sure_yazi(time.time() - self.okuma.ilerleme.bas)
        if self.hata_oldu:
            self.cubuk_yazi.setText("Hata oluştu." + (" Okunan sayfalar kaydedildi." if biten else ""))
        else:
            self.cubuk.setValue(1000)
            self.cubuk_yazi.setText(f"{'Durduruldu' if durduruldu else 'Bitti'} · {len(biten)} sayfa · {sure}")
        if not biten:
            self.sayfalari_temizle()
            self.dosya_seridini_doldur()
            self.cubuk.hide()
            return
        self.kaydet()
        toplam = sum(s.sure for s in biten)
        ozet = (f"<b>{'Okuma durduruldu' if durduruldu else 'Okuma bitti'}.</b> {len(biten)} sayfa · "
                f"{sum(kelime_sayisi(s.metin()) for s in biten)} kelime · sayfa başına ortalama "
                f"{sure_yazi(toplam / len(biten))}.")
        if self.dikkatli_okuma:
            supheli = sum(len(sari_araliklar(s.belge)) for s in biten)
            ozet += (f" <b>{supheli}</b> şüpheli kelime sarıyla işaretlendi: <b>F3</b> sonrakine gider, yanlışsa "
                     f"üzerine yazın, doğruysa <b>F4</b>. Bitince <b>Kaydet</b>." if supheli
                     else " Şüpheli kelime bulunmadı.")
        yarida = [s.baslik for s in biten if YARIDA_UYARISI in s.metin()]
        if yarida:
            ozet += (f"<br><span style='color:{self.renk['kirmizi']}'>⚠ {len(yarida)} sayfada okuma yarıda kaldı; "
                     f"bu sayfalar eksik olabilir: {html.escape(', '.join(yarida))}</span>")
        self.bant_yazi.setText(ozet)
        self.bant.show()
        self.dugmeleri_guncelle()

    def model_degisti(self):
        global _okuyucu
        surum = self.model.currentData()
        os.environ["OCR_SURUM"] = surum
        AYARLAR.setValue("model", surum)
        if _okuyucu is not None:  # açık model kapatılır; seçilen model bir sonraki okumada yüklenir
            _okuyucu.kapat()
            _okuyucu = None

    def okuma_hatasi(self, ayrinti):
        global _okuyucu
        self.hata_oldu = True
        if self.sayfalar and not self.sayfalar[-1].bitti:  # yarıda kalan sayfa atılır, bitenler kaydedilir
            self.sayfalar.pop().belge.deleteLater()
            self.serit.takeItem(self.serit.count() - 1)
            if self.gorunen is not None and self.gorunen >= len(self.sayfalar):
                self.sayfa_goster(len(self.sayfalar) - 1 if self.sayfalar else None)
        if _okuyucu is not None and getattr(_okuyucu, "_surec", None) and _okuyucu._surec.poll() is not None:
            _okuyucu = None  # model sunucusu kapanmış; bir dahaki okumada yeniden açılır
        kutu = QMessageBox(QMessageBox.Critical, BASLIK,
                           "Okuma sırasında bir hata oluştu. Ayrıntı aşağıda; model sunucusunun kaydı:\n"
                           f"{KAYIT_KLASORU / 'llama-sunucu.log'}", parent=self)
        kutu.setDetailedText(ayrinti)
        kutu.exec()

    # Sayfalar
    def sayfalari_temizle(self):
        self.sayfa_goster(None)
        for s in self.sayfalar:
            s.belge.deleteLater()
        self.sayfalar.clear()
        self.takip = True
        self.degisti = False
        self.kayit_zamani = ""

    def sayfa_adini_yaz(self, no: int):
        s = self.sayfalar[no]
        oge = self.serit.item(no)
        if not s.bitti:
            yazi, renk = f"{no + 1} · okunuyor", self.renk["vurgu"]
        else:
            supheli = len(sari_araliklar(s.belge))
            if supheli:
                yazi, renk = f"{no + 1} · {supheli} şüpheli", self.renk["turuncu"]
            elif YARIDA_UYARISI in s.metin() or DURDURULDU in s.metin():
                yazi, renk = f"{no + 1} · eksik", self.renk["kirmizi"]
            else:
                yazi, renk = f"{no + 1}  ✓", self.renk["yesil"]
        oge.setText(yazi)
        oge.setForeground(QColor(renk))

    def sayfa_kaydir(self, adim: int):
        if self.gorunen is not None:
            self.sayfa_sec(self.gorunen + adim)

    def sayfa_sec(self, no: int):
        """Kullanıcı başka sayfaya geçti; okunan sayfa ancak ona dönerse yeniden kendiliğinden gösterilir."""
        if not self.sayfalar:
            return
        no = max(0, min(no, len(self.sayfalar) - 1))
        self.takip = self.okuyor() and no == len(self.sayfalar) - 1
        if no != self.gorunen:
            self.sayfa_goster(no)

    def sayfa_goster(self, no: int | None):
        self.gorunen = no
        if no is None:
            self.duzenleyici.setDocument(self.bos_belge)
            self.duzenleyici.setReadOnly(True)
            self.resim.resim_koy(None)
            self.resim_baslik.setText("")
            self.sayfa_bilgi.setText("")
            self.supheli_cip.hide()
            self.dugmeleri_guncelle()
            return
        s = self.sayfalar[no]
        s.belge.setDefaultFont(self.duzenleyici.document().defaultFont())  # Ctrl+tekerlekle büyütülen yazı korunur
        self.duzenleyici.setDocument(s.belge)
        self.duzenleyici.setReadOnly(not s.bitti)
        self.resim.resim_koy(s.resim, s.donus)
        self.serit.blockSignals(True)
        self.serit.setCurrentRow(no)
        self.serit.blockSignals(False)
        self.serit.scrollToItem(self.serit.item(no))
        self.sayfa_bilgisi_yaz()
        self.dugmeleri_guncelle()

    def sayfa_bilgisi_yaz(self):
        if self.gorunen is None:
            return
        s = self.sayfalar[self.gorunen]
        toplam = self.okuma.toplam if self.okuyor() else len(self.sayfalar)
        self.resim_baslik.setText(f"Sayfa {self.gorunen + 1} / {toplam} · {s.baslik}")
        if not s.bitti:
            self.sayfa_bilgi.setText("Bu sayfa okunuyor; bitince düzeltebilirsiniz.")
            self.supheli_cip.hide()
            return
        self.sayfa_bilgi.setText(okuma_ozeti(s.metin(), s.sure))
        supheli = len(sari_araliklar(s.belge))
        self.supheli_cip.setText(f"{supheli} şüpheli kelime" if supheli else "Şüpheli kelime yok")
        self.supheli_cip.setVisible(bool(supheli) or self.dikkatli_okuma)
        self.sayfa_adini_yaz(self.gorunen)

    # Düzeltme
    def belge_degisti(self, sayfa: Sayfa, konum: int, silinen: int, eklenen: int):
        """Kullanıcı yazınca: düzeltilen kelimenin sarı işareti kalkar (kontrol edildi sayılır)."""
        metin = sayfa.belge.toPlainText()
        if metin == sayfa.son_metin:  # yalnızca biçim değişti (örn. işaret kaldırıldı)
            return
        sayfa.son_metin = metin
        self.degisiklik_oldu()
        if not self.duzenleyici.geri_aliniyor:
            QTimer.singleShot(0, lambda: self.yazilan_kelimeyi_temizle(sayfa, konum, eklenen))

    def yazilan_kelimeyi_temizle(self, sayfa: Sayfa, konum: int, eklenen: int):
        belge = sayfa.belge
        konum = min(konum, belge.characterCount() - 1)
        blok = belge.findBlock(konum)
        goreli, yazi = konum - blok.position(), blok.text()
        araliklar = [(konum, konum + eklenen)]  # yazılanın kendisi önceki kelimenin sarısını almasın
        if eklenen == 0 or yazi[goreli:goreli + eklenen].strip():  # yalnızca boşluk eklendiyse kelimeye dokunulmaz
            araliklar += [(blok.position() + m.start(), blok.position() + m.end()) for m in re.finditer(r"\S+", yazi)
                          if m.start() <= goreli + eklenen and m.end() >= goreli]
        self.isaret_kaldir(belge, araliklar, onceki_adima_ekle=True)

    def isaret_kaldir(self, belge, araliklar, onceki_adima_ekle=False):
        """Verilen aralıklardaki sarı işareti kaldırır. onceki_adima_ekle: geri alınca yazıyla birlikte geri gelsin."""
        degisecek = []
        for parca in parcalar(belge):
            if not sari_mi(parca.charFormat()):
                continue
            p_bas, p_son = parca.position(), parca.position() + parca.length()
            for bas, son in araliklar:
                if max(bas, p_bas) < min(son, p_son):
                    bicim = QTextCharFormat(parca.charFormat())
                    bicim.clearBackground()
                    bicim.clearForeground()
                    degisecek.append((max(bas, p_bas), min(son, p_son), bicim))
        if not degisecek:
            return False
        imlec = QTextCursor(belge)
        imlec.joinPreviousEditBlock() if onceki_adima_ekle else imlec.beginEditBlock()
        for bas, son, bicim in degisecek:
            imlec.setPosition(bas)
            imlec.setPosition(son, QTextCursor.KeepAnchor)
            imlec.setCharFormat(bicim)
        imlec.endEditBlock()
        self.sayfa_bilgisi_yaz()
        return True

    def supheliye_git(self, yon: int):
        """Sonraki (yon=1) ya da önceki (-1) şüpheli kelimeyi seçer; sayfada kalmadıysa sonraki sayfalarda arar."""
        if self.gorunen is None:
            return
        imlec = self.duzenleyici.textCursor()
        no, konum = self.gorunen, (imlec.selectionEnd() if yon > 0 else imlec.selectionStart())
        for _ in range(len(self.sayfalar) + 1):
            s = self.sayfalar[no]
            araliklar = sari_araliklar(s.belge) if s.bitti else []
            adaylar = [a for a in araliklar if (a[0] >= konum if yon > 0 else a[1] <= konum)]
            if adaylar:
                bas, son = adaylar[0] if yon > 0 else adaylar[-1]
                if no != self.gorunen:
                    self.sayfa_sec(no)
                imlec = QTextCursor(s.belge)
                imlec.setPosition(bas)
                imlec.setPosition(son, QTextCursor.KeepAnchor)
                self.duzenleyici.setTextCursor(imlec)
                self.duzenleyici.ensureCursorVisible()
                self.duzenleyici.setFocus()
                return
            no = (no + yon) % len(self.sayfalar)
            konum = 0 if yon > 0 else 10 ** 9
        self.sayfa_bilgi.setText("Şüpheli kelime kalmadı.")

    def dogru_say(self):
        """İmlecin üstündeki (ya da seçili) şüpheli kelimenin işaretini kaldırır, sonrakine geçer."""
        if self.gorunen is None or not self.sayfalar[self.gorunen].bitti:
            return
        imlec = self.duzenleyici.textCursor()
        bas, son = imlec.selectionStart(), imlec.selectionEnd()
        araliklar = [a for a in sari_araliklar(self.sayfalar[self.gorunen].belge) if a[0] <= son and a[1] >= bas]
        if araliklar and self.isaret_kaldir(self.sayfalar[self.gorunen].belge, araliklar):
            self.degisiklik_oldu()
        self.supheliye_git(1)

    def degisiklik_oldu(self):
        if not self.degisti:
            self.degisti = True
            self.dugmeleri_guncelle()
        self.takip = False  # kullanıcı bu sayfada çalışıyor; okunan yeni sayfa onu yerinden etmesin
        self.sayfa_bilgisi_yaz()

    # Kaydetme
    def tum_metin(self) -> str:
        return "\n\n".join(f"===== {s.baslik} =====\n{s.metin()}" for s in self.sayfalar if s.bitti)

    def kaydedilecek(self) -> list[tuple]:
        return [(s.baslik, s.metin(), belge_satirlari(s.belge)) for s in self.sayfalar if s.bitti]

    def kaydet(self, hedef: Path | None = None) -> bool:
        """Biten sayfaları (düzeltmelerle) Word'e ve yanına .txt olarak yazar."""
        if self.okuyor() or not self.hedef:
            return False
        hedef = Path(hedef or self.hedef)
        sayfalar = self.kaydedilecek()
        if not sayfalar:
            return False
        try:
            hedef.parent.mkdir(parents=True, exist_ok=True)
            docx_kaydet(sayfalar, hedef)
            txt_kaydet(sayfalar, hedef.with_suffix(".txt"))
        except OSError as hata:
            QMessageBox.warning(self, BASLIK, f"Kaydedilemedi:\n{hata}\n\n"
                                              "Word dosyası başka bir programda açıksa kapatıp yeniden deneyin.")
            return False
        self.hedef, self.degisti, self.kayit_zamani = hedef, False, time.strftime("%H:%M")
        self.dugmeleri_guncelle()
        return True

    def farkli_kaydet(self, secim: str):
        """secim: BICIMLER'den biri. Ayrı bir dosya yazılır; programın kendi kaydı (çıktı klasöründeki Word ve txt)
        yerinde kalır."""
        if self.okuyor() or not self.hedef:
            return
        uzanti, yaz = BICIMLER[secim]
        klasor = Path(AYARLAR.value("farkli_klasor", str(Path.home())))
        if not klasor.is_dir():
            klasor = Path.home()
        yol, _ = QFileDialog.getSaveFileName(self, f"{secim.split(' (')[0]} olarak kaydet",
                                             str(klasor / (self.hedef.stem + uzanti)), secim)
        if not yol:
            return
        hedef = Path(yol)
        if hedef.suffix.lower() != uzanti:  # uzantı silinmiş ya da başka biçimin uzantısı yazılmışsa düzeltilir
            bilinen = hedef.suffix.lower() in {u for u, _ in BICIMLER.values()}
            hedef = hedef.with_suffix(uzanti) if bilinen else hedef.with_name(hedef.name + uzanti)
            if hedef.exists() and QMessageBox.question(
                    self, BASLIK, f"{hedef.name} zaten var. Üzerine yazılsın mı?") != QMessageBox.Yes:
                return
        AYARLAR.setValue("farkli_klasor", str(hedef.parent))
        if self.degisti and not self.kaydet():  # program klasöründeki Word ve txt de güncel kalsın
            return
        try:
            yaz(self.kaydedilecek(), hedef)
        except OSError as hata:
            QMessageBox.warning(self, BASLIK, f"Kaydedilemedi:\n{hata}\n\n"
                                              "Dosya başka bir programda açıksa kapatıp yeniden deneyin.")
            return
        self.kayit_yazi.setText(f"<span style='color:{self.renk['yesil']}'>✓ {html.escape(hedef.name)} "
                                "kaydedildi</span>")
        self.kayit_yazi.setToolTip(str(hedef))

    def word_dosyasini_ac(self):
        if self.degisti and not self.kaydet():
            return
        self.ac(self.hedef)

    def degisiklikleri_sor(self, ne_zaman: str) -> bool:
        """Kaydedilmemiş düzeltme varsa sorar; devam edilecekse True."""
        if not self.degisti:
            return True
        cevap = QMessageBox.question(self, BASLIK, f"{ne_zaman} düzeltmeleriniz kaydedilsin mi?",
                                     QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, QMessageBox.Save)
        if cevap == QMessageBox.Save:
            return self.kaydet()
        return cevap == QMessageBox.Discard

    def dugmeleri_guncelle(self):
        okuyor = self.okuyor()
        biten = any(s.bitti for s in self.sayfalar)
        if okuyor:
            self.basla.setText("Durduruluyor…" if self.okuma.dur.is_set() else "■  Durdur")
            self.basla.setEnabled(not self.okuma.dur.is_set())
            tur_degistir(self.basla, "durdur")
        else:
            self.basla.setText("▶  Yazıya dök")
            self.basla.setEnabled(True)
            tur_degistir(self.basla, "birincil")
        for d in (self.ekle, self.dil, self.model, self.dikkatli):
            d.setEnabled(not okuyor)
        self.kaydet_dugmesi.setVisible(biten)
        self.kaydet_dugmesi.setEnabled(not okuyor and self.degisti)
        self.word_ac.setVisible(biten)
        self.farkli.setVisible(biten)
        self.word_ac.setEnabled(not okuyor)
        for d in (self.farkli, self.kopyala):
            d.setEnabled(not okuyor and biten)
        for d in (self.onceki_supheli, self.sonraki_supheli, self.dogru):
            d.setEnabled(biten)
        r = self.renk
        if self.degisti:
            self.kayit_yazi.setText(f"<span style='color:{r['turuncu']}'>● Kaydedilmemiş düzeltmeler</span>"
                                    if not okuyor else "Düzeltmeler okuma bitince kaydedilecek")
            self.kayit_yazi.setToolTip("Ctrl+S ile kaydedin")
        elif self.kayit_zamani and biten:
            self.kayit_yazi.setText(f"<span style='color:{r['yesil']}'>✓ Kaydedildi {self.kayit_zamani}</span>")
            self.kayit_yazi.setToolTip(f"{self.hedef}\nve {self.hedef.with_suffix('.txt').name}")
        else:
            self.kayit_yazi.setText("")
        self.setWindowTitle(BASLIK + (" •" if self.degisti else ""))

    # Görünüm
    def tema_degistir(self):
        aydinlik = self.renk is RENKLER["koyu"]
        AYARLAR.setValue("tema", "aydinlik" if aydinlik else "koyu")
        self.renk = RENKLER["aydinlik" if aydinlik else "koyu"]
        self.tema_uygula()

    def tema_uygula(self):
        koyu = self.renk is RENKLER["koyu"]
        tema_uygula(QApplication.instance(), koyu)
        QApplication.instance().setStyleSheet(stil(self.renk))
        self.tema.setText("☀" if koyu else "☾")
        self.tema.setToolTip("Aydınlık temaya geç" if koyu else "Koyu temaya geç")
        for i in range(len(self.sayfalar)):
            self.sayfa_adini_yaz(i)
        self.dugmeleri_guncelle()

    def ac(self, yol):
        if not yol:
            return
        if yol == CIKTI_KLASORU:
            CIKTI_KLASORU.mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(yol)))

    def closeEvent(self, olay):  # noqa: N802
        if self.okuyor():
            if QMessageBox.question(self, BASLIK, "Okuma sürüyor. Durdurup kapatılsın mı?") != QMessageBox.Yes:
                olay.ignore()
                return
            self.okuma.dur.set()
            self.okuma.wait(15000)
            QApplication.processEvents()  # okunan kısım kaydedilsin (okuma_bitti)
        if not self.degisiklikleri_sor("Kapatmadan önce"):
            olay.ignore()
            return
        AYARLAR.setValue("bolme2", self.bolme.saveState())
        if _okuyucu is not None:
            _okuyucu.kapat()
        olay.accept()


def stil(r: dict) -> str:
    """Pencerenin görünümü (Qt stil sayfası); r: RENKLER'den biri."""
    return f"""
    QWidget {{ color:{r['yazi']}; }}
    QMainWindow, QFrame#kok {{ background:{r['zemin']}; }}
    QFrame#ust {{ background:{r['yuzey']}; border:none; border-bottom:1px solid {r['cizgi']}; }}
    QFrame#alt {{ background:{r['yuzey']}; border:none; border-top:1px solid {r['cizgi']}; }}
    QFrame#panel {{ background:{r['yuzey']}; border:1px solid {r['cizgi']}; border-radius:12px; }}
    QFrame#serit_kutu {{ background:transparent; border:none; }}
    QFrame#bos {{ background:{r['yuzey']}; border:2px dashed {r['cizgi_guclu']}; border-radius:16px; }}
    QFrame#bant {{ background:{r['vurgu_zemin']}; border:1px solid {r['vurgu_cizgi']}; border-radius:10px; }}
    QLabel {{ background:transparent; border:none; }}
    QLabel#baslik {{ font-size:12pt; font-weight:600; }}
    QLabel#bos_baslik {{ font-size:17pt; font-weight:600; }}
    QLabel#panel_baslik {{ font-weight:600; }}
    QLabel#ikincil {{ color:{r['soluk']}; }}
    QLabel#cip {{ background:{r['sari_zemin']}; color:{r['sari_yazi']}; border-radius:9px; padding:2px 10px; }}
    QPushButton, QToolButton {{ background:{r['dugme']}; border:1px solid {r['cizgi']}; border-radius:8px;
        padding:6px 14px; }}
    QPushButton:hover, QToolButton:hover {{ background:{r['dugme_ustu']}; border-color:{r['cizgi_guclu']}; }}
    QPushButton:pressed, QToolButton:pressed {{ background:{r['cizgi']}; }}
    QPushButton:disabled, QToolButton:disabled {{ color:{r['pasif']}; }}
    QPushButton::menu-indicator {{ image:none; width:0; }}
    QPushButton:checked {{ background:{r['vurgu_zemin']}; border-color:{r['vurgu']}; color:{r['vurgu_yazi']}; }}
    QPushButton[tur="birincil"] {{ background:{r['vurgu']}; border-color:{r['vurgu']}; color:#ffffff;
        font-weight:600; padding:7px 20px; }}
    QPushButton[tur="birincil"]:hover {{ background:{r['vurgu_ustu']}; }}
    QPushButton[tur="durdur"] {{ background:{r['kirmizi']}; border-color:{r['kirmizi']}; color:#ffffff;
        font-weight:600; padding:7px 20px; }}
    QPushButton[tur="durdur"]:disabled {{ background:{r['cizgi']}; border-color:{r['cizgi']}; color:{r['soluk']}; }}
    QPushButton[tur="duz"] {{ background:transparent; border-color:transparent; padding:4px 9px; }}
    QPushButton[tur="duz"]:hover {{ background:{r['dugme_ustu']}; }}
    QPushButton[tur="duz"]:disabled {{ background:transparent; }}
    QPushButton#tema {{ font-size:15pt; padding:0 8px; }}
    QToolButton::menu-indicator {{ image:none; width:0; }}
    QComboBox {{ background:{r['dugme']}; border:1px solid {r['cizgi']}; border-radius:8px; padding:5px 10px;
        min-width:110px; }}
    QComboBox:hover {{ border-color:{r['cizgi_guclu']}; }}
    QComboBox::drop-down {{ border:none; width:22px; }}
    QComboBox QAbstractItemView {{ background:{r['yuzey']}; border:1px solid {r['cizgi']}; padding:4px;
        selection-background-color:{r['vurgu_zemin']}; selection-color:{r['yazi']}; outline:none; }}
    QListWidget#serit {{ background:transparent; border:none; outline:none; }}
    QListWidget#serit::item {{ border-radius:10px; padding:4px 0; margin:2px; }}
    QListWidget#serit::item:hover {{ background:{r['dugme_ustu']}; }}
    QListWidget#serit::item:selected {{ background:{r['vurgu_zemin']}; border:1px solid {r['vurgu_cizgi']};
        color:{r['yazi']}; }}
    QTextEdit#kagit {{ background:{r['kagit']}; border:1px solid {r['cizgi']}; border-radius:10px;
        selection-background-color:{r['vurgu']}; selection-color:#ffffff; }}
    QTextEdit#kagit:focus {{ border-color:{r['vurgu_cizgi']}; }}
    QGraphicsView#resim {{ background:{r['resim_zemin']}; border:none; border-radius:10px; }}
    QProgressBar {{ background:{r['cizgi']}; border:none; border-radius:3px; }}
    QProgressBar::chunk {{ background:{r['vurgu']}; border-radius:3px; }}
    QSplitter::handle {{ background:transparent; }}
    QScrollBar:vertical {{ background:transparent; width:10px; margin:2px; }}
    QScrollBar:horizontal {{ background:transparent; height:10px; margin:2px; }}
    QScrollBar::handle {{ background:{r['cizgi_guclu']}; border-radius:3px; min-height:30px; min-width:30px; }}
    QScrollBar::handle:hover {{ background:{r['soluk']}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height:0; width:0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background:none; }}
    QMenu {{ background:{r['yuzey']}; border:1px solid {r['cizgi']}; border-radius:10px; padding:5px; }}
    QMenu::item {{ padding:7px 22px; border-radius:6px; }}
    QMenu::item:selected {{ background:{r['vurgu_zemin']}; color:{r['yazi']}; }}
    QMenu::item:disabled {{ color:{r['pasif']}; }}
    QToolTip {{ background:{r['yuzey']}; color:{r['yazi']}; border:1px solid {r['cizgi']}; padding:5px 8px; }}
    QMessageBox {{ background:{r['yuzey']}; }}
    """


def tema_uygula(uygulama: QApplication, koyu: bool):
    """Pencere dışı parçalar (dosya seçme penceresi gibi) için de renkler; her sistemde aynı görünsün diye Fusion."""
    uygulama.setStyle("Fusion")
    r = RENKLER["koyu" if koyu else "aydinlik"]
    renk = QPalette()
    for rol, deger in ((QPalette.Window, r["yuzey"]), (QPalette.WindowText, r["yazi"]), (QPalette.Base, r["kagit"]),
                       (QPalette.AlternateBase, r["dugme_ustu"]), (QPalette.ToolTipBase, r["yuzey"]),
                       (QPalette.ToolTipText, r["yazi"]), (QPalette.Text, r["yazi"]), (QPalette.Button, r["dugme"]),
                       (QPalette.ButtonText, r["yazi"]), (QPalette.BrightText, r["kirmizi"]),
                       (QPalette.Link, r["vurgu"]), (QPalette.Highlight, r["vurgu"]),
                       (QPalette.HighlightedText, "#ffffff"), (QPalette.PlaceholderText, r["soluk"])):
        renk.setColor(rol, QColor(deger))
    for rol in (QPalette.WindowText, QPalette.Text, QPalette.ButtonText):
        renk.setColor(QPalette.Disabled, rol, QColor(r["pasif"]))
    uygulama.setPalette(renk)


def main():
    uygulama = QApplication(sys.argv)
    uygulama.setApplicationName(BASLIK)
    if os.environ.get("OCR_SIMGE"):  # kurulu pakette görev çubuğu simgesi
        uygulama.setWindowIcon(QIcon(os.environ["OCR_SIMGE"]))
    pencere = Pencere()
    pencere.showMaximized()
    sys.exit(uygulama.exec())


if __name__ == "__main__":
    main()
