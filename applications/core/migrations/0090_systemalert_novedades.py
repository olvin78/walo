from django.db import migrations


def create(apps, schema_editor):
    SystemAlert = apps.get_model("core", "SystemAlert")
    SystemAlert.objects.get_or_create(
        name="NovedadesIgualo",
        defaults={
            "active": False,
            "title": "IGUALO se renovó ✨",
            "message": "Preparamos mejoras para que compres y vendas más fácil y con más confianza. Mirá lo nuevo en 30 segundos.",
            "order": 5,
        },
    )


def remove(apps, schema_editor):
    apps.get_model("core", "SystemAlert").objects.filter(name="NovedadesIgualo").delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0089_price_watch")]
    operations = [migrations.RunPython(create, remove)]
