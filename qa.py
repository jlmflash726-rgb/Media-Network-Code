"""Etapa 5: control automático + aprobación humana."""
import json
from .common import folder, run, sha256

def check(project):
    video = folder(project["id"]) / "final.mp4"
    info = json.loads(run("ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", video))
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    seconds = float(info["format"]["duration"])
    problems = []
    if (v["width"], v["height"]) != (1080, 1920): problems.append("resolución distinta de 1080x1920")
    if not any(s["codec_type"] == "audio" for s in info["streams"]): problems.append("sin audio")
    if not 3 <= seconds <= 90: problems.append(f"duración {seconds:.0f}s fuera de 3-90s")
    missing = [i for i in range(1, len(project["guion"]["escenas"]) + 1)
               if not list((folder(project["id"]) / "imagenes").glob(f"{i:02}.*"))]
    if missing: problems.append(f"escenas sin imagen: {missing}")
    return problems

def approve(project):
    problems = check(project)
    if problems:
        raise SystemExit("No pasa el control:\n- " + "\n- ".join(problems))
    video = folder(project["id"]) / "final.mp4"
    print(f"Mira el video: {video}\nFuentes a verificar: {project['guion']['fuentes']}")
    if input("¿Aprobar para publicar? (si/no): ").strip().lower() not in ("si", "sí"):
        project.pop("aprobado", None); return False
    project["aprobado"] = sha256(video)
    return True
