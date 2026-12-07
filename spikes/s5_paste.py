import json, time
from pcclient import PhotoCraftClient, pipeline, cmd
c = PhotoCraftClient()
faces = c.run("type.fonts", family="Anime Ace 2.0 BB")["faces"]; print([f["postscriptName"] for f in faces])
ps = faces[0]["postscriptName"]
d0 = c.run("document.inspect"); n0 = len(d0["history"])
sel = [207, 206, 686, 440]          # adjusted selection from s4b
w = sel[2]*0.9; h = sel[3]
text = "¡Hola! Esto es una prueba del pegado de TypeR en PhotoCraft."
t = time.perf_counter()
res = c.run("type.create", x=sel[0], y=sel[1], text=text, box=[sel[0], sel[1], w, h], font=ps, size=30,
            color="#000000", align="center", name="TypeR test")
print("create", res, f"{(time.perf_counter()-t)*1000:.0f}ms")
info = c.run("type.info")
print(json.dumps({k: info[k] for k in info if k not in ("runs","paragraphs")}, ensure_ascii=False)[:1500])
print("runs", json.dumps(info.get("runs"))[:700])
d = c.run("document.inspect"); print("history+", d["history"][n0:])
c.call("ui.screenshot", {"path": "shot3.png"})
