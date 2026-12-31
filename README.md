# Estudio de video (panel web)

## Desplegar (ejemplo en Render)
1. Crea un Web Service desde este repositorio con entorno **Docker** (instala FFmpeg solo).
2. No pongas comando de inicio: ya está en el Dockerfile.
3. En las variables de entorno añade las de `variables-ejemplo.txt`. `PANEL_PASSWORD` es obligatoria.
4. Al entrar, el usuario puede ser cualquiera; la contraseña es `PANEL_PASSWORD`.

## Uso
Tema → idea → guion → subir una imagen por escena → Crear video → Aprobar → Publicar.

## Límites
- Sin disco persistente, los proyectos y métricas se borran al reiniciar o redesplegar.
- Un plan con poca memoria puede fallar al crear el video.
- YouTube: corre `auth_youtube.py` en una computadora para obtener el token. Las subidas de APIs sin auditar quedan privadas.
- Nunca escribas tus claves en archivos del repositorio.
