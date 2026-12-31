import hashlib, json, os, subprocess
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
CATALOGO_2D = {
    "fondo": ("morado", "azul", "verde", "naranja", "rosa", "noche"),
    "expresion": ("calm", "wow", "worry", "dizzy", "relief", "estornudo"),
    "pose": ("stand", "walk", "hop", "point", "shrug", "hold", "hug",
             "stretch", "cover", "think", "wave", "press"),
    "objeto": ("sol", "puerta", "cerebro", "corazon", "reloj", "gato",
               "pulpo", "telefono", "lupa", "interrogacion", "familia",
               "ninguno"),
}
DEFECTO_2D = {"fondo": "morado", "expresion": "calm", "pose": "stand",
              "objeto": "ninguno"}
