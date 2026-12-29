"""Lo que el asistente ✦ sabe de IGUALO. Es la única fuente: la IA la recibe entera y, sin IA, se elige una respuesta por reglas.

Si cambia una función o una norma de la app, se actualiza aquí. Los precios salen del catálogo.
"""
import re

from django.conf import settings
from django.urls import reverse

from . import credits


# Botón que acompaña a la respuesta: principio de la respuesta → (nombre de la url, texto)
LINKS = [
    ("Tocá «Publicar»", "create_listing", "Publicar un anuncio"),
    ("Tocá «Registrarse»", "signup", "Crear mi cuenta"),
    ("Para eliminar tu cuenta", "edit_profile", "Ir a Configuración"),
    ("Verificá tu identidad", "edit_profile", "Ir a Configuración"),
    ("En tu perfil", "edit_profile", "Ir a Configuración"),
    ("Entrá a «Mis anuncios»", "my_listings", "Ir a Mis anuncios"),
    ("Las fichas ✦", "my_listings", "Ir a Mis anuncios"),
    ("Nunca pagués", "safety_rules", "Ver consejos de seguridad"),
    ("Escribile al equipo", "help_center", "Centro de Ayuda"),
    ("Tocá el corazón", "favorites", "Ver mis favoritos"),
    ("Tus conversaciones", "inbox", "Ir a Mensajes"),
]


