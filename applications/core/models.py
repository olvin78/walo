from datetime import timedelta

from django.contrib.postgres.indexes import GinIndex
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.contrib.auth.models import User
from django.core.files.storage import default_storage
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

class Category(models.Model):
    name = models.CharField(max_length=100)
    icon = models.CharField(max_length=50, help_text="Emoji o clase de icono")
    description = models.TextField(blank=True, help_text="Descripción de la categoría")
    keywords = models.TextField(blank=True, help_text="Palabras clave para el buscador (ej: celular, movil, cable)")
    order = models.PositiveIntegerField(default=100, verbose_name="orden", help_text="Orden de visualización (menor número primero)")
    image = models.ImageField(upload_to='categories/', null=True, blank=True)
    slug = models.SlugField(unique=True)

    class Meta:
        verbose_name = "Categoría"
        verbose_name_plural = "Categorías"
        ordering = ['order', 'name']

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("category_detail", kwargs={"slug": self.slug})

    def save(self, *args, **kwargs):
        is_new_image = False
        if self.pk:
            old_obj = Category.objects.filter(pk=self.pk).first()
            if old_obj and old_obj.image != self.image:
                is_new_image = True
        else:
            if self.image:
                is_new_image = True

        super().save(*args, **kwargs)
        
        if is_new_image and self.image:
            from .utils import process_image
            process_image(self.image)

    @property
    def get_thumb(self):
        return self._get_size_url('thumb')

    def _get_size_url(self, suffix):
        if not self.image:
            return None
        from .utils import get_thumbnail_path
        import os
        from django.conf import settings
        
        thumb_relative_path = get_thumbnail_path(self.image.name, suffix)
        thumb_full_path = os.path.join(settings.MEDIA_ROOT, thumb_relative_path)
        
        if os.path.exists(thumb_full_path):
            return settings.MEDIA_URL + thumb_relative_path
        return self.image.url

class Subcategory(models.Model):
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="subcategories")
    name = models.CharField(max_length=100)
    icon = models.CharField(max_length=50, help_text="Emoji o clase de icono")
    description = models.TextField(blank=True, help_text="Descripción de la subcategoría")
    keywords = models.TextField(blank=True, help_text="Palabras clave para el buscador")
    order = models.PositiveIntegerField(default=100, verbose_name="orden", help_text="Orden de visualización")
    slug = models.SlugField(unique=True)

    class Meta:
        verbose_name = "Subcategoría"
        verbose_name_plural = "Subcategorías"
        ordering = ['order', 'name']

    def get_absolute_url(self):
        return reverse("subcategory_detail", kwargs={"slug": self.category.slug, "sub_slug": self.slug})

    def __str__(self):
        return f"{self.category.name} - {self.name}"

class Department(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="nombre")
    slug = models.SlugField(unique=True)
    order = models.PositiveIntegerField(default=100, verbose_name="orden")

    class Meta:
        verbose_name = "Departamento"
        verbose_name_plural = "Departamentos"
        ordering = ["order", "name"]

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("city_landing", kwargs={"city_slug": self.slug})


class City(models.Model):
    department = models.ForeignKey(Department, on_delete=models.CASCADE, related_name="cities", verbose_name="departamento")
    name = models.CharField(max_length=100, verbose_name="nombre")
    slug = models.SlugField(unique=True)
    is_active = models.BooleanField(default=True, verbose_name="activo")

    class Meta:
        verbose_name = "Municipio"
        verbose_name_plural = "Municipios"
        ordering = ["name"]
        unique_together = ("department", "name")

    def __str__(self):
        return f"{self.name}, {self.department.name}"


class Brand(models.Model):
    name = models.CharField(max_length=100, unique=True, verbose_name="nombre")
    slug = models.SlugField(unique=True)
    is_active = models.BooleanField(default=True, verbose_name="activo")
    order = models.PositiveIntegerField(default=100, verbose_name="orden")

    class Meta:
        verbose_name = "Marca"
        verbose_name_plural = "Marcas"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Model(models.Model):
    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="models", verbose_name="marca")
    name = models.CharField(max_length=120, verbose_name="nombre")
    slug = models.SlugField()
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name="models", verbose_name="categoría")
    is_active = models.BooleanField(default=True, verbose_name="activo")

    class Meta:
        verbose_name = "Modelo"
        verbose_name_plural = "Modelos"
        ordering = ["brand__name", "name"]
        unique_together = (("brand", "name"), ("brand", "slug"))

    def __str__(self):
        return f"{self.brand.name} {self.name}"


def department_listings_q(department):
    """
    QuerySet Q para anuncios de un departamento. Fase transitoria: incluye los
    anuncios aún no geocodificados cuyo texto de dirección contiene el nombre.
    """
    from django.db.models import Q
    return Q(department=department) | Q(department__isnull=True, address_text__icontains=department.name)

