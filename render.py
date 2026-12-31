"""Etapa 4: edición y render 1080x1920 con FFmpeg."""
from common import folder, run, duration

W, H, FPS = 1080, 1920, 24
# Codificación ligera: cabe en instancias pequeñas (512 MB, p. ej. Render Free).
X264 = ["-preset", "ultrafast", "-threads", "1", "-crf", "20"]
FIT = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"

def stamp(t):
    cs = round(t * 100)
    return f"{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}"

def subtitles(scenes, lengths, out):
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, Bold, Outline, Alignment, MarginL, MarginR, MarginV
Style: S,Arial,84,&H0000FFFF,&H00000000,1,6,2,80,80,420

[Events]
Format: Layer, Start, End, Style, Text
"""
    lines, t = [], 0.0
    for scene, length in zip(scenes, lengths):
        words = scene["narracion"].replace("{", "(").replace("}", ")").split()
        at = t
        for i in range(0, len(words), 3):
            chunk = words[i:i+3]
            end = at + length * len(chunk) / len(words)
            lines.append(f"Dialogue: 0,{stamp(at)},{stamp(end)},S,{' '.join(chunk)}")
            at = end
        t += length
    out.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")

def render(project):
    d = folder(project["id"]).resolve()
    tmp = d / "tmp"; tmp.mkdir(exist_ok=True)
    scenes, lengths, names = project["guion"]["escenas"], [], []
    for i, _ in enumerate(scenes, 1):
        audio = d / "audio" / f"{i:02}.mp3"
        length = round(duration(audio) * FPS + 3) / FPS  # pequeña pausa
        found = sorted(p for p in (d / "imagenes").glob(f"{i:02}.*"))
        if not found:
            src, vf = ["-f", "lavfi", "-i", f"color=c=0x1d2b53:s={W}x{H}:r={FPS}"], "null"
        elif found[0].suffix.lower() in (".mp4", ".mov", ".webm"):
            src, vf = ["-stream_loop", "-1", "-i", found[0]], FIT + f",fps={FPS}"
        else:  # imagen fija con paneo lento (sin zoompan: consume mucha memoria)
            src = ["-loop", "1", "-framerate", FPS, "-i", found[0]]
            vf = (f"scale={round(W * 1.1)}:{round(H * 1.1)}:force_original_aspect_ratio=increase,"
                  f"crop={W}:{H}:x='(in_w-out_w)*(1-t/{length})':y='(in_h-out_h)/2'")
        out = tmp / f"{i:02}.mp4"
        run("ffmpeg", "-y", *src, "-i", audio, "-map", "0:v", "-map", "1:a", "-vf", vf + ",setsar=1",
            "-af", "apad", "-t", length, "-r", FPS, "-c:v", "libx264", *X264, "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "48000", "-ac", "2", out)
        lengths.append(length); names.append(f"file '{out.name}'")
    (tmp / "lista.txt").write_text("\n".join(names))
    run("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "lista.txt", "-c", "copy", "unido.mp4", cwd=tmp)
    subtitles(scenes, lengths, tmp / "subs.ass")
    args = ["ffmpeg", "-y", "-i", "unido.mp4"]
    music = d / "musica.mp3"
    if music.exists():
        args += ["-stream_loop", "-1", "-i", music, "-filter_complex",
                 "[0:v]ass=subs.ass[v];[1:a]volume=0.12[m];[0:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                 "-map", "[v]", "-map", "[a]"]
    else:
        args += ["-vf", "ass=subs.ass"]
    run(*args, "-c:v", "libx264", *X264, "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-movflags", "+faststart", d / "final.mp4", cwd=tmp)
