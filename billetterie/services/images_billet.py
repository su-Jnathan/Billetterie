"""Billet au format de la maquette, dessiné avec Pillow et les polices du dossier static.

Deux usages, une seule boîte à outils de dessin (classe Toile) :
  * billet_png()      billet complet 1600 × 600 (8:3), QR code et nom compris : pièce jointe du mail
                      et page d'aperçu /billet/ ;
  * images du mail    morceaux du même billet à 700 px de large (≈ 2:1, pour loger un QR de 200 px) :
                      bande des filières, perforation, bord droit, textes manuscrits, sceau, équerres, icônes.
                      Le mail les assemble en tableau autour du QR code et des textes en Poppins (HTML).

Les messageries ne savent ni tourner du texte, ni découper des encoches, ni charger des polices de façon
fiable : tout ce qui est manuscrit, pivoté ou découpé est donc une image ; le reste est du texte.
Les encoches sont blanches, comme le fond autour du billet sur la maquette.
"""
import base64
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .billets import FOND_CREME, nombre_modules, qr_image

STATIQUE = Path(__file__).resolve().parent.parent / "static" / "billetterie"
POLICES = {
    "poppins": "poppins-400.woff2",
    "poppins-gras": "poppins-700.woff2",
    "poppins-extra": "poppins-800.woff2",
    "pinyon": "pinyon-script-400.woff2",
    "vibes": "great-vibes-400.woff2",
}

CREME = (245, 241, 234)  # #f5f1ea
BLANC = (255, 255, 255)
BORDEAUX = (110, 16, 32)  # #6e1020
ENCRE = (26, 26, 26)
GRIS = (122, 116, 110)  # nom et code, très discrets (4,4:1 sur la crème)
ROUGE_COEUR = (226, 35, 61)

TITRE_HAUT = "Département des sciences numériques et techniques"
TITRE = "Soirée de binômage de la nouvelle promo 2026"
CITATION = "<< …… C'est ainsi que nous, mortels, nous sommes immortels >> Albert Einstein (Comment je vois le monde)"
FILIERES = ("IGL Mines", "Pétrole Agro")
DATE = "18.12.2026"
ADRESSE = ("Haliat Parc Yamoussoukro", "Rue du Lycée scientifique")
HORAIRES = (("Binômage", "9H30"), ("Soirée", "18H30"))
CONSIGNE = ("Présenter le ticket", "muni du QR code à l'entrée de la salle")
TENUE = "Tenue élégante exigée"

# Billet complet (repères mesurés sur la maquette 1600 × 605)
BILLET_L, BILLET_H = 1600, 600
QR_MODULE_PX = 8  # 29 modules × 8 = 232 px dans le PNG


@lru_cache(maxsize=128)
def _police(nom, taille):
    return ImageFont.truetype(str(STATIQUE / "fonts" / POLICES[nom]), max(4, int(round(taille))))


@lru_cache(maxsize=1)
def _sceau():
    return Image.open(STATIQUE / "mail" / "sceau.png").convert("RGBA")


