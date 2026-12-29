"""El Yazısı Okuyucu'yu bu bilgisayara uygun ayarlarla başlatır (Windows, Mac, Linux).

    calistir.py                 program penceresi
    calistir.py toplu <klasör>  komut satırından toplu okuma (toplu.py'nin seçenekleri geçerlidir)

Model sunucusu seçimi: NVIDIA ekran kartı varsa CUDA, yoksa başka ekran kartı için Vulkan; bunlar açılamazsa
kendiliğinden yalnızca işlemci. Mac'te Apple ekran kartı (Metal). Ekran kartına sığmayan kısım ana bellekte kalır.
"""

import json
import os
import runpy
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

PROGRAM = Path(__file__).resolve().parent
KOK = PROGRAM.parent  # kurulum klasörü (kur.py oluşturur)
AYAR = json.loads((PROGRAM / "ayar.json").read_text(encoding="utf-8"))
# Kayıtların yazıldığı klasör. Mac uygulamasında program klasörüne (Uygulamalar) yazılamaz: ayar.json'daki
# "kayitlar" kullanıcının Library klasörünü gösterir.
YAZILABILIR = Path(os.path.expanduser(AYAR["kayitlar"])) if AYAR.get("kayitlar") else PROGRAM
KAYIT = YAZILABILIR / "program.log"
# Windows'ta nvidia-smi çalışırken siyah pencere açılmasın
SURECSIZ = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


def sunucu(klasor: str) -> str:
    ad = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    return str(KOK / klasor / ad)


def bellek_gb() -> float:
    import psutil

    return psutil.virtual_memory().total / 1024 ** 3


def model_sec(nvidia: bool) -> str:
    """Büyük model (27B, 5bit) yalnızca tamamen ekran kartında çalışabileceği yerde seçilir; yoksa küçük (9B).
    52 sayfada ikisi aynı doğrulukta; 27B ekran kartına sığmayınca işlemcide çalışır ve sayfa başına
    dakikalar yerine yarım saat sürer (6 GB ekran kartlı dizüstünde ölçüldü).
    Paketler 2026-11-07'den beri yalnızca 9B taşır; 27B, hazirla.sh ile eklenmişse seçilebilir.
    9B'nin eğitilmiş ek ağırlığı pakette varsa (2026-12-21'den beri) varsayılan odur ("9b-egitimli");
    pencerede "Model" listesinden eğitimsiz 9B'ye geçilebilir."""
    kucuk = "9b-egitimli" if (KOK / "modeller" / "kucuk/qwen3.5-9b/lora-tur6-a220.gguf").exists() else "9b"
    if not (KOK / "modeller" / "Qwen3.8-27B-UD-Q5_K_XL.gguf").exists():
        return kucuk
    if sys.platform == "darwin":  # ortak bellek; macOS ekran kartına belleğin ~%75'ini verir
        return "5bit" if bellek_gb() >= 36 else kucuk
    if nvidia:
        cikti = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                               capture_output=True, text=True, **SURECSIZ).stdout.split()
        if any(d.isdigit() and int(d) >= 22 * 1024 for d in cikti):  # 24 GB'lık kartlar
            return "5bit"
        if cikti and not any(d.isdigit() for d in cikti):  # ortak bellekli NVIDIA (ör. DGX Spark): "[N/A]"
            return "5bit" if bellek_gb() >= 64 else kucuk
    return kucuk


def ayarla():
    if not (KOK / "llama-cpu").exists() and not (KOK / "llama-mac").exists():
        raise SystemExit("Program eksik kurulmuş. Paketteki Kur dosyasına çift tıklayıp yeniden kurun.")
    nvidia = sys.platform != "darwin" and shutil.which("nvidia-smi") is not None
    # Seçim elle değiştirilebilir: OCR_SURUM ortam değişkeni ya da ayar.json'da "surum" (5bit / 9b).
    surum = os.environ.get("OCR_SURUM") or AYAR.get("surum") or model_sec(nvidia)
    print(f"Model: {surum} (bellek {bellek_gb():.0f} GB, NVIDIA: {'var' if nvidia else 'yok'})", flush=True)
    os.environ.update({
        "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
        "OCR_SURUM": surum,
        "OCR_MODELLER": str(KOK / "modeller"),
        "OCR_CIKTI": os.path.expanduser(AYAR.get("cikti") or KOK / "ciktilar"),  # kurulum Belgeler klasörünü yazar
        "OCR_KAYITLAR": str(YAZILABILIR),
        "OCR_SIMGE": str(KOK / "simge.png"),
        "OCR_NGL": os.environ.get("OCR_NGL", "auto"),  # ekran kartına sığdığı kadar
        "OCR_ISLEMCI": os.environ.get("OCR_ISLEMCI", "auto"),
    })
    if sys.platform == "darwin":
        os.environ["LLAMA_SUNUCU"] = sunucu("llama-mac")
        return
    sira = (["llama-cuda"] if nvidia else []) + ["llama-vulkan", "llama-cpu"]
    if os.environ.get("OCR_ISLEMCI_ILE"):  # sorun olursa yalnızca işlemciyle çalıştırmak için
        sira = ["llama-cpu"]
    os.environ["LLAMA_SUNUCU"] = sunucu(sira[0])
    os.environ["LLAMA_SUNUCU_YEDEK"] = os.pathsep.join(sunucu(k) for k in sira[1:])


def hata_goster(mesaj: str):
    """Pencere açılamadan çıkan hatayı, konsol olmasa da kullanıcıya gösterir."""
    baslik = "El Yazısı Okuyucu"
    try:
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, mesaj, baslik, 0x10)
        elif sys.platform == "darwin":
            subprocess.run(["osascript", "-e", f"display alert {json.dumps(baslik)} message {json.dumps(mesaj)}"])
        elif shutil.which("zenity"):
            subprocess.run(["zenity", "--error", "--title", baslik, "--text", mesaj])
    except Exception:  # noqa: BLE001 – gösterilemezse kayıtta kalır
        pass
    print(mesaj, file=sys.stderr)


def main():
    toplu = sys.argv[1:2] == ["toplu"]
    if sys.stdout is None or (not toplu and not sys.stdout.isatty()):
        # Konsolsuz açıldı (simge): çıktılar kayıt dosyasına
        YAZILABILIR.mkdir(parents=True, exist_ok=True)
        sys.stdout = sys.stderr = open(KAYIT, "w", encoding="utf-8", buffering=1)
    try:
        ayarla()
        sys.path.insert(0, str(PROGRAM))
        if toplu:
            sys.argv = [str(PROGRAM / "toplu.py"), *sys.argv[2:]]
            runpy.run_path(str(PROGRAM / "toplu.py"), run_name="__main__")
        else:
            runpy.run_path(str(PROGRAM / "masaustu.py"), run_name="__main__")
    except SystemExit as cikis:
        if isinstance(cikis.code, str):
            hata_goster(cikis.code)
        raise
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        hata_goster(f"Program açılamadı. Ayrıntı: {KAYIT}\n\n{traceback.format_exc(limit=3)}")
        sys.exit(1)


if __name__ == "__main__":
    main()
