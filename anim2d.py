"""Motor de animación 2D automática del panel «Estudio de video».

Estilo de la muestra que Claude hizo para Jesus («Pipeline de video con
IA»): lienzo nativo 1080x1920, dibujo vectorial plano con contorno oscuro
grueso y colores saturados. El protagonista es el objeto del tema con
cara, brazos y piernas (una gota, un cerebro, el sol...), con squash &
stretch, parpadeo, rebote de entrada y expresiones. Fondo degradado por
tema con óvalos en movimiento y suelo ondulado, zoom lento por escena y
subtítulos grandes arriba con la palabra actual en pastilla amarilla.
Tipos de escena: protagonista, multitud, contador (número que cuenta),
tarjetas (pasos/meses que se revelan) y familia.

Todo se dibuja con Pillow en un solo proceso, sin numpy ni degradados
caros: los fondos se cachean y los subtítulos se pre-dibujan por palabra.
Pensado para instancias pequeñas (512 MB, p. ej. Render Free).

Una escena es un dict con: narracion, fondo, expresion, pose,
protagonista, tipo_escena, numero, tarjetas y palabra_clave (opcionales).
Compatibilidad: los guiones anteriores con objeto/palabra_clave y las
expresiones calm/wow/worry/dizzy/relief siguen funcionando; "objeto"
pasa a ser el protagonista. Los valores válidos están en
common.CATALOGO_2D; cualquier otro se corrige a uno por defecto.
"""
import math
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from common import normalizar_escena_2d as normalizar

W, H, FPS = 1080, 1920, 30
LW, LH, S = 540, 960, 2          # coordenadas lógicas (mitad) x S = nativo
INK = (45, 12, 35)               # contorno oscuro de la muestra
AMARILLO = (255, 214, 50)
CREMA = (255, 246, 230)

# ----------------------------------------------------------------- fuentes
_FONT_PATHS = [
    Path(__file__).resolve().parent / "fonts" / "NotoSans-Bold.ttf",
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
]
_font_cache = {}


def _font_embebida():
    """Decodifica la fuente incluida en font_data.py a /tmp (una vez)."""
    destino = Path("/tmp/NotoSans-Bold.ttf")
    if not destino.exists():
        import base64
        from font_data import FONT_B64
        destino.write_bytes(base64.b64decode(FONT_B64))
    return destino


def font(size):
    """Fuente en tamaño lógico (se dibuja al doble, nativo)."""
    size = max(9, int(round(size)))
    if size not in _font_cache:
        if len(_font_cache) > 48:
            _font_cache.clear()
        f = None
        for p in _FONT_PATHS:
            if p.exists():
                try:
                    f = ImageFont.truetype(str(p), size * S)
                    break
                except Exception:
                    f = None
        if f is None:
            try:
                f = ImageFont.truetype(str(_font_embebida()), size * S)
            except Exception:
                f = None
        _font_cache[size] = f or ImageFont.load_default()
    return _font_cache[size]


# -------------------------------------------------------------- utilidades
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def seg(t, a, b):
    return clamp((t - a) / (b - a)) if b > a else 1.0


def ease(k):                     # entrada con rebote, como la muestra
    k = clamp(k)
    c = 1.9
    return 1 + (c + 1) * (k - 1) ** 3 + c * (k - 1) ** 2


def ease_out(k):
    return 1 - (1 - clamp(k)) ** 3


def mix(c1, c2, k):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * k) for i in range(3))


def apagar(color, k=0.45):       # color viejo/apagado hacia gris cálido
    return mix(color, (150, 128, 122), k)


def _b(box):
    return [v * S for v in box]


def _p(pts):
    return [(x * S, y * S) for x, y in pts]


def linea(d, pts, fill=INK, w=7):
    d.line(_p(pts), fill=fill, width=max(2, int(round(w * S))), joint="curve")


def elipse(d, box, **kw):
    if "width" in kw:
        kw["width"] = max(1, int(round(kw["width"] * S)))
    d.ellipse(_b(box), **kw)


def circulo(d, cx, cy, r, **kw):
    elipse(d, [cx - r, cy - r, cx + r, cy + r], **kw)


def poligono(d, pts, **kw):
    d.polygon(_p(pts), **kw)


def rect_redondo(d, box, r, **kw):
    if "width" in kw:
        kw["width"] = max(1, int(round(kw["width"] * S)))
    d.rounded_rectangle(_b(box), radius=int(r * S), **kw)


def arco(d, box, a1, a2, fill=INK, w=7):
    d.arc(_b(box), a1, a2, fill=fill, width=max(2, int(round(w * S))))


def texto(d, xy, s, size, fill=(255, 255, 255), anchor="mm", stroke=0):
    d.text((xy[0] * S, xy[1] * S), s, font=font(size), fill=fill,
           anchor=anchor, stroke_width=int(stroke * S),
           stroke_fill=INK if stroke else None)


def ancho_texto(d, s, size):
    return d.textlength(s, font=font(size)) / S


# ------------------------------------------------------------------ fondos
# tema: (arriba, abajo, decoración, suelo)
TEMAS = {
    "rojo":    ((105, 18, 60), (255, 135, 135), (190, 50, 85), (178, 38, 78)),
    "azul":    ((20, 45, 105), (80, 120, 220), (45, 70, 160), (28, 62, 150)),
    "naranja": ((95, 45, 20), (240, 170, 70), (150, 80, 35), (166, 92, 34)),
    "morado":  ((58, 22, 110), (150, 80, 220), (96, 52, 170), (84, 40, 150)),
    "verde":   ((12, 84, 62), (92, 205, 140), (24, 120, 88), (18, 110, 78)),
    "rosa":    ((122, 26, 92), (255, 140, 190), (180, 62, 130), (196, 72, 138)),
    "noche":   ((16, 18, 58), (52, 62, 140), (40, 48, 110), (26, 32, 92)),
    "turquesa": ((8, 84, 104), (70, 200, 205), (16, 128, 150), (12, 116, 140)),
}
_bg_cache = {}


