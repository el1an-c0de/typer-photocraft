import json, time
from pcclient import PhotoCraftClient, pipeline, cmd
c = PhotoCraftClient()
d0 = c.run("document.inspect"); n0 = len(d0["history"]); print(d0["history"][-2:])
sel = [207, 206, 686, 440]; size = 30
info = c.run("type.info")
b = info["bounds"]                       # x0,y0,x1,y1
w = info["shape"]["Box"]["width"]
new_h = (b[3]-b[1]) + size + 2
K = "typer-paste-1"
res = pipeline(c, [
    cmd("type.edit", box=[sel[0], sel[1], w, new_h], coalesce=K),
    cmd("type.info"),
])
print("edit", res[0])
b2 = res[1]["result"]["bounds"]; print("bounds after box", b2, res[1]["result"]["shape"])
cx = sel[0] + sel[2]/2; cy = sel[1] + sel[3]/2
dx = round(cx - (b2[0]+b2[2])/2); dy = round(cy - (b2[1]+b2[3])/2)
res = pipeline(c, [
    cmd("layer.translate", dx=dx, dy=dy, coalesce=K),
    cmd("layer.layerStyle.stroke", size=3, position="outside", color="#ffffff", opacity=100, coalesce=K),
    cmd("type.info"), cmd("document.inspect"),
])
print([r.get("error") for r in res])
print("final bounds", res[2]["result"]["bounds"], "centre target", cx, cy)
print("history+", res[3]["result"]["history"][n0:])
c.call("ui.screenshot", {"path": "shot4.png"})