class Listing(models.Model):
    STATUS_ACTIVE = "active"
    STATUS_PAUSED = "paused"
    STATUS_SOLD = "sold"
    STATUS_EXPIRED = "expired"
    STATUS_CHOICES = [
        (STATUS_ACTIVE, "Activo"),
        (STATUS_PAUSED, "Pausado"),
        (STATUS_SOLD, "Vendido"),
        (STATUS_EXPIRED, "Expirado"),
    ]

    CONDITION_NEW = "new"
    CONDITION_USED = "used"
    CONDITION_CHOICES = [
        (CONDITION_NEW, "Nuevo"),
        (CONDITION_USED, "Usado"),
    ]

    title = models.CharField(max_length=200)
    description = models.TextField()
    price = models.DecimalField(max_digits=10, decimal_places=2)
    is_negotiable = models.BooleanField(default=False, verbose_name="precio negociable", help_text="Si está marcado, se muestra 'Negociable' en vez de un precio fijo.")
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='listings')
    subcategory = models.ForeignKey(Subcategory, on_delete=models.SET_NULL, null=True, blank=True, related_name='listings')
    slug = models.SlugField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_ACTIVE, verbose_name="estado")
    condition = models.CharField(max_length=12, choices=CONDITION_CHOICES, blank=True, null=True, verbose_name="condición")
    brand = models.ForeignKey(Brand, on_delete=models.SET_NULL, null=True, blank=True, related_name="listings", verbose_name="marca")
    model = models.ForeignKey(Model, on_delete=models.SET_NULL, null=True, blank=True, related_name="listings", verbose_name="modelo")
    year = models.PositiveSmallIntegerField(blank=True, null=True, validators=[MinValueValidator(1950)], verbose_name="año")
    department = models.ForeignKey(Department, on_delete=models.SET_NULL, null=True, blank=True, related_name="listings", verbose_name="departamento")
    city = models.ForeignKey(City, on_delete=models.SET_NULL, null=True, blank=True, related_name="listings", verbose_name="municipio")
    address_text = models.CharField(max_length=100, blank=True, default="", verbose_name="dirección")
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    image = models.ImageField(upload_to='listings/', null=True, blank=True)
    payment_methods = models.CharField(max_length=200, default='Efectivo')
    is_active = models.BooleanField(default=True, verbose_name="activo", help_text="¿Está el anuncio visible al público? (sincronizado desde status)")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="creado el")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="actualizado el")
    user = models.ForeignKey(User, on_delete=models.CASCADE, verbose_name="creador")
    favorites = models.ManyToManyField(User, related_name='favorite_listings', blank=True)
    is_featured_paid = models.BooleanField(default=False, verbose_name="destacado", help_text="Se activa al usar fichas (impulso Destacado) y se apaga solo al vencer.")
    # Impulsos comprados con fichas (ver applications/core/credits.py)
    featured_until = models.DateTimeField(null=True, blank=True, verbose_name="destacado hasta")
    home_until = models.DateTimeField(null=True, blank=True, verbose_name="en portada hasta")
    urgent_until = models.DateTimeField(null=True, blank=True, verbose_name="etiqueta «Urge» hasta")
    is_reserved = models.BooleanField(default=False, verbose_name="reservado",
                                      help_text="Sigue visible para todos, con la etiqueta «Reservado».")
    reserved_at = models.DateTimeField(null=True, blank=True, verbose_name="reservado el")
    views_count = models.PositiveIntegerField(default=0, verbose_name="vistas", help_text="Personas distintas por día que vieron el anuncio.")
    bumped_at = models.DateTimeField(null=True, blank=True, db_index=True, verbose_name="subido el",
                                     help_text="Orden de «Recientes»: fecha de publicación o del último «Subir».")

    @property
    def location(self):
        return self.address_text or "Nicaragua"

    @location.setter
    def location(self, value):
        self.address_text = value or ""

    def get_absolute_url(self):
        return reverse('listing_detail', kwargs={'listing_id': self.pk, 'slug': self.slug})

    def clean(self):
        if self.model_id and self.brand_id and self.model.brand_id != self.brand_id:
            raise ValidationError({"model": "El modelo seleccionado no pertenece a la marca."})
        if self.city_id and self.department_id and self.city.department_id != self.department_id:
            raise ValidationError({"city": "El municipio seleccionado no pertenece al departamento."})
        if self.year:
            current_year = timezone.now().year
            if self.year < 1950 or self.year > current_year + 1:
                raise ValidationError({"year": f"El año debe estar entre 1950 y {current_year + 1}."})

    def save(self, *args, **kwargs):
        # Coherencia estructural: derivar brand/category/department desde model/city
        if self.model_id and self.model and self.model.brand_id and self.brand_id != self.model.brand_id:
            self.brand = self.model.brand
        if self.model_id and self.model and self.model.category_id and self.category_id != self.model.category_id:
            self.category = self.model.category
        if self.city_id and self.city and self.department_id != self.city.department_id:
            self.department = self.city.department

        # is_active queda derivado/sincronizado desde status (compatibilidad)
        self.is_active = self.status == self.STATUS_ACTIVE
        # Solo un anuncio activo puede estar reservado (vendido/pausado quita la reserva)
        if not self.is_active and self.is_reserved:
            self.is_reserved = False
            self.reserved_at = None
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = list(set(kwargs["update_fields"]) | {"is_reserved", "reserved_at"})

        is_new_image = False
        if self.pk:
            old_listing = Listing.objects.filter(pk=self.pk).first()
            if old_listing and old_listing.image != self.image:
                is_new_image = True
        else:
            if self.image:
                is_new_image = True

        if not self.bumped_at:
            self.bumped_at = self.created_at or timezone.now()

        if not self.slug:
            base = slugify(self.title or "anuncio")
            self.slug = base or "anuncio"

        super().save(*args, **kwargs)

        # Procesar imágenes después de guardar para tener la ruta física
        if is_new_image and self.image:
            from .utils import process_image
            process_image(self.image)

    @property
    def display_price(self):
        from django.utils.safestring import mark_safe
        if self.is_negotiable or (self.price is not None and self.price == 0):
            return mark_safe('<span class="walo-badge-negotiable">🤝 Negociable</span>')
        return f"C$ {self.price:,.2f}"

    @property
    def get_thumb(self):
        return self._get_size_url('thumb')

    @property
    def get_medium(self):
        return self._get_size_url('medium')

    @property
    def get_large(self):
        return self._get_size_url('large')

    def _get_size_url(self, suffix):
        if not self.image:
            return None
        from .utils import get_thumbnail_path
        import os
        from django.conf import settings
        
        thumb_relative_path = get_thumbnail_path(self.image.name, suffix)
        thumb_full_path = os.path.join(settings.MEDIA_ROOT, thumb_relative_path)
        
        if os.path.exists(thumb_full_path):
            return settings.MEDIA_URL + thumb_relative_path
        return self.image.url

    def __str__(self):
        return self.title

    class Meta:
        verbose_name = "Anuncio"
        verbose_name_plural = "Anuncios"
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=["active", "paused", "sold", "expired"]),
                name="listing_status_valid",
            ),
            models.CheckConstraint(
                condition=Q(condition__isnull=True) | Q(condition__in=["new", "used"]),
                name="listing_condition_valid",
            ),
            models.CheckConstraint(
                condition=Q(year__isnull=True) | Q(year__gte=1950, year__lte=2100),
                name="listing_year_range",
            ),
        ]
        indexes = [
            GinIndex(fields=["title"], name="listing_title_trgm_idx", opclasses=["gin_trgm_ops"]),
            models.Index(fields=["created_at"], name="listing_active_created_idx", condition=Q(status="active")),
            models.Index(fields=["status", "category", "created_at"], name="listing_status_cat_created_idx"),
            models.Index(fields=["status", "city", "category", "created_at"], name="listing_status_city_cat_idx"),
            models.Index(fields=["status", "brand", "created_at"], name="listing_status_brand_idx"),
            models.Index(fields=["status", "model", "created_at"], name="listing_status_model_idx"),
            models.Index(fields=["status", "city", "model", "created_at"], name="listing_status_city_model_idx"),
            models.Index(fields=["status", "department", "created_at"], name="listing_status_dept_idx"),
        ]

    @property
    def is_promoted(self):
        if not SystemPaymentSetting.get_solo().enabled:
            return False
        if self.is_featured_paid:
            return True
        profile = getattr(self.user, "profile", None)
        return bool(profile and profile.is_pro)

