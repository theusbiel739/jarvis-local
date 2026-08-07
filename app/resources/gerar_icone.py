"""Gera o ícone provisório do Jarvis.app (círculo azul com "J") em PNG e .icns.

Uso:
    python3 app/resources/gerar_icone.py

Regenere depois de trocar o placeholder. Requer Pillow (`pip install pillow`).
O `.icns` é o formato que o py2app usa. Alternativa nativa no macOS (sem Pillow):
converta um PNG 1024×1024 com `sips`/`iconutil` (veja core/README.md, seção 9.6)."""
import os

from PIL import Image, ImageDraw, ImageFont

_AQUI = os.path.dirname(os.path.abspath(__file__))
_PNG = os.path.join(_AQUI, "jarvis.png")
_ICNS = os.path.join(_AQUI, "jarvis.icns")

AZUL = (31, 111, 235, 255)      # #1f6feb
BRANCO = (255, 255, 255, 255)


def _fonte(tamanho: int):
    for nome in ("Helvetica.ttc", "Arial.ttf", "DejaVuSans-Bold.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(nome, tamanho)
        except OSError:
            continue
    return ImageFont.load_default()


def gerar(lado: int = 1024) -> Image.Image:
    img = Image.new("RGBA", (lado, lado), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, lado - 1, lado - 1), fill=AZUL)
    fonte = _fonte(int(lado * 0.62))
    d.text((lado / 2, lado / 2), "J", font=fonte, fill=BRANCO, anchor="mm")
    return img


def main() -> int:
    base = gerar(1024)
    base.save(_PNG)
    # .icns exige várias resoluções; o Pillow monta a partir da lista.
    tamanhos = [16, 32, 64, 128, 256, 512, 1024]
    base.save(_ICNS, format="ICNS",
              append_images=[base.resize((s, s)) for s in tamanhos])
    print(f"ok: {_PNG}\nok: {_ICNS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
