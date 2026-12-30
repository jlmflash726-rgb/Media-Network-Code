"""Ejecutar una vez en tu PC, con client_secret.json (OAuth de escritorio) en la carpeta."""
from google_auth_oauthlib.flow import InstalledAppFlow

flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", [
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.readonly"])
print("YT_REFRESH_TOKEN=" + flow.run_local_server(port=0).refresh_token)
