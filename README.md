# El Yazısı Okuyucu

> **Bu depoda yalnızca programın kodu var.** Modeller, eğitilmiş ek ağırlık, eğitim verisi, el yazısı sayfaları ve
> kurulum paketleri burada değildir; aşağıda adı geçen `egitim_verisi/`, `modeller/`, `paket/`, `dizustu_paketi/`
> gibi klasörler asıl proje klasöründedir. 9B için gereken dosyalar `modeller/kucuk/qwen3.5-9b/` altına konur:
> `Qwen3.5-9B-Q4_K_M.gguf`, `mmproj-BF16.gguf` ve (eğitilmiş sürüm için) `lora-tur6-a220.gguf`.
> Model sunucusu `llama.cpp/build/bin/llama-server` yolunda aranır (`LLAMA_SUNUCU` ile değiştirilir).

El yazısı (ve basılı) sayfaları bilgisayar metnine çevirir. **Tamamen offline çalışır**: hiçbir resim ya da metin internete gönderilmez.

- Diller: Kurmancî, Türkçe, Soranî, Farsça, Arapça (ve model başka dilleri de okuyabilir)
- Girdi: JPG, PNG, TIFF, BMP, WEBP resimleri ve çok sayfalı PDF
- Çıktı: ekranda metin + `.txt` ve Word (`.docx`) dosyası; Arap harfli satırlar Word'de sağdan sola dizilir
- Model: Qwen3.8-27B (görsel dil modeli). Varsayılan olarak 8-bit sürümü (~29 GB) kullanılır; testlerde tam sürümle aynı kalitede okudu

## Programı açmak

Masaüstündeki **El Yazısı Okuyucu** simgesine çift tıklayın, ya da terminalde:

```bash
~/OCR/baslat.sh
```

Program kendi penceresinde açılır (tarayıcı kullanılmaz):

1. Resimleri ya da PDF'leri pencereye sürükleyip bırakın ya da **Dosya ekle…** düğmesine basın (bütün bir klasör de olur)
2. Sayfanın dilini seçin (bilmiyorsanız **Otomatik** kalsın; dili seçmek okumayı biraz iyileştirir)
3. **Yazıya dök** düğmesine basın; metin okundukça pencerede belirir. **Durdur** ile istediğiniz an durdurabilirsiniz
4. Üstteki çubuk ilerlemeyi, geçen süreyi ve kalan süreyi gösterir. Kalan süre bu okumada biten sayfalardan,
   ilk sayfa bitene kadar da bu bilgisayardaki önceki okumalardan (`sure_gecmisi.json`) hesaplanır
5. Sonuç `.txt` ve `.docx` olarak `ciktilar/` klasörüne kendiliğinden kaydedilir; **Word dosyasını aç**,
   **Farklı kaydet** ve **Metnin tamamını kopyala** düğmeleri vardır

Pencere varsayılan olarak karanlık temadadır; sol alttaki **Aydınlık tema** kutusuyla değiştirilir (seçim hatırlanır).

Her sayfanın başlığının altında kaç kelime okunduğu, okumanın ne kadar sürdüğü ve dakikada kaç kelime okunduğu yazar;
okuma bitince toplam sayfa, kelime ve süre görünür (toplu okumada aynı bilgiler ve ilerleme çubuğu terminale yazılır).
Kelime sayısına `[?]` işaretleri ve tek başına duran noktalama dahil değildir.

İlk okumada model belleğe yüklenir (bir-iki dakika sürebilir); sonra her sayfa birkaç dakika içinde okunur (dikkatli okumada daha uzun).
Programı kapatmak için pencereyi kapatın. Tarayıcıda açılan eski sürüm de duruyor: `.venv/bin/python uygulama.py`

## Çok sayıda dosyayı toplu okumak

```bash
cd ~/OCR && .venv/bin/python toplu.py /yol/taranmis_sayfalar/ --dil Kurmancî
```

Klasördeki her dosya için `ciktilar/` içine aynı adla `.txt` ve `.docx` oluşturulur.
`--dil` seçenekleri: `Otomatik`, `Kurmancî`, `Türkçe`, `Soranî`, `Farsça`, `Arapça`.

