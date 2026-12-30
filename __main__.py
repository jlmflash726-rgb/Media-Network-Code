"""Orquestador: python -m pipeline <comando>"""
import argparse, time
from . import ai, voice, render, qa, publish, analytics
from .common import folder, load, save

def main():
    ap = argparse.ArgumentParser(prog="pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    new = sub.add_parser("nuevo"); new.add_argument("nicho"); new.add_argument("--segundos", type=int, default=60)
    for name in ("producir", "aprobar"):
        sub.add_parser(name).add_argument("id")
    pub = sub.add_parser("publicar"); pub.add_argument("id"); pub.add_argument("destinos", nargs="+")
    sub.add_parser("metricas")
    a = ap.parse_args()

    if a.cmd == "nuevo":
        options = ai.ideas(a.nicho, analytics.history(a.nicho))
        for i, idea in enumerate(options, 1):
            print(f"{i}. {idea['titulo']} | {idea['gancho']}")
        idea = options[int(input("Elige una idea: ")) - 1]
        p = {"id": time.strftime("%Y%m%d-%H%M%S"), "nicho": a.nicho, "idea": idea,
             "guion": ai.script(a.nicho, idea, a.segundos)}
        save(p); (folder(p["id"]) / "imagenes").mkdir(exist_ok=True)
        for i, s in enumerate(p["guion"]["escenas"], 1):
            print(f"\n[{i:02}] {s['narracion']}\n     IMAGEN: {s['imagen_prompt']}")
        print(f"\nPon las imágenes/clips (01.png, 02.mp4...) en {folder(p['id'])/'imagenes'}"
              f"\nDespués: python -m pipeline producir {p['id']}")
        return
    if a.cmd == "metricas":
        for r in analytics.collect(): print(f"{r['vistas']:>8}  {r['destino']:<20} {r['titulo']}")
        return
    p = load(a.id)
    if a.cmd == "producir":
        ai.validate(p["guion"]); voice.generate(p); render.render(p)
        p.pop("aprobado", None); save(p)
        print("Listo:", folder(p["id"]) / "final.mp4", "| Avisos:", qa.check(p) or "ninguno")
    elif a.cmd == "aprobar":
        ok = qa.approve(p); save(p); print("Aprobado" if ok else "Rechazado")
    elif a.cmd == "publicar":
        publish.publish(p, a.destinos)

if __name__ == "__main__":
    main()
