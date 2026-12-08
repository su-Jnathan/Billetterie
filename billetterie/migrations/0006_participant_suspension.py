from django.db import migrations

ANCIENNES_ACTIONS = {"suppression": "suspension", "scan_annule": "scan_suspendu"}


def renommer_actions(apps, schema_editor, sens=1):
    Journal = apps.get_model("billetterie", "Journal")
    for ancienne, nouvelle in ANCIENNES_ACTIONS.items():
        de, vers = (ancienne, nouvelle) if sens == 1 else (nouvelle, ancienne)
        Journal.objects.filter(action=de).update(action=vers)


def annuler(apps, schema_editor):
    renommer_actions(apps, schema_editor, sens=-1)


class Migration(migrations.Migration):
    """« Supprimer » devient « Suspendre » : l'accès se coupe et se redonne (même QR code)."""

    dependencies = [
        ("billetterie", "0005_participant_suppression"),
    ]

    operations = [
        migrations.RenameField("participant", "supprime_le", "suspendu_le"),
        migrations.RenameField("participant", "supprime_par", "suspendu_par"),
        migrations.RunPython(renommer_actions, annuler),
    ]