class ListingImage(models.Model):
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name='images')
    image = models.ImageField(upload_to='listings/extra/')
    created_at = models.DateTimeField(auto_now_add=True)
    position = models.PositiveIntegerField(default=0, verbose_name="posición", help_text="Orden en la galería (la portada es la imagen principal del anuncio).")

    def save(self, *args, **kwargs):
        is_new_image = False
        if self.pk:
            old_img = ListingImage.objects.filter(pk=self.pk).first()
            if old_img and old_img.image != self.image:
                is_new_image = True
        else:
            if self.image:
                is_new_image = True

        super().save(*args, **kwargs)
        
        if is_new_image and self.image:
            from .utils import process_image
            process_image(self.image)

    @property
    def get_thumb(self):
        return self._get_size_url('thumb')

    @property
    def get_medium(self):
        return self._get_size_url('medium')

    def _get_size_url(self, suffix):
        if not self.image:
            return None
        from .utils import get_thumbnail_path
        import os
        from django.conf import settings
        
        thumb_relative_path = get_thumbnail_path(self.image.name, suffix)
        thumb_full_path = os.path.join(settings.MEDIA_ROOT, thumb_relative_path)
        
        if os.path.exists(thumb_full_path):
            return settings.MEDIA_URL + thumb_relative_path
        return self.image.url

    def __str__(self):
        return f"Imagen de {self.listing.title}"

    class Meta:
        verbose_name = "Imagen de anuncio"
        verbose_name_plural = "Imágenes de anuncio"
        ordering = ["position", "id"]

class Conversation(models.Model):
    participants = models.ManyToManyField(User, related_name='conversations')
    listing = models.ForeignKey(Listing, on_delete=models.SET_NULL, null=True, related_name='conversations')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def get_other_user(self, user):
        return self.participants.exclude(id=user.id).first()

    def __str__(self):
        return f"Chat sobre {self.listing.title if self.listing else 'Consulta'}"

class Message(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='messages_sent')
    text = models.TextField(blank=True, null=True)
    image = models.ImageField(upload_to='chat_images/', null=True, blank=True)
    audio = models.FileField(upload_to='chat_audio/', null=True, blank=True)
    file = models.FileField(upload_to='chat_files/', null=True, blank=True)
    is_read = models.BooleanField(default=False)
    is_view_once = models.BooleanField(default=False)
    viewed_by_sender = models.BooleanField(default=False)
    viewed_by_receiver = models.BooleanField(default=False)
    is_deleted = models.BooleanField(default=False)
    deleted_for = models.ManyToManyField(User, blank=True, related_name='messages_deleted_for_me')
    created_at = models.DateTimeField(auto_now_add=True)
    edited_at = models.DateTimeField(null=True, blank=True, verbose_name="editado el")
    reply_to = models.ForeignKey('self', null=True, blank=True, on_delete=models.SET_NULL, related_name='replies', verbose_name="en respuesta a")

    # Ventanas de tiempo estilo WhatsApp
    EDIT_WINDOW_MINUTES = 15
    DELETE_FOR_ALL_HOURS = 48

    class Meta:
        ordering = ['created_at']

    def __str__(self):
        return f"Mensaje de {self.sender.username}"

    @property
    def is_offer(self):
        return bool(self.text and "HE HECHO UNA OFERTA" in self.text)

    def can_edit(self, user):
        from django.utils import timezone
        import datetime
        return (
            self.sender_id == user.id and not self.is_deleted and bool(self.text) and not self.is_offer
            and not self.image and not self.audio
            and timezone.now() - self.created_at <= datetime.timedelta(minutes=self.EDIT_WINDOW_MINUTES)
        )

    def can_delete_for_all(self, user):
        from django.utils import timezone
        import datetime
        return (
            self.sender_id == user.id and not self.is_deleted
            and timezone.now() - self.created_at <= datetime.timedelta(hours=self.DELETE_FOR_ALL_HOURS)
        )


class MessageReaction(models.Model):
    """Reacción con emoji a un mensaje (una por usuario y mensaje)."""
    message = models.ForeignKey(Message, on_delete=models.CASCADE, related_name='reactions')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='message_reactions')
    emoji = models.CharField(max_length=16)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Reacción"
        verbose_name_plural = "Reacciones"
        constraints = [models.UniqueConstraint(fields=["message", "user"], name="one_reaction_per_user")]

    def __str__(self):
        return f"{self.emoji} de {self.user.username}"
