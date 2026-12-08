"""Réglages Django de la Billetterie QR.

Tous les secrets et réglages propres à un événement sont lus dans le fichier .env
(voir .env.example). Rien de sensible n'est écrit dans le code.
"""
import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

EN_TEST = len(sys.argv) > 1 and sys.argv[1] == "test"


def env(nom, defaut=None):
    return os.environ.get(nom, defaut)


def env_bool(nom, defaut=False):
    valeur = os.environ.get(nom)
    if valeur is None:
        return defaut
    return valeur.strip().lower() in {"1", "true", "vrai", "oui", "yes", "on"}


def env_int(nom, defaut):
    valeur = os.environ.get(nom)
    return int(valeur) if valeur not in (None, "") else defaut


def env_liste(nom, defaut=""):
    return [v.strip() for v in os.environ.get(nom, defaut).split(",") if v.strip()]


DEBUG = env_bool("DEBUG", False)

SECRET_KEY = env("SECRET_KEY")
if not SECRET_KEY or SECRET_KEY == "a-remplacer":
    if DEBUG or EN_TEST:
        SECRET_KEY = "cle-de-developpement-uniquement-ne-pas-utiliser-en-production"
    else:
        raise ImproperlyConfigured("SECRET_KEY manquante : renseignez-la dans le fichier .env.")

ALLOWED_HOSTS = env_liste("ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_liste("CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_q",
    "billetterie",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "billetterie.securite.PolitiqueContenuMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "billetterie.context_processors.roles",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# SQLite en mode WAL : lectures et écritures simultanées (scans + envois en tâche de fond).
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
        "OPTIONS": {
            "timeout": 20,
            "transaction_mode": "IMMEDIATE",
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
        },
    }
}
if EN_TEST:
    # Base de test sur fichier (et non en mémoire) : mêmes verrous qu'en production,
    # indispensable au test des scans simultanés depuis plusieurs téléphones.
    import tempfile

    DATABASES["default"]["TEST"] = {"NAME": str(Path(tempfile.gettempdir()) / "billetterie_test.sqlite3")}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fr-fr"
TIME_ZONE = "Europe/Paris"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "accueil"
LOGOUT_REDIRECT_URL = "login"

# --- Mail : Gmail en SMTP avec mot de passe d'application ---
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_HOST_USER = env("GMAIL_ADRESSE", "")
EMAIL_HOST_PASSWORD = env("GMAIL_MOT_DE_PASSE_APP", "")
EMAIL_TIMEOUT = 30
EXPEDITEUR_NOM = env("EXPEDITEUR_NOM", "Billetterie")
DEFAULT_FROM_EMAIL = f"{EXPEDITEUR_NOM} <{EMAIL_HOST_USER}>" if EMAIL_HOST_USER else "billetterie@localhost"

# --- Réglages propres à la billetterie (points ouverts du cahier des charges) ---
BILLETTERIE = {
    "SITE_URL": env("SITE_URL", "http://localhost:8000").rstrip("/"),
    "REPLY_TO": env("REPLY_TO", ""),
    "LIMITE_MAILS_JOUR": env_int("LIMITE_MAILS_JOUR", 500),
    "PAUSE_ENTRE_MAILS": float(env("PAUSE_ENTRE_MAILS", "5")),
    # Envoi des billets lancé tout seul après chaque import qui ajoute des participants
    "ENVOI_AUTO_APRES_IMPORT": env_bool("ENVOI_AUTO_APRES_IMPORT", True),
    "NOM_EVENEMENT": env("NOM_EVENEMENT", "Mon Événement"),
    "DATE_EVENEMENT": env("DATE_EVENEMENT", ""),
    "LIEU_EVENEMENT": env("LIEU_EVENEMENT", ""),
    "SUJET_MAIL": env("SUJET_MAIL", "Votre billet"),
    # Date machine (AAAA-MM-JJ) et horaires de l'événement, pour le tableau de bord
    "DATE_EVENEMENT_ISO": env("DATE_EVENEMENT_ISO", "2026-12-18"),
    "HORAIRES_EVENEMENT": env("HORAIRES_EVENEMENT", "Parrainage=9H30,Soirée=18H30"),
    "IMAP_HOTE": env("IMAP_HOTE", "imap.gmail.com"),
    "REBONDS_INTERVALLE_MINUTES": env_int("REBONDS_INTERVALLE_MINUTES", 15),
    "DELAI_RECU_HEURES": 24,
    # Chemins des fichiers du designer (vides = modèles fournis dans billetterie/templates/billetterie/mail/)
    "MODELE_MAIL_HTML": env("MODELE_MAIL_HTML", ""),
    "MODELE_MAIL_TEXTE": env("MODELE_MAIL_TEXTE", ""),
    "DOSSIER_SAUVEGARDES": BASE_DIR / "backups",
}

# --- Tâches en arrière-plan : django-q2 avec la base Django (pas de Redis) ---
Q_CLUSTER = {
    "name": "billetterie",
    "orm": "default",
    "workers": 2,
    # Un envoi en série peut durer plusieurs heures (500 mails × pause).
    "timeout": 6 * 3600,
    "retry": 6 * 3600 + 600,
    "max_attempts": 1,
    "catch_up": False,
    "label": "Tâches",
}
if EN_TEST:
    Q_CLUSTER["sync"] = True

# --- Sécurité en production (HTTPS obligatoire : la caméra du téléphone l'exige) ---
if not DEBUG and not EN_TEST:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = "same-origin"

# Pas de « HSTS preload » : inscription quasi irréversible du domaine, à décider en connaissance de cause.
SILENCED_SYSTEM_CHECKS = ["security.W021"]

SESSION_COOKIE_AGE = 14 * 24 * 3600  # le contrôleur reste connecté le jour J
CSRF_COOKIE_HTTPONLY = True  # le JavaScript lit le jeton dans la page, jamais dans le cookie
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "{asctime} {levelname} {name} : {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "loggers": {"billetterie": {"handlers": ["console"], "level": "INFO"}},
}
