from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.admin.views.main import ChangeList
from django.urls import path, reverse
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin
from .models import (
    Category, Subcategory, Listing, Profile, ProfileReview, BugReport,
    SearchHistory, SystemPaymentSetting, ListingReport, ProfileReport,
    Department, City, Brand, Model, Conversation, Message, SystemAlert,
)
from django.utils.safestring import mark_safe
from django.urls import reverse

admin.site.site_header = "Administración de IGUALO"
admin.site.site_title = "IGUALO Admin"
admin.site.index_title = "Panel de administración"

User = get_user_model()
admin.site.unregister(User)


class CreditTransactionInline(admin.TabularInline):
    """Últimos movimientos de fichas, de solo lectura, dentro de la ficha del usuario."""
    from .models import CreditTransaction as _CT
    model = _CT
    fk_name = "user"
    extra = 0
    max_num = 0
    can_delete = False
    fields = ("created_at", "amount", "kind", "description")
    readonly_fields = fields
    ordering = ("-created_at",)
    verbose_name = "movimiento de fichas"
    verbose_name_plural = "✦ Últimos movimientos de fichas"

    def get_queryset(self, request):
        return super().get_queryset(request).order_by("-created_at")


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    list_display = DjangoUserAdmin.list_display + ("date_joined", "fichas")
    list_filter = DjangoUserAdmin.list_filter + ("date_joined",)
    readonly_fields = ("fichas_panel",)
    inlines = [CreditTransactionInline]

    def get_fieldsets(self, request, obj=None):
        fieldsets = list(super().get_fieldsets(request, obj))
        if obj:
            fieldsets.insert(1, ("✦ Fichas", {"fields": ("fichas_panel",)}))
        return fieldsets

    @admin.display(description="fichas")
    def fichas(self, obj):
        from .credits import balance
        return f"{balance(obj)} ✦"

    @admin.display(description="Saldo")
    def fichas_panel(self, obj):
        from django.utils.html import format_html
        from .credits import balance
        url = reverse("admin:core_credittransaction_add") + f"?user={obj.pk}&kind=admin"
        return format_html(
            '<b style="font-size:1.4em">{} ✦</b> &nbsp; '
            '<a class="button" href="{}" style="padding:6px 12px">➕ Dar o quitar fichas</a>'
            '<p class="help">Para quitar, escribí un número negativo (ej.: -5). Cada cambio queda registrado.</p>',
            balance(obj), url,
        )


@admin.register(BugReport)
class BugReportAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "description_short")
    list_filter = ("created_at", "user")
    readonly_fields = ("created_at", "user", "description", "screenshot_preview")
    
    def description_short(self, obj):
        return obj.description[:80] + "..." if len(obj.description) > 80 else obj.description
    
    def screenshot_preview(self, obj):
        if obj.screenshot:
            return mark_safe(f'<img src="{obj.screenshot.url}" width="300" />')
        return "No hay captura"


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "order", "slug")
    list_editable = ("order",)
    search_fields = ("name", "slug")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Subcategory)
class SubcategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name", "category", "order", "slug")
    list_editable = ("order",)
    list_filter = ("category",)
    search_fields = ("name", "slug", "category__name")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "order")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name", "slug")
    ordering = ("order",)


@admin.register(City)
class CityAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "department", "is_active")
    list_filter = ("department", "is_active")
    search_fields = ("name", "slug", "department__name")
    autocomplete_fields = ("department",)
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Brand)
class BrandAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "order", "is_active")
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ("name",)
    ordering = ("name",)


@admin.register(Model)
class ModelAdmin(admin.ModelAdmin):
    list_display = ("name", "brand", "category", "slug", "is_active")
    list_filter = ("brand", "category", "is_active")
    search_fields = ("name", "brand__name")
    autocomplete_fields = ("brand", "category")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(Listing)
