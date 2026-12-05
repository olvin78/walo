"""Borra definitivamente los mensajes conservados cuyo plazo legal venció.

Programar una vez al día, por ejemplo con cron:
    0 4 * * * cd /app && python manage.py purge_retained_messages
"""
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand
from django.utils import timezone

from applications.core.models import RetainedMessage


class Command(BaseCommand):
    help = "Elimina los mensajes conservados (y sus archivos) cuyo plazo de conservación venció."

    def handle(self, *args, **options):
        expired = RetainedMessage.objects.filter(purge_after__lte=timezone.now())
        files = 0
        for r in expired.iterator():
            for name in filter(None, (r.files or "").splitlines()):
                try:
                    if default_storage.exists(name):
                        default_storage.delete(name)
                        files += 1
                except Exception:
                    pass
        n = expired.count()
        expired.delete()
        self.stdout.write(self.style.SUCCESS(f"Borrados {n} mensajes conservados y {files} archivos."))