class Toile:
    """Image RGB crème ; toutes les coordonnées sont en pixels affichés, multipliées par `k` (densité)."""

    def __init__(self, largeur, hauteur, k=1, fond=CREME):
        self.k = k
        self.image = Image.new("RGB", (round(largeur * k), round(hauteur * k)), fond)
        self.d = ImageDraw.Draw(self.image)

    # --- polices et texte ---
    def police(self, nom, taille, texte=None, largeur_max=None):
        """Police à la taille demandée, réduite si besoin pour que `texte` tienne dans `largeur_max`."""
        while largeur_max and taille > 5 and self.d.textlength(texte, font=_police(nom, taille * self.k)) > largeur_max * self.k:
            taille -= 0.5
        return _police(nom, taille * self.k)

    def largeur(self, texte, police):
        return self.d.textlength(texte, font=police) / self.k

    def texte(self, x, y, texte, police, couleur=ENCRE, ancre="ms"):
        self.d.text((x * self.k, y * self.k), texte, font=police, fill=couleur, anchor=ancre)

    def ligne_composee(self, cx, y, morceaux):
        """Morceaux [(texte, police, couleur) ou ("coeur", taille)] centrés sur cx, même ligne de base y."""
        def l(m):
            return m[1] * 1.15 if m[0] == "coeur" else self.largeur(m[0], m[1])
        x = cx - sum(l(m) for m in morceaux) / 2
        for m in morceaux:
            if m[0] == "coeur":
                self.coeur(x + m[1] * 0.575, y - m[1] * 0.42, m[1])
            else:
                self.texte(x, y, m[0], m[1], m[2], ancre="ls")
            x += l(m)

    def vertical(self, texte, police, x_centre, y_haut=None, y_bas=None, couleur=ENCRE):
        """Texte pivoté de 90° (lu de haut en bas), comme la bande des filières de la maquette."""
        longueur = int(self.d.textlength(texte, font=police)) + 4
        hauteur = int(police.size * 1.5)
        bande = Image.new("RGBA", (longueur, hauteur), (0, 0, 0, 0))
        ImageDraw.Draw(bande).text((2, hauteur / 2), texte, font=police, fill=couleur, anchor="lm")
        bande = bande.rotate(-90, expand=True, resample=Image.BICUBIC)
        x = round(x_centre * self.k - bande.width / 2)
        y = round(y_haut * self.k) if y_haut is not None else round(y_bas * self.k) - bande.height
        self.image.paste(bande, (x, y), bande)

    # --- formes ---
    def rect(self, x0, y0, x1, y1, couleur):
        k = self.k
        self.d.rectangle((round(x0 * k), round(y0 * k), round(x1 * k) - 1, round(y1 * k) - 1), fill=couleur)

    def cercle(self, cx, cy, r, couleur=BLANC):
        k = self.k
        self.d.ellipse(((cx - r) * k, (cy - r) * k, (cx + r) * k, (cy + r) * k), fill=couleur)

    def tirets(self, x, y0, y1, epaisseur, plein, vide, couleur=ENCRE):
        y = y0
        while y < y1:
            self.rect(x - epaisseur / 2, y, x + epaisseur / 2, min(y + plein, y1), couleur)
            y += plein + vide

    def equerres(self, x0, y0, x1, y1, branche, epaisseur, couleur=BORDEAUX):
        """Quatre coins en équerre autour du rectangle (x0, y0)–(x1, y1)."""
        e, b = epaisseur, branche
        for (cx, sx) in ((x0, 1), (x1, -1)):
            for (cy, sy) in ((y0, 1), (y1, -1)):
                for (lx, ly) in ((b, e), (e, b)):  # branche horizontale, puis verticale
                    xa, xb = sorted((cx, cx + sx * lx))
                    ya, yb = sorted((cy, cy + sy * ly))
                    self.rect(xa, ya, xb, yb, couleur)

    def coeur(self, cx, cy, taille, couleur=ROUGE_COEUR):
        k, r = self.k, taille * 0.28
        self.d.ellipse(((cx - 2 * r) * k, (cy - r) * k, cx * k, (cy + r) * k), fill=couleur)
        self.d.ellipse((cx * k, (cy - r) * k, (cx + 2 * r) * k, (cy + r) * k), fill=couleur)
        self.d.polygon([((cx - 1.93 * r) * k, (cy + 0.35 * r) * k), ((cx + 1.93 * r) * k, (cy + 0.35 * r) * k),
                        (cx * k, (cy + 2.3 * r) * k)], fill=couleur)

    def coller(self, image, x, y, largeur):
        """Colle `image` (RGBA) en (x, y), redimensionnée à `largeur` px affichés."""
        l = round(largeur * self.k)
        image = image.resize((l, round(image.height * l / image.width)), Image.LANCZOS)
        self.image.paste(image, (round(x * self.k), round(y * self.k)), image)
        return image.height / self.k

    # --- icônes (grille de 24) ---
    def icone_date(self, x, y, taille, couleur=BORDEAUX):
        u, k = taille / 24, self.k
        def r(a, b, c, d):
            return ((x + a * u) * k, (y + b * u) * k, (x + c * u) * k, (y + d * u) * k)
        self.d.rounded_rectangle(r(2, 4, 22, 22), radius=2.5 * u * k, outline=couleur, width=max(1, round(1.8 * u * k)))
        self.d.rectangle(r(2, 4, 22, 9), fill=couleur)
        for a in (7, 17):
            self.d.rounded_rectangle(r(a - 1, 1.5, a + 1, 6.5), radius=u * k, fill=couleur)
        for ligne in range(3):
            for col in range(4):
                a, b = 5 + col * 4, 11.2 + ligne * 3.3
                self.d.rectangle(r(a, b, a + 2.2, b + 2), fill=couleur)

    def icone_lieu(self, x, y, taille, couleur=BORDEAUX, fond=CREME):
        u, k = taille / 24, self.k
        def p(a, b):
            return ((x + a * u) * k, (y + b * u) * k)
        def goutte(m, c):
            self.d.ellipse((*p(4 + m, 1.5 + m), *p(20 - m, 17.5 - m)), fill=c)
            self.d.polygon([p(5.2 + m, 12.5), p(18.8 - m, 12.5), p(12, 22.5 - 1.4 * m)], fill=c)
        goutte(0, couleur)
        goutte(1.8, fond)
        self.d.ellipse((*p(8.6, 6.1), *p(15.4, 12.9)), outline=couleur, width=max(1, round(1.8 * u * k)))

    def png(self):
        tampon = BytesIO()
        self.image.save(tampon, format="PNG", optimize=True)
        return tampon.getvalue()


