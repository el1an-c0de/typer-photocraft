import json, time
from pcclient import PhotoCraftClient, pipeline, cmd
c = PhotoCraftClient()
c.run("select.rect", x=250, y=1000, width=600, height=300)   # narration box selection
d0 = c.run("document.inspect"); n0 = len(d0["history"]); sel = d0["selectionBounds"]
K = "typer-paste-2"; size = 28
t = time.perf_counter()
r1 = pipeline(c, [cmd("type.create", x=sel[0], y=sel[1], text="Mientras tanto, en otra parte...",
                      box=[sel[0], sel[1], sel[2]*0.9, sel[3]], font="AnimeAce2.0BB", size=size,
                      color="#ffffff", align="center", name="TypeR narration", coalesce=K)])[0]
b = r1["result"]["bounds"]
r2 = pipeline(c, [cmd("type.edit", box=[sel[0], sel[1], sel[2]*0.9, (b[3]-b[1])+size+2], coalesce=K), cmd("type.info")])
b2 = r2[1]["result"]["bounds"]
cx = sel[0]+sel[2]/2; cy = sel[1]+sel[3]/2
r3 = pipeline(c, [cmd("layer.translate", dx=round(cx-(b2[0]+b2[2])/2), dy=round(cy-(b2[1]+b2[3])/2), coalesce=K),
                  cmd("document.inspect")])
print(f"paste {(time.perf_counter()-t)*1000:.0f} ms")
print("history+", r3[1]["result"]["history"][n0:])
u = pipeline(c, [cmd("history.undo"), cmd("layer.list"), cmd("document.inspect")])
print("after 1 undo layers:", [l["name"] for l in u[1]["result"]["layers"]], "sel", u[2]["result"]["selectionBounds"])
pipeline(c, [cmd("history.redo")])