def _fondo_base(tema):
    if tema not in _bg_cache:
        if len(_bg_cache) >= 3:  # cada fondo pesa ~6 MB
            _bg_cache.clear()
        arriba, abajo, _dec, _suelo = TEMAS[tema]
        col = Image.new("RGB", (1, H))
        col.putdata([mix(arriba, abajo, y / H) for y in range(H)])
        _bg_cache[tema] = col.resize((W, H))
    return _bg_cache[tema].copy()


def fondo(t, tema):
    """Degradado del tema + óvalos en movimiento + suelo ondulado."""
    im = _fondo_base(tema)
    d = ImageDraw.Draw(im)
    _a, _b2, decor, suelo = TEMAS[tema]
    for i in range(12):
        x = (i * 137 + t * (25 + i * 3)) % 640 - 50
        y = (i * 211) % 760 + 80
        elipse(d, [x, y, x + 34, y + 22], outline=decor, width=2)
    if tema == "noche":
        for i in range(26):
            x = (i * 173 + 40) % 540
            y = (i * 97 + 30) % 620
            r = 2.2 + (i % 3)
            circulo(d, x, y, r, fill=(255, 240, 170))
    pts = [(x, 800 + 18 * math.sin(x / 70 + t * 2)) for x in range(0, 561, 20)]
    poligono(d, pts + [(LW, LH), (0, LH)], fill=suelo)
    return im, d


# --------------------------------------------------------------- subtítulos
def word_times(text, duration):
    """Tiempos por palabra según su peso (largo + 2) en la escena."""
    words = text.split()
    if not words:
        return []
    weights = [len(w) + 2 for w in words]
    total = sum(weights)
    out, t = [], 0.0
    util = max(0.5, duration - 0.15)
    for w, wt in zip(words, weights):
        d = util * wt / total
        out.append((t, t + d, w))
        t += d
    return out


_sub_cache = {}


def _sub_strip(text, active):
    """Subtítulo completo pre-dibujado (como la muestra), por palabra activa."""
    key = (text, active)
    strip = _sub_cache.get(key)
    if strip is not None:
        return strip
    words = text.split()
    strip = Image.new("RGBA", (W, 440), (0, 0, 0, 0))
    d = ImageDraw.Draw(strip)
    size = 38
    while size > 26:
        lineas, actual = [], []
        for i, wd in enumerate(words):
            prueba = " ".join(words[j] for j in actual + [i])
            if actual and ancho_texto(d, prueba, size) > 480:
                lineas.append(actual)
                actual = [i]
            else:
                actual.append(i)
        if actual:
            lineas.append(actual)
        if len(lineas) <= 3:
            break
        size -= 3
    espacio = ancho_texto(d, " ", size)
    for n, linea_idx in enumerate(lineas[:3]):
        total = sum(ancho_texto(d, words[i], size) for i in linea_idx)
        total += espacio * (len(linea_idx) - 1)
        x, y = (LW - total) / 2, 55 + n * 52
        for i in linea_idx:
            wl = ancho_texto(d, words[i], size)
            if i == active:
                rect_redondo(d, [x - 6, y - 3, x + wl + 6, y + 46], 9,
                             fill=AMARILLO + (255,))
                texto(d, (x, y), words[i], size, fill=INK, anchor="la")
            else:
                texto(d, (x, y), words[i], size, fill=(255, 255, 255),
                      anchor="la", stroke=3)
            x += wl + espacio
    if len(_sub_cache) > 16:  # cada tira pesa ~2 MB: caché pequeña
        _sub_cache.clear()
    _sub_cache[key] = strip
    return strip


def subtitulos(im, t, words, text):
    if not words:
        return
    idx = len(words) - 1
    for i, (a, b, _w) in enumerate(words):
        if a <= t < b:
            idx = i
            break
    im.paste(_sub_strip(text, idx), (0, 40), _sub_strip(text, idx))


# ----------------------------------------------------------------- tarjetas
def tarjeta(d, box, s, size=52, fill=CREMA, tc=INK, etiqueta=""):
    x1, y1, x2, y2 = box
    if etiqueta:
        texto(d, ((x1 + x2) / 2, y1 - 16), etiqueta, 20,
              fill=(255, 255, 255), stroke=2)
    rect_redondo(d, box, 18, fill=fill, outline=INK, width=2.5)
    # Ajusta el tamaño para que el texto quepa en una o dos líneas.
    while size > 17 and ancho_texto(d, s, size) > (x2 - x1) - 16:
        palabras = s.split()
        if len(palabras) > 1 and size <= 34:
            mitad = (len(palabras) + 1) // 2
            l1, l2 = " ".join(palabras[:mitad]), " ".join(palabras[mitad:])
            if max(ancho_texto(d, l1, size), ancho_texto(d, l2, size)) <= (x2 - x1) - 14:
                cy = (y1 + y2) / 2
                texto(d, ((x1 + x2) / 2, cy - size * .58), l1, size, fill=tc)
                texto(d, ((x1 + x2) / 2, cy + size * .58), l2, size, fill=tc)
                return
        size -= 3
    texto(d, ((x1 + x2) / 2, (y1 + y2) / 2), s, size, fill=tc)


def formato_numero(n):
    return f"{n:,}".replace(",", ".")