## Dikkatli okuma (şüpheli kelimeleri işaretleme)

Arayüzde **Dikkatli okuma** kutusu işaretliyse (varsayılan) her sayfa iki biçimde okunur:

1. Sayfa bütün olarak okunur.
2. Sayfa üst üste binen iki parçaya bölünür, parçalar büyütülerek ayrıca okunur.
3. İki okumanın uyuşmadığı yerler modele seçenek olarak gösterilir; model sayfaya tekrar bakıp karar verir.

İki okumada farklı çıkan kelimeler ekranda ve Word dosyasında **sarıyla** işaretlenir; kontrol edilmesi gereken yerler bunlardır.
Okuma yaklaşık 3-4 kat uzun sürer.

Sınırları:
- İki okumanın **aynı şekilde yanlış** okuduğu kelimeler işaretlenmez (örn. ikisi de "öğün" yerine "ögün" derse).
- Tamamen atlanan bir satır işaretlenemez; çok önemli belgelerde satır sayısını da kontrol edin.

Toplu okumada: `toplu.py ... --dikkatli`

## "Okuma yarıda kaldı" uyarısı

Model ara sıra aynı karakteri ya da parçayı durmadan yazmaya başlar (en çok Farsça sayfalarda, ör. `۰۰۰۰۰…`).
Program bunu fark edince okumayı durdurur, tekrarlanan kısmı atar ve o ana kadar okunan metnin sonuna kırmızıyla şunu yazar:

> ⚠ Okuma yarıda kaldı (model aynı şeyi durmadan tekrarlamaya başladı), kontrol gerekli.

Bu sayfa **eksik** olabilir: döngünün başladığı yerden sonrası okunmamıştır. Sayfayı kâğıtla karşılaştırın; gerekirse
o sayfayı tekrar (ör. dikkatli okumayla ya da başka bir model sürümüyle) okutun. Okuma bitince en üstte ve toplu okumada
terminalin sonunda, yarıda kalan sayfaların listesi ayrıca verilir.

Döngü sayılan: kısa bir parçanın (en fazla 50 karakter) art arda en az 6 kez ve toplam 40 karakterden uzun yazılması,
ya da daha uzun bir parçanın (ör. birkaç satırlık bir isim listesi, en fazla 500 karakter) art arda en az 3 kez yazılması.
Sınırı: yalnızca **tekrar döngüsünü** yakalar; modelin akıcı ama kâğıtta olmayan bir metin yazmasını yakalamaz.

## Model sürümleri (tam / 8-bit / 4-bit)

| Sürüm | Boyut | Gereken bellek | Motor |
|---|---|---|---|
| `tam` | ~55 GB | 64 GB+ (NVIDIA ekran kartı) | transformers |
| `8bit` (varsayılan) | ~29 GB | 48 GB+ | llama.cpp |
| `4bit` | ~17.6 GB | 32 GB+ | llama.cpp |
| `9b` / `9b-egitimli` | ~6.6 GB | 16 GB+ | llama.cpp |

