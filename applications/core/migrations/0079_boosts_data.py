from django.db import migrations
from django.db.models import F


def forwards(apps, schema_editor):
    Listing = apps.get_model("core", "Listing")
    # «Recientes» se ordena por bumped_at: arranca igual a la fecha de publicación
    Listing.objects.filter(bumped_at__isnull=True).update(bumped_at=F("created_at"))
    # Los destacados ahora duran un tiempo (featured_until). Los que ya estaban destacados en producción
    # (pagados con el sistema anterior o puestos a mano) se respetan 30 días más en vez de quitarlos de golpe.
    from datetime import timedelta
    from django.utils import timezone
    Listing.objects.filter(is_featured_paid=True, featured_until__isnull=True).update(
        featured_until=timezone.now() + timedelta(days=30))


class Migration(migrations.Migration):
    dependencies = [("core", "0078_credits_and_boosts")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