# ======================================================================================
# Billet complet 1600 × 600 (pièce jointe et aperçu)
# ======================================================================================
def _y(y):
    """Ordonnée mesurée sur la maquette (605 px de haut) → billet de 600 px."""
    return y * BILLET_H / 605


PERFORATION_Y = (87, 134, 181, 228, 373, 420, 467, 514)  # petites encoches des bords gauche et droit


def _encoches(t, largeur, hauteur, echelle, x_haut_bas):
    """Coins arrondis, perforation des bords gauche et droit, demi-cercles en haut et en bas de la ligne pointillée."""
    for cx in (0, largeur):
        for cy in (0, hauteur):
            t.cercle(cx, cy, 62 * echelle)
        for y in PERFORATION_Y:
            t.cercle(cx, y * hauteur / 605, 15 * echelle)
        t.cercle(cx, 302 * hauteur / 605, 44 * echelle)
    for cy in (0, hauteur):
        t.cercle(x_haut_bas, cy, 38 * echelle)


TALON_CENTRE = 1344


def position_qr(code):
    """Coin haut gauche du QR code (zone de silence comprise) dans le billet PNG."""
    cote = qr_px_dans_billet(code)
    return round(TALON_CENTRE - cote / 2), round(_y(262) - cote / 2)


def billet_png(nom, code_affiche, code):
    """Billet complet, identique à la maquette, avec le QR code de `code` (≥ 200 px) et le nom du participant."""
    t = Toile(BILLET_L, BILLET_H)
    _encoches(t, BILLET_L, BILLET_H, 1, 1082)

    # Bande des filières et filet bordeaux
    gras = _police("poppins-gras", 28)
    t.vertical(FILIERES[0], gras, 38, y_haut=_y(104))
    t.vertical(FILIERES[1], gras, 38, y_bas=_y(535))
    t.rect(82, _y(66), 86, _y(540), BORDEAUX)

    # Corps
    cx = 583
    t.texte(cx, _y(64), TITRE_HAUT, t.police("vibes", 46, TITRE_HAUT, 690), BORDEAUX)
    t.coller(_sceau(), cx - 55, _y(80), 110)
    t.texte(cx, _y(224), TITRE, t.police("pinyon", 54, TITRE, 780))
    t.rect(cx - 164, _y(252), cx + 164, _y(252) + 3, BORDEAUX)
    t.ligne_composee(cx, _y(281), [("#Love ", _police("poppins-gras", 15), ENCRE), ("coeur", 15),
                                   (" Binômage", _police("poppins-gras", 15), ENCRE)])
    t.texte(cx, _y(334), CITATION, t.police("pinyon", 22, CITATION, 800), BORDEAUX)

    x0, x1 = cx - 276, cx + 276  # bloc Date / Lieu : 55 % du corps, centré
    grand = _police("poppins-gras", 40)
    t.icone_date(x0, _y(386), 32)
    t.texte(x0 + 36, _y(419), "Date", grand, ENCRE, "ls")
    date_police = _police("poppins-gras", 42)
    x_valeur = x1 - 12 - t.largeur(DATE, date_police)
    t.texte(x_valeur, _y(419), DATE, date_police, BORDEAUX, "ls")
    t.rect(x0, _y(425), x1, _y(425) + 4, BORDEAUX)
    t.icone_lieu(x0 + 1, _y(435), 30)
    t.texte(x0 + 36, _y(466), "Lieu", grand, ENCRE, "ls")
    adresse = _police("poppins", 19)
    t.texte(x_valeur, _y(448), ADRESSE[0], adresse, ENCRE, "ls")
    t.texte(x_valeur, _y(465), ADRESSE[1], adresse, ENCRE, "ls")

    t.ligne_composee(cx, _y(560), [("Code vestimentaire : ", _police("poppins", 25), BORDEAUX),
                                   (TENUE, _police("pinyon", 30), BORDEAUX)])

    # Perforation
    t.tirets(1081.5, _y(62), _y(556), 3, 10, 9)

    # Talon
    tx0, tx1, tc = 1185, 1503, TALON_CENTRE
    horaire = _police("poppins-gras", 21)
    (l1, h1), (l2, h2) = HORAIRES
    t.texte(tx0, _y(60), l1, horaire, ENCRE, "ls")
    t.texte(tx1, _y(60), h1, horaire, ENCRE, "rs")
    t.rect(tx0, _y(68), tx1, _y(68) + 5, BORDEAUX)
    t.texte(tx0, _y(100), l2, horaire, ENCRE, "ls")
    t.texte(tx1, _y(100), h2, horaire, ENCRE, "rs")

    qr = qr_image(code, QR_MODULE_PX, FOND_CREME)  # bordeaux sur crème, sans carré blanc
    qx, qy = position_qr(code)
    t.image.paste(qr, (qx, qy))
    t.equerres(qx - 9, qy - 9, qx + qr.width + 9, qy + qr.height + 9, 36, 5)

    consigne = _police("poppins", 14)
    y_consigne = qy + qr.height + 34
    t.texte(tc, y_consigne, CONSIGNE[0], consigne)
    t.texte(tc, y_consigne + 16, CONSIGNE[1], consigne)
    discret = f"{nom} · {code_affiche}"
    t.texte(tc, y_consigne + 38, discret, t.police("poppins", 12, discret, 440), GRIS)
    t.texte(tc, _y(505), TITRE_HAUT, t.police("vibes", 32, TITRE_HAUT, 470), BORDEAUX)
    return t.png()