# ------------------------------------------------------------ cara y cuerpo
def cara(d, cx, cy, r, t, expr="feliz", fase=0.0):
    """Cara del protagonista: ojos grandes, parpadeo y expresión."""
    viejo = expr == "viejo"
    if viejo:
        expr = "triste"
    w = max(2.2, r * .07)
    parpadeo = ((t + fase) % 2.3) < .13 and expr in ("feliz", "preocupado")
    for side in (-1, 1):
        ex, ey = cx + side * r * .34, cy - r * .12
        if expr == "estornudo":            # ojos apretados > <
            linea(d, [(ex - r * .2, ey - r * .14), (ex - side * r * .16, ey),
                      (ex - r * .2, ey + r * .14)], w=w)
        elif expr == "alivio" or parpadeo:  # ojos cerrados contentos
            arco(d, [ex - r * .2, ey - r * .16, ex + r * .2, ey + r * .2],
                 200, 340, w=w)
        elif expr == "mareado":
            for k in (-1, 1):
                linea(d, [(ex - r * .15, ey + k * r * .15),
                          (ex + r * .15, ey - k * r * .15)], w=w * .85)
        else:
            elipse(d, [ex - r * .23, ey - r * .27, ex + r * .23, ey + r * .27],
                   fill=(255, 255, 255), outline=INK, width=w * .55)
            lx = ex + math.sin(t * 2 + fase) * r * .06
            ly = ey + (r * .05 if expr == "triste" else 0)
            circulo(d, lx, ly, r * .125, fill=INK)
            circulo(d, lx - r * .045, ly - r * .05, r * .04,
                    fill=(255, 255, 255))
        # cejas
        by = ey - r * .42
        if viejo:
            linea(d, [(ex - r * .25, by + r * .04), (ex + r * .25, by - r * .03)],
                  fill=(255, 255, 255), w=w * 1.15)
        elif expr == "sorpresa":
            arco(d, [ex - r * .2, by - r * .12, ex + r * .2, by + r * .14],
                 200, 340, w=w * .8)
        elif expr in ("triste", "preocupado"):
            linea(d, [(ex - side * r * .2, by - r * .1),
                      (ex + side * r * .2, by + r * .06)], w=w * .85)
        elif expr == "estornudo":
            linea(d, [(ex - r * .2, by + r * .08), (ex + r * .2, by + r * .02)],
                  w=w * .85)
    # mejillas
    for side in (-1, 1):
        elipse(d, [cx + side * r * .52 - r * .13, cy + r * .16,
                   cx + side * r * .52 + r * .13, cy + r * .34],
               fill=(255, 150, 165))
    # boca
    if expr == "sorpresa":
        elipse(d, [cx - r * .12, cy + r * .3, cx + r * .12, cy + r * .6],
               fill=INK)
    elif expr == "estornudo":
        elipse(d, [cx - r * .17, cy + r * .28, cx + r * .17, cy + r * .66],
               fill=(120, 30, 45), outline=INK, width=w * .7)
        elipse(d, [cx - r * .1, cy + r * .5, cx + r * .1, cy + r * .66],
               fill=(255, 130, 150))
    elif expr == "triste":
        arco(d, [cx - r * .25, cy + r * .42, cx + r * .25, cy + r * .78],
             200, 340, w=w)
    elif expr in ("preocupado", "mareado"):
        pts = [(cx - r * .24 + i * r * .12,
                cy + r * .48 + (r * .07 if i % 2 else -r * .02))
               for i in range(5)]
        linea(d, pts, w=w * .85)
    else:                                   # feliz / alivio
        d.chord(_b([cx - r * .3, cy + r * .08, cx + r * .3, cy + r * .56]),
                10, 170, fill=INK)
        elipse(d, [cx - r * .16, cy + r * .34, cx + r * .16, cy + r * .55],
               fill=(255, 130, 150))


def _manos(pose, t, r):
    """Posición de manos (relativa al centro, en unidades de r)."""
    swing = math.sin(t * 2.6) * .13
    tabla = {
        "stand":   ((-1.42, -.12 + swing), (1.42, -.12 - swing)),
        "walk":    ((-1.42, -.12 - swing * 2), (1.42, -.12 + swing * 2)),
        "hop":     ((-1.5, -.75), (1.5, -.75)),
        "point":   ((-1.42, -.1), (1.62, -1.05)),
        "shrug":   ((-1.55, -.85), (1.55, -.85)),
        "hold":    ((-.32, .62), (.32, .62)),
        "hug":     ((.78, .18), (-.78, .18)),
        "stretch": ((-1.35, -1.45), (1.35, -1.45)),
        "cover":   ((-1.42, -.1), (.18, .42)),
        "think":   ((-1.42, -.1), (.42, .38)),
        "wave":    ((-1.42, -.1), (1.5, -1.25 + math.sin(t * 9) * .18)),
        "press":   ((-1.42, -.1), (1.7, .05)),
    }
    return tabla.get(pose, tabla["stand"])


_POSES_FRENTE = {"hold", "hug", "cover", "think"}


