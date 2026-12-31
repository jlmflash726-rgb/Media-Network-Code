"""Etapas 1 y 2: ideación y guion estructurado.

El guion trae, por escena, el plan de animación 2D: fondo, expresion, pose,
objeto y palabra_clave, elegidos solo del catálogo de common.CATALOGO_2D.
El panel dibuja esa animación automáticamente; subir imágenes es opcional.
Los guiones viejos con imagen_prompt siguen siendo válidos (modo manual).
"""
import json, requests
from common import env, CATALOGO_2D, DEFECTO_2D

def ask(prompt):
    r = requests.post(env("LLM_BASE_URL").rstrip("/") + "/chat/completions",
        headers={"Authorization": f"Bearer {env('LLM_API_KEY')}"},
        json={"model": env("LLM_MODEL"), "messages": [{"role": "user", "content": prompt}]},
        timeout=180)
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"]
    return json.loads(text[text.find("{"): text.rfind("}") + 1])

def ideas(nicho, historial, n=5):
    return ask(f"""Propón {n} ideas de videos cortos verticales en español latino para el nicho: {nicho}.
Resultados anteriores (título y vistas), úsalos para repetir lo que funciona sin copiarlo:
{json.dumps(historial, ensure_ascii=False)}
Responde SOLO JSON: {{"ideas":[{{"titulo":"","gancho":"","por_que":""}}]}}""")["ideas"]

def validate(script):
    for key in ("titulo", "descripcion", "escenas", "fuentes"):
        if key not in script:
            raise ValueError(f"al guion le falta '{key}'")
    if not script["escenas"]:
        raise ValueError("guion sin escenas")
    for s in script["escenas"]:
        if not str(s.get("narracion") or "").strip():
            raise ValueError("cada escena necesita 'narracion'")
        # Plan 2D: valores fuera de catálogo se corrigen, no se falla.
        for campo, validos in CATALOGO_2D.items():
            valor = str(s.get(campo) or "").strip().lower()
            s[campo] = valor if valor in validos else DEFECTO_2D[campo]
        s["palabra_clave"] = str(s.get("palabra_clave") or "").strip()[:28]
        s.setdefault("imagen_prompt", "")  # compatibilidad con guiones viejos
    return script

def _catalogo_texto():
    return "\n".join(f"- {campo}: {' | '.join(valores)}"
                     for campo, valores in CATALOGO_2D.items())

def script(nicho, idea, segundos=60):
    prompt = f"""Escribe el guion de un video vertical animado en 2D de unos {segundos} segundos.
Nicho: {nicho}. Idea: {json.dumps(idea, ensure_ascii=False)}.
Gancho fuerte en la primera escena, escenas de 3 a 5 segundos, gancho final. No inventes datos.
El video lo anima automáticamente una mascota chibi; por cada escena elige su plan visual
SOLO con estos valores exactos:
{_catalogo_texto()}
- expresion y pose deben contar lo que dice la narración de esa escena.
- objeto: el dibujo animado que acompaña a la mascota; usa "ninguno" si la mascota basta.
- palabra_clave: 1 a 3 palabras en mayúsculas para destacar en grande (dato o remate),
  o "" si esa escena no necesita ninguna. No la repitas en todas las escenas.
- fondo: varía el color entre escenas, sin cambiar a cada rato sin motivo.
Responde SOLO JSON: {{"titulo":"","descripcion":"con hashtags","fuentes":["de dónde sale cada dato"],
"escenas":[{{"narracion":"","fondo":"morado","expresion":"wow","pose":"point","objeto":"sol","palabra_clave":""}}]}}"""
    for attempt in range(3):
        try:
            return validate(ask(prompt))
        except (ValueError, KeyError) as e:
            if attempt == 2:
                raise SystemExit(f"La IA no devolvió un guion válido: {e}")