class ListingAdmin(admin.ModelAdmin):
    list_editable = ("status",)
    list_filter = ("status", "condition", "is_featured_paid", "category", "subcategory", "brand", "model", "year", "department", "city", "created_at")
    search_fields = ("title", "description", "address_text", "user__username", "user__email", "user__first_name", "user__last_name")
    autocomplete_fields = ("category", "subcategory", "brand", "model", "department", "city", "user")
    readonly_fields = ("is_active", "location", "creador_panel")
    list_select_related = ("user", "user__profile", "category", "city")

    def get_fieldsets(self, request, obj=None):
        # El creador va primero, bien visible; el resto de campos debajo, como siempre
        fields = [f for f in self.get_fields(request, obj) if f not in ("user", "creador_panel")]
        return [
            ("👤 Creador del anuncio", {"fields": (("creador_panel",) if obj else ()) + ("user",)}),
            ("Anuncio", {"fields": fields}),
        ]

    @admin.display(description="creador", ordering="user__username")
    def creador(self, obj):
        from django.utils.html import format_html
        u = obj.user
        name = u.get_full_name() or u.username
        badges = ("✔" if getattr(u.profile, "is_verified", False) else "") + (" ★PRO" if getattr(u.profile, "is_pro", False) else "")
        return format_html('<a href="{}"><b>{}</b></a> <span style="opacity:.7">@{}</span> <span style="color:#0d9488">{}</span>',
                           reverse("admin:auth_user_change", args=[u.pk]), name, u.username, badges)

    @admin.display(description="Datos del creador")
    def creador_panel(self, obj):
        from django.utils.html import format_html
        from .credits import balance
        u = obj.user
        p = getattr(u, "profile", None)
        others = Listing.objects.filter(user=u).exclude(pk=obj.pk).count()
        return format_html(
            '<div style="line-height:1.7">'
            '<b style="font-size:1.15em">{name}</b> &nbsp;@{username} {ver}{pro}<br>'
            '✉️ {email} &nbsp;·&nbsp; 📞 {phone} &nbsp;·&nbsp; 📍 {loc}<br>'
            '📅 En IGUALO desde {joined} &nbsp;·&nbsp; 📦 {others} anuncio(s) más &nbsp;·&nbsp; ✦ {credits} fichas<br>'
            '<a class="button" href="{admin_url}">Ver usuario en el admin</a> '
            '<a class="button" href="{profile_url}" target="_blank">Ver perfil público</a> '
            '<a class="button" href="{listings_url}">Todos sus anuncios</a>'
            '</div>',
            name=u.get_full_name() or u.username, username=u.username,
            ver=" ✔ verificado" if p and p.is_verified else "", pro=" ★ PRO" if p and p.is_pro else "",
            email=u.email or "sin correo", phone=(p.phone if p and p.phone else "sin teléfono"),
            loc=(p.location if p and p.location else "—"), joined=u.date_joined.strftime("%d/%m/%Y"),
            others=others, credits=balance(u),
            admin_url=reverse("admin:auth_user_change", args=[u.pk]),
            profile_url=reverse("user_profile", args=[u.username]),
            listings_url=reverse("admin:core_listing_changelist") + f"?user__id__exact={u.pk}",
        )
    date_hierarchy = "created_at"
    actions = ("boost_selected", "mark_active", "mark_paused", "mark_sold")
    list_display = ("id", "title", "creador", "price", "category", "status", "impulso", "city", "created_at")

    # ---------------------------------------------------------- impulsar desde el admin
    def get_urls(self):
        from django.urls import path
        urls = super().get_urls()
        return [path("impulsar/", self.admin_site.admin_view(self.boost_view), name="core_listing_boost")] + urls

    @admin.display(description="impulso")
    def impulso(self, obj):
        from django.utils import timezone
        from django.utils.html import format_html
        now = timezone.now()
        if obj.featured_until and obj.featured_until > now:
            extra = (" 🔥" if obj.urgent_until and obj.urgent_until > now else "") + (" 🚀" if obj.home_until and obj.home_until > now else "")
            return format_html('<b style="color:#b7791f">★ hasta {}</b>{}', timezone.localtime(obj.featured_until).strftime("%d/%m %H:%M"), extra)
        return "—"

    @admin.action(description="✦ Impulsar los anuncios seleccionados…")
    def boost_selected(self, request, queryset):
        from django.http import HttpResponseRedirect
        ids = ",".join(str(pk) for pk in queryset.values_list("pk", flat=True))
        return HttpResponseRedirect(reverse("admin:core_listing_boost") + f"?ids={ids}")

    def boost_view(self, request):
        from django.contrib import messages as dj_messages
        from django.http import HttpResponseRedirect
        from django.template.response import TemplateResponse
        from . import credits

        raw = request.POST.get("ids") or request.GET.get("ids") or ""
        ids = [int(x) for x in raw.split(",") if x.strip().isdigit()][:200]
        listings = list(Listing.objects.filter(pk__in=ids).select_related("user"))
        if not listings:
            self.message_user(request, "Elegí al menos un anuncio.", dj_messages.WARNING)
            return HttpResponseRedirect(reverse("admin:core_listing_changelist"))

        if request.method == "POST" and request.POST.get("apply"):
            code = request.POST.get("option", "")
            free = request.POST.get("pay") == "free"
            ok, fail = [], []
            for l in listings:
                try:
                    credits.apply_boost(l.user, l, code, admin=request.user, free=free)
                    ok.append(l.title)
                except credits.CreditError as exc:
                    fail.append(f"«{l.title}»: {exc}")
            if ok:
                title = credits.BOOSTS_BY_CODE.get(code, {}).get("title", code)
                how = "como cortesía de IGUALO" if free else "con las fichas del dueño"
                self.message_user(request, f"✦ {title} aplicado a {len(ok)} anuncio(s) {how}.", dj_messages.SUCCESS)
            for f in fail:
                self.message_user(request, f, dj_messages.ERROR)
            if len(listings) == 1:
                return HttpResponseRedirect(reverse("admin:core_listing_change", args=[listings[0].pk]))
            return HttpResponseRedirect(reverse("admin:core_listing_changelist"))

        for l in listings:
            l.owner_balance = credits.balance(l.user)
        context = {
            **self.admin_site.each_context(request),
            "title": "✦ Impulsar anuncios",
            "opts": self.model._meta,
            "listings": listings,
            "ids": ",".join(str(l.pk) for l in listings),
            "boosts": credits.BOOSTS,
            "payments_enabled": credits.payments_enabled(),
        }
        return TemplateResponse(request, "admin/core/listing/boost.html", context)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        extra_context = extra_context or {}
        extra_context["boost_url"] = reverse("admin:core_listing_boost") + f"?ids={object_id}"
        return super().change_view(request, object_id, form_url, extra_context)

    @admin.action(description="Marcar como activo")
    def mark_active(self, request, queryset):
        queryset.update(status="active")

    @admin.action(description="Marcar como pausado")
    def mark_paused(self, request, queryset):
        queryset.update(status="paused")

    @admin.action(description="Marcar como vendido")
    def mark_sold(self, request, queryset):
        queryset.update(status="sold")


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "show_verification_photo", "is_verified", "es_pro", "phone", "location", "fecha_registro")
    list_filter = ("is_verified", "is_pro", "location")
    list_editable = ("is_verified",)
    search_fields = ("user__username", "phone", "location")
    readonly_fields = ("show_details_verification_photo",)
    list_select_related = ("user",)

    @admin.display(boolean=True, description="Usuario Pro")
    def es_pro(self, obj):
        return obj.is_pro

    @admin.display(description="Fecha de registro", ordering="user__date_joined")
    def fecha_registro(self, obj):
        return obj.user.date_joined

    def show_verification_photo(self, obj):
        if obj.verification_photo:
            return mark_safe(f'<img src="{obj.verification_photo.url}" width="50" height="50" style="border-radius: 5px; object-fit: cover; border: 2px solid #22c55e;" />')
        return "No escaneada"
    show_verification_photo.short_description = "Escaneo"

    def show_details_verification_photo(self, obj):
        if obj.verification_photo:
            return mark_safe(f'<img src="{obj.verification_photo.url}" width="300" style="border-radius: 10px; border: 3px solid #22c55e;" />')
        return "Sin foto de verificación"
    show_details_verification_photo.short_description = "Detalle del Escaneo"

