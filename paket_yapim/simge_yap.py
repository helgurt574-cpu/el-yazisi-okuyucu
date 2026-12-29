"""Program simgesini çizer: kaynak/simge.png, simge.ico (Windows), simge.icns (Mac). hazirla.sh çağırır."""

import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HEDEF = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "kaynak")
B = 1024  # büyük çizilip küçültülür

resim = Image.new("RGBA", (B, B), (0, 0, 0, 0))
c = ImageDraw.Draw(resim)
c.rounded_rectangle((40, 40, B - 40, B - 40), radius=200, fill="#2b2d30")
# kâğıt
c.rounded_rectangle((210, 150, B - 210, B - 150), radius=40, fill="#f4f1e8")
# okunan satırlar; biri sarıyla işaretli (programdaki "şüpheli kelime" işareti)
for i, y in enumerate(range(270, 760, 110)):
    sol, sag = 290, B - 290 - (120 if i % 2 else 0)
    if i == 2:
        c.rounded_rectangle((sol - 18, y - 34, sol + 300, y + 34), radius=14, fill="#ffe066")
    c.rounded_rectangle((sol, y - 14, sag, y + 14), radius=14, fill="#3a3d42")
# kalem
c.polygon([(700, 900), (900, 700), (960, 760), (760, 960)], fill="#e04040")
c.polygon([(700, 900), (760, 960), (660, 1000)], fill="#f4c27a")

HEDEF.mkdir(parents=True, exist_ok=True)
resim.resize((256, 256), Image.LANCZOS).save(HEDEF / "simge.png")
resim.save(HEDEF / "simge.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
resim.save(HEDEF / "simge.icns")
print("simge:", HEDEF)
