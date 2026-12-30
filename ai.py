"""Etapas 1 y 2: ideación y guion estructurado."""
import json, requests
from .common import env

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
        if not s.get("narracion", "").strip() or not s.get("imagen_prompt"):
            raise ValueError("cada escena necesita 'narracion' e 'imagen_prompt'")
    return script

def script(nicho, idea, segundos=60):
    prompt = f"""Escribe el guion de un video vertical de unos {segundos} segundos.
Nicho: {nicho}. Idea: {json.dumps(idea, ensure_ascii=False)}.
Gancho fuerte en la primera escena, escenas de 3 a 5 segundos, gancho final. No inventes datos.
Responde SOLO JSON: {{"titulo":"","descripcion":"con hashtags","fuentes":["de dónde sale cada dato"],
"escenas":[{{"narracion":"","imagen_prompt":"estilo, personajes y movimiento"}}]}}"""
    for attempt in range(3):
        try:
            return validate(ask(prompt))
        except (ValueError, KeyError) as e:
            if attempt == 2:
                raise SystemExit(f"La IA no devolvió un guion válido: {e}")
