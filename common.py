import hashlib, json, os, re, subprocess
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
ROOT = Path("proyectos")

def env(name, default=None):
    value = os.getenv(name) or default
    if not value:
        raise SystemExit(f"Falta {name} en el archivo .env")
    return value

def folder(pid):
    return ROOT / pid

def load(pid):
    return json.loads((folder(pid) / "proyecto.json").read_text(encoding="utf-8"))

def save(project):
    d = folder(project["id"]); d.mkdir(parents=True, exist_ok=True)
    tmp = d / "proyecto.tmp"
    tmp.write_text(json.dumps(project, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(d / "proyecto.json")

def run(*args, cwd=None):
    r = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"Error en {args[0]}:\n{r.stderr[-1500:]}")
    return r.stdout

def duration(path):
    return float(run("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path))

def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

# Catálogo del motor de animación 2D (anim2d.py): la IA solo puede elegir
# estos valores por escena; cualquier otro se corrige al valor por defecto.
# Estilo de la muestra de Claude: vector plano 1080x1920 con contorno oscuro
# y el objeto del tema como protagonista con cara, brazos y piernas.
PROTAGONISTAS_2D = ("gota", "cerebro", "corazon", "sol", "gato", "pulpo",
                    "reloj", "telefono", "lupa", "puerta", "cebolla",
                    "interrogacion", "mascota")
CATALOGO_2D = {
    "fondo": ("morado", "azul", "verde", "naranja", "rosa", "noche",
              "rojo", "turquesa"),
    # Expresiones nuevas + alias de los guiones anteriores (calm, wow...).
    "expresion": ("feliz", "sorpresa", "triste", "preocupado", "mareado",
                  "alivio", "estornudo", "viejo",
                  "calm", "wow", "worry", "dizzy", "relief"),
    "pose": ("stand", "walk", "hop", "point", "shrug", "hold", "hug",
             "stretch", "cover", "think", "wave", "press"),
    # "objeto" es el campo de los guiones anteriores; sigue válido y pasa a
    # ser el protagonista. "familia"/"ninguno" se traducen en anim2d.
    "objeto": PROTAGONISTAS_2D + ("familia", "ninguno"),
    "protagonista": PROTAGONISTAS_2D,
    "tipo_escena": ("protagonista", "multitud", "contador", "tarjetas",
                    "familia"),
}
DEFECTO_2D = {"fondo": "morado", "expresion": "feliz", "pose": "stand",
              "objeto": "mascota", "protagonista": "mascota",
              "tipo_escena": "protagonista"}
# Alias de expresiones de guiones anteriores -> expresión del estilo nuevo.
ALIAS_EXPRESION_2D = {"calm": "feliz", "wow": "sorpresa",
                      "worry": "preocupado", "dizzy": "mareado",
                      "relief": "alivio"}


def _numero_2d(valor):
    """Entero para el contador; acepta 2000000, '2.000.000' o '2 millones'."""
    if isinstance(valor, (int, float)):
        return max(0, min(999_999_999, int(round(valor))))
    texto = str(valor or "").strip().lower()
    if not texto:
        return 0
    mult = 1_000_000 if "mill" in texto else 1_000 if "mil" in texto else 1
    limpio = re.sub(r"[^0-9.,]", "", texto).replace(".", "").replace(",", ".")
    try:
        return max(0, min(999_999_999, int(round(float(limpio) * mult))))
    except ValueError:
        return 0


def normalizar_escena_2d(scene):
    """Escena con valores de catálogo; corrige lo demás en vez de fallar.

    Compatibilidad: guiones anteriores con objeto/palabra_clave y
    expresiones calm/wow/worry/dizzy/relief; "objeto" pasa a protagonista.
    """
    s = dict(scene or {})
    for key, validos in CATALOGO_2D.items():
        valor = str(s.get(key) or "").strip().lower()
        s[key] = valor if valor in validos else DEFECTO_2D[key]
    s["expresion"] = ALIAS_EXPRESION_2D.get(s["expresion"], s["expresion"])
    if not str((scene or {}).get("protagonista") or "").strip():
        if s["objeto"] == "familia":
            s["protagonista"] = "mascota"
            if not str((scene or {}).get("tipo_escena") or "").strip():
                s["tipo_escena"] = "familia"
        elif s["objeto"] == "ninguno":
            s["protagonista"] = "mascota"
        else:
            s["protagonista"] = s["objeto"]
    s["objeto"] = s["protagonista"]
    s["narracion"] = str(s.get("narracion") or "").strip()
    s["palabra_clave"] = str(s.get("palabra_clave") or "").strip()[:28]
    s["numero"] = _numero_2d(s.get("numero"))
    s["unidad_numero"] = str(s.get("unidad_numero") or "").strip()[:40]
    s["etiqueta_tarjetas"] = str(s.get("etiqueta_tarjetas") or "").strip()[:14]
    tarjetas = s.get("tarjetas") or []
    if isinstance(tarjetas, str):
        tarjetas = [t for t in re.split(r"[|;,]", tarjetas) if t.strip()]
    s["tarjetas"] = [str(t).strip()[:24] for t in tarjetas if str(t).strip()][:4]
    if s["tipo_escena"] == "tarjetas" and len(s["tarjetas"]) < 2:
        s["tipo_escena"] = "protagonista"
    if s["tipo_escena"] == "contador" and not s["numero"]:
        s["tipo_escena"] = "multitud"
    s["_normalizada"] = True
    return s
