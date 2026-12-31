"""Panel web del estudio. Arranque: gunicorn Main:app"""
import hmac, json, os, threading, time
from functools import wraps
from urllib.parse import urlparse
from flask import Flask, request, redirect, render_template_string, send_file, abort
from werkzeug.exceptions import HTTPException
import ai, voice, render, qa, publish, analytics
from common import ROOT, folder, load, save, sha256

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 200 * 1024 * 1024
JOBS = {}
LOCK = threading.Lock()  # un solo render o publicación a la vez

PAGE = """<!doctype html><meta name=viewport content="width=device-width,initial-scale=1">
<title>Estudio de video</title><style>body{font-family:sans-serif;max-width:640px;margin:auto;padding:16px}
input,textarea,button,select{width:100%;box-sizing:border-box;padding:10px;margin:4px 0;font-size:16px}
input[type=checkbox]{width:auto}video{width:100%}</style><a href="/">Inicio</a>{% if msg %}<p><b>{{msg}}</b></p>{% endif %}"""

def page(body, msg="", **kw):
    return render_template_string(PAGE + body, msg=msg or request.args.get("msg", ""), **kw)

@app.before_request
def protect():
    password = os.getenv("PANEL_PASSWORD")
    if not password:
        return "Falta la variable PANEL_PASSWORD en el servidor.", 503
    auth = request.authorization
    if not auth or not hmac.compare_digest((auth.password or "").encode(), password.encode()):
        return "Acceso restringido", 401, {"WWW-Authenticate": 'Basic realm="estudio"'}
    origin = request.headers.get("Origin")
    if request.method == "POST" and origin and urlparse(origin).netloc != request.host:
        abort(403)

def safe(fn):
    @wraps(fn)
    def wrapper(*a, **k):
        try:
            return fn(*a, **k)
        except HTTPException:
            raise
        except (Exception, SystemExit) as e:
            return page("", f"Error: {e}"), 500
    return wrapper

def project(pid):
    if not pid.replace("-", "").isdigit() or not (folder(pid) / "proyecto.json").exists():
        abort(404)
    return load(pid)

def back(pid, msg):
    return redirect(f"/p/{pid}?msg={msg}")

def background(pid, fn):
    if not LOCK.acquire(blocking=False):
        return back(pid, "Hay otra tarea en curso, espera")
    JOBS[pid] = "Trabajando... recarga en un momento"
    def work():
        try:
            fn(); JOBS[pid] = "Terminado"
        except (Exception, SystemExit) as e:
            JOBS[pid] = f"Error: {e}"
        finally:
            LOCK.release()
    threading.Thread(target=work, daemon=True).start()
    return back(pid, "Iniciado")


@app.get("/voz.mp3")
@safe
def voz_muestra():
    """Audio corto para comparar voces: /voz.mp3?voz=es-MX-JorgeNeural"""
    import tempfile
    from pathlib import Path
    voz = request.args.get("voz", voice.VOZ_DEFECTO)
    texto = request.args.get(
        "texto",
        "¿A dónde va tu sangre vieja? Mientras oyes esta frase, "
        "se te mueren millones de glóbulos rojos.")
    out = Path(tempfile.gettempdir()) / f"voz-{voz}.mp3"
    voice.muestra(texto, voz, out,
                  request.args.get("velocidad", "+12%"),
                  request.args.get("tono", "+0Hz"))
    return send_file(out, mimetype="audio/mpeg")

@app.get("/")
@safe
def home():
    items = [load(f.parent.name) for f in sorted(ROOT.glob("*/proyecto.json"), reverse=True)]
    return page("""<h2>Nuevo video</h2><form method=post action=/ideas>
<input name=nicho required placeholder="Nicho o tema"><button>Proponer ideas</button></form>
<h2>Crear con guion propio</h2><form method=post action=/crear-manual>
<input name=nicho required placeholder="Nicho o tema">
<p>El panel anima el video en 2D automáticamente: el objeto del tema es el protagonista con cara, brazos y piernas. No necesitas subir imágenes.</p>
<textarea name=guion rows=10 required placeholder='Guion en JSON: {"titulo":"","descripcion":"","fuentes":[],"escenas":[{"narracion":"","protagonista":"gota","tipo_escena":"protagonista","expresion":"feliz","pose":"stand","fondo":"rojo","numero":0,"tarjetas":[],"palabra_clave":""}]}'></textarea>
<button>Crear proyecto con este guion</button></form>
<h2>Proyectos</h2>{% for p in items %}<p><a href="/p/{{p.id}}">{{p.guion.titulo}}</a></p>{% endfor %}
<form method=post action=/metricas><button>Actualizar métricas</button></form>""", items=items)

@app.post("/ideas")
@safe
def ideas():
    nicho = request.form["nicho"]
    options = ai.ideas(nicho, analytics.history(nicho))
    return page("""<h2>Elige una idea</h2>{% for i in options %}<form method=post action=/crear>
<input type=hidden name=nicho value="{{nicho}}"><input type=hidden name=idea value="{{i|tojson|forceescape}}">
<p><b>{{i.titulo}}</b><br>{{i.gancho}}</p><button>Usar esta</button></form>{% endfor %}""",
        options=options, nicho=nicho)

@app.post("/crear")
@safe
def create():
    nicho, idea = request.form["nicho"], json.loads(request.form["idea"])
    p = {"id": time.strftime("%Y%m%d-%H%M%S"), "nicho": nicho, "idea": idea, "guion": ai.script(nicho, idea)}
    save(p); (folder(p["id"]) / "imagenes").mkdir(exist_ok=True)
    return redirect(f"/p/{p['id']}")