def extremidades(d, cx, cy, r, t, pose, expr, fase=0.0, frente=False,
                 color_brazo=INK, sombra=(80, 30, 60)):
    """Piernas, sombra y brazos. frente=True dibuja solo brazos delanteros."""
    w = max(2.2, r * .07)
    if not frente:
        elipse(d, [cx - r * .8, cy + r * 1.26, cx + r * .8, cy + r * 1.46],
               fill=sombra)
        for side in (-1, 1):
            paso = math.sin(t * 7 + fase) * r * .3 if pose == "walk" else 0
            salto = -r * .22 if pose == "hop" else 0
            fx = cx + side * r * .45 + (paso if side < 0 else -paso)
            fy = cy + r * 1.34 + salto + (abs(paso) * .3 if pose == "walk" else 0)
            linea(d, [(cx + side * r * .35, cy + r * .78), (fx, fy)], w=w)
            elipse(d, [fx - r * .2, fy - r * .05, fx + r * .24, fy + r * .11],
                   fill=INK)
    if (pose in _POSES_FRENTE) != frente:
        return
    for side, (hx, hy) in zip((-1, 1), _manos(pose, t + fase, r)):
        linea(d, [(cx + side * r * .88, cy + r * .18),
                  (cx + hx * r, cy + hy * r)], fill=color_brazo, w=w)
        circulo(d, cx + hx * r, cy + hy * r, r * .11, fill=color_brazo)
    if expr == "viejo" and not frente:      # bastón
        linea(d, [(cx + r * 1.42, cy - r * .12), (cx + r * 1.42, cy + r * 1.36)],
              fill=(235, 180, 110), w=w * 1.8)


def nube_estornudo(d, cx, cy, r, t):
    """Nube de estornudo con gotitas, crece y se disipa en ciclo."""
    k = (t % 1.6) / 1.6
    if k > .55:
        return
    esc = ease_out(k / .3) if k < .3 else 1 - (k - .3) / .25
    bx, by = cx + r * .68 + k * r * .55, cy + r * .42
    for dx, dy, rr in ((0, 0, .34), (.34, -.16, .26), (.3, .2, .24),
                       (-.28, .14, .22)):
        circulo(d, bx + dx * r * esc, by + dy * r * esc, rr * r * esc,
                fill=(255, 255, 255), outline=INK, width=max(1.6, r * .035))
    for i in range(6):
        ang = -0.9 + i * .36
        dist = r * (.55 + k * .8)
        circulo(d, bx + math.cos(ang) * dist, by + math.sin(ang) * dist,
                r * .045, fill=(170, 225, 255))


