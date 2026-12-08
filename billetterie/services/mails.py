"""Construction du mail de billet à partir du modèle du designer.

Repères disponibles dans le modèle HTML (syntaxe des gabarits Django) :
    {{ billet }}     balise <img> complète du billet (PNG 1600 × 600 affiché sur 600 px au plus)
    {{ billet_src }} uniquement la source de l'image du billet (« cid:… »)
    {{ qr_code }}    balise <img> complète du QR code seul (240 × 240 px)
    {{ qr_code_src }} uniquement la source de l'image du QR code
    {{ code }}       code du billet en texte (groupé par 4 : ABCD-EFGH-…)
    {{ nom_evenement }}, {{ date_evenement }}, {{ lieu_evenement }}, {{ site_url }}
    {{ invitation_url }} URL absolue de la page « Votre invitation » du participant (/invitation/<code>/)
    {{ gif_url }}    URL absolue du GIF de l'invitation (servi en static)

Le modèle par défaut commence par le bloc « Invitation animée » (bloc_invitation_animee.html) :
GIF cliquable et bouton « Ouvrir mon invitation ». Le GIF est chargé depuis SITE_URL, pas joint au mail.

Mail volontairement sobre (délivrabilité) : un court texte, le billet, le QR code à 240 px.
Seules les images réellement utilisées par le modèle sont intégrées au mail ; aucune autre pièce jointe.

Structure MIME produite :
    multipart/related
      multipart/alternative (texte brut + HTML, avec le lien de l'invitation)
      image/png  billet complet (Content-ID, inline)
      image/png  QR code seul, bordeaux sur blanc (Content-ID, inline)
"""
import base64
from email.mime.image import MIMEImage
from email.utils import make_msgid
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.mail.message import SafeMIMEMultipart
from django.template import Context, Engine
from django.templatetags.static import static
from django.urls import reverse
from django.utils.html import format_html

from ..models import Participant, formater_code, generer_code
from .billets import generer_qr_png, qr_data_uri
from .images_billet import BILLET_H, BILLET_L, billet_png

DOSSIER_MAIL = Path(__file__).resolve().parent.parent / "templates" / "billetterie" / "mail"
TAILLE_MAX_HTML = 100 * 1024  # au-delà, Gmail coupe le mail (« Message tronqué »)
QR_AFFICHE_PX = 240  # cahier des charges : 200 au moins ; lisible même quand le billet est réduit (téléphone)
BILLET_AFFICHE_PX = 600  # largeur maximale du billet dans le mail

GIF_INVITATION = "invitations/reveal/img/invitation-parrainage.gif"

# Les {% include %} du modèle sont cherchés dans le dossier des modèles de mail.
_moteur = Engine(dirs=[str(DOSSIER_MAIL)], autoescape=True)


def url_absolue(chemin):
    """URL absolue à partir d'un chemin du site (/invitation/…, /static/…), préfixée par SITE_URL."""
    if chemin.startswith(("http://", "https://")):
        return chemin
    return settings.BILLETTERIE["SITE_URL"].rstrip("/") + "/" + chemin.lstrip("/")


def url_invitation(participant):
    return url_absolue(reverse("invitation", args=[participant.code]))


def chemin_modele_html():
    return Path(getattr(settings, "BILLETTERIE", {}).get("MODELE_MAIL_HTML") or DOSSIER_MAIL / "billet.html")


def chemin_modele_texte():
    return Path(getattr(settings, "BILLETTERIE", {}).get("MODELE_MAIL_TEXTE") or DOSSIER_MAIL / "billet.txt")


def _lire(chemin):
    return Path(chemin).read_text(encoding="utf-8")


def _contexte(participant, qr_src, billet_src):
    conf = settings.BILLETTERIE
    code = formater_code(participant.code)
    return {
        "nom": participant.nom,
        "code": code,
        "qr_code_src": qr_src,
        "qr_code": format_html(
            '<img src="{}" width="{}" height="{}" alt="QR code de votre billet : {}" '
            'style="display:block;width:{}px;height:{}px;border:0;margin:0 auto;">',
            qr_src, QR_AFFICHE_PX, QR_AFFICHE_PX, code, QR_AFFICHE_PX, QR_AFFICHE_PX,
        ),
        "billet_src": billet_src,
        "billet": format_html(
            '<img src="{}" width="{}" height="{}" alt="Votre billet pour {}, au nom de {} : code {}" '
            'style="display:block;width:100%;max-width:{}px;height:auto;border:0;margin:0 auto;">',
            billet_src, BILLET_AFFICHE_PX, BILLET_AFFICHE_PX * BILLET_H // BILLET_L, conf["NOM_EVENEMENT"], participant.nom, code, BILLET_AFFICHE_PX,
        ),
        "nom_evenement": conf["NOM_EVENEMENT"],
        "date_evenement": conf["DATE_EVENEMENT"],
        "lieu_evenement": conf["LIEU_EVENEMENT"],
        "site_url": conf["SITE_URL"],
        "invitation_url": url_invitation(participant),
        "gif_url": url_absolue(static(GIF_INVITATION)),
    }


