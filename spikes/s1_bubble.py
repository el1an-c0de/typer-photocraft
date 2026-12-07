import json, time
from pcclient import PhotoCraftClient
c = PhotoCraftClient()
def r(cmd, **p):
    t=time.perf_counter(); out=c.run(cmd, **p); dt=(time.perf_counter()-t)*1000
    print(f"{cmd} {dt:.1f}ms ->", json.dumps(out, ensure_ascii=False)[:200]); return out
r("file.new", width=1200, height=1600, mode="rgb", depth=8, background="white", name="typer-spike")
# outer shape: ellipse + tail triangle
r("select.rect", x=200, y=200, width=700, height=450, ellipse=True)
r("select.lasso", points=[[420,600],[480,600],[330,820]], polygonal=True, mode="add")
r("edit.fill", contents="color", color="#000000")
r("select.modify.contract", radius=6)
r("edit.fill", contents="color", color="#ffffff")
# second bubble, black narration box
r("select.rect", x=250, y=1000, width=600, height=300)
r("edit.fill", contents="color", color="#000000")
r("select.deselect")
r("select.magicWand", x=550, y=425, tolerance=32)
d = r("document.inspect")
print("selectionBounds", d["selectionBounds"], "history", d["history"][-3:])
c.call("ui.screenshot", {"path": "shot2.png"})