class Profile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    avatar = models.ImageField(upload_to='avatars/', null=True, blank=True)
    cover_image = models.ImageField(upload_to='covers/', null=True, blank=True)
    followers = models.ManyToManyField(User, related_name='following', blank=True)
    location = models.CharField(max_length=100, default='Nicaragua', blank=True)
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    bio = models.TextField(max_length=500, blank=True)
    # Se recalculan solos a partir de las opiniones reales (ver _sync_profile_rating)
    rating = models.DecimalField(max_digits=3, decimal_places=2, default=0)
    reviews_count = models.PositiveIntegerField(default=0)
    is_pro = models.BooleanField(default=False, verbose_name="pro", help_text="¿Es usuario Pro?")
    expo_push_token = models.CharField(max_length=255, blank=True, null=True, verbose_name="Expo Push Token")

    # Suscripción PRO recurrente (Stripe y/o PayPal)
    stripe_customer_id = models.CharField(max_length=255, blank=True, null=True)
    stripe_subscription_id = models.CharField(max_length=255, blank=True, null=True)
    paypal_subscription_id = models.CharField(max_length=255, blank=True, null=True)
    pro_activated_at = models.DateTimeField(blank=True, null=True)
    pro_current_period_end = models.DateTimeField(blank=True, null=True)
    pro_cancel_at_period_end = models.BooleanField(default=False)

    def refund_eligible(self) -> bool:
        """Política de Cancelación: reembolso del cargo actual solo si se cancela
        dentro de las primeras 12 horas desde la activación. Cada usuario se renueva
        un mes después de su propia fecha de activación (estilo Amazon Prime)."""
        if not self.pro_activated_at:
            return False
        return timezone.now() - self.pro_activated_at <= timedelta(hours=12)

    def maybe_expire_pro(self):
        """Si el usuario canceló la renovación y ya pasó su fecha de fin de período
        pagado, le quita el PRO. Se llama de forma perezosa cada vez que se lee el
        perfil (no depende de un webhook ni de una tarea programada)."""
        if (
            self.is_pro
            and self.pro_cancel_at_period_end
            and self.pro_current_period_end
            and timezone.now() >= self.pro_current_period_end
        ):
            self.is_pro = False
            self.pro_cancel_at_period_end = False
            self.stripe_subscription_id = None
            self.paypal_subscription_id = None
            self.save(update_fields=[
                "is_pro", "pro_cancel_at_period_end", "stripe_subscription_id", "paypal_subscription_id",
            ])

    def save(self, *args, **kwargs):
        is_new_avatar = False
        is_new_cover = False
        
        if self.pk:
            old = Profile.objects.filter(pk=self.pk).first()
            if old:
                if old.avatar != self.avatar:
                    is_new_avatar = True
                if old.cover_image != self.cover_image:
                    is_new_cover = True
        else:
            if self.avatar: is_new_avatar = True
            if self.cover_image: is_new_cover = True

        super().save(*args, **kwargs)

        from .utils import process_image
        if is_new_avatar and self.avatar:
            process_image(self.avatar)
        if is_new_cover and self.cover_image:
            process_image(self.cover_image)
    
    # Sistema de Verificación Biométrico
    verification_photo = models.ImageField(upload_to='verification_docs/', blank=True, null=True)
    is_verified = models.BooleanField(default=False, verbose_name="verificado")
    push_news = models.BooleanField(default=True, verbose_name="avisos de publicaciones nuevas")
    push_news_at = models.DateTimeField(null=True, blank=True, editable=False, verbose_name="último aviso de publicaciones nuevas")
    news_seen = models.CharField(max_length=40, blank=True, default="", verbose_name="novedades vistas",
                                 help_text="Qué aviso de «Novedades de IGUALO» ya vio (se muestra una sola vez por persona).")
    deleted_at = models.DateTimeField(null=True, blank=True, verbose_name="cuenta eliminada el",
                                      help_text="Si tiene fecha, el usuario eliminó su cuenta: sus datos personales se borraron.")

    def __str__(self):
        return f"Perfil de {self.user.username}"

    class Meta:
        verbose_name = "Perfil"
        verbose_name_plural = "Perfiles"

    @property
    def has_avatar_file(self):
        return bool(self.avatar and default_storage.exists(self.avatar.name))

    @property
    def has_cover_file(self):
        return bool(self.cover_image and default_storage.exists(self.cover_image.name))

# Señales para crear el perfil automáticamente
from django.db.models.signals import post_save, m2m_changed
from django.dispatch import receiver

@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        Profile.objects.create(user=instance)

@receiver(post_save, sender=User)
def save_user_profile(sender, instance, **kwargs):
    if hasattr(instance, 'profile'):
        instance.profile.save()

class Review(models.Model):
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name='reviews')
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    text = models.TextField()
    rating = models.PositiveIntegerField(default=5)
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="creado el")

    def __str__(self):
        return f"Review de {self.user.username} en {self.listing.title}"

    class Meta:
        verbose_name = "Reseña"
        verbose_name_plural = "Reseñas"

class Story(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='stories')
    image = models.ImageField(upload_to='stories/')
    text = models.TextField(blank=True)
    audio_url = models.URLField(blank=True)
    audio_start = models.FloatField(default=0)
    audio_name = models.CharField(max_length=120, blank=True)
    metadata = models.TextField(blank=True, null=True) # Para JSON de stickers
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="creado el")
    expires_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = "Historia"
        verbose_name_plural = "Historias"
        ordering = ['-created_at']

    def __str__(self):
        return f"Historia de {self.user.username} @ {self.created_at}"

    def save(self, *args, **kwargs):
        if not self.expires_at:
            from django.utils import timezone
            import datetime
            self.expires_at = timezone.now() + datetime.timedelta(hours=24)
        super().save(*args, **kwargs)

    @property
    def is_expired(self):
        from django.utils import timezone
        return bool(self.expires_at and self.expires_at <= timezone.now())

class ProfileReview(models.Model):
    profile_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='received_reviews')
    reviewer = models.ForeignKey(User, on_delete=models.CASCADE, related_name='given_reviews')
    rating = models.IntegerField(default=5)
    comment = models.TextField(blank=True)
    conversation = models.ForeignKey("Conversation", on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="reviews", verbose_name="conversación",
                                     help_text="Chat real entre ambos que habilitó la opinión.")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="creado el")

    @property
    def is_verified(self):
        return bool(self.conversation_id)

    class Meta:
        verbose_name = "Valoración de perfil"
        verbose_name_plural = "Valoraciones de perfil"
        unique_together = ('profile_user', 'reviewer')

    def __str__(self):
        return f"{self.reviewer.username} calificó a {self.profile_user.username} con {self.rating}★"
class BugReport(models.Model):
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    description = models.TextField()
    screenshot = models.ImageField(upload_to='bugs/', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="creado el")

    def __str__(self):
        return f"Fallo reportado el {self.created_at.strftime('%d/%m/%Y')}"

    class Meta:
        verbose_name = "Reporte de fallo"
        verbose_name_plural = "Reportes de fallo"
class MarketingConsent(models.Model):
    CONSENT_TYPES = [
        ('notifications', 'Notificaciones'),
        ('marketing', 'Publicidad y Ofertas'),
    ]
    
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    email = models.EmailField(max_length=255, null=True, blank=True)
    allows_notifications = models.BooleanField(default=False)
    allows_marketing = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="creado el")

    class Meta:
        verbose_name = "Consentimiento de marketing"
        verbose_name_plural = "Consentimientos de marketing"

    def __str__(self):
        return f"{self.email or 'Usuario ' + str(self.user.id)} - {self.created_at.strftime('%d/%m/%Y')}"