# ======================================================================================
# Morceaux du billet pour le mail (700 px de large, 360 px de haut, images à 2×)
# ======================================================================================
K = 2
MAIL_H = 360
MAIL_COLONNES = {"bande": 44, "corps": 384, "perforation": 30, "talon": 212, "bord": 30}  # = 700 px
MAIL_ECHELLE = MAIL_H / 605  # rapport à la maquette, pour les encoches


def _encoches_bord(t, x_bord, largeur_colonne):
    e = MAIL_ECHELLE
    for cy in (0, MAIL_H):
        t.cercle(x_bord, cy, min(62 * e, largeur_colonne))
    for y in PERFORATION_Y:
        t.cercle(x_bord, y * e, 9)
    t.cercle(x_bord, 302 * e, 26)


@lru_cache(maxsize=1)
def mail_bande():
    l = MAIL_COLONNES["bande"]
    t = Toile(l, MAIL_H, K)
    _encoches_bord(t, 0, l - 14)
    gras = t.police("poppins-gras", 16)
    t.vertical(FILIERES[0], gras, 21, y_haut=66)
    t.vertical(FILIERES[1], gras, 21, y_bas=318)
    t.rect(l - 3, 39, l - 1, 322, BORDEAUX)
    return t.png()


@lru_cache(maxsize=1)
def mail_perforation():
    l = MAIL_COLONNES["perforation"]
    t = Toile(l, MAIL_H, K)
    for cy in (0, MAIL_H):
        t.cercle(l / 2, cy, 15)
    t.tirets(l / 2, 37, 324, 2, 6, 5)
    return t.png()


@lru_cache(maxsize=1)
def mail_bord():
    l = MAIL_COLONNES["bord"]
    t = Toile(l, MAIL_H, K)
    _encoches_bord(t, l, l)
    return t.png()


MAIL_ENTETE_H = 140


@lru_cache(maxsize=1)
def mail_entete():
    """Haut du corps : titre du département, sceau, titre de la soirée sur une ligne, filet."""
    l = MAIL_COLONNES["corps"]
    t = Toile(l, MAIL_ENTETE_H, K)
    cx = l / 2
    t.texte(cx, 24, TITRE_HAUT, t.police("vibes", 22, TITRE_HAUT, 350), BORDEAUX)
    t.coller(_sceau(), cx - 31, 31, 62)
    t.texte(cx, 118, TITRE, t.police("pinyon", 28, TITRE, 372))
    t.rect(cx - 80, 132, cx + 80, 134, BORDEAUX)
    return t.png()