@app.post("/crear-manual")
@safe
def create_manual():
    nicho = request.form["nicho"]
    guion = ai.validate(json.loads(request.form["guion"]))
    p = {"id": time.strftime("%Y%m%d-%H%M%S"), "nicho": nicho,
         "idea": {"titulo": guion["titulo"]}, "guion": guion}
    save(p); (folder(p["id"]) / "imagenes").mkdir(exist_ok=True)
    return redirect(f"/p/{p['id']}")

@app.get("/p/<pid>")
@safe
def show(pid):
    p = project(pid)
    return page("""<h2>{{p.guion.titulo}}</h2><p>{{job}}</p>
<h3>1. Guion</h3><form method=post action="/p/{{p.id}}/guion"><textarea name=guion rows=12>{{texto}}</textarea>
<button>Guardar cambios</button></form>
<h3>2. Imágenes o clips (opcional)</h3><p>Si no subes nada, cada escena se anima en 2D automáticamente con su protagonista. Sube una imagen o clip solo si quieres reemplazar la animación de esa escena.</p>{% for s in p.guion.escenas %}<form method=post enctype=multipart/form-data
action="/p/{{p.id}}/imagen/{{loop.index}}"><p>{{loop.index}}. {{s.imagen_prompt or (s.protagonista ~ " · " ~ s.tipo_escena ~ " · " ~ s.expresion ~ " · fondo " ~ s.fondo)}}
{% if loop.index in listas %}✅{% endif %}</p><input type=file name=archivo required accept="image/*,video/*">
<button>Subir</button></form>{% endfor %}
<h3>3. Producir</h3><form method=post action="/p/{{p.id}}/producir"><button>Crear video</button></form>
{% if video %}<video controls src="/p/{{p.id}}/video"></video>
<h3>4. Aprobar</h3><p>Verifica las fuentes: {{p.guion.fuentes}}</p><form method=post action="/p/{{p.id}}/aprobar">
<label><input type=checkbox required> Vi el video y revisé los datos</label><button>Aprobar</button></form>
<h3>5. Publicar</h3><form method=post action="/p/{{p.id}}/publicar"><select name=destino>
<option value="facebook:mundo">Facebook: Mundo</option><option value="facebook:biblia">Facebook: Biblia</option>
<option value="facebook:historias">Facebook: Historias</option>
<option value="facebook:tehapasado">Facebook: ¿Te ha pasado?</option><option value=youtube>YouTube</option></select>
<button>Publicar</button></form><p>Publicado: {{p.get("publicado", {})}}</p>{% endif %}""",
        p=p, job=JOBS.get(pid, ""), texto=json.dumps(p["guion"], ensure_ascii=False, indent=2),
        video=(folder(pid) / "final.mp4").exists(),
        listas={int(f.stem) for f in (folder(pid) / "imagenes").glob("*.*") if f.stem.isdigit()})

def busy(pid):
    return back(pid, "Espera a que termine la tarea en curso")

@app.post("/p/<pid>/guion")
@safe
def edit(pid):
    p = project(pid)
    if LOCK.locked(): return busy(pid)
    p["guion"] = ai.validate(json.loads(request.form["guion"])); p.pop("aprobado", None)
    (folder(pid) / "final.mp4").unlink(missing_ok=True)
    save(p); return back(pid, "Guion guardado, vuelve a crear el video")

@app.post("/p/<pid>/imagen/<int:n>")
@safe
def upload(pid, n):
    p = project(pid); f = request.files["archivo"]
    if LOCK.locked(): return busy(pid)
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm") or not 1 <= n <= len(p["guion"]["escenas"]):
        return back(pid, "Formato o escena no válidos")
    images = folder(pid) / "imagenes"; images.mkdir(exist_ok=True)
    for old in images.glob(f"{n:02}.*"): old.unlink()
    f.save(images / f"{n:02}{ext}")
    (folder(pid) / "final.mp4").unlink(missing_ok=True)
    p.pop("aprobado", None); save(p); return back(pid, f"Escena {n} subida")

@app.post("/p/<pid>/producir")
@safe
def produce(pid):
    p = project(pid)
    def job():
        p.pop("aprobado", None); save(p); voice.generate(p); render.render(p)
    return background(pid, job)

@app.get("/p/<pid>/video")
@safe
def video(pid):
    project(pid)
    path = (folder(pid) / "final.mp4").resolve()
    if not path.exists(): abort(404)
    return send_file(path, conditional=True)

@app.post("/p/<pid>/aprobar")
@safe
def approve(pid):
    p = project(pid)
    if LOCK.locked(): return busy(pid)
    problems = qa.check(p)
    if problems: return back(pid, "No pasa el control: " + ", ".join(problems))
    p["aprobado"] = sha256(folder(pid) / "final.mp4"); save(p)
    return back(pid, "Aprobado")

@app.post("/p/<pid>/publicar")
@safe
def send(pid):
    p = project(pid); target = request.form["destino"]
    return background(pid, lambda: publish.publish(p, [target]))

@app.post("/metricas")
@safe
def metrics():
    rows = analytics.collect()
    return page("<h2>Métricas</h2>{% for r in rows %}<p>{{r.vistas}} · {{r.destino}} · {{r.titulo}}</p>{% else %}<p>Sin publicaciones.</p>{% endfor %}", rows=rows)
