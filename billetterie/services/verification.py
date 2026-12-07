"""F2 – Vérification des adresses : format, puis domaine doté d'un serveur de messagerie (MX).

Si les serveurs DNS ne répondent pas (pas de connexion), on lève VerificationImpossible
pour que l'import s'arrête, au lieu de rejeter toutes les adresses.
"""
import dns.exception
import dns.resolver
from email_validator import EmailNotValidError, validate_email

# Domaines Apple acceptés d'office (cahier des charges F2).
DOMAINES_APPLE = {"icloud.com", "me.com", "mac.com", "privaterelay.appleid.com"}

# Domaine de référence pour tester la connexion avant un import.
DOMAINE_TEMOIN = "gmail.com"

DNS_DELAI_SECONDES = 5.0


class VerificationImpossible(Exception):
    """Les domaines ne peuvent pas être vérifiés (réseau ou DNS indisponible)."""


MESSAGE_HORS_LIGNE = (
    "Impossible de vérifier les domaines des adresses : le serveur n'arrive pas à joindre le DNS "
    "(connexion Internet absente ou coupée). Aucun participant n'a été importé. Réessayez dans un instant."
)


def resoudre_mx(domaine):
    """Renvoie 'ok', 'inexistant' ou 'sans_mx'. Lève VerificationImpossible si le DNS ne répond pas."""
    resolveur = dns.resolver.Resolver()
    resolveur.lifetime = DNS_DELAI_SECONDES
    try:
        reponse = resolveur.resolve(domaine, "MX")
    except dns.resolver.NXDOMAIN:
        return "inexistant"
    except dns.resolver.NoAnswer:
        return "sans_mx"
    except (dns.resolver.NoNameservers, dns.exception.Timeout, dns.resolver.LifetimeTimeout) as e:
        raise VerificationImpossible(MESSAGE_HORS_LIGNE) from e
    except dns.exception.DNSException as e:
        raise VerificationImpossible(MESSAGE_HORS_LIGNE) from e

    # « MX nul » (RFC 7505) : le domaine déclare explicitement ne recevoir aucun mail.
    serveurs = [str(r.exchange).rstrip(".") for r in reponse]
    if not serveurs or all(s == "" for s in serveurs):
        return "sans_mx"
    return "ok"


class VerificateurEmails:
    """Vérifie une série d'adresses avec un cache par domaine (un import = un vérificateur)."""

    def __init__(self):
        self._cache = {}

    def verifier_connexion(self):
        if resoudre_mx(DOMAINE_TEMOIN) != "ok":
            raise VerificationImpossible(MESSAGE_HORS_LIGNE)

    def verifier(self, brute):
        """Renvoie (email_normalise, None) si l'adresse est acceptée, sinon (None, raison)."""
        email = "".join((brute or "").split()).lower()  # espaces retirés partout, minuscules
        if not email:
            return None, "email manquant"
        if "@" not in email:
            return None, f"adresse mal formée (pas de @) : {email}"

        try:
            resultat = validate_email(email, check_deliverability=False, allow_smtputf8=False)
        except EmailNotValidError:
            return None, f"adresse mal formée : {email}"
        email = resultat.normalized.lower()
        domaine = resultat.ascii_domain.lower()

        if domaine in DOMAINES_APPLE:
            return email, None

        if domaine not in self._cache:
            self._cache[domaine] = resoudre_mx(domaine)
        etat = self._cache[domaine]
        if etat == "inexistant":
            return None, f"domaine inexistant ({domaine}) : {email}"
        if etat == "sans_mx":
            return None, f"le domaine {domaine} n'a pas de serveur de messagerie : {email}"
        return email, None
