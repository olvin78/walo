"""
Biblioteca de música para las historias: canciones reales con licencia libre
(CC0 / CC BY) de artistas independientes en Jamendo, buscadas vía Openverse.

Guarda un fragmento de ~50 s de cada canción (recortado en fotogramas MP3
completos, sin ffmpeg) y su portada en MEDIA_ROOT/story_music/, junto con
library.json (título, artista, estilo, licencia y enlace a la obra original,
para poder dar crédito al artista como exige CC BY).

    python manage.py story_music            # crea la biblioteca (o añade lo que falte)
    python manage.py story_music --reset    # la borra y la vuelve a crear
"""
import io
import json
import os
import shutil
import time

import requests
from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils.text import slugify
from PIL import Image

API = "https://api.openverse.org/v1/audio/"
UA = {"User-Agent": "igualo-story-music/1.0 (development script)"}
OUT = os.path.join(settings.MEDIA_ROOT, "story_music")
LIBRARY = os.path.join(OUT, "library.json")

# (estilo visible, búsqueda, cuántas)
MOODS = [
    ("Pop", "happy pop", 4),
    ("Latino", "latin", 4),
    ("Tropical", "reggae", 3),
    ("Tropical", "summer", 4),
    ("Chill", "chill", 4),
    ("Chill", "lounge", 5),
    ("Alegre", "ukulele", 3),
    ("Acústico", "acoustic guitar", 4),
    ("Bossa", "bossa nova", 3),
    ("Electrónica", "electronic dance", 4),
    ("Romántica", "romantic", 3),
]
SKIP_WORDS = ("master", "group ", "demo", "remix contest", "test")
BAD_GENRES = {"classical", "gothic", "metal", "industrial", "noise", "experimental",
              "progressiverock", "hardrock", "punk", "darkwave", "horror", "soundtrack"}
CLIP_SECONDS = 50

# --- MP3 (MPEG-1/2 Layer III) -------------------------------------------------
BITRATES = {  # kbps, índice 1..14
    1: [32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],   # MPEG-1
    2: [8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160],       # MPEG-2/2.5
}
RATES = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def _frame(buf, i):
    """Devuelve (longitud, bitrate_kbps) si en buf[i] empieza un fotograma MP3 válido."""
    if i + 4 > len(buf) or buf[i] != 0xFF or (buf[i + 1] & 0xE0) != 0xE0:
        return None
    version = (buf[i + 1] >> 3) & 0x03          # 3=MPEG1, 2=MPEG2, 0=MPEG2.5
    layer = (buf[i + 1] >> 1) & 0x03            # 1=Layer III
    br_idx = (buf[i + 2] >> 4) & 0x0F
    sr_idx = (buf[i + 2] >> 2) & 0x03
    pad = (buf[i + 2] >> 1) & 0x01
    if version == 1 or layer != 1 or br_idx in (0, 15) or sr_idx == 3:
        return None
    kbps = BITRATES[1 if version == 3 else 2][br_idx - 1]
    rate = RATES[version][sr_idx]
    coef = 144 if version == 3 else 72
    length = coef * kbps * 1000 // rate + pad
    return (length, kbps) if length > 20 else None


def clean_mp3_slice(buf):
    """Recorta buf para que empiece y termine en fotogramas completos."""
    for i in range(min(len(buf) - 4, 200_000)):
        f = _frame(buf, i)
        if not f:
            continue
        # Confirmar con 3 fotogramas encadenados para no confundir datos con cabecera
        j, ok = i, True
        for _ in range(3):
            g = _frame(buf, j)
            if not g:
                ok = False
                break
            j += g[0]
        if not ok:
            continue
        end = i
        while True:
            g = _frame(buf, end)
            if not g or end + g[0] > len(buf):
                break
            end += g[0]
        return buf[i:end], f[1]
    return None, 0


