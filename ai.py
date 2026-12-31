"""Etapas 1 y 2: ideación y guion estructurado.

El guion trae, por escena, el plan de animación 2D en el estilo de la
muestra de Claude: el objeto del tema es el protagonista con cara,
brazos y piernas, y cada escena puede ser de protagonista, multitud,
contador, tarjetas o familia. Solo se aceptan valores del catálogo de
common.CATALOGO_2D; el panel dibuja la animación automáticamente y
subir imágenes es opcional. Los guiones viejos con objeto/palabra_clave
e imagen_prompt siguen siendo válidos (modo manual).
"""
import json
import time

import requests

from common import env, CATALOGO_2D, ALIAS_EXPRESION_2D
from common import normalizar_escena_2d


def ask(prompt):
    """Llama al LLM con reintentos y modelos de respaldo.

    Si el modelo principal está saturado (429/503 o no responde en
    50 s), prueba modelos Gemini más ligeros antes de rendirse.
    """
    modelos = [env("LLM_MODEL"), "gemini-3.6-flash", "gemini-3.5-flash-lite"]
    ultimo_error = None
    for modelo in dict.fromkeys(m for m in modelos if m):
        for intento in range(2):
            try:
                r = requests.post(
                    env("LLM_BASE_URL").rstrip("/") + "/chat/completions",
                    headers={"Authorization": f"Bearer {env('LLM_API_KEY')}"},
                    json={"model": modelo,
                          "messages": [{"role": "user", "content": prompt}]},
                    timeout=50)
            except requests.RequestException as e:
                ultimo_error = e
                break  # sin respuesta: pasar al modelo de respaldo
            if r.status_code in (429, 503):
                ultimo_error = requests.HTTPError(
                    f"{r.status_code} con {modelo}", response=r)
                if intento == 0:
                    espera = r.headers.get("Retry-After", "")
                    time.sleep(min(10, float(espera)) if espera.isdigit() else 3)
                    continue
                break
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"]
            return json.loads(text[text.find("{"):text.rfind("}") + 1])
    raise ultimo_error  # agotados los modelos: error claro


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
    script["escenas"] = [normalizar_escena_2d(s) for s in script["escenas"]]
    for s in script["escenas"]:
        if not s["narracion"]:
            raise ValueError("cada escena necesita 'narracion'")
        s.pop("_normalizada", None)
        s.setdefault("imagen_prompt", "")  # compatibilidad con guiones viejos
    return script


def _catalogo_texto():
    lineas = []
    for campo in ("protagonista", "tipo_escena", "expresion", "pose", "fondo"):
        valores = CATALOGO_2D[campo]
        if campo == "expresion":  # en el prompt solo las expresiones nuevas
            valores = tuple(v for v in valores if v not in ALIAS_EXPRESION_2D)
        lineas.append(f"- {campo}: {' | '.join(valores)}")
    return "\n".join(lineas)


def script(nicho, idea, segundos=60):
    prompt = f"""Escribe el guion de un video vertical animado en 2D de unos {segundos} segundos.
Nicho: {nicho}. Idea: {json.dumps(idea, ensure_ascii=False)}.
Gancho fuerte en la primera escena, escenas de 3 a 5 segundos, gancho final. No inventes datos.
El video lo anima automáticamente el panel en estilo vector plano: el objeto del tema es el
protagonista con cara, brazos y piernas (ej.: una gota de sangre, el sol, un cerebro) y la
mascota es un niño con hoodie verde azulado. Por cada escena elige su plan visual SOLO con
estos valores exactos:
{_catalogo_texto()}
Cómo elegir tipo_escena:
- "protagonista": un personaje grande cuenta la escena (la mayoría).
- "contador": cuando la narración dice un número grande o una cantidad que impresiona;
  pon ese número entero en "numero" (ej. 2000000) y su unidad corta en "unidad_numero"
  (ej. "glóbulos rojos por segundo"). La tarjeta cuenta hasta el número y abajo aparece
  una multitud del protagonista.
- "multitud": cuando se habla de muchos/miles/millones sin un número exacto que mostrar,
  o con "numero" si también quieres la tarjeta contando.
- "tarjetas": pasos, meses, días o una lista corta en orden; pon de 2 a 4 textos muy
  cortos en "tarjetas" (ej. ["1","2","3","4"] con "etiqueta_tarjetas":"MES", o
  ["Pisa","Duele","Sana"]) y la etiqueta que se repite en "etiqueta_tarjetas" si aplica.
- "familia": herencia, mamá/papá/hijos o cuando la mascota con su familia cuenta mejor.
- protagonista: el objeto del tema de esa escena; usa "mascota" cuando habla el niño o
  no hay un objeto claro. Puede cambiar entre escenas si el tema cambia.
- expresion y pose deben contar lo que dice la narración ("viejo" = personaje anciano
  con bastón y color apagado; "estornudo" solo si estornuda).
- palabra_clave: 1 a 3 palabras en mayúsculas para destacar en tarjeta amarilla (dato o
  remate), o "" si esa escena no necesita ninguna. No la repitas en todas las escenas y
  déjala vacía en escenas de contador/tarjetas.
- fondo: color según el tema de la escena (ej. "rojo" sangre, "azul" agua/cielo,
  "naranja" sol/calor); varía entre escenas sin cambiar a cada rato sin motivo.
Responde SOLO JSON: {{"titulo":"","descripcion":"con hashtags","fuentes":["de dónde sale cada dato"],
"escenas":[{{"narracion":"","protagonista":"gota","tipo_escena":"protagonista","expresion":"feliz","pose":"stand","fondo":"rojo","numero":0,"unidad_numero":"","tarjetas":[],"etiqueta_tarjetas":"","palabra_clave":""}}]}}"""
    for attempt in range(3):
        try:
            return validate(ask(prompt))
        except (ValueError, KeyError) as e:
            if attempt == 2:
                raise SystemExit(f"La IA no devolvió un guion válido: {e}")
