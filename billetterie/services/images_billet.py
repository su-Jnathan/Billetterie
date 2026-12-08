"""Images décoratives du billet, intégrées au mail comme le QR code (Content-ID).

Gmail et Outlook ne savent pas tourner du texte (pas de `transform` ni de `writing-mode` fiables) :
les filières écrites à la verticale sont donc une image, dessinée ici avec la police Poppins du site.
Les icônes « Date » et « Lieu » sont dessinées de la même façon ; le sceau est un fichier statique.
Images à 3× leur taille d'affichage pour rester nettes sur les écrans haute densité.
"""
import base64
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

STATIQUE = Path(__file__).resolve().parent.parent / "static" / "billetterie"
BORDEAUX = (110, 16, 32, 255)
ENCRE = (26, 26, 26, 255)
TRANSPARENT = (0, 0, 0, 0)
ECHELLE = 3

FILIERES = ("IGL Mines", "Pétrole Agro")
FILIERES_LARGEUR = 26    # px affichés
FILIERES_HAUTEUR = 300
ICONE_PX = 22
SCEAU_LARGEUR = 64       # le fichier fait 126 × 112 px


def _png(image):
    tampon = BytesIO()
    image.save(tampon, format="PNG", optimize=True)
    return tampon.getvalue()


@lru_cache(maxsize=1)
def filieres_png():
    """Bandeau latéral : « IGL Mines » en haut, « Pétrole Agro » en bas, lus de haut en bas."""
    police = ImageFont.truetype(str(STATIQUE / "fonts" / "poppins-700.woff2"), 17 * ECHELLE)
    largeur, hauteur = FILIERES_HAUTEUR * ECHELLE, FILIERES_LARGEUR * ECHELLE
    bande = Image.new("RGBA", (largeur, hauteur), TRANSPARENT)
    dessin = ImageDraw.Draw(bande)
    haut, bas = FILIERES
    dessin.text((6 * ECHELLE, hauteur // 2), haut, font=police, fill=ENCRE, anchor="lm")
    dessin.text((largeur - 6 * ECHELLE, hauteur // 2), bas, font=police, fill=ENCRE, anchor="rm")
    return _png(bande.rotate(-90, expand=True, resample=Image.BICUBIC))


def _lisse(dessiner, taille=ICONE_PX):
    """Dessine à 4× puis réduit : bords nets sans crénelage."""
    grand = taille * ECHELLE * 4
    image = Image.new("RGBA", (grand, grand), TRANSPARENT)
    dessiner(ImageDraw.Draw(image), grand)
    return _png(image.resize((taille * ECHELLE, taille * ECHELLE), Image.LANCZOS))


@lru_cache(maxsize=1)
def icone_date_png():
    def dessiner(d, n):
        u = n / 24  # unité : grille de 24
        d.rounded_rectangle((2 * u, 4 * u, 22 * u, 22 * u), radius=2.5 * u, outline=BORDEAUX, width=round(1.8 * u))
        d.rectangle((2 * u, 4 * u, 22 * u, 9 * u), fill=BORDEAUX)
        for x in (7, 17):
            d.rounded_rectangle(((x - 1) * u, 1.5 * u, (x + 1) * u, 6.5 * u), radius=u, fill=BORDEAUX)
        for ligne in range(3):
            for col in range(4):
                x, y = 5 * u + col * 4 * u, 11.2 * u + ligne * 3.3 * u
                d.rectangle((x, y, x + 2.2 * u, y + 2 * u), fill=BORDEAUX)

    return _lisse(dessiner)


@lru_cache(maxsize=1)
def icone_lieu_png():
    def dessiner(d, n):
        u = n / 24
        def goutte(marge, couleur):
            d.ellipse((4 * u + marge, 1.5 * u + marge, 20 * u - marge, 17.5 * u - marge), fill=couleur)
            d.polygon([(5.2 * u + marge, 12.5 * u), (18.8 * u - marge, 12.5 * u), (12 * u, 22.5 * u - 1.4 * marge)],
                      fill=couleur)
        goutte(0, BORDEAUX)
        goutte(1.8 * u, TRANSPARENT)  # contour : on évide l'intérieur
        d.ellipse((8.6 * u, 6.1 * u, 15.4 * u, 12.9 * u), outline=BORDEAUX, width=round(1.8 * u))

    return _lisse(dessiner)


@lru_cache(maxsize=1)
def sceau_png():
    return (STATIQUE / "mail" / "sceau.png").read_bytes()


# Repère du gabarit → (Content-ID, fonction qui fournit le PNG)
IMAGES = {
    "img_filieres": ("filieres@billetterie", filieres_png),
    "img_sceau": ("sceau@billetterie", sceau_png),
    "img_date": ("icone-date@billetterie", icone_date_png),
    "img_lieu": ("icone-lieu@billetterie", icone_lieu_png),
}


def sources_cid():
    return {repere: f"cid:{cid}" for repere, (cid, _) in IMAGES.items()}


def sources_data_uri():
    return {
        repere: "data:image/png;base64," + base64.b64encode(fournir()).decode("ascii")
        for repere, (_, fournir) in IMAGES.items()
    }


def pieces_jointes_inline():
    """(Content-ID, PNG, nom de fichier) de chaque image, pour la partie multipart/related du mail."""
    return [(cid, fournir(), cid.split("@")[0] + ".png") for cid, fournir in IMAGES.values()]
