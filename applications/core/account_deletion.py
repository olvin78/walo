"""Eliminar la cuenta de un usuario.

No se borra la fila del usuario: los pagos y movimientos de fichas cuelgan de ella y la ley obliga
a conservarlos, igual que las copias de mensajes para requerimientos judiciales (ver Política de privacidad).
Lo que se hace es borrar todo lo personal y dejar la cuenta anónima («Usuario eliminado») y sin acceso.
"""
from django.contrib.sessions.models import Session
from django.db import transaction
from django.utils import timezone


def _drop_file(field):
    try:
        if field:
            field.delete(save=False)
    except Exception:
        pass


def delete_account(user):
    from .models import (Listing, Notification, PriceWatch, ProfileReview, SavedSearch, SearchHistory, Story)

    now = timezone.now()
    with transaction.atomic():
        # Anuncios con sus fotos (los pagos que apuntan a un anuncio quedan, sin el anuncio)
        for listing in Listing.objects.filter(user=user).prefetch_related("images"):
            for img in listing.images.all():
                _drop_file(img.image)
            _drop_file(listing.image)
            listing.delete()

        # Actividad personal
        user.favorite_listings.clear()
        user.following.clear()
        SavedSearch.objects.filter(user=user).delete()
        PriceWatch.objects.filter(user=user).delete()
        Notification.objects.filter(user=user).delete()
        user.push_subscriptions.all().delete()
        SearchHistory.objects.filter(user=user).delete()
        for st in Story.objects.filter(user=user):
            for f in ("image", "video", "media"):
                _drop_file(getattr(st, f, None))
            st.delete()
        ProfileReview.objects.filter(profile_user=user).delete()  # opiniones sobre su perfil

        # Perfil
        profile = getattr(user, "profile", None)
        if profile:
            for f in ("avatar", "cover_image", "verification_photo"):
                _drop_file(getattr(profile, f, None))
                setattr(profile, f, None)
            profile.followers.clear()
            profile.phone = ""
            profile.bio = ""
            profile.location = ""
            profile.latitude = profile.longitude = None
            profile.expo_push_token = None
            profile.is_verified = False
            profile.deleted_at = now
            profile.save()

        # Inicio de sesión: redes sociales, correos y sesiones abiertas
        try:
            from allauth.account.models import EmailAddress
            from allauth.socialaccount.models import SocialAccount

            SocialAccount.objects.filter(user=user).delete()
            EmailAddress.objects.filter(user=user).delete()
        except Exception:
            pass
        for s in Session.objects.filter(expire_date__gt=now).iterator():
            try:
                if str(s.get_decoded().get("_auth_user_id")) == str(user.pk):
                    s.delete()
            except Exception:
                continue

        # Usuario anónimo y sin acceso (los tokens de la app dejan de valer porque is_active=False)
        user.username = f"eliminado_{user.pk}"
        user.email = ""
        user.first_name = ""
        user.last_name = ""
        user.is_active = False
        user.is_staff = False
        user.is_superuser = False
        user.set_unusable_password()
        user.save()
    return True