def guide() -> list[tuple[str, str]]:
    """[(patrón de la pregunta sin tildes, respuesta)]. Gana la primera que coincide."""
    boosts = ", ".join(f"{b['title']} ({b['cost']})" for b in credits.BOOSTS)
    if credits.payments_enabled():
        packs = ", ".join(f"{p['credits'] + p['bonus']} por US$ {p['usd']}" for p in credits.PACKS)
        buy = f"Las fichas se compran en «Mis fichas», con un solo pago: {packs}. La primera compra da el doble. Se puede pagar por transferencia bancaria en córdobas."
        pro = f"El plan PRO es opcional: US$ {settings.PAYPAL_PRO_PRICE} al mes, da {credits.PRO_MONTHLY} fichas cada mes y se cancela en Configuración → Plan y fichas."
    else:
        buy = "Por ahora no se pueden comprar fichas: los pagos todavía no están activados."
        pro = "El plan PRO todavía no se puede contratar: los pagos no están activados."
    return [
        (r"\b(que es|como funciona|para que sirve) (igualo|esta (app|pagina|web)|esto)\b",
         "IGUALO es un sitio de anuncios de Nicaragua para comprar y vender entre personas. Crear la cuenta y publicar es gratis. IGUALO no vende, no cobra las compras y no hace envíos."),
        (r"\b(elimin|borr|cerrar)\w* (mi |la )?cuenta\b",
         "Para eliminar tu cuenta entrá a Configuración → Cuenta y seguridad → «Eliminar cuenta» y confirmá. Se borra en el momento, con tus anuncios. Si no podés entrar, escribí por «Sugerencias»."),
        (r"\b(olvid|recuper|restablec|cambiar)\w* .*\b(contrasena|clave)\b|\bno puedo (entrar|iniciar)\b",
         "Si olvidaste la contraseña, tocá «¿Olvidaste tu contraseña?» al entrar y te llega un enlace al correo."),
        (r"\b(crear|abrir|hacer|hago|creo) .*\bcuenta\b|\bregistr(ar|o|arme)\b",
         f"Tocá «Registrarse». Es gratis y te regalamos {credits.SIGNUP_BONUS} fichas. Hay que tener 18 años, o de 15 a 17 con permiso de tu madre, padre o tutor."),
        (r"\b(verific\w*) .*\b(cuenta|perfil|identidad)\b|\bverificarme\b|\bperfil verificado\b",
         f"Verificá tu identidad con una selfie desde Configuración. Da más confianza a quien te compra y te regalamos {credits.WELCOME_BONUS} fichas."),
        (r"\b(editar|cambiar|modificar|pausar|quitar|borrar|eliminar|marcar) .*\b(anuncio|publicacion|vendido)\b|\bdonde (estan?|veo) mis? (anuncios?|publicacion\w*)\b",
         "Entrá a «Mis anuncios»: ahí podés editar, pausar, marcar como vendido o eliminar cada anuncio."),
        (r"\b(comprar|compro|cuestan?|valen?|precios? de|conseguir) .*\bfichas?\b", buy),
        (r"\b(destac|impuls|promocion|promov)\w*\b|\bvender (mas )?rapido\b|\bfichas?\b",
         f"Las fichas ✦ dan más visibilidad a tu anuncio y no vencen. En «Mis anuncios» tocá «✦ Impulsar». Costo en fichas: {boosts}."),
        (r"\b(plan )?pro\b.*\b(cuesta|precio|plan|sirve|incluye)\b|\bplan pro\b", pro),
        (r"\b(prohibid|permitid)\w*\b|\b(vender|publicar) ((un|una|mi|mis|el|la) )?(animal(es)?|perr[oa]s?|gat[oa]s?|mascotas?|armas?)\b",
         "Está prohibido publicar animales vivos (ni en adopción), armas, drogas, medicinas con receta, artículos robados o falsos y contenido sexual. Sí se permiten productos para mascotas."),
        (r"\b(como|donde) (\w+ )?(public|vend|anunci|sub)\w*\b|\bquiero (vender|publicar|anunciar)\b|\b(cuanto cuesta|cobran por) (publicar|vender)\b",
         "Tocá «Publicar», poné fotos, título y precio, y listo. Es gratis."),
        (r"\b(estaf|segur[oa] comprar|confiable|fraude|enganar)\w*\b|\bes seguro\b",
         "Nunca pagués por adelantado, ni un «apartado». Quedá en un lugar público, revisá el producto antes de pagar y desconfiá si el precio es demasiado bajo. Si te estafaron, reportá el anuncio y denunciá a la Policía."),
        (r"\b(cambi|edit|pon|actualiz|sub)\w* .*\b(foto|nombre|telefono|numero|correo)\b.*\b(perfil|cuenta)\b|\b(editar|cambiar|completar) (mi |el )?perfil\b",
         "En tu perfil podés cambiar la foto, el nombre, el teléfono y la ubicación: está en Configuración. Un perfil completo da más confianza."),
        (r"\bfavoritos?\b|\bguard(ar|o) .*\b(anuncio|producto)s?\b",
         "Tocá el corazón de un anuncio para guardarlo. Los encontrás todos en Favoritos."),
        (r"\b(donde|como) .*\bmis? (mensajes?|chats?|conversacion\w*)\b",
         "Tus conversaciones con compradores y vendedores están en Mensajes, en el menú."),
        (r"\breport(ar|o)\b|\bdenunciar?\b",
         "Abrí el anuncio o el perfil y tocá «Reportar». El equipo de IGUALO revisa cada reporte."),
        (r"\b(envios?|entregas?|delivery|mandan|envian)\b",
         "IGUALO no hace envíos: la entrega la acordás con cada vendedor. Escribile desde el anuncio y preguntale."),
        (r"\b(garantia|devoluci\w+|devolver|reembolso)\b",
         "IGUALO no da garantía ni devoluciones de lo que compran los usuarios: es un trato directo con el vendedor. Preguntale antes y revisá todo antes de pagar."),
        (r"\b(como|donde|formas? de|metodos? de) (se )?(pag(o|a|ar)|pagos?)\b|\baceptan (tarjeta|efectivo|transferencia)\b",
         "El pago lo acordás con el vendedor: efectivo, transferencia o lo que prefieran. IGUALO no recibe ese dinero. Pagá solo cuando tengás el producto en la mano."),
        (r"\b(como|donde) (\w+ )?(contact|escrib|habl|llam)\w*\b.*\bvendedor\b|\bcontactar (al|un) vendedor\b|\bcomo (compro|comprar|se compra)\b",
         "Abrí el anuncio y escribile al vendedor por el chat de IGUALO o por WhatsApp. Acordás con él el pago y la entrega."),
        (r"\b(activ|desactiv|quit|apag|pon)\w* .*\bnotific\w*\b|\bnotific\w* .*\b(celular|telefono|iphone|navegador)\b",
         "En Configuración → Cuenta y seguridad, tocá «Activar» o «Desactivar» en Notificaciones. Ahí también podés apagar solo las publicaciones nuevas. En iPhone, primero agregá IGUALO a la pantalla de inicio con Compartir → «Agregar a inicio»."),
        (r"\b(alertas?|avis(a|e)(me|n)|notific\w*)\b",
         "En Explorar, buscá algo y tocá «Avisarme» para saber cuando publiquen algo así. También podés pedir aviso si baja el precio desde el anuncio."),
        (r"\b(soporte|contactar?(los)?|hablar con (alguien|ustedes)|atencion al cliente|sugerencias?|error|falla)\b",
         "Escribile al equipo desde el botón «Sugerencias» del menú o desde Soporte. En el Centro de Ayuda hay más respuestas."),
    ]


def find(text: str) -> dict | None:
    """Respuesta del chat, con su botón si lo hay. `text` sin tildes ni signos y en minúsculas."""
    reply = next((reply for rx, reply in guide() if re.search(rx, text)), None)
    if not reply:
        return None
    link = next(((name, label) for start, name, label in LINKS if reply.startswith(start)), None)
    return {"message": reply, **({"url_alt": reverse(link[0]), "label_alt": link[1]} if link else {})}


def as_text() -> str:
    return "\n".join(f"- {reply}" for _, reply in guide())