class SystemPaymentSetting(models.Model):
    enabled = models.BooleanField(
        default=False,
        verbose_name="Sistema de pagos activo",
        help_text="Activa o desactiva Pro, estrellas y promociones de anuncios en toda la web.",
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name="actualizado el")

    class Meta:
        verbose_name = "Sistema de pago"
        verbose_name_plural = "Sistema de pago"

    def __str__(self):
        return "Sistema de pago"

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1, defaults={"enabled": False})
        return obj


class SystemAlert(models.Model):
    name = models.CharField(
        max_length=60,
        unique=True,
        verbose_name="Nombre interno",
        help_text="Ej: Mantenimiento, Novedad, Incidente...",
    )
    active = models.BooleanField(
        default=False,
        verbose_name="Activa",
        help_text="Enciende o apaga este aviso en toda la web.",
    )
    title = models.CharField(max_length=120, verbose_name="Título del aviso")
    message = models.TextField(verbose_name="Mensaje")
    image = models.ImageField(
        upload_to="alerts/",
        null=True,
        blank=True,
        verbose_name="Imagen promocional",
        help_text="Imagen opcional para alertas promocionales.",
    )
    link_url = models.URLField(
        blank=True,
        default="",
        verbose_name="Enlace del botón",
        help_text="URL opcional para el botón principal.",
    )
    button_text = models.CharField(
        max_length=40,
        blank=True,
        default="",
        verbose_name="Texto del botón",
    )
    starts_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Mostrar desde",
        help_text="Fecha y hora de inicio. Vacío = sin inicio programado.",
    )
    ends_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="Mostrar hasta",
        help_text="Fecha y hora de fin. Vacío = sin fin programado.",
    )
    order = models.PositiveIntegerField(default=100, verbose_name="orden")
    updated_at = models.DateTimeField(auto_now=True, verbose_name="actualizado el")

    class Meta:
        verbose_name = "Alerta del sistema"
        verbose_name_plural = "Alertas del sistema"
        ordering = ["order", "name"]

    def __str__(self):
        estado = "🟢" if self.active else "⚪"
        return f"{estado} {self.name}"

    @property
    def visible_now(self):
        """True si está activa y dentro del rango de fechas (si tiene)."""
        from django.utils import timezone

        if not self.active:
            return False
        now = timezone.now()
        if self.starts_at and now < self.starts_at:
            return False
        if self.ends_at and now > self.ends_at:
            return False
        return True

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self._bust_public_cache()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        self._bust_public_cache()

    @staticmethod
    def _bust_public_cache():
        """Invalida la caché de páginas públicas al cambiar una alerta."""
        import time

        from django.core.cache import cache

        try:
            # nanosegundos: cada guardado genera un token único aunque
            # ocurran varios en el mismo segundo
            cache.set("alerts_bust", time.time_ns(), None)
        except Exception:
            pass

class SearchHistory(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='search_history')
    query = models.CharField(max_length=255)
    normalized_query = models.CharField(max_length=255, db_index=True)
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True)
    results_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, verbose_name="actualizado el")

    class Meta:
        verbose_name = "Historial de búsqueda"
        verbose_name_plural = "Historiales de búsqueda"
        ordering = ['-updated_at']

    def __str__(self):
        return f"{self.user.username}: {self.query}"
class Notification(models.Model):
    NOTIFICATION_TYPES = [
        ('message', 'Nuevo mensaje'),
        ('offer', 'Nueva oferta'),
        ('favorite', 'Anuncio guardado'),
        ('alert', 'Alerta de búsqueda'),
        ('price_drop', 'Bajó de precio'),
        ('available', 'Volvió a estar disponible'),
        ('review', 'Nueva opinión'),
        ('system', 'Sistema'),
    ]
    
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    notification_type = models.CharField(max_length=20, choices=NOTIFICATION_TYPES)
    title = models.CharField(max_length=255)
    body = models.TextField()
    related_listing = models.ForeignKey(Listing, on_delete=models.SET_NULL, null=True, blank=True)
    related_conversation = models.ForeignKey(Conversation, on_delete=models.SET_NULL, null=True, blank=True)
    url = models.CharField(max_length=500, blank=True, verbose_name="enlace", help_text="A dónde lleva al tocarla.")
    
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Notificación"
        verbose_name_plural = "Notificaciones"
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.notification_type} para {self.user.username}"


def send_expo_push_notification(token, message, extra=None):
    from exponent_server_sdk import PushClient, PushMessage
    import requests
    try:
        response = PushClient().publish(
            PushMessage(to=token, body=message, data=extra, sound="default")
        )
    except Exception as exc:
        print(f"Error sending push notification: {exc}")

@receiver(post_save, sender=Notification)
def notify_expo_push(sender, instance, created, **kwargs):
    if created and hasattr(instance.user, 'profile') and instance.user.profile.expo_push_token:
        # Check if it's a valid Expo token format
        token = instance.user.profile.expo_push_token
        if token.startswith("ExponentPushToken"):
            extra_data = {
                "type": instance.notification_type,
                "notification_id": instance.id
            }
            if instance.related_listing:
                extra_data["listing_id"] = instance.related_listing.id
            if instance.related_conversation:
                extra_data["conversation_id"] = instance.related_conversation.id
                
            # En segundo plano: el aviso push no debe frenar el chat si Expo tarda
            import threading
            threading.Thread(target=send_expo_push_notification, args=(token, instance.body),
                             kwargs={"extra": extra_data}, daemon=True).start()