# ------------------------------------------------------- cuerpos protagonistas
def _cuerpo(d, tipo, cx, cy, rx, ry, t, expr, fase):
    """Dibuja el cuerpo plano del protagonista; devuelve (cara_cx, cara_cy, r)."""
    viejo = expr == "viejo"
    w = max(2.2, rx * .07)

    def col(c):
        return apagar(c) if viejo else c

    if tipo == "gota":
        c = col((232, 42, 70))
        poligono(d, [(cx, cy - ry * 1.65), (cx - rx * .83, cy - ry * .5),
                     (cx + rx * .83, cy - ry * .5)], fill=c)
        elipse(d, [cx - rx, cy - ry, cx + rx, cy + ry], fill=c,
               outline=INK, width=w)
        linea(d, [(cx - rx * .82, cy - ry * .52), (cx, cy - ry * 1.65),
                  (cx + rx * .82, cy - ry * .52)], w=w)
        elipse(d, [cx - rx * .68, cy - ry * .55, cx - rx * .45, cy - ry * .2],
               fill=(255, 150, 165))
        return cx, cy, rx
    if tipo == "corazon":
        c = col((240, 60, 95))
        pulso = 1 + .05 * math.sin(t * 6 + fase)
        rx, ry = rx * pulso, ry * pulso
        circulo(d, cx - rx * .48, cy - ry * .42, rx * .56, fill=c)
        circulo(d, cx + rx * .48, cy - ry * .42, rx * .56, fill=c)
        poligono(d, [(cx - rx * .98, cy - ry * .18), (cx + rx * .98, cy - ry * .18),
                     (cx, cy + ry * 1.05)], fill=c)
        arco(d, [cx - rx * 1.04, cy - ry * .98, cx - rx * .02, cy + ry * .12],
             130, 300, w=w)
        arco(d, [cx + rx * .02, cy - ry * .98, cx + rx * 1.04, cy + ry * .12],
             240, 50, w=w)
        linea(d, [(cx - rx * .98, cy - ry * .16), (cx, cy + ry * 1.05),
                  (cx + rx * .98, cy - ry * .16)], w=w)
        elipse(d, [cx - rx * .72, cy - ry * .72, cx - rx * .42, cy - ry * .42],
               fill=(255, 170, 190))
        return cx, cy - ry * .18, rx * .92
    if tipo == "cerebro":
        c = col((255, 150, 180))
        for dx, dy, rr in ((-.55, -.35, .58), (0, -.62, .66), (.55, -.35, .58),
                           (-.68, .18, .55), (.68, .18, .55), (-.3, .42, .58),
                           (.3, .42, .58), (0, -.05, .72)):
            circulo(d, cx + dx * rx, cy + dy * ry, rr * rx, fill=c,
                    outline=INK, width=w * .8)
        circulo(d, cx, cy - ry * .05, rx * .62, fill=c)
        for dx, dy in ((-.52, -.62), (.48, -.66), (-.78, -.08), (.78, -.02)):
            arco(d, [cx + dx * rx - rx * .22, cy + dy * ry - ry * .18,
                     cx + dx * rx + rx * .22, cy + dy * ry + ry * .18],
                 20, 300, fill=col((214, 92, 130)), w=w * .75)
        return cx, cy + ry * .08, rx * .9
    if tipo == "sol":
        c = col((255, 196, 40))
        for i in range(12):
            ang = i * math.pi / 6 + t * .35
            linea(d, [(cx + math.cos(ang) * rx * 1.08,
                       cy + math.sin(ang) * ry * 1.08),
                      (cx + math.cos(ang) * rx * 1.38,
                       cy + math.sin(ang) * ry * 1.38)],
                  fill=col((255, 150, 40)), w=w * 1.7)
        circulo(d, cx, cy, rx, fill=c, outline=INK, width=w)
        elipse(d, [cx - rx * .66, cy - ry * .66, cx - rx * .34, cy - ry * .38],
               fill=(255, 232, 150))
        return cx, cy, rx
    if tipo == "reloj":
        circulo(d, cx, cy, rx, fill=col((255, 250, 238)), outline=INK, width=w)
        circulo(d, cx, cy, rx * .86, outline=col((90, 140, 240)), width=w * .8)
        for i in range(12):
            ang = i * math.pi / 6
            linea(d, [(cx + math.sin(ang) * rx * .72, cy - math.cos(ang) * ry * .72),
                      (cx + math.sin(ang) * rx * .82, cy - math.cos(ang) * ry * .82)],
                  w=w * .7)
        for ang, largo, color in ((t * 1.2, .78, (240, 70, 90)),
                                  (t * .1 + 2.2, .52, INK)):
            linea(d, [(cx, cy), (cx + math.sin(ang) * rx * largo,
                                 cy - math.cos(ang) * ry * largo)],
                  fill=color, w=w * .9)
        return cx, cy + ry * .4, rx * .7
    if tipo == "telefono":
        c = col((70, 90, 220))
        rect_redondo(d, [cx - rx * .68, cy - ry * 1.08, cx + rx * .68, cy + ry * 1.08],
                     rx * .22, fill=c, outline=INK, width=w)
        rect_redondo(d, [cx - rx * .54, cy - ry * .86, cx + rx * .54, cy + ry * .78],
                     rx * .12, fill=col((190, 235, 255)))
        linea(d, [(cx - rx * .18, cy - ry * .97), (cx + rx * .18, cy - ry * .97)],
              w=w * .8)
        circulo(d, cx, cy + ry * .93, rx * .09, fill=(255, 255, 255))
        for i, color in enumerate(((255, 110, 140), (255, 205, 70), (90, 220, 150))):
            circulo(d, cx - rx * .34 + i * rx * .34, cy + ry * .58, rx * .11,
                    fill=color, outline=INK, width=w * .45)
        return cx, cy - ry * .18, rx * .8
    if tipo == "lupa":
        linea(d, [(cx + rx * .62, cy + ry * .62), (cx + rx * 1.25, cy + ry * 1.25)],
              fill=col((150, 95, 55)), w=w * 2.6)
        circulo(d, cx, cy, rx, fill=col((205, 240, 255)), outline=INK, width=w * 1.5)
        arco(d, [cx - rx * .72, cy - ry * .72, cx + rx * .1, cy + ry * .1],
             110, 210, fill=(255, 255, 255), w=w * 1.1)
        return cx, cy, rx * .92
    if tipo == "puerta":
        abre = .25 + .75 * seg(math.sin(t * .9 + fase), -1, 1)
        rect_redondo(d, [cx - rx * .78, cy - ry * 1.25, cx + rx * .78, cy + ry * 1.1],
                     rx * .14, fill=col((255, 214, 130)), outline=INK, width=w)
        poligono(d, [(cx - rx * .62, cy - ry * 1.1), (cx + rx * .62, cy - ry * 1.1),
                     (cx + rx * .62, cy + ry * .95), (cx - rx * .62, cy + ry * .95)],
                 fill=col((255, 240, 190)))
        borde = cx - rx * .62 + rx * 1.24 * (1 - abre * .72)
        poligono(d, [(cx - rx * .62, cy - ry * 1.1), (borde, cy - ry * .92),
                     (borde, cy + ry * .8), (cx - rx * .62, cy + ry * .95)],
                 fill=col((255, 150, 85)), outline=INK)
        linea(d, [(cx - rx * .62, cy - ry * 1.1), (borde, cy - ry * .92),
                  (borde, cy + ry * .8), (cx - rx * .62, cy + ry * .95),
                  (cx - rx * .62, cy - ry * 1.1)], w=w * .8)
        circulo(d, borde - rx * .14, cy, rx * .09, fill=AMARILLO, outline=INK,
                width=w * .5)
        return cx + rx * .18, cy - ry * .25, rx * .72
    if tipo == "cebolla":
        c = col((196, 130, 220))
        for ang in (-.5, 0, .5):
            linea(d, [(cx, cy - ry * .95),
                      (cx + math.sin(ang) * rx * .55, cy - ry * 1.5)],
                  fill=col((70, 190, 110)), w=w * 1.2)
        poligono(d, [(cx, cy - ry * 1.12), (cx - rx * .8, cy - ry * .35),
                     (cx + rx * .8, cy - ry * .35)], fill=c)
        elipse(d, [cx - rx, cy - ry * .72, cx + rx, cy + ry], fill=c,
               outline=INK, width=w)
        linea(d, [(cx - rx * .8, cy - ry * .38), (cx, cy - ry * 1.12),
                  (cx + rx * .8, cy - ry * .38)], w=w)
        for k in (.62, .34):
            arco(d, [cx - rx * k, cy - ry * .78, cx + rx * k, cy + ry * .92],
                 15, 165, fill=col((235, 200, 250)), w=w * .7)
        return cx, cy + ry * .05, rx
    if tipo == "interrogacion":
        rebote = abs(math.sin(t * 3.4 + fase)) * ry * .08
        texto(d, (cx, cy - ry * .18 - rebote), "?", int(ry * 2.15),
              fill=col(AMARILLO), stroke=max(2, rx * .045))
        return cx, cy + ry * .28, rx * .8
    if tipo == "gato":
        c = col((255, 165, 80))
        cola = [(cx + rx * .82, cy + ry * .55),
                (cx + rx * 1.35, cy + ry * .35 + math.sin(t * 4 + fase) * ry * .12),
                (cx + rx * 1.3, cy - ry * .25)]
        linea(d, cola, fill=c, w=w * 2.2)
        linea(d, cola, w=w * .55)
        elipse(d, [cx - rx * .82, cy + ry * .05, cx + rx * .82, cy + ry * 1.02],
               fill=c, outline=INK, width=w)
        elipse(d, [cx - rx * .42, cy + ry * .42, cx + rx * .42, cy + ry * .98],
               fill=(255, 240, 220))
        for side in (-1, 1):                # orejas
            poligono(d, [(cx + side * rx * .78, cy - ry * .52),
                         (cx + side * rx * .62, cy - ry * 1.18),
                         (cx + side * rx * .18, cy - ry * .82)],
                     fill=c, outline=INK)
            poligono(d, [(cx + side * rx * .64, cy - ry * .62),
                         (cx + side * rx * .56, cy - ry * .98),
                         (cx + side * rx * .3, cy - ry * .78)],
                     fill=(255, 170, 190))
        circulo(d, cx, cy - ry * .28, rx * .86, fill=c, outline=INK, width=w)
        for dx in (-.3, 0, .3):             # rayas
            linea(d, [(cx + dx * rx, cy - ry * 1.08), (cx + dx * rx, cy - ry * .88)],
                  fill=col((220, 115, 45)), w=w * .8)
        for side in (-1, 1):                # bigotes
            for dy in (-.05, .12):
                linea(d, [(cx + side * rx * .42, cy - ry * .05 + dy * ry),
                          (cx + side * rx * 1.05, cy - ry * .12 + dy * ry * 1.7)],
                      w=w * .45)
        poligono(d, [(cx - rx * .1, cy - ry * .14), (cx + rx * .1, cy - ry * .14),
                     (cx, cy - ry * .02)], fill=(240, 90, 120), outline=INK)
        return cx, cy - ry * .3, rx * .8
    if tipo == "pulpo":
        c = col((190, 110, 235))
        for i in range(6):                  # tentáculos
            bx = cx + (i - 2.5) * rx * .34
            onda = math.sin(t * 5 + i * 1.2 + fase) * rx * .16
            linea(d, [(bx, cy + ry * .55), (bx + onda, cy + ry * 1.05),
                      (bx - onda * .6, cy + ry * 1.32)], fill=c, w=w * 2.4)
            circulo(d, bx - onda * .6, cy + ry * 1.32, rx * .13, fill=c,
                    outline=INK, width=w * .55)
        elipse(d, [cx - rx, cy - ry * 1.05, cx + rx, cy + ry * .78], fill=c,
               outline=INK, width=w)
        for dx, dy, rr in ((-.55, -.62, .14), (.42, -.78, .11), (.66, -.3, .09)):
            circulo(d, cx + dx * rx, cy + dy * ry, rr * rx,
                    fill=(235, 195, 255))
        return cx, cy - ry * .12, rx
    return cx, cy, rx