def rendre_html(participant, qr_src, billet_src):
    contexte = Context(_contexte(participant, qr_src, billet_src))
    return _moteur.from_string(_lire(chemin_modele_html())).render(contexte)


def rendre_texte(participant):
    # Version texte : aucun échappement HTML (sinon « Léa <D> » deviendrait « Léa &lt;D&gt; »).
    contexte = Context(_contexte(participant, "", ""), autoescape=False)
    return _moteur.from_string(_lire(chemin_modele_texte())).render(contexte)


def apercu_html(participant=None):
    """HTML du mail avec les images en data-URI, pour l'afficher dans le navigateur."""
    participant = participant or participant_fictif()
    billet = "data:image/png;base64," + base64.b64encode(billet_png_participant(participant)).decode("ascii")
    return rendre_html(participant, qr_data_uri(participant.code), billet)


def billet_png_participant(participant):
    """Billet complet en PNG (pièce jointe du mail et page d'aperçu)."""
    return billet_png(participant.nom, formater_code(participant.code), participant.code)


def participant_fictif(nom="Camille Exemple"):
    """Participant non enregistré, pour l'aperçu et le mail de test (son code n'existe pas en base)."""
    return Participant(nom=nom, email="test@example.com", code=generer_code())


def verifier_modele():
    """Contrôles du modèle du designer. Renvoie une liste d'avertissements (vide si tout va bien)."""
    avertissements = []
    try:
        brut = _lire(chemin_modele_html())
    except OSError:
        return [f"Modèle HTML introuvable : {chemin_modele_html()}"]
    if not chemin_modele_texte().exists():
        avertissements.append("Version texte du mail introuvable (billet.txt).")
    for repere in ("nom", "code"):
        if "{{ " + repere + " }}" not in brut and "{{" + repere + "}}" not in brut:
            avertissements.append(f"Le repère {{{{ {repere} }}}} est absent du modèle HTML.")
    if "qr_code" not in brut and "billet" not in brut:
        avertissements.append(
            "Ni {{ billet }} ni {{ qr_code }} dans le modèle HTML : le QR code n'apparaîtra pas."
        )
    if "<script" in brut.lower():
        avertissements.append("Le modèle contient du JavaScript : il sera bloqué par les messageries.")
    taille = len(apercu_rendu_mail().encode("utf-8"))
    if taille >= TAILLE_MAX_HTML:
        avertissements.append(
            f"Le HTML du mail fait {taille // 1024} Ko : au-delà de 100 Ko, Gmail coupe le message."
        )
    return avertissements


def apercu_rendu_mail():
    p = participant_fictif()
    return rendre_html(p, "cid:qr-code@billetterie", "cid:billet@billetterie")


class MessageBillet(EmailMultiAlternatives):
    """Mail HTML + texte ; les images citées par le HTML sont intégrées (multipart/related, CID)."""

    def __init__(self, *args, images_inline=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.images_inline = list(images_inline)  # [(Content-ID, PNG, nom de fichier)]

    def _create_alternatives(self, msg):
        alternatives = super()._create_alternatives(msg)
        if not self.images_inline:
            return alternatives
        related = SafeMIMEMultipart(_subtype="related", encoding=self.encoding)
        related.attach(alternatives)
        for cid, png, nom_fichier in self.images_inline:
            image = MIMEImage(png, "png")
            image.add_header("Content-ID", f"<{cid}>")
            image.add_header("Content-Disposition", "inline", filename=nom_fichier)
            related.attach(image)
        return related


def construire_message(participant, destinataire=None, connexion=None, sujet_prefixe=""):
    """Construit le mail du billet de `participant` (envoyé à `destinataire` si fourni)."""
    conf = settings.BILLETTERIE
    expediteur = settings.DEFAULT_FROM_EMAIL
    domaine = expediteur.rsplit("@", 1)[-1].strip(">") or "billetterie.local"
    message_id = make_msgid(idstring="billet", domain=domaine)
    cid_billet = make_msgid(idstring="billet", domain=domaine)[1:-1]
    cid_qr = make_msgid(idstring="qr", domain=domaine)[1:-1]

    html = rendre_html(participant, f"cid:{cid_qr}", f"cid:{cid_billet}")
    nom_fichier = f"billet-{participant.code[:4]}.png"
    # Seules les images que le modèle affiche sont jointes : une image inutilisée apparaîtrait en pièce jointe.
    images = [
        (cid, fournir(), nom)
        for cid, fournir, nom in (
            (cid_billet, lambda: billet_png_participant(participant), nom_fichier),
            (cid_qr, lambda: generer_qr_png(participant.code), "qr-code.png"),
        )
        if f"cid:{cid}" in html
    ]
    msg = MessageBillet(
        subject=f"{sujet_prefixe}{conf['SUJET_MAIL']}",
        body=rendre_texte(participant),
        from_email=expediteur,
        to=[destinataire or participant.email],
        reply_to=[conf["REPLY_TO"]] if conf["REPLY_TO"] else None,
        headers={"Message-ID": message_id},
        connection=connexion,
        images_inline=images,
    )
    msg.attach_alternative(html, "text/html")
    return msg, message_id
