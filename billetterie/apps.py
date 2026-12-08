from django.apps import AppConfig


class BilletterieConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "billetterie"
    verbose_name = "Billetterie"

    def ready(self):
        from . import securite  # noqa: F401  (enregistre le signal des échecs de connexion)
