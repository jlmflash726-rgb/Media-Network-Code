# Estudio de video

Videos verticales en español: idea → guion → voz → render → aprobación → publicación → métricas.

## Instalar
Necesitas Python 3.10+ y FFmpeg en el PATH.

    pip install -r requirements.txt
    cp .env.example .env    # y completa los datos

## Usar
    python -m pipeline nuevo "datos curiosos del mundo"
    # pon 01.png, 02.png... (o .mp4) en proyectos/<id>/imagenes
    # opcional: proyectos/<id>/musica.mp3
    python -m pipeline producir <id>
    python -m pipeline aprobar <id>
    python -m pipeline publicar <id> facebook:mundo youtube
    python -m pipeline metricas     # las vistas guían las próximas ideas

Puedes editar el guion en `proyectos/<id>/proyecto.json` antes de `producir`.

## Credenciales
- **IA:** URL, clave y modelo de un proveedor compatible con OpenAI.
- **Facebook:** token de página con permisos para publicar y leer métricas (`pages_show_list`, `pages_manage_posts`, `pages_read_engagement`, `read_insights`).
- **YouTube:** activa YouTube Data API v3, crea un cliente OAuth de escritorio y corre `python auth_youtube.py`.

## Límites
- Las imágenes se generan fuera (con la herramienta que prefieras) usando los prompts que se imprimen.
- Instagram y TikTok no están incluidos.
- YouTube deja en privado las subidas de proyectos de API sin auditar.
- edge-tts es un servicio no oficial y puede fallar o cambiar.
- Si usas imágenes o voz de IA realistas, márcalo en cada plataforma.
- Nunca subas `.env` a GitHub.
