"""Construction du mail de billet à partir du modèle du designer.

Repères disponibles dans le modèle HTML (syntaxe des gabarits Django) :
    {{ nom }}        nom du participant
    {{ qr_code }}    balise <img> complète du QR code (200 × 200 px)
    {{ qr_code_src }} uniquement la source de l'image (« cid:… »), si le designer
                     préfère écrire sa propre balise <img>
    {{ code }}       code du billet en texte (groupé par 4 : ABCD-EFGH-…)
    {{ nom_evenement }}, {{ date_evenement }}, {{ lieu_evenement }}, {{ site_url }}
    {{ img_bande }}, {{ img_entete }}, … sources des images du billet (voir services/images_billet.py)

Structure MIME produite :
    multipart/mixed
      multipart/related
        multipart/alternative (texte brut + HTML)
        image/png  QR code intégré (Content-ID, inline), bordeaux sur crème
        image/png  images du billet (bande, en-tête, encoches, équerres…), intégrées de la même façon
      image/png    billet complet joint (billet-XXXX.png, 1600 × 600, QR code compris)
"""
from email.mime.image import MIMEImage
from email.utils import make_msgid
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.mail.message import SafeMIMEMultipart
from django.template import Context, Engine
from django.utils.html import format_html

from ..models import Participant, formater_code, generer_code
from .billets import FOND_CREME, generer_qr_png, qr_data_uri
from .images_billet import billet_png, pieces_jointes_inline, sources_cid, sources_data_uri

DOSSIER_MAIL = Path(__file__).resolve().parent.parent / "templates" / "billetterie" / "mail"
TAILLE_MAX_HTML = 100 * 1024  # au-delà, Gmail coupe le mail (« Message tronqué »)
QR_AFFICHE_PX = 200  # minimum du cahier des charges ; tient dans le talon du billet du mail (700 px)

_moteur = Engine(autoescape=True)


def chemin_modele_html():
    return Path(getattr(settings, "BILLETTERIE", {}).get("MODELE_MAIL_HTML") or DOSSIER_MAIL / "billet.html")


def chemin_modele_texte():
    return Path(getattr(settings, "BILLETTERIE", {}).get("MODELE_MAIL_TEXTE") or DOSSIER_MAIL / "billet.txt")


def _lire(chemin):
    return Path(chemin).read_text(encoding="utf-8")


def _contexte(participant, qr_src, images=None):
    conf = settings.BILLETTERIE
    return {
        "nom": participant.nom,
        "code": formater_code(participant.code),
        "qr_code_src": qr_src,
        "qr_code": format_html(
            '<img src="{}" width="{}" height="{}" alt="QR code de votre billet : {}" '
            'style="display:block;width:{}px;height:{}px;border:0;margin:0 auto;background:#f5f1ea;">',
            qr_src, QR_AFFICHE_PX, QR_AFFICHE_PX, formater_code(participant.code), QR_AFFICHE_PX, QR_AFFICHE_PX,
        ),
        "nom_evenement": conf["NOM_EVENEMENT"],
        "date_evenement": conf["DATE_EVENEMENT"],
        "lieu_evenement": conf["LIEU_EVENEMENT"],
        "site_url": conf["SITE_URL"],
        **(images if images is not None else sources_cid()),
    }


def rendre_html(participant, qr_src, images=None):
    contexte = Context(_contexte(participant, qr_src, images))
    return _moteur.from_string(_lire(chemin_modele_html())).render(contexte)


def rendre_texte(participant):
    # Version texte : aucun échappement HTML (sinon « Léa <D> » deviendrait « Léa &lt;D&gt; »).
    contexte = Context(_contexte(participant, ""), autoescape=False)
    return _moteur.from_string(_lire(chemin_modele_texte())).render(contexte)


def apercu_html(participant=None):
    """HTML du mail avec le QR code en data-URI, pour l'afficher dans le navigateur."""
    participant = participant or participant_fictif()
    return rendre_html(participant, qr_data_uri(participant.code, FOND_CREME), sources_data_uri())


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
    if "qr_code" not in brut:
        avertissements.append("Le repère {{ qr_code }} est absent du modèle HTML : le QR code n'apparaîtra pas.")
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
    return rendre_html(p, "cid:qr-code@billetterie")


class MessageBillet(EmailMultiAlternatives):
    """Mail HTML + texte avec le QR code intégré (CID, multipart/related) et joint."""

    def __init__(self, *args, qr_png=b"", qr_cid="", images_inline=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.qr_png = qr_png
        self.qr_cid = qr_cid
        self.images_inline = list(images_inline)  # [(Content-ID, PNG, nom de fichier)]

    def _create_alternatives(self, msg):
        alternatives = super()._create_alternatives(msg)
        if not self.qr_png:
            return alternatives
        related = SafeMIMEMultipart(_subtype="related", encoding=self.encoding)
        related.attach(alternatives)
        for cid, png, nom_fichier in [(self.qr_cid, self.qr_png, "qr-code.png"), *self.images_inline]:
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
    cid = make_msgid(idstring="qr", domain=domaine)[1:-1]

    qr_png = generer_qr_png(participant.code, FOND_CREME)
    msg = MessageBillet(
        subject=f"{sujet_prefixe}{conf['SUJET_MAIL']}",
        body=rendre_texte(participant),
        from_email=expediteur,
        to=[destinataire or participant.email],
        reply_to=[conf["REPLY_TO"]] if conf["REPLY_TO"] else None,
        headers={"Message-ID": message_id},
        connection=connexion,
        qr_png=qr_png,
        qr_cid=cid,
        images_inline=pieces_jointes_inline(),
    )
    msg.attach_alternative(rendre_html(participant, f"cid:{cid}"), "text/html")
    msg.attach(f"billet-{participant.code[:4]}.png", billet_png_participant(participant), "image/png")
    return msg, message_id