class Command(BaseCommand):
    help = "Descarga una biblioteca de música CC (Jamendo vía Openverse) para las historias."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true")

    def handle(self, *args, **opts):
        if opts["reset"] and os.path.isdir(OUT):
            shutil.rmtree(OUT)
        os.makedirs(OUT, exist_ok=True)
        library = []
        if os.path.exists(LIBRARY):
            with open(LIBRARY, encoding="utf-8") as f:
                library = json.load(f)
        have = {t["source_id"] for t in library}

        for mood, query, want in MOODS:
            current = sum(1 for t in library if t["mood"] == mood)
            if current >= want:
                continue
            results = self._search(query)
            for it in results:
                if current >= want:
                    break
                if it["id"] in have:
                    continue
                title = it.get("title") or ""
                if any(ord(ch) > 0x24F for ch in title) or any(w in title.lower() for w in SKIP_WORDS):
                    continue  # títulos en otros alfabetos o con pinta de pista de trabajo
                genres = set(it.get("genres") or [])
                dur = (it.get("duration") or 0) / 1000
                if genres & BAD_GENRES or not (90 <= dur <= 420) or it.get("mature"):
                    continue
                track = self._download(it, mood, dur)
                if not track:
                    continue
                library.append(track)
                have.add(it["id"])
                current += 1
                self.stdout.write(f"♫ [{mood}] {track['title']} — {track['artist']} ({track['license']})")
                with open(LIBRARY, "w", encoding="utf-8") as f:
                    json.dump(library, f, ensure_ascii=False, indent=1)
            time.sleep(3)

        self.stdout.write(self.style.SUCCESS(f"Biblioteca lista: {len(library)} canciones en {OUT}"))

    # ------------------------------------------------------------------
    def _search(self, query):
        for attempt in range(3):
            try:
                r = requests.get(API, params={
                    "q": query, "license": "cc0,by", "category": "music",
                    "source": "jamendo", "page_size": 20, "mature": "false",
                }, headers=UA, timeout=30)
            except requests.RequestException:
                return []
            if r.status_code == 429:
                self.stdout.write("  límite de la API; esperando 60 s…")
                time.sleep(60)
                continue
            return r.json().get("results", []) if r.status_code == 200 else []
        return []

    def _download(self, it, mood, duration):
        url = it.get("url")
        if not url:
            return None
        try:
            head = requests.get(url, headers=dict(UA, Range="bytes=0-0"), timeout=30)
            total = int((head.headers.get("Content-Range") or "/0").split("/")[-1] or 0)
        except (requests.RequestException, ValueError):
            return None
        if total < 500_000:
            return None
        kbps_guess = max(96, int(total * 8 / max(duration, 1) / 1000))
        want = int(kbps_guess * 1000 / 8 * (CLIP_SECONDS + 2))
        start = int(total * 0.28)                      # saltar la intro, ir al "estribillo"
        end = min(total - 1, start + want)
        try:
            r = requests.get(url, headers=dict(UA, Range=f"bytes={start}-{end}"), timeout=60)
            if r.status_code not in (200, 206) or not r.headers.get("Content-Type", "").startswith("audio"):
                return None
        except requests.RequestException:
            return None
        clip, kbps = clean_mp3_slice(r.content)
        if not clip or len(clip) < 200_000:
            return None

        slug = slugify(f"{it.get('creator') or ''}-{it.get('title') or ''}")[:60] or it["id"][:12]
        audio_name = f"{slug}.mp3"
        with open(os.path.join(OUT, audio_name), "wb") as f:
            f.write(clip)

        cover_name = ""
        thumb = it.get("thumbnail")
        if thumb:
            try:
                t = requests.get(thumb, headers=UA, timeout=30)
                img = Image.open(io.BytesIO(t.content)).convert("RGB")
                img.thumbnail((240, 240))
                cover_name = f"{slug}.jpg"
                img.save(os.path.join(OUT, cover_name), "JPEG", quality=82)
            except Exception:
                cover_name = ""

        base = settings.MEDIA_URL.rstrip("/") + "/story_music/"
        return {
            "source_id": it["id"],
            "title": (it.get("title") or "Sin título").strip()[:80],
            "artist": (it.get("creator") or "Artista independiente").strip()[:60],
            "mood": mood,
            "url": base + audio_name,
            "cover": base + cover_name if cover_name else "",
            "seconds": round(len(clip) * 8 / (kbps * 1000)),
            "license": (it.get("license") or "").upper(),
            "license_url": it.get("license_url") or "",
            "page": it.get("foreign_landing_url") or "",
        }