def _mascota(d, cx, cy, r, t, expr, pose, fase, variante="mascota"):
    """El niño de ¿Te ha pasado? en versión plana con contorno."""
    viejo = expr == "viejo"
    piel = apagar((255, 205, 165)) if viejo else (255, 205, 165)
    pelo = (235, 235, 235) if viejo else (74, 48, 38)
    hoodie, pantalon, medallon = {
        "mascota": ((24, 196, 178), (58, 84, 180), True),
        "papa": ((70, 110, 230), (52, 64, 120), False),
        "mama": ((245, 120, 175), (130, 80, 190), False),
    }[variante]
    if viejo:
        hoodie, pantalon = apagar(hoodie), apagar(pantalon)
    w = max(2.2, r * .07)
    cabeza_cy, cabeza_r = cy - r * .72, r * .8
    if variante == "mama":                  # pelo largo detrás
        elipse(d, [cx - cabeza_r * 1.12, cabeza_cy - cabeza_r * .95,
                   cx + cabeza_r * 1.12, cabeza_cy + cabeza_r * 1.75],
               fill=pelo, outline=INK, width=w)
    # piernas y zapatos
    for side in (-1, 1):
        paso = math.sin(t * 7 + fase) * r * .28 if pose == "walk" else 0
        fx = cx + side * r * .34 + (paso if side < 0 else -paso)
        fy = cy + r * 1.34
        linea(d, [(cx + side * r * .3, cy + r * .72), (fx, fy - r * .08)],
              fill=pantalon, w=w * 2.5)
        elipse(d, [fx - r * .22, fy - r * .1, fx + r * .28, fy + r * .1],
               fill=(255, 205, 60), outline=INK, width=w * .7)
    # brazos traseros (manga + mano)
    if pose not in _POSES_FRENTE:
        for side, (hx, hy) in zip((-1, 1), _manos(pose, t + fase, r)):
            linea(d, [(cx + side * r * .58, cy - r * .02),
                      (cx + hx * r * .92, cy + hy * r + r * .28)],
                  fill=hoodie, w=w * 2.1)
            circulo(d, cx + hx * r * .92, cy + hy * r + r * .28, r * .13,
                    fill=piel, outline=INK, width=w * .55)
    # torso hoodie
    rect_redondo(d, [cx - r * .66, cy - r * .18, cx + r * .66, cy + r * .82],
                 r * .3, fill=hoodie, outline=INK, width=w)
    rect_redondo(d, [cx - r * .34, cy + r * .42, cx + r * .34, cy + r * .74],
                 r * .12, outline=INK, width=w * .65)
    if medallon:
        circulo(d, cx, cy + r * .12, r * .24, fill=AMARILLO, outline=INK,
                width=w * .7)
        poligono(d, [(cx + r * .05, cy - r * .04), (cx - r * .11, cy + r * .16),
                     (cx - r * .01, cy + r * .16), (cx - r * .06, cy + r * .3),
                     (cx + r * .12, cy + r * .08), (cx + r * .02, cy + r * .08)],
                 fill=(255, 140, 30), outline=INK)
    else:
        circulo(d, cx, cy + r * .16, r * .13, fill=(255, 255, 255),
                outline=INK, width=w * .6)
    # cabeza
    circulo(d, cx - cabeza_r, cabeza_cy + cabeza_r * .08, cabeza_r * .2,
            fill=piel, outline=INK, width=w * .7)
    circulo(d, cx + cabeza_r, cabeza_cy + cabeza_r * .08, cabeza_r * .2,
            fill=piel, outline=INK, width=w * .7)
    circulo(d, cx, cabeza_cy, cabeza_r, fill=piel, outline=INK, width=w)
    # pelo: flequillo plano con ondas
    pts = [(cx - cabeza_r * .98, cabeza_cy - cabeza_r * .28)]
    for i in range(7):
        ang = math.pi * (1 - i / 6)
        rr = cabeza_r * (1.02 if i % 2 == 0 else .9)
        pts.append((cx + math.cos(ang) * rr, cabeza_cy - math.sin(ang) * rr))
    pts.append((cx + cabeza_r * .98, cabeza_cy - cabeza_r * .28))
    for i in range(5, -1, -1):
        x = cx - cabeza_r * .82 + i * cabeza_r * .33
        pts.append((x, cabeza_cy - cabeza_r * (.42 if i % 2 else .3)))
    poligono(d, pts, fill=pelo, outline=INK)
    if variante == "papa":                  # gorra
        elipse(d, [cx - cabeza_r * .92, cabeza_cy - cabeza_r * 1.12,
                   cx + cabeza_r * .92, cabeza_cy - cabeza_r * .42],
               fill=(255, 150, 64), outline=INK, width=w * .8)
        elipse(d, [cx + cabeza_r * .35, cabeza_cy - cabeza_r * .62,
                   cx + cabeza_r * 1.45, cabeza_cy - cabeza_r * .38],
               fill=(240, 120, 45), outline=INK, width=w * .7)
    cara(d, cx, cabeza_cy + cabeza_r * .18, cabeza_r * .92, t, expr, fase)
    # brazos delanteros sobre el torso/cara
    if pose in _POSES_FRENTE:
        for side, (hx, hy) in zip((-1, 1), _manos(pose, t + fase, r)):
            linea(d, [(cx + side * r * .58, cy - r * .02),
                      (cx + hx * r * .92, cy + hy * r + r * .28)],
                  fill=hoodie, w=w * 2.1)
            circulo(d, cx + hx * r * .92, cy + hy * r + r * .28, r * .13,
                    fill=piel, outline=INK, width=w * .55)
    if expr == "viejo":
        linea(d, [(cx + r * 1.3, cy + r * .1), (cx + r * 1.3, cy + r * 1.36)],
              fill=(235, 180, 110), w=w * 1.8)
    if expr == "estornudo":
        nube_estornudo(d, cx + cabeza_r * .3, cabeza_cy + cabeza_r * .25,
                       r * .8, t + fase)


