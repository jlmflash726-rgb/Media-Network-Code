"""Etapa 4: edición y render con FFmpeg.

Cada escena se produce a 720x1280: si tiene imagen o clip subido se usa
ese archivo; si no, el motor anim2d la anima en 2D automáticamente (con
subtítulos palabra por palabra ya dibujados). Al final se escala todo a
1080x1920 en una sola pasada, que es más ligero que producir cada escena
a 1080 en instancias pequeñas (512 MB, p. ej. Render Free).
"""
from common import folder, run, duration

W, H, FPS = 720, 1280, 24          # tamaño de cada escena
FW, FH = 1080, 1920                # tamaño final del video
# Codificación ligera: cabe en instancias pequeñas (512 MB, p. ej. Render Free).
X264 = ["-preset", "ultrafast", "-threads", "1", "-crf", "20"]
FIT = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"


def stamp(t):
    cs = round(t * 100)
    return f"{cs//360000}:{cs//6000%60:02}:{cs//100%60:02}.{cs%100:02}"


def subtitles(scenes, lengths, es_2d, out):
    """Subtítulos ASS solo para escenas con archivo subido.

    Las escenas 2D ya llevan los subtítulos dibujados palabra por palabra;
    incluirlas aquí los duplicaría. Devuelve False si ninguna los necesita.
    """
    if all(es_2d):
        return False
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {FW}
PlayResY: {FH}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, Bold, Outline, Alignment, MarginL, MarginR, MarginV
Style: S,Arial,84,&H0000FFFF,&H00000000,1,6,2,80,80,420

[Events]
Format: Layer, Start, End, Style, Text
"""
    lines, t = [], 0.0
    for scene, length, animada in zip(scenes, lengths, es_2d):
        if not animada:
            words = scene["narracion"].replace("{", "(").replace("}", ")").split()
            at = t
            for i in range(0, len(words), 3):
                chunk = words[i:i + 3]
                end = at + length * len(chunk) / len(words)
                lines.append(
                    f"Dialogue: 0,{stamp(at)},{stamp(end)},S,{' '.join(chunk)}")
                at = end
        t += length
    out.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")
    return True


def render(project):
    d = folder(project["id"]).resolve()
    tmp = d / "tmp"
    tmp.mkdir(exist_ok=True)
    scenes, lengths, names, es_2d = project["guion"]["escenas"], [], [], []
    for i, scene in enumerate(scenes, 1):
        audio = d / "audio" / f"{i:02}.mp3"
        length = round(duration(audio) * FPS + 3) / FPS  # pequeña pausa
        found = sorted(p for p in (d / "imagenes").glob(f"{i:02}.*"))
        out = tmp / f"{i:02}.mp4"
        if not found:
            # Sin archivo subido: animación 2D automática con la mascota.
            import anim2d  # perezoso: Pillow/numpy solo al producir
            anim2d.render_scene(scene, length, audio, out, fps=FPS)
            es_2d.append(True)
        else:
            es_2d.append(False)
            if found[0].suffix.lower() in (".mp4", ".mov", ".webm"):
                src, vf = ["-stream_loop", "-1", "-i", found[0]], FIT + f",fps={FPS}"
            else:  # imagen fija con paneo lento (sin zoompan: mucha memoria)
                src = ["-loop", "1", "-framerate", FPS, "-i", found[0]]
                vf = (f"scale={round(W * 1.1)}:{round(H * 1.1)}:"
                      f"force_original_aspect_ratio=increase,"
                      f"crop={W}:{H}:x='(in_w-out_w)*(1-t/{length})':"
                      f"y='(in_h-out_h)/2'")
            run("ffmpeg", "-y", *src, "-i", audio, "-map", "0:v", "-map", "1:a",
                "-vf", vf + ",setsar=1", "-af", "apad", "-t", length,
                "-r", FPS, "-c:v", "libx264", *X264, "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-ar", "48000", "-ac", "2", out)
        lengths.append(length)
        names.append(f"file '{out.name}'")
    (tmp / "lista.txt").write_text("\n".join(names))
    run("ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "lista.txt",
        "-c", "copy", "unido.mp4", cwd=tmp)
    con_subs = subtitles(scenes, lengths, es_2d, tmp / "subs.ass")
    vf = f"scale={FW}:{FH}:flags=bilinear" + (",ass=subs.ass" if con_subs else "")
    args = ["ffmpeg", "-y", "-i", "unido.mp4"]
    music = d / "musica.mp3"
    if music.exists():
        args += ["-stream_loop", "-1", "-i", music, "-filter_complex",
                 f"[0:v]{vf}[v];[1:a]volume=0.12[m];"
                 "[0:a][m]amix=inputs=2:duration=first:normalize=0[a]",
                 "-map", "[v]", "-map", "[a]"]
    else:
        args += ["-vf", vf]
    # Pasada final a crf 23: el video ya viene de 720 y el peso baja mucho
    # sin pérdida visible en dibujo plano.
    run(*args, "-c:v", "libx264", "-preset", "ultrafast", "-threads", "1",
        "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac",
        "-movflags", "+faststart", d / "final.mp4", cwd=tmp)
