"""Tekerlekleri (wheel) bir site-packages klasörüne açar; hazirla.sh, kurulum pip gerektirmesin diye kullanır.
Wheel bir zip'tir: kökü olduğu gibi açılır, *.data/purelib ve platlib köke taşınır (betikler gerekmez).
Kullanım: python tekerlek_ac.py <hedef> <wheel>..."""

import shutil
import sys
import zipfile
from pathlib import Path

hedef = Path(sys.argv[1])
hedef.mkdir(parents=True, exist_ok=True)
for tekerlek in sys.argv[2:]:
    with zipfile.ZipFile(tekerlek) as z:
        z.extractall(hedef)
    for veri in hedef.glob("*.data"):
        for alt in ("purelib", "platlib"):
            if (veri / alt).is_dir():
                shutil.copytree(veri / alt, hedef, dirs_exist_ok=True)
        shutil.rmtree(veri)
# Hazır derlenmiş .pyc dosyaları atılır: Python bunları paketin içinde yeniden yazınca sha256 denetimi tutmuyordu.
for onbellek in list(hedef.rglob("__pycache__")):
    shutil.rmtree(onbellek)
print(f"{len(sys.argv) - 2} tekerlek açıldı: {hedef}")