@admin.register(ProfileReview)
class ProfileReviewAdmin(admin.ModelAdmin):
    list_display = ("profile_user", "reviewer", "rating", "created_at")
    list_filter = ("rating", "created_at")

from .models import MarketingConsent

@admin.register(MarketingConsent)
class MarketingConsentAdmin(admin.ModelAdmin):
    list_display = ("email", "user", "allows_notifications", "allows_marketing", "created_at")
    list_filter = ("allows_notifications", "allows_marketing", "created_at")
    search_fields = ("email", "user__username", "user__email")
    readonly_fields = ("created_at",)


@admin.register(SystemPaymentSetting)
class SystemPaymentSettingAdmin(admin.ModelAdmin):
    list_display = ("display_enabled", "display_status", "updated_at")
    readonly_fields = ("updated_at",)
    list_display_links = ("display_enabled",)

    @admin.display(description="Sistema de pagos activo")
    def display_enabled(self, obj):
        if obj.enabled:
            return "✓ Sí, ACTIVO"
        return "✗ No, INACTIVO"

    @admin.display(description="Estado")
    def display_status(self, obj):
        from django.utils.safestring import mark_safe
        if obj.enabled:
            return mark_safe(
                '<span style="background:#22c55e;color:#000;padding:4px 12px;border-radius:20px;font-weight:700;">🟢 Pro y promociones ENCENDIDOS</span>'
            )
        return mark_safe(
            '<span style="background:#6b7280;color:#fff;padding:4px 12px;border-radius:20px;font-weight:700;">⚪ Sistema apagado</span>'
        )

    def has_add_permission(self, request):
        return not SystemPaymentSetting.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False