class PushSubscription(models.Model):
    """Un navegador o celular que aceptó recibir notificaciones."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="push_subscriptions")
    endpoint = models.CharField(max_length=1000, unique=True)
    p256dh = models.CharField(max_length=120)
    auth = models.CharField(max_length=40)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Aparato con notificaciones"
        verbose_name_plural = "Aparatos con notificaciones"

    def __str__(self):
        return f"Aparato {self.pk} de {self.user.username}"

    def info(self):
        return {"endpoint": self.endpoint, "keys": {"p256dh": self.p256dh, "auth": self.auth}}


@receiver(post_save, sender=Notification)
def notify_web_push(sender, instance, created, **kwargs):
    if created:
        from .push import payload, public_key, send_to_user
        if public_key():
            send_to_user(instance.user_id, payload(instance))


@receiver(post_save, sender=Message)
def create_message_notification(sender, instance, created, **kwargs):
    if created:
        conversation = instance.conversation
        receiver_user = conversation.participants.exclude(id=instance.sender.id).first()
        if receiver_user:
            # Check if it's an offer
            sender_name = instance.sender.get_full_name() or instance.sender.username
            listing = conversation.listing
            if instance.text and instance.text.startswith("📢 HE HECHO UNA OFERTA"):
                amount = instance.text.split("C$", 1)[-1].split("\n", 1)[0].strip() if "C$" in instance.text else ""
                Notification.objects.create(
                    user=receiver_user,
                    notification_type='offer',
                    title='🤝 Nueva oferta' + (f': C$ {amount}' if amount else ''),
                    body=f'{sender_name} ofrece' + (f' C$ {amount}' if amount else ' un precio') + (f' por «{listing.title[:40]}»' if listing else ''),
                    related_listing=listing,
                    related_conversation=conversation
                )
            else:
                preview = (instance.text or '').strip()
                preview = (preview[:80] + '…') if len(preview) > 80 else preview
                Notification.objects.create(
                    user=receiver_user,
                    notification_type='message',
                    title=f'💬 {sender_name}',
                    body=preview or ('📷 Te envió una foto' if instance.image else '🎤 Te envió una nota de voz' if instance.audio else 'Te envió un mensaje'),
                    related_listing=listing,
                    related_conversation=conversation
                )


@receiver(m2m_changed, sender=Listing.favorites.through)
def create_favorite_notification(sender, instance, action, pk_set, **kwargs):
    if action == "post_add":
        for user_id in pk_set:
            try:
                favorited_by = User.objects.get(id=user_id)
                if favorited_by != instance.user:
                    who = favorited_by.get_full_name() or favorited_by.username
                    title = f'A {who} le gustó tu anuncio'
                    # Sin duplicados: si quita y vuelve a poner el favorito, no avisamos otra vez
                    if not Notification.objects.filter(user=instance.user, notification_type='favorite',
                                                       related_listing=instance, title=title).exists():
                        Notification.objects.create(
                            user=instance.user,
                            notification_type='favorite',
                            title=title,
                            body=f'Lo guardó en favoritos: {instance.title[:60]}',
                            related_listing=instance
                        )
            except User.DoesNotExist:
                continue

REPORT_STATUS = [
    ('pending', 'Pendiente'),
    ('reviewed', 'Revisado'),
    ('actioned', 'Se tomó acción'),
    ('dismissed', 'Descartado'),
]


class ListingReport(models.Model):
    REPORT_REASONS = [
        ('fraud', 'Fraude o estafa'),
        ('prohibited', 'Producto prohibido o ilegal'),
        ('animals', 'Venta de animales (no permitida)'),
        ('misleading', 'Precio, fotos o datos engañosos'),
        ('spam', 'Spam / Anuncio repetido'),
        ('inappropriate', 'Contenido inapropiado / Ofensivo'),
        ('wrong_category', 'Categoría incorrecta'),
        ('sold', 'Ya se vendió'),
        ('other', 'Otro motivo'),
    ]

    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name='reports')
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True)
    reason = models.CharField(max_length=20, choices=REPORT_REASONS)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=REPORT_STATUS, default='pending', verbose_name="estado")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Reporte de anuncio"
        verbose_name_plural = "Reportes de anuncio"
        ordering = ['-created_at']

    def __str__(self):
        return f"Reporte de {self.get_reason_display()} para {self.listing.title}"


class ProfileReport(models.Model):
    """Reporte de un perfil (vendedor/comprador) hecho por otro usuario."""
    REPORT_REASONS = [
        ('fraud', 'Fraude o estafa'),
        ('fake', 'Perfil falso o suplantación'),
        ('harassment', 'Acoso o lenguaje ofensivo'),
        ('no_show', 'Incumplió el trato o no se presentó'),
        ('spam', 'Spam o publicidad engañosa'),
        ('inappropriate', 'Contenido inapropiado'),
        ('other', 'Otro motivo'),
    ]

    reported_user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='reports_received', verbose_name="perfil reportado")
    reporter = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='reports_made', verbose_name="reportado por")
    reason = models.CharField(max_length=20, choices=REPORT_REASONS, verbose_name="motivo")
    description = models.TextField(blank=True, verbose_name="detalles")
    status = models.CharField(max_length=12, choices=REPORT_STATUS, default='pending', verbose_name="estado")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="creado el")

    class Meta:
        verbose_name = "Reporte de perfil"
        verbose_name_plural = "Reportes de perfil"
        ordering = ['-created_at']

    def __str__(self):
        return f"Reporte de {self.get_reason_display()} a {self.reported_user.username}"



# ============================================================================
# Fichas ✦ (créditos) e impulsos de anuncios
# ============================================================================

class CreditTransaction(models.Model):
    """Libro de movimientos de fichas: nunca se edita ni se borra; el saldo es la suma."""
    KIND_CHOICES = [
        ("purchase", "Compra"),
        ("spend", "Uso en un impulso"),
        ("bonus", "Regalo"),
        ("pro", "Fichas del plan PRO"),
        ("refund", "Devolución de una compra"),
        ("admin", "Ajuste del administrador"),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="credit_transactions", verbose_name="usuario")
    amount = models.IntegerField(verbose_name="fichas", help_text="Positivo suma, negativo resta.")
    kind = models.CharField(max_length=12, choices=KIND_CHOICES, default="admin", verbose_name="tipo")
    description = models.CharField(max_length=200, blank=True, verbose_name="detalle")
    reference = models.CharField(max_length=120, null=True, blank=True, unique=True, verbose_name="referencia",
                                 help_text="Evita duplicados (p. ej. id del pago). Vacío para ajustes manuales.")
    listing = models.ForeignKey(Listing, on_delete=models.SET_NULL, null=True, blank=True, related_name="credit_transactions")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="fecha")

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "movimiento de fichas"
        verbose_name_plural = "✦ Fichas: dar o quitar (movimientos)"

    def __str__(self):
        return f"{self.user} {self.amount:+d} ({self.get_kind_display()})"


def _proof_path(instance, filename):
    """Nombre imposible de adivinar para los comprobantes (son datos bancarios)."""
    import os
    import uuid
    ext = os.path.splitext(filename)[1].lower()[:5] or ".jpg"
    return f"payment_proofs/{uuid.uuid4().hex}{ext}"


class PaymentAccount(models.Model):
    """Cuenta donde los usuarios transfieren para comprar fichas (se edita en el admin)."""
    KIND_CHOICES = [("bank", "Cuenta bancaria"), ("wallet", "Billetera / app de pagos"), ("other", "Otro")]
    CURRENCY_CHOICES = [("NIO", "Córdobas (C$)"), ("USD", "Dólares (US$)")]
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default="bank", verbose_name="tipo")
    name = models.CharField(max_length=80, verbose_name="banco o servicio", help_text="Ej.: BAC Credomatic, Banpro, Lafise…")
    holder = models.CharField(max_length=120, verbose_name="titular")
    number = models.CharField(max_length=60, verbose_name="número de cuenta / teléfono / usuario")
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES, default="NIO", verbose_name="moneda")
    account_type = models.CharField(max_length=40, blank=True, verbose_name="tipo de cuenta", help_text="Ej.: Ahorro, Corriente.")
    notes = models.CharField(max_length=200, blank=True, verbose_name="indicaciones", help_text="Se muestra debajo de la cuenta.")
    active = models.BooleanField(default=True, verbose_name="visible")
    order = models.PositiveSmallIntegerField(default=0, verbose_name="orden")

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "cuenta para transferencias"
        verbose_name_plural = "✦ Fichas: cuentas para transferencias"

    def __str__(self):
        return f"{self.name} · {self.get_currency_display()} · {self.number}"


class CreditPurchase(models.Model):
    """Compra de un paquete de fichas. Solo pasa a «pagada» con la confirmación del proveedor."""
    STATUS_CHOICES = [
        ("pending", "Pendiente"),
        ("paid", "Pagada"),
        ("refunded", "Devuelta"),
        ("failed", "Fallida"),
    ]
    PROVIDER_CHOICES = [
        ("stripe", "Tarjeta (Stripe)"), ("paypal", "PayPal"),
        ("manual", "Transferencia bancaria (confirma el admin)"), ("dev", "Simulado (desarrollo)"),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="credit_purchases", verbose_name="usuario")
    pack = models.CharField(max_length=10, verbose_name="paquete")
    credits = models.PositiveIntegerField(verbose_name="fichas (con regalo)")
    amount = models.DecimalField(max_digits=8, decimal_places=2, verbose_name="importe")
    currency = models.CharField(max_length=3, default="USD", verbose_name="moneda")
    provider = models.CharField(max_length=10, choices=PROVIDER_CHOICES, verbose_name="medio de pago")
    provider_ref = models.CharField(max_length=120, blank=True, db_index=True, verbose_name="id en el proveedor",
                                    help_text="Sesión de Stripe u orden de PayPal.")
    payment_ref = models.CharField(max_length=120, blank=True, db_index=True, verbose_name="id del cobro",
                                   help_text="PaymentIntent de Stripe o captura de PayPal (para devoluciones).")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending", verbose_name="estado")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="creada el")
    paid_at = models.DateTimeField(null=True, blank=True, verbose_name="pagada el")
    # Transferencia: comprobante que sube el usuario (lo revisa el admin)
    proof = models.FileField(upload_to=_proof_path, null=True, blank=True, verbose_name="comprobante")
    proof_note = models.CharField(max_length=200, blank=True, verbose_name="nota del usuario",
                                  help_text="Banco, número de referencia, nombre de quien transfirió…")
    proof_at = models.DateTimeField(null=True, blank=True, verbose_name="comprobante enviado el")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "compra de fichas"
        verbose_name_plural = "✦ Fichas: compras y transferencias"

    def __str__(self):
        return f"#{self.pk} {self.user} · {self.credits} fichas · {self.amount} {self.currency} ({self.get_status_display()})"


class ListingBoost(models.Model):
    """Impulso aplicado a un anuncio (Subir, Destacado, Portada, Urge)."""
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="boosts", verbose_name="anuncio")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="listing_boosts", verbose_name="usuario")
    option = models.CharField(max_length=12, verbose_name="impulso")
    credits = models.PositiveSmallIntegerField(verbose_name="fichas usadas")
    starts_at = models.DateTimeField(verbose_name="desde")
    ends_at = models.DateTimeField(null=True, blank=True, verbose_name="hasta")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "impulso de anuncio"
        verbose_name_plural = "✦ Fichas: impulsos de anuncios"

    def __str__(self):
        return f"{self.listing} · {self.option}"



# Regalo de bienvenida: fichas al verificar la identidad (una sola vez por usuario)
from django.db.models.signals import pre_save as _pre_save  # noqa: E402


@receiver(_pre_save, sender=Profile)
def _welcome_credits_on_verify(sender, instance, **kwargs):
    if not instance.pk or not instance.is_verified:
        return
    was = Profile.objects.filter(pk=instance.pk).values_list("is_verified", flat=True).first()
    if was:
        return
    from django.db import transaction as _tx

    def _grant():
        from .credits import WELCOME_BONUS, grant
        grant(instance.user, WELCOME_BONUS, "bonus", "Regalo por verificar tu identidad ✦",
              reference=f"welcome-{instance.user_id}")
    _tx.on_commit(_grant)



# Regalo de bienvenida al crear la cuenta (una sola vez)
from django.db.models.signals import post_save as _post_save  # noqa: E402


@receiver(_post_save, sender=User)
def _signup_credits(sender, instance, created, **kwargs):
    if not created:
        return
    from django.db import transaction as _tx

    def _grant():
        from .credits import SIGNUP_BONUS, grant
        grant(instance, SIGNUP_BONUS, "bonus", "Regalo de bienvenida a IGUALO ✦", reference=f"signup-{instance.pk}")
    _tx.on_commit(_grant)



# ============================================================================
# Conservación legal de mensajes (para responder a requerimientos judiciales)
# ============================================================================
MESSAGE_RETENTION_DAYS = 365


class RetainedMessage(models.Model):
    """Copia interna de mensajes eliminados o editados. Los usuarios ya no los ven;
    se conservan MESSAGE_RETENTION_DAYS días solo para atender requerimientos de
    autoridades competentes y prevenir fraudes, y luego se borran
    (python manage.py purge_retained_messages)."""
    REASON_CHOICES = [("deleted", "Eliminado para todos"), ("edited", "Versión anterior (editado)")]
    original_id = models.PositiveIntegerField(db_index=True, verbose_name="id del mensaje")
    conversation = models.ForeignKey(Conversation, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    sender = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name="+", verbose_name="remitente")
    participants = models.CharField(max_length=300, blank=True, verbose_name="participantes")
    reason = models.CharField(max_length=10, choices=REASON_CHOICES, verbose_name="motivo")
    text = models.TextField(blank=True, verbose_name="texto")
    files = models.TextField(blank=True, verbose_name="archivos", help_text="Rutas de fotos, audios o archivos conservados.")
    sent_at = models.DateTimeField(null=True, verbose_name="enviado el")
    retained_at = models.DateTimeField(auto_now_add=True, verbose_name="conservado el")
    purge_after = models.DateTimeField(db_index=True, verbose_name="se borra el")

    class Meta:
        ordering = ["-retained_at"]
        verbose_name = "mensaje conservado (uso legal)"
        verbose_name_plural = "🔒 Mensajes conservados (uso legal)"

    def __str__(self):
        return f"Mensaje {self.original_id} · {self.get_reason_display()}"

    @classmethod
    def keep(cls, message, reason):
        """Guarda una copia de `message` antes de borrarlo o editarlo."""
        from datetime import timedelta as _td
        files = [f.name for f in (message.image, message.audio, message.file) if f]
        names = ", ".join(message.conversation.participants.values_list("username", flat=True)) if message.conversation_id else ""
        return cls.objects.create(
            original_id=message.pk, conversation_id=message.conversation_id, sender_id=message.sender_id,
            participants=names[:300], reason=reason, text=message.text or "", files="\n".join(files),
            sent_at=message.created_at if hasattr(message, "created_at") else None,
            purge_after=timezone.now() + _td(days=MESSAGE_RETENTION_DAYS),
        )



# ============================================================================
# Vistas de anuncios y alertas de búsqueda
# ============================================================================

class ListingView(models.Model):
    """Una fila por persona distinta y día que vio un anuncio (para no inflar el contador)."""
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="view_rows")
    day = models.DateField(db_index=True)
    visitor = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["listing", "day", "visitor"], name="listingview_unique_daily")]
        verbose_name = "vista de anuncio"
        verbose_name_plural = "vistas de anuncios"


class SavedSearch(models.Model):
    """Alerta: «avisame cuando publiquen algo así». Guarda los filtros de Explorar."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="saved_searches", verbose_name="usuario")
    params = models.CharField(max_length=500, verbose_name="filtros", help_text="Querystring de Explorar.")
    label = models.CharField(max_length=160, verbose_name="nombre")
    active = models.BooleanField(default=True, verbose_name="activa")
    matches = models.PositiveIntegerField(default=0, verbose_name="avisos enviados")
    last_match_at = models.DateTimeField(null=True, blank=True, verbose_name="último aviso")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="creada el")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "params"], name="savedsearch_unique_per_user")]
        verbose_name = "alerta de búsqueda"
        verbose_name_plural = "alertas de búsqueda"

    def __str__(self):
        return f"{self.user} · {self.label}"