def protagonista(d, tipo, cx, cy, r, t, expr="feliz", pose="stand",
                 fase=0.0, entrada=1.0, sombra=(80, 30, 60),
                 variante="mascota"):
    """Protagonista-objeto completo: squash, balanceo, cara y extremidades."""
    if entrada <= .01:
        return
    r = r * max(.02, entrada)
    squash = 1 + .04 * math.sin(t * 7 + fase)
    rx, ry = r / squash, r * squash
    cx += math.sin(t * 2.2 + fase) * r * .035
    cy += math.sin(t * 3 + fase) * r * .045
    if tipo == "mascota":
        elipse(d, [cx - r * .8, cy + r * 1.26, cx + r * .8, cy + r * 1.46],
               fill=sombra)
        _mascota(d, cx, cy, r, t, expr, pose, fase, variante)
        return
    extremidades(d, cx, cy, r, t, pose, expr, fase, sombra=sombra)
    cara_cx, cara_cy, cara_r = _cuerpo(d, tipo, cx, cy, rx, ry, t, expr, fase)
    cara(d, cara_cx, cara_cy, cara_r, t, expr, fase)
    extremidades(d, cx, cy, r, t, pose, expr, fase, frente=True)
    if expr == "estornudo":
        nube_estornudo(d, cara_cx + cara_r * .5, cara_cy + cara_r * .35,
                       cara_r, t + fase)


# ------------------------------------------------------------------- escena
def _zoom(x, y, r, z):
    """Zoom lento: acerca los elementos al centro de la escena."""
    return (270 + (x - 270) * z, 575 + (y - 575) * z, r * z)


