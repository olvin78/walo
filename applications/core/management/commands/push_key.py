from django.core.management.base import BaseCommand

from applications.core.push import new_private_key


class Command(BaseCommand):
    help = "Crea la clave de las notificaciones push (línea lista para el .env)."

    def handle(self, *args, **options):
        self.stdout.write(f"VAPID_PRIVATE_KEY={new_private_key()}")