@receiver(post_save, sender=ProfileReview)
@receiver(models.signals.post_delete, sender=ProfileReview)
def _sync_profile_rating(sender, instance, **kwargs):
    """Mantiene Profile.rating / reviews_count iguales a las opiniones reales."""
    from django.db.models import Avg, Count
    agg = ProfileReview.objects.filter(profile_user_id=instance.profile_user_id).aggregate(a=Avg("rating"), n=Count("id"))
    Profile.objects.filter(user_id=instance.profile_user_id).update(rating=round(agg["a"] or 0, 2), reviews_count=agg["n"] or 0)



def review_conversation(reviewer, target):
    """Chat real entre ambos (mensajes de los DOS lados) que habilita opinar. None si no hay."""
    if not reviewer or not target or reviewer.pk == target.pk:
        return None
    return (Conversation.objects.filter(participants=reviewer).filter(participants=target)
            .filter(messages__sender=reviewer, messages__is_deleted=False)
            .filter(messages__sender=target)
            .order_by("-updated_at").distinct().first())



# ---- Disparadores: anuncio nuevo (alertas) y bajada de precio (favoritos) ----
from django.db.models.signals import pre_save as _pre_save_listing  # noqa: E402


@receiver(_pre_save_listing, sender=Listing)
def _remember_old_price(sender, instance, **kwargs):
    instance._old_price = None
    instance._was_active = False
    if instance.pk:
        old = Listing.objects.filter(pk=instance.pk).values("price", "status").first()
        if old:
            instance._old_price = old["price"]
            instance._was_active = old["status"] == Listing.STATUS_ACTIVE


