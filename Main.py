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

PAGE = """<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name=viewport content="width=device-width,initial-scale=1">
<title>Estudio de video · ¿Te ha pasado?</title><style>
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
background:linear-gradient(180deg,#0b2e35 0,#0e3a42 220px,#eef6f5 220px);color:#12333a;min-height:100vh}
.wrap{max-width:680px;margin:auto;padding:18px 16px 48px}
header{display:flex;align-items:center;gap:12px;color:#fff;padding:8px 2px 18px}
.logo{width:46px;height:46px;border-radius:14px;background:#ffd23f;display:grid;place-items:center;
font-size:24px;font-weight:800;color:#0b2e35;box-shadow:0 6px 16px rgba(0,0,0,.25)}
header h1{font-size:21px;margin:0;line-height:1.15}header small{opacity:.85;font-size:13px}
header a{margin-left:auto;color:#0b2e35;background:#ffd23f;text-decoration:none;font-weight:700;
padding:9px 16px;border-radius:999px;font-size:14px}
.card{background:#fff;border-radius:18px;padding:20px;margin:16px 0;
box-shadow:0 10px 30px rgba(11,46,53,.12);border:1px solid #dcebe8}
.card h2{margin:0 0 6px;font-size:19px}.card h3{margin:0 0 6px;font-size:17px}
.card p{color:#4c6a70;line-height:1.45;margin:6px 0 12px}
label{font-weight:600;font-size:14px}
input,textarea,select{width:100%;padding:13px 14px;margin:6px 0 12px;font-size:16px;
border:1.5px solid #cfe0dc;border-radius:12px;background:#f7fbfb;color:#12333a}
input:focus,textarea:focus,select:focus{outline:2px solid #14b8a6;border-color:#14b8a6}
textarea{font-family:ui-monospace,Menlo,monospace;font-size:13px;line-height:1.5}
button{width:100%;padding:14px;border:0;border-radius:12px;font-size:16px;font-weight:700;
background:linear-gradient(90deg,#0d9488,#14b8a6);color:#fff;cursor:pointer;
box-shadow:0 6px 16px rgba(13,148,136,.35)}
button:active{transform:scale(.99)}
button.amarillo{background:linear-gradient(90deg,#f5b301,#ffd23f);color:#0b2e35;
box-shadow:0 6px 16px rgba(245,179,1,.4)}
button.suave{background:#e6f2f0;color:#0b5563;box-shadow:none}
.msg{background:#fff7d6;border:1.5px solid #ffd23f;color:#6b5200;border-radius:14px;
padding:13px 16px;margin:16px 0;font-weight:600}
.pill{display:inline-block;background:#e0f5f1;color:#0b5563;border-radius:999px;
padding:5px 12px;font-size:13px;font-weight:700;margin:4px 0}
.proyecto{display:flex;align-items:center;gap:12px;text-decoration:none;color:#12333a;
background:#f7fbfb;border:1.5px solid #dcebe8;border-radius:14px;padding:14px 16px;margin:10px 0}
.proyecto b{flex:1}.proyecto span{color:#0d9488;font-weight:800}
.escena{background:#f7fbfb;border:1.5px solid #dcebe8;border-radius:14px;padding:14px 16px;margin:12px 0}
.escena p{margin:0 0 8px;color:#12333a;font-weight:600}
video{width:100%;border-radius:16px;background:#000;box-shadow:0 10px 30px rgba(0,0,0,.25)}
input[type=checkbox]{width:auto;transform:scale(1.3);margin-right:8px}
input[type=file]{background:#fff}
.pasos{display:flex;gap:6px;margin:2px 0 14px}
.pasos i{flex:1;height:5px;border-radius:99px;background:#dcebe8}
.pasos i.on{background:#14b8a6}
footer{text-align:center;color:#7d9aa0;font-size:13px;padding:10px}
/* --- modo computadora + animaciones --- */
.wrap{max-width:1120px}
body{background:linear-gradient(180deg,#0b2e35 0,#0e3a42 260px,#e8f3f1 260px)}
header{position:relative;overflow:hidden;border-radius:22px;padding:22px;
background:linear-gradient(120deg,#0b5563,#0d9488 55%,#14b8a6);margin-top:6px;
box-shadow:0 14px 34px rgba(11,46,53,.35)}
header::after{content:"? ? ?";position:absolute;right:110px;top:-18px;font-size:96px;
font-weight:900;color:rgba(255,210,63,.16);letter-spacing:18px;animation:flota 5s ease-in-out infinite}
@keyframes flota{0%,100%{transform:translateY(0) rotate(-3deg)}50%{transform:translateY(14px) rotate(3deg)}}
@keyframes entra{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}
.card{animation:entra .45s ease both;border-radius:20px}
.card:nth-of-type(2){animation-delay:.06s}.card:nth-of-type(3){animation-delay:.12s}
.card:nth-of-type(4){animation-delay:.18s}
.logo{animation:rebota 2.6s ease-in-out infinite}
@keyframes rebota{0%,100%{transform:translateY(0)}50%{transform:translateY(-5px)}}
button{transition:transform .15s,box-shadow .15s,filter .15s}
button:hover{transform:translateY(-2px);filter:brightness(1.05)}
.proyecto{transition:transform .15s,border-color .15s,background .15s}
.proyecto:hover{transform:translateX(4px);border-color:#14b8a6;background:#eefaf7}
.escena{transition:transform .15s,border-color .15s}
.escena:hover{transform:translateY(-3px);border-color:#14b8a6}
.grid{display:grid;grid-template-columns:1fr;gap:16px}
.grid .card{margin:0}
.escenas{display:grid;grid-template-columns:1fr;gap:12px}
.escenas .escena{margin:0}
video{max-height:72vh}
.pill{animation:entra .4s ease both}
@media(min-width:860px){
 .grid{grid-template-columns:1fr 1fr;align-items:start}
 .grid .ancha{grid-column:1/-1}
 .escenas{grid-template-columns:1fr 1fr}
 header h1{font-size:27px}header small{font-size:15px}
 .logo{width:58px;height:58px;font-size:30px;border-radius:17px}
}
@media(min-width:1180px){.escenas{grid-template-columns:1fr 1fr 1fr}}

</style></head><body><div class="wrap">
<header><div class="logo">?</div><div><h1>Estudio de video</h1>
<small>¿Te ha pasado? · videos 2D automáticos</small></div><a href="/">Inicio</a></header>
{% if msg %}<div class="msg">{{msg}}</div>{% endif %}"""