@lru_cache(maxsize=1)
def mail_citation():
    l = MAIL_COLONNES["corps"]
    t = Toile(l, 22, K)
    t.texte(l / 2, 15, CITATION, t.police("pinyon", 13, CITATION, 376), BORDEAUX)
    return t.png()


MAIL_TENUE = (132, 22)


@lru_cache(maxsize=1)
def mail_tenue():
    t = Toile(*MAIL_TENUE, K)
    t.texte(2, 16, TENUE, t.police("pinyon", 17, TENUE, MAIL_TENUE[0] - 4), BORDEAUX, "ls")
    return t.png()


@lru_cache(maxsize=1)
def mail_signature():
    l = MAIL_COLONNES["talon"]
    t = Toile(l, 22, K)
    t.texte(l / 2, 16, TITRE_HAUT, t.police("vibes", 17, TITRE_HAUT, l - 8), BORDEAUX)
    return t.png()


# Équerres autour du QR code (200 px) : bandes du haut et du bas (212 × 9) et côtés (6 × 200)
EQUERRE_BRANCHE, EQUERRE_EPAISSEUR = 26, 3


def _equerres_bande(bas):
    l = MAIL_COLONNES["talon"]
    t = Toile(l, 9, K)
    y = 6 if bas else 0
    for x in (0, l - EQUERRE_BRANCHE):
        t.rect(x, y, x + EQUERRE_BRANCHE, y + EQUERRE_EPAISSEUR, BORDEAUX)
    for x in (0, l - EQUERRE_EPAISSEUR):
        t.rect(x, 0, x + EQUERRE_EPAISSEUR, 9, BORDEAUX)
    return t.png()


def _equerres_cote(droite):
    t = Toile(6, 200, K)
    x = 3 if droite else 0
    reste = EQUERRE_BRANCHE - 9
    t.rect(x, 0, x + EQUERRE_EPAISSEUR, reste, BORDEAUX)
    t.rect(x, 200 - reste, x + EQUERRE_EPAISSEUR, 200, BORDEAUX)
    return t.png()


@lru_cache(maxsize=1)
def mail_equerres_haut():
    return _equerres_bande(False)


@lru_cache(maxsize=1)
def mail_equerres_bas():
    return _equerres_bande(True)


@lru_cache(maxsize=1)
def mail_equerres_gauche():
    return _equerres_cote(False)


@lru_cache(maxsize=1)
def mail_equerres_droite():
    return _equerres_cote(True)


@lru_cache(maxsize=1)
def mail_icone_date():
    t = Toile(20, 20, K)
    t.icone_date(0, 0, 20)
    return t.png()


@lru_cache(maxsize=1)
def mail_icone_lieu():
    t = Toile(20, 20, K)
    t.icone_lieu(0, 0, 20)
    return t.png()


# Repère du gabarit → (Content-ID, fonction qui fournit le PNG)
IMAGES = {
    "img_bande": ("bande@billetterie", mail_bande),
    "img_perforation": ("perforation@billetterie", mail_perforation),
    "img_bord": ("bord@billetterie", mail_bord),
    "img_entete": ("entete@billetterie", mail_entete),
    "img_citation": ("citation@billetterie", mail_citation),
    "img_tenue": ("tenue@billetterie", mail_tenue),
    "img_signature": ("signature@billetterie", mail_signature),
    "img_eq_haut": ("equerres-haut@billetterie", mail_equerres_haut),
    "img_eq_bas": ("equerres-bas@billetterie", mail_equerres_bas),
    "img_eq_gauche": ("equerres-gauche@billetterie", mail_equerres_gauche),
    "img_eq_droite": ("equerres-droite@billetterie", mail_equerres_droite),
    "img_date": ("icone-date@billetterie", mail_icone_date),
    "img_lieu": ("icone-lieu@billetterie", mail_icone_lieu),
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


def qr_px_dans_billet(code):
    """Côté du QR code dans le billet PNG (pour les tests et la documentation)."""
    return nombre_modules(code) * QR_MODULE_PX
