"""Etapa 3: voz superpuesta (edge-tts, servicio gratuito no oficial).

Voz por defecto: hombre joven y cercano, ritmo ágil como los Shorts de
curiosidades. Se cambia con las variables VOZ, VOZ_VELOCIDAD y VOZ_TONO.
"""
import asyncio, edge_tts
from common import env, folder

VOZ_DEFECTO = "es-MX-JorgeNeural"


async def _speak(text, voice, out, rate="+12%", pitch="+0Hz"):
    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(str(out))


def muestra(texto, voz, out, velocidad="+12%", tono="+0Hz"):
    """Genera un audio corto de prueba con la voz pedida."""
    asyncio.run(_speak(texto[:300], voz, out, velocidad, tono))
    return out


def generate(project):
    d = folder(project["id"]) / "audio"; d.mkdir(exist_ok=True)
    voice = env("VOZ", VOZ_DEFECTO)
    rate = env("VOZ_VELOCIDAD", "+12%")
    pitch = env("VOZ_TONO", "+0Hz")
    for i, scene in enumerate(project["guion"]["escenas"], 1):
        asyncio.run(_speak(scene["narracion"], voice, d / f"{i:02}.mp3",
                           rate, pitch))
