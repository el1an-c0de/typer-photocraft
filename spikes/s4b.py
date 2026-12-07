import json, time
from pcclient import PhotoCraftClient, pipeline, cmd
c = PhotoCraftClient()
c.run("select.magicWand", x=550, y=425, tolerance=32)   # fresh action: drops old redo states
d0 = c.run("document.inspect"); n = len(d0["history"]); print("before", d0["selectionBounds"], "states", n, "redo", d0["canRedo"])
seq = [cmd("select.modify.expand", radius=30), cmd("select.modify.contract", radius=30)]
seq += [cmd("select.modify.contract", radius=5)]*6 + [cmd("select.modify.expand", radius=5)]*6
seq.append(cmd("document.inspect"))
t=time.perf_counter()
res = pipeline(c, seq); adj = res[-1]["result"]["selectionBounds"]
back = pipeline(c, [cmd("history.deleteState", state=n), cmd("document.inspect")])
print(f"total {(time.perf_counter()-t)*1000:.0f} ms adjusted {adj}")
print("deleteState ->", back[0])
d1 = back[-1]["result"]; print("after", d1["selectionBounds"], "states", len(d1["history"]), d1["history"][-2:], "redo", d1["canRedo"])