FOOTER = """<footer>Gemini guiona · el panel anima en 2D · voz Jorge con emoción</footer></div></body></html>"""

def page(body, msg="", **kw):
    return render_template_string(PAGE + body + FOOTER, msg=msg or request.args.get("msg", ""), **kw)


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
    return page("""<div class="grid"><div class="card"><h2>✨ Nuevo video con IA</h2>
<p>Escribe el nicho y Gemini propone ideas, escribe el guion y el panel lo anima en 2D solo.</p>
<form method=post action=/ideas><label>Nicho o tema</label>
<input name=nicho required placeholder="Ej.: curiosidades del cuerpo humano ¿Te ha pasado?">
<button class="amarillo">Proponer ideas</button></form></div>
<div class="card"><h2>📝 Crear con guion propio</h2>
<p>Pega un guion en JSON. El objeto del tema es el protagonista con cara, brazos y piernas. No necesitas subir imágenes.</p>
<form method=post action=/crear-manual><label>Nicho o tema</label>
<input name=nicho required placeholder="Nicho o tema"><label>Guion en JSON</label>
<textarea name=guion rows=10 required placeholder='{"titulo":"","descripcion":"","fuentes":[],"escenas":[{"narracion":"","protagonista":"gota","tipo_escena":"protagonista","expresion":"feliz","pose":"stand","fondo":"rojo","numero":0,"tarjetas":[],"palabra_clave":""}]}'></textarea>
<button>Crear proyecto con este guion</button></form></div>
<div class="card ancha"><h2>🎬 Proyectos</h2>
{% for p in items %}<a class="proyecto" href="/p/{{p.id}}"><b>{{p.guion.titulo}}</b><span>›</span></a>
{% else %}<p>Todavía no hay proyectos. Crea el primero arriba.</p>{% endfor %}
<form method=post action=/metricas><button class="suave">Actualizar métricas</button></form></div></div>""", items=items)