@admin.register(SystemAlert)
class SystemAlertAdmin(admin.ModelAdmin):
    list_display = ("alert_status", "name", "title", "display_schedule", "order", "updated_at")
    list_editable = ("order",)
    fields = (
        "name", "active", "title", "message", "image", "link_url", "button_text",
        "starts_at", "ends_at", "order",
    )
    list_display_links = ("name",)
    list_filter = ("active",)

    @admin.display(description="Estado")
    def alert_status(self, obj):
        if not obj.active:
            return mark_safe(
                '<span style="background:#6b7280;color:#fff;padding:4px 12px;border-radius:20px;font-weight:700;">⚪ apagada</span>'
            )
        if not obj.visible_now:
            return mark_safe(
                '<span style="background:#f59e0b;color:#000;padding:4px 12px;border-radius:20px;font-weight:700;">⏳ fuera de fecha</span>'
            )
        return mark_safe(
            '<span style="background:#22c55e;color:#000;padding:4px 12px;border-radius:20px;font-weight:700;">🟢 ENCENDIDA</span>'
        )

    @admin.display(description="Programación")
    def display_schedule(self, obj):
        if not obj.starts_at and not obj.ends_at:
            return "siempre"
        parts = []
        if obj.starts_at:
            parts.append(f"desde {obj.starts_at.strftime('%d/%m/%Y %H:%M')}")
        if obj.ends_at:
            parts.append(f"hasta {obj.ends_at.strftime('%d/%m/%Y %H:%M')}")
        return " ".join(parts)


@admin.register(SearchHistory)
class SearchHistoryAdmin(admin.ModelAdmin):
    list_display = ('query', 'user', 'category', 'results_count', 'updated_at')
    list_filter = ('category', 'created_at', 'updated_at')
    search_fields = ('query', 'normalized_query', 'user__username')
    readonly_fields = ('created_at', 'updated_at')
    date_hierarchy = 'updated_at'
@admin.action(description="Marcar como revisado")
def mark_reviewed(modeladmin, request, queryset):
    queryset.update(status="reviewed")


@admin.action(description="Descartar (no hubo problema)")
def mark_dismissed(modeladmin, request, queryset):
    queryset.update(status="dismissed")


@admin.register(ListingReport)
class ListingReportAdmin(admin.ModelAdmin):
    list_display = ("listing", "listing_owner", "user", "reason", "status", "total_reports", "created_at")
    list_editable = ("status",)
    list_filter = ("status", "reason", "created_at")
    search_fields = ("listing__title", "listing__user__username", "user__username", "description")
    readonly_fields = ("listing", "user", "reason", "description", "created_at")
    list_select_related = ("listing", "listing__user", "user")
    actions = [mark_reviewed, mark_dismissed, "pause_listings"]

    @admin.display(description="Dueño del anuncio")
    def listing_owner(self, obj):
        return obj.listing.user.username

    @admin.display(description="Reportes del anuncio")
    def total_reports(self, obj):
        return obj.listing.reports.count()

    @admin.action(description="Pausar los anuncios reportados (y marcar 'Se tomó acción')")
    def pause_listings(self, request, queryset):
        from .models import Listing
        ids = list(queryset.values_list("listing_id", flat=True))
        for listing in Listing.objects.filter(id__in=ids):
            listing.status = Listing.STATUS_PAUSED
            listing.save()
        queryset.update(status="actioned")
        self.message_user(request, f"{len(set(ids))} anuncio(s) pausado(s).")


