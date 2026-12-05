from django.db import migrations
from django.db.models import Avg, Count


def forwards(apps, schema_editor):
    """La valoración del perfil pasa a salir SOLO de opiniones reales (antes había 5,0 por defecto)."""
    Profile = apps.get_model("core", "Profile")
    ProfileReview = apps.get_model("core", "ProfileReview")
    stats = {r["profile_user"]: r for r in ProfileReview.objects.values("profile_user").annotate(avg=Avg("rating"), n=Count("id"))}
    for p in Profile.objects.all():
        s = stats.get(p.user_id)
        p.rating = round(s["avg"], 2) if s else 0
        p.reviews_count = s["n"] if s else 0
        p.save(update_fields=["rating", "reviews_count"])


class Migration(migrations.Migration):
    dependencies = [("core", "0085_views_reviews_alerts")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