@app.post("/ideas")
@safe
def ideas():
    nicho = request.form["nicho"]
    options = ai.ideas(nicho, analytics.history(nicho))
    return page("""<div class="card"><h2>💡 Elige una idea</h2>
<p>Gemini escribió estas ideas para «{{nicho}}». Toca una y crea el guion completo.</p></div>
{% for i in options %}<div class="card"><h3>{{i.titulo}}</h3><p>{{i.gancho}}</p>
<form method=post action=/crear><input type=hidden name=nicho value="{{nicho}}">
<input type=hidden name=idea value="{{i|tojson|forceescape}}">
<button class="amarillo">Usar esta idea</button></form></div>{% endfor %}""",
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
    return page("""<div class="card"><h2>{{p.guion.titulo}}</h2>
{% if job %}<span class="pill">{{job}}</span>{% endif %}
<div class="pasos"><i class="on"></i><i class="on"></i><i class="{% if video %}on{% endif %}"></i><i></i><i></i></div>
<h3>1. Guion</h3><form method=post action="/p/{{p.id}}/guion">
<textarea name=guion rows=12>{{texto}}</textarea>
<button class="suave">Guardar cambios</button></form></div>
<div class="card"><h3>2. Imágenes o clips (opcional)</h3>
<p>Si no subes nada, cada escena se anima en 2D automáticamente con su protagonista. Sube una imagen o clip solo si quieres reemplazar la animación de esa escena.</p>
<div class="escenas">{% for s in p.guion.escenas %}<div class="escena"><form method=post enctype=multipart/form-data
action="/p/{{p.id}}/imagen/{{loop.index}}"><p>{{loop.index}}. {{s.imagen_prompt or (s.protagonista ~ " · " ~ s.tipo_escena ~ " · " ~ s.expresion ~ " · fondo " ~ s.fondo)}}
{% if loop.index in listas %}✅{% endif %}</p><input type=file name=archivo required accept="image/*,video/*">
<button class="suave">Subir</button></form></div>{% endfor %}</div></div>
<div class="card"><h3>3. Producir</h3><p>El panel pone la voz y anima todas las escenas en 2D. Tarda unos minutos; puedes salir y volver.</p>
<form method=post action="/p/{{p.id}}/producir"><button class="amarillo">🎬 Crear video</button></form>
{% if video %}<p></p><video controls src="/p/{{p.id}}/video"></video></div>
<div class="card"><h3>4. Aprobar</h3><p>Verifica las fuentes: {{p.guion.fuentes}}</p>
<form method=post action="/p/{{p.id}}/aprobar">
<label><input type=checkbox required> Vi el video y revisé los datos</label>
<button>Aprobar</button></form></div>
<div class="card"><h3>5. Publicar</h3><form method=post action="/p/{{p.id}}/publicar">
<label>Destino</label><select name=destino>
<option value="facebook:tehapasado">Facebook: ¿Te ha pasado?</option>
<option value=youtube>YouTube</option><option value="facebook:mundo">Facebook: Mundo</option>
<option value="facebook:biblia">Facebook: Biblia</option>
<option value="facebook:historias">Facebook: Historias</option></select>
<button>Publicar</button></form><p>Publicado: {{p.get("publicado", {})}}</p></div>{% else %}</div>{% endif %}""",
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
    return page("""<div class="card"><h2>📊 Métricas</h2>
{% for r in rows %}<p><b>{{r.vistas}}</b> vistas · {{r.destino}} · {{r.titulo}}</p>
{% else %}<p>Sin publicaciones.</p>{% endfor %}</div>""", rows=rows)
