"""Dessine les photos de contacts des téléphones (PNG 150 x 150, nommés d'après le numéro).

    python photos/photos.py photos.tar [planche.png]

Sort une archive, car Windows refuse les noms comme « *884.png ». À lancer sous Windows :
les pictogrammes viennent de la police Segoe Fluent Icons. Installation : voir docs/telephonie.md.
"""
import io, sys, tarfile, time
from PIL import Image, ImageDraw, ImageFont

POLICES = "C:/Windows/Fonts/"
T, E = 150, 4                   # taille finale, suréchantillonnage

# Une couleur par situation
POSTE, MOBILE, GROUPE = (37, 99, 235), (8, 145, 178), (22, 150, 80)     # bleu, turquoise, vert
DEHORS, DISCORD, MESSAGES = (234, 88, 12), (88, 101, 242), (202, 138, 4)  # orange, indigo, jaune
MUSIQUE, SERVICE, ANNONCE = (219, 39, 119), (124, 58, 237), (210, 30, 40)  # rose, violet, rouge
NUIT, TECHNIQUE = (49, 46, 129), (71, 85, 105)                           # bleu nuit, gris

PHOTOS = [  # numéros, pictogramme, couleur
    (("13", "15", "16", "17"), 0xE717, POSTE),
    (("11",), 0xE7F4, POSTE),
    (("12",), 0xE8EA, MOBILE),
    (("14",), 0xE717, MOBILE),
    (("10",), 0xE80F, GROUPE),
    (("fxo1", "9", "externe"), 0xE717, DEHORS),
    (("anonymous",), 0xE77B, DEHORS),
    (("9999", "sipcord", "7"), 0xE8BD, DISCORD),
    (("19", "*97", "*98"), 0xE715, MESSAGES),
    (("*880", "*881", "*882", "*883"), 0xE93E, MUSIQUE),
    (("*884",), 0xE8D6, MUSIQUE),
    (("*60",), 0xE823, SERVICE),
    (("*702",), 0xE753, SERVICE),
    (("*885",), 0xE720, SERVICE),
    (("*701",), 0xE7E8, SERVICE),
    (("*102",), 0xE789, ANNONCE),
    (("*271",), 0xE708, NUIT),
    (("70", "71", "72"), 0xE804, TECHNIQUE),
    (("91", "92", "1000"), 0xE839, TECHNIQUE),
    (("93",), 0xE749, TECHNIQUE),
    (("20",), 0xE9CE, TECHNIQUE),
]


def dessiner(picto, couleur):
    """Le pictogramme tient dans le cercle inscrit : les Mitel découpent la photo en rond."""
    c = T * E
    img = Image.new("RGB", (c, c))
    d = ImageDraw.Draw(img)
    for y in range(c):          # dégradé : plus sombre en bas
        d.line((0, y, c, y), fill=tuple(int(v * (1 - 0.25 * y / c)) for v in couleur))
    d.text((c / 2, c / 2), chr(picto), font=ImageFont.truetype(POLICES + "SegoeIcons.ttf", 84 * E), fill="white", anchor="mm")
    return img.resize((T, T), Image.LANCZOS)


images = [(numeros, dessiner(*reste)) for numeros, *reste in PHOTOS]
with tarfile.open(sys.argv[1], "w") as tar:
    for numeros, img in images:
        f = io.BytesIO()
        img.save(f, "PNG", optimize=True)
        for n in numeros:
            info = tarfile.TarInfo(n + ".png")
            info.size, info.mode, info.mtime = len(f.getvalue()), 0o644, int(time.time())
            tar.addfile(info, io.BytesIO(f.getvalue()))
if len(sys.argv) > 2:
    planche = Image.new("RGB", (8 * 160, -(-len(images) // 8) * 160), "#ddd")
    for i, (_, img) in enumerate(images):
        planche.paste(img, (i % 8 * 160 + 5, i // 8 * 160 + 5))
    planche.save(sys.argv[2])
