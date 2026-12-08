"""F3 – Génération du QR code d'un billet.

Le QR code n'encode QUE le code du billet (aucune donnée personnelle).
Modules bordeaux foncé (charte UIYA) : contraste de 12:1 sur blanc et de 10:1 sur la crème du billet,
lu comme du noir par les lecteurs de QR code et par une imprimante noir et blanc.
Marge (zone de silence) de 4 modules, au moins 200 × 200 px.
"""
import base64
import math
from io import BytesIO

import qrcode
from qrcode.constants import ERROR_CORRECT_M

COULEUR_MODULES = "#6e1020"
FOND_CREME = "#f5f1ea"  # fond du billet : le QR y est posé sans carré blanc
TAILLE_MIN_PX = 200
TAILLE_CIBLE_PX = 300
MARGE_MODULES = 4  # zone de silence recommandée par la norme QR


def _qr(code, taille_module):
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, border=MARGE_MODULES, box_size=taille_module)
    qr.add_data(code)
    qr.make(fit=True)
    return qr


def nombre_modules(code):
    """Côté du QR code en modules, zone de silence comprise."""
    return _qr(code, 1).modules_count + 2 * MARGE_MODULES


def qr_image(code, taille_module, fond="white"):
    """Image Pillow (RGB) du QR code : côté = nombre_modules(code) × taille_module pixels."""
    image = _qr(code, taille_module).make_image(fill_color=COULEUR_MODULES, back_color=fond)
    return image.get_image().convert("RGB")


def generer_qr_png(code, fond="white"):
    """Renvoie l'image PNG (octets) du QR code encodant uniquement `code`."""
    image = qr_image(code, max(1, math.ceil(TAILLE_CIBLE_PX / nombre_modules(code))), fond)
    tampon = BytesIO()
    image.save(tampon, format="PNG")
    return tampon.getvalue()


def qr_data_uri(code, fond="white"):
    """QR code en data-URI, pour l'aperçu dans le navigateur."""
    return "data:image/png;base64," + base64.b64encode(generer_qr_png(code, fond)).decode("ascii")