@admin.register(ProfileReport)
class ProfileReportAdmin(admin.ModelAdmin):
    list_display = ("reported_user", "reporter", "reason", "status", "total_reports", "created_at")
    list_editable = ("status",)
    list_filter = ("status", "reason", "created_at")
    search_fields = ("reported_user__username", "reporter__username", "description")
    readonly_fields = ("reported_user", "reporter", "reason", "description", "created_at")
    list_select_related = ("reported_user", "reporter")
    actions = [mark_reviewed, mark_dismissed]

    @admin.display(description="Reportes del perfil")
    def total_reports(self, obj):
        return obj.reported_user.reports_received.count()


class MessageInline(admin.TabularInline):
    model = Message
    extra = 0
    fields = ('sender', 'short_text', 'is_read', 'created_at')
    readonly_fields = ('sender', 'short_text', 'is_read', 'created_at')
    can_delete = False
    max_num = 0

    @admin.display(description="Mensaje")
    def short_text(self, obj):
        if obj.is_deleted:
            return "(eliminado)"
        if obj.text:
            return obj.text[:80]
        if obj.image:
            return "🖼️ imagen"
        if obj.audio:
            return "🎤 audio"
        if obj.file:
            return "📎 archivo"
        return "-"


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ('id', 'listing_link', 'participants_display', 'message_count', 'last_message_at', 'view_chat_button')
    list_display_links = ('listing_link',)
    search_fields = ('listing__title', 'participants__username', 'participants__email', 'messages__text')
    list_filter = ('created_at', 'updated_at')
    date_hierarchy = 'updated_at'
    inlines = [MessageInline]

    @admin.display(description="Anuncio")
    def listing_link(self, obj):
        return obj.listing.title if obj.listing else "(consulta directa)"

    @admin.display(description="Participantes")
    def participants_display(self, obj):
        return ", ".join(f"{u.username} (id {u.pk})" for u in obj.participants.all()[:4])

    @admin.display(description="Mensajes")
    def message_count(self, obj):
        return obj.messages.count()

    @admin.display(description="Último mensaje", ordering='updated_at')
    def last_message_at(self, obj):
        last = obj.messages.order_by('-created_at').first()
        return last.created_at if last else None

    @admin.display(description="Chat")
    def view_chat_button(self, obj):
        url = reverse('chat_detail', args=[obj.pk]) + '?preview=1'
        return mark_safe(
            f'<a class="button" href="{url}" target="_blank" rel="noopener" style="background:#2563eb;color:#fff;border:none;'
            f'padding:6px 12px;border-radius:6px;font-weight:600;">👁 Ver conversación</a>'
        )


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ('sender', 'id', 'conversation_info', 'short_text', 'is_read', 'created_at')
    list_filter = ('is_read', 'is_deleted', 'created_at')
    search_fields = ('text', 'sender__username', 'conversation__participants__username')
    date_hierarchy = 'created_at'

    @admin.display(description="Mensaje")
    def short_text(self, obj):
        if obj.text:
            return obj.text[:80]
        if obj.image:
            return "🖼️ imagen"
        if obj.audio:
            return "🎤 audio"
        if obj.file:
            return "📎 archivo"
        return "-"

    @admin.display(description="Conversación")
    def conversation_info(self, obj):
        others = obj.conversation.participants.exclude(id=obj.sender.id)
        other = others.first()
        listing = obj.conversation.listing.title if obj.conversation.listing else "consulta"
        return f"con {other.username if other else '?'} · {listing}"


# ============================================================ Fichas ✦
from .models import CreditTransaction, CreditPurchase, ListingBoost, PaymentAccount  # noqa: E402


@admin.register(PaymentAccount)
class PaymentAccountAdmin(admin.ModelAdmin):
    list_display = ("name", "kind", "currency", "holder", "number", "active", "order")
    list_editable = ("active", "order")


