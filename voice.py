"""Etapa 3: voz superpuesta (edge-tts, servicio gratuito no oficial)."""
import asyncio, edge_tts
from .common import env, folder

async def _speak(text, voice, out):
    await edge_tts.Communicate(text, voice).save(str(out))

def generate(project):
    d = folder(project["id"]) / "audio"; d.mkdir(exist_ok=True)
    voice = env("VOZ", "es-DO-EmilioNeural")
    for i, scene in enumerate(project["guion"]["escenas"], 1):
        asyncio.run(_speak(scene["narracion"], voice, d / f"{i:02}.mp3"))