Program ve `toplu.py` varsayılan olarak `8bit` sürümünü kullanır.
Başka sürüm seçmek için: `OCR_SURUM=tam ./baslat.sh` ya da `toplu.py ... --surum tam`.
8-bit ve 4-bit dosyaları `modeller/` klasöründedir; başka bir bilgisayarda (ör. Mac'te LM Studio/Ollama/llama.cpp ile) aynı dosyalar kullanılabilir.

Sürümleri kendi sayfalarınızla karşılaştırmak için sayfaları `test_sayfalari/` klasörüne koyun
(doğru metni biliyorsanız yanına `sayfaadi.dogru.txt`) ve çalıştırın:

```bash
cd ~/OCR && .venv/bin/python karsilastir.py test_sayfalari/ --dil Türkçe
```

Rapor `karsilastirma/rapor.html` dosyasına yazılır; daha önce okunan sayfalar tekrar okunmaz.

### Hızlı sürüm (9b) ve eğitilmiş ek ağırlık

`--surum 9b` (Qwen3.5-9B) 27B'den yaklaşık 4 kat hızlıdır: 13 fotoğraflık el yazısı setinde sayfa başına
9 sn, kelime doğruluğu %89 (27B 8-bit: 35 sn, %90). Sayfa yan ya da ters çekilmişse program önce yönünü bulup çevirir.

**9B eğitilmiş (`9b-egitimli`, 2026-12-21'den beri programda, kullanıcı kararı):** aynı 9B + 6. turda eğitilen
ek ağırlık `modeller/kucuk/qwen3.5-9b/lora-tur6-a220.gguf` (220. adım). Eğitimsiz 9B'ye göre: kullanıcının 14 sayfası
%66→%72, 574 satır %83→%89, MPHD Farsça (özgün) %30→%41, KHATT Arapça (özgün) %59→%62; TR-17 %88,7→%88,1.
Önceden konan kuralların ikisini geçmedi (TR-17, Farsçada 2 uydurma bölge); kullanıcı yine de iki modeli de
programa koymaya karar verdi. Ayrıntı: `egitim_verisi/tur6/sonuc.md`.

Pencerenin üst çubuğundaki **Model** listesinden sürüm seçilir (bu bilgisayarda kurulu olanlar görünür: 27B
sürümleri, "9B eğitimsiz", "9B eğitilmiş"); seçim hatırlanır, değiştirince yeni model bir sonraki okumada yüklenir.
Toplu okumada: `toplu.py ... --surum 9b-egitimli`. Kurulum paketleri (`paket/`) iki 9B'yi de taşır; varsayılan
eğitilmiş olandır (`paket_yapim/kaynak/program/calistir.py`). 2026-11-07 paketleri `paket_eski_2026-11-07/` içinde.

`OCR_LORA=<dosya.gguf>` verilirse model, seçilen sürümden bağımsız olarak o ek ağırlığı yükler. 4. turda eğitilen
`lora-tur4.gguf` ve 5. turdaki `lora-tur5.gguf` **kullanılmıyor** (kurallar sağlanmadı); ayrıntı `egitim_verisi/tur4/`,
`tur5/sonuc.md`.

Not (2026-12-21): okuma bittikten sonra yeni sayfa eklenince pencerenin çökmesi düzeltildi (`masaustu.py`, boş belge).

## İyi sonuç için

- Sayfayı düz, gölgesiz ve iyi ışıkta çekin; tarayıcı varsa 300 DPI yeterlidir
- Bir fotoğrafa bir sayfa koyun
- Okunamayan kelimeler `[?]` ile, emin olunmayan kelimeler `kelime[?]` biçiminde işaretlenir
- Önemli belgelerde sonucu mutlaka gözden geçirin: çok bozuk yazıda model bazen kelimeyi tahmin eder

## Dosyalar

| Dosya | Görevi |
|---|---|
| `baslat.sh` | Programı offline modda başlatır |
| `masaustu.py` | Program penceresi (Qt; Windows, Mac, Linux) |
| `uygulama.py` | Eski tarayıcı arayüzü |
| `toplu.py` | Komut satırından toplu okuma |
| `ocr_motor.py` | Okuma motoru (model, istem, txt/docx kaydı) |
| `dikkatli.py` | Dikkatli okuma ve şüpheli kelime işaretleme |
| `karsilastir.py` | Model sürümlerini karşılaştırma |
| `ciktilar/` | Okunan metinler |
| `dizustu_paketi/` | Başka bir Linux bilgisayar (MSI dizüstü) için internetsiz kurulum paketi; kendi `BENIOKU.md`'si vardır. Programda değişiklik yapılırsa `.py` dosyaları pakete yeniden kopyalanmalı |

Başka bir model denemek için: `OCR_MODEL=Qwen/Qwen3.5-9B ./baslat.sh` (model önceden indirilmiş olmalıdır).

## Lisans

Bu depodaki kod [GPL-3.0](LICENSE) ile lisanslıdır. Program başka projeleri kullanır; onların kendi lisansları geçerlidir
(ör. Qwen modelleri, llama.cpp, PySide6, PyMuPDF).