@admin.register(CreditTransaction)
class CreditTransactionAdmin(admin.ModelAdmin):
    list_display = ("created_at", "user", "amount", "kind", "description", "listing")
    list_filter = ("kind", "created_at")
    search_fields = ("user__username", "user__email", "description", "reference")
    autocomplete_fields = ("user",)
    raw_id_fields = ("listing",)
    readonly_fields = ("created_at",)
    date_hierarchy = "created_at"

    def get_readonly_fields(self, request, obj=None):
        # El libro no se edita: los movimientos existentes son de solo lectura
        if obj:
            return [f.name for f in self.model._meta.fields]
        return self.readonly_fields

    def has_delete_permission(self, request, obj=None):
        return False

    def get_changeform_initial_data(self, request):
        data = super().get_changeform_initial_data(request)
        data.setdefault("kind", "admin")
        return data

    def save_model(self, request, obj, form, change):
        if not change and not obj.description:
            obj.description = ("Regalo del equipo de IGUALO ✦" if obj.amount > 0 else "Ajuste del equipo de IGUALO")
        super().save_model(request, obj, form, change)

    def response_add(self, request, obj, post_url_continue=None):
        # Volver a la ficha del usuario después de dar/quitar fichas
        from django.http import HttpResponseRedirect
        from .credits import balance
        self.message_user(request, f"Listo: {obj.amount:+d} fichas para {obj.user}. Saldo actual: {balance(obj.user)} ✦")
        return HttpResponseRedirect(reverse("admin:auth_user_change", args=[obj.user_id]))


@admin.register(CreditPurchase)
class CreditPurchaseAdmin(admin.ModelAdmin):
    list_display = ("id", "code", "user", "credits", "amount", "currency", "provider", "status", "review", "created_at", "paid_at")
    list_filter = ("status", "provider", "created_at")

    @admin.display(description="comprobante")
    def review(self, obj):
        if not obj.proof:
            return "—"
        url = reverse("payment_proof", args=[obj.pk])
        label = "📎 Ver comprobante" + (" · ⏳ revisar" if obj.status == "pending" else "")
        return mark_safe(f'<a href="{url}" target="_blank" rel="noopener">{label}</a>')
    search_fields = ("id", "user__username", "user__email", "provider_ref", "payment_ref")
    readonly_fields = [f.name for f in CreditPurchase._meta.fields]
    actions = ("confirm_manual_payment",)
    date_hierarchy = "created_at"

    @admin.display(description="código")
    def code(self, obj):
        return f"IGU-{obj.pk}"

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @admin.action(description="✓ Transferencia confirmada: sumar las fichas")
    def confirm_manual_payment(self, request, queryset):
        from . import credits
        done = 0
        for purchase in queryset.filter(provider="manual", status="pending"):
            if credits.fulfill_purchase(purchase.pk, provider_ref=f"admin:{request.user.username}"):
                done += 1
        skipped = queryset.count() - done
        self.message_user(request, f"Se acreditaron {done} pedido(s)." + (f" {skipped} no eran pedidos manuales pendientes." if skipped else ""))


@admin.register(ListingBoost)
class ListingBoostAdmin(admin.ModelAdmin):
    list_display = ("created_at", "listing", "user", "option", "credits", "ends_at")
    list_filter = ("option", "created_at")
    search_fields = ("listing__title", "user__username")
    readonly_fields = [f.name for f in ListingBoost._meta.fields]

    def has_add_permission(self, request):
        return False


# ============================================================ Conservación legal
from .models import RetainedMessage  # noqa: E402


@admin.register(RetainedMessage)
class RetainedMessageAdmin(admin.ModelAdmin):
    """Solo superusuarios: copias de mensajes eliminados/editados para responder
    a requerimientos de autoridades. No se pueden editar."""
    list_display = ("retained_at", "reason", "sender", "participants", "short_text", "purge_after")
    list_filter = ("reason", "retained_at")
    search_fields = ("sender__username", "participants", "text", "original_id")
    readonly_fields = [f.name for f in RetainedMessage._meta.fields]
    date_hierarchy = "retained_at"

    @admin.display(description="texto")
    def short_text(self, obj):
        return (obj.text[:80] + "…") if len(obj.text) > 80 else (obj.text or "—")

    def has_module_permission(self, request):
        return request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_superuser

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return request.user.is_superuser