def _multitud(d, s, t, duration, z, con_tarjeta):
    """Muchos protagonistas pequeños apareciendo uno a uno (como la muestra)."""
    cols, filas = 4, 4
    r = 36 if con_tarjeta else 42
    y0 = 478 if con_tarjeta else 448
    paso_y = 104 if con_tarjeta else 112
    for i in range(cols * filas):
        inicio = .25 + i * (duration * .58) / (cols * filas)
        if t < inicio:
            continue
        x = 82 + (i % cols) * 125
        y = y0 + (i // cols) * paso_y
        x, y, rr = _zoom(x, y, r, z)
        protagonista(d, s["protagonista"], x, y, rr, t,
                     expr=s["expresion"] if s["expresion"] != "viejo" else "feliz",
                     pose="stand", fase=i * .37,
                     entrada=ease(seg(t, inicio, inicio + .45)),
                     sombra=mix(TEMAS[s["fondo"]][3], INK, .25))


def frame(scene, t, duration, words=None):
    """Un cuadro nativo 1080x1920 (RGB) de la escena en el segundo t."""
    s = scene if scene.get("_normalizada") else normalizar(scene)
    im, d = fondo(t, s["fondo"])
    z = 1 + .05 * seg(t, 0, duration)        # zoom lento continuo
    entrada = ease(seg(t, 0, .6))
    sombra = mix(TEMAS[s["fondo"]][3], INK, .25)
    tipo = s["tipo_escena"]

    if tipo in ("contador", "multitud"):
        con_tarjeta = bool(s["numero"])
        if con_tarjeta:
            avance = ease_out(seg(t, .15, max(.6, duration * .78)))
            n = int(avance * s["numero"])
            x1, y1, x2, y2 = 75, 262, 465, 362
            x1, y1, _ = _zoom(x1, y1, 0, z)
            x2, y2, _ = _zoom(x2, y2, 0, z)
            tarjeta(d, (x1, y1, x2, y2), formato_numero(n), size=62)
            if s["unidad_numero"]:
                texto(d, (270, y2 + 24), s["unidad_numero"], 24,
                      fill=(255, 255, 255), stroke=2)
        _multitud(d, s, t, duration, z, con_tarjeta)
    elif tipo == "tarjetas":
        tarjetas = s["tarjetas"]
        n = len(tarjetas)
        ancho = min(150, (500 - (n - 1) * 14) / n)
        total = ancho * n + (n - 1) * 14
        for i, txt in enumerate(tarjetas):
            x1 = 270 - total / 2 + i * (ancho + 14)
            x2, y1, y2 = x1 + ancho, 282, 382
            x1, y1, _ = _zoom(x1, y1, 0, z)
            x2, y2, _ = _zoom(x2, y2, 0, z)
            encendida = t > .3 + i * max(.35, duration * .16)
            tarjeta(d, (x1, y1, x2, y2), txt if encendida else "?",
                    size=52 if len(txt) <= 2 else 34,
                    fill=CREMA if encendida else (170, 140, 125),
                    etiqueta=s["etiqueta_tarjetas"])
        cx, cy, r = _zoom(270, 625, 108, z)
        protagonista(d, s["protagonista"], cx, cy, r, t,
                     expr=s["expresion"], pose=s["pose"], entrada=entrada,
                     sombra=sombra)
    elif tipo == "familia":
        for x, var, expr, fase in ((112, "papa", "feliz", 1.3),
                                   (428, "mama",
                                    "estornudo" if s["expresion"] == "estornudo"
                                    else "feliz", 2.6)):
            cx, cy, r = _zoom(x, 632, 86, z)
            protagonista(d, "mascota", cx, cy, r, t, expr=expr, pose="stand",
                         fase=fase, entrada=ease(seg(t, .18, .78)),
                         sombra=sombra, variante=var)
        cx, cy, r = _zoom(270, 598, 108, z)
        protagonista(d, "mascota", cx, cy, r, t, expr=s["expresion"],
                     pose=s["pose"], entrada=entrada, sombra=sombra)
        if s["palabra_clave"]:
            tarjeta(d, (120, 288, 420, 362), s["palabra_clave"], size=40,
                    fill=AMARILLO)
    else:                                    # protagonista grande
        cy_base, r_base = (612, 116) if s["palabra_clave"] else (578, 126)
        if s["palabra_clave"]:
            k = ease(seg(t, .25, .8))
            if k > .05:
                ancho = min(430, max(220, ancho_texto(d, s["palabra_clave"], 42) + 56))
                x1, y1, _ = _zoom(270 - ancho / 2 * k, 292, 0, z)
                x2, y2, _ = _zoom(270 + ancho / 2 * k, 366, 0, z)
                tarjeta(d, (x1, y1, x2, y2), s["palabra_clave"], size=42,
                        fill=AMARILLO)
        cx, cy, r = _zoom(270, cy_base, r_base, z)
        protagonista(d, s["protagonista"], cx, cy, r, t,
                     expr=s["expresion"], pose=s["pose"], entrada=entrada,
                     sombra=sombra)

    subtitulos(im, t, words if words is not None
               else word_times(s["narracion"], duration), s["narracion"])
    return im


def limpiar_caches():
    """Libera cachés entre escenas: en 512 MB cada MB cuenta."""
    import gc
    _sub_cache.clear()
    _bg_cache.clear()
    gc.collect()


def render_scene(scene, duration, audio, out, fps=FPS):
    """Produce el MP4 de una escena 2D nativa 1080x1920 con su audio.

    Los cuadros se pasan por pipe a FFmpeg; codificación ligera
    (libx264 ultrafast, 1 hilo, crf 23, aac) para instancias pequeñas.
    audio puede ser None (silencio), útil para pruebas.
    """
    s = normalizar(scene)
    words = word_times(s["narracion"], duration)
    total = max(1, int(round(duration * fps)))
    if audio:
        entrada_audio = ["-i", str(audio)]
    else:
        entrada_audio = ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    cmd = ["ffmpeg", "-v", "error", "-y",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(fps), "-i", "-", *entrada_audio,
           "-map", "0:v", "-map", "1:a", "-vf", "setsar=1", "-af", "apad",
           "-t", str(duration), "-r", str(fps),
           "-c:v", "libx264", "-preset", "ultrafast", "-threads", "1",
           "-crf", "23", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-ar", "48000", "-ac", "2", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    try:
        for i in range(total):
            proc.stdin.write(frame(s, i / fps, duration, words).tobytes())
        proc.stdin.close()
    except (BrokenPipeError, OSError):
        pass
    err = proc.stderr.read().decode("utf-8", "replace")
    limpiar_caches()
    if proc.wait() != 0:
        raise RuntimeError(f"FFmpeg falló en la escena 2D:\n{err[-1200:]}")
    return out
