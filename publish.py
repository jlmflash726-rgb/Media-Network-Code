"""Etapa 6: Facebook Reels (una o varias páginas) y YouTube Shorts."""
import requests
from .common import env, folder, sha256, save

def graph():
    return "https://graph.facebook.com/" + env("FB_GRAPH_VERSION", "v26.0")

def check_response(r):
    if not r.ok:
        raise SystemExit(f"Error de la API ({r.status_code}): {r.text[:600]}")
    return r.json()

def facebook(video, guion, page):
    pid, token = env(f"FB_PAGE_{page.upper()}_ID"), env(f"FB_PAGE_{page.upper()}_TOKEN")
    url = f"{graph()}/{pid}/video_reels"
    start = check_response(requests.post(url, data={"upload_phase": "start", "access_token": token}, timeout=60))
    with open(video, "rb") as f:
        check_response(requests.post(start["upload_url"], data=f, timeout=600, headers={
            "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(video.stat().st_size)}))
    check_response(requests.post(url, data={
        "upload_phase": "finish", "video_id": start["video_id"], "video_state": "PUBLISHED",
        "description": guion["descripcion"], "access_token": token}, timeout=120))
    return start["video_id"]

def youtube_client():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    creds = Credentials(None, refresh_token=env("YT_REFRESH_TOKEN"), client_id=env("YT_CLIENT_ID"),
        client_secret=env("YT_CLIENT_SECRET"), token_uri="https://oauth2.googleapis.com/token")
    return build("youtube", "v3", credentials=creds)

def youtube(video, guion):
    from googleapiclient.http import MediaFileUpload
    body = {"snippet": {"title": guion["titulo"][:100], "description": guion["descripcion"], "categoryId": "27"},
            "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}}
    return youtube_client().videos().insert(part="snippet,status", body=body,
        media_body=MediaFileUpload(str(video), resumable=True)).execute()["id"]

def publish(project, targets):
    video = folder(project["id"]) / "final.mp4"
    if project.get("aprobado") != sha256(video):
        raise SystemExit("Falta aprobación (o el video cambió después de aprobarlo).")
    done = project.setdefault("publicado", {})
    for target in targets:
        if target in done:
            print(f"{target}: ya publicado, se omite"); continue
        kind, _, page = target.partition(":")
        if kind == "facebook" and page: done[target] = facebook(video, project["guion"], page)
        elif target == "youtube": done[target] = youtube(video, project["guion"])
        else: raise SystemExit("Destinos válidos: youtube, facebook:<pagina>")
        save(project)
        print(f"{target}: enviado, id {done[target]}")
