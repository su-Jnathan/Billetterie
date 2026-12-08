"""F3 – Génération du QR code d'un billet.

Le QR code n'encode QUE le code du billet (aucune donnée personnelle).
Modules bordeaux foncé (charte DSNT) sur fond blanc : contraste de 12:1, lu comme du noir par les
lecteurs de QR code et par une imprimante noir et blanc. Marge blanche de 4 modules, au moins 200 × 200 px.
"""
import base64
import math
from io import BytesIO

import qrcode
from qrcode.constants import ERROR_CORRECT_M

COULEUR_MODULES = "#6e1020"
TAILLE_MIN_PX = 200
TAILLE_CIBLE_PX = 300
MARGE_MODULES = 4  # zone de silence recommandée par la norme QR


def generer_qr_png(code):
    """Renvoie l'image PNG (octets) du QR code encodant uniquement `code`."""
    qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, border=MARGE_MODULES, box_size=1)
    qr.add_data(code)
    qr.make(fit=True)
    modules = qr.modules_count + 2 * MARGE_MODULES
    qr.box_size = max(1, math.ceil(TAILLE_CIBLE_PX / modules))
    image = qr.make_image(fill_color=COULEUR_MODULES, back_color="white")
    tampon = BytesIO()
    image.save(tampon, format="PNG")
    return tampon.getvalue()


def qr_data_uri(code):
    """QR code en data-URI, pour l'aperçu dans le navigateur."""
    return "data:image/png;base64," + base64.b64encode(generer_qr_png(code)).decode("ascii")
