import json, time
from pcclient import PhotoCraftClient
c = PhotoCraftClient()
def r(cmd, **p):
    t=time.perf_counter(); out=c.run(cmd, **p); dt=(time.perf_counter()-t)*1000
    s=json.dumps(out, ensure_ascii=False); print(f"{cmd} {dt:.1f}ms len={len(s)} ->", s[:250]); return out
h0 = c.run("document.inspect")["history"]
wp = r("select.toWorkPath", tolerance=2)
info = r("path.info", name="work")
sub = info["path"]["subpaths"]
print("subpaths", len(sub), "knots", [len(s["knots"]) for s in sub], "first", json.dumps(sub[0]["knots"][:2]))
d = c.run("document.inspect"); print("hasSelection", d["hasSelection"], "history+", d["history"][len(h0):])
r("path.list")
r("path.delete", name="work")
d = c.run("document.inspect"); print("hasSelection", d["hasSelection"], "history+", d["history"][len(h0):], "canUndo", d["canUndo"])