@receiver(post_save, sender=Listing)
def _listing_alerts(sender, instance, created, **kwargs):
    from django.db import transaction as _tx
    from . import alerts
    if instance.status == Listing.STATUS_ACTIVE and (created or not getattr(instance, "_was_active", True)):
        _tx.on_commit(lambda: alerts.notify_new_listing(instance.pk))
        _tx.on_commit(lambda: alerts.push_new_listing(instance.pk))
        from .indexnow import submit_later
        _tx.on_commit(lambda: submit_later(instance.get_absolute_url()))
    old = getattr(instance, "_old_price", None)
    if not created and old and instance.price and instance.price < old:
        _tx.on_commit(lambda: alerts.notify_price_drop(instance, old))



class PriceWatch(models.Model):
    """«Avisame si baja de precio» en un anuncio concreto (opcional: precio objetivo)."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="price_watches", verbose_name="usuario")
    listing = models.ForeignKey(Listing, on_delete=models.CASCADE, related_name="price_watches", verbose_name="anuncio")
    target_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, verbose_name="precio objetivo",
                                       help_text="Vacío: avisar con cualquier bajada.")
    notified_at = models.DateTimeField(null=True, blank=True, verbose_name="último aviso")
    created_at = models.DateTimeField(auto_now_add=True, verbose_name="creado el")

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["user", "listing"], name="pricewatch_unique")]
        verbose_name = "aviso de precio"
        verbose_name_plural = "avisos de precio"

    def __str__(self):
        return f"{self.user} · {self.listing}"
