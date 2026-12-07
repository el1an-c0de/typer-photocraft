import json, time
from pcclient import PhotoCraftClient, pipeline, cmd
c = PhotoCraftClient()
d0 = c.run("document.inspect"); n = len(d0["history"]); print("before", d0["selectionBounds"], "states", n)
text_size = 30
seq = [cmd("select.modify.expand", radius=text_size), cmd("select.modify.contract", radius=text_size)]
for a in [5]*6: seq.append(cmd("select.modify.contract", radius=a))
for a in [5]*6: seq.append(cmd("select.modify.expand", radius=a))
seq.append(cmd("document.inspect"))
t=time.perf_counter()
res = pipeline(c, seq)
print("errors", [r.get("error") for r in res if not r["ok"]])
adj = res[-1]["result"]["selectionBounds"]
back = pipeline(c, [cmd("history.selectState", state=n-1), cmd("history.deleteState", state=n), cmd("document.inspect")])
print(f"total {(time.perf_counter()-t)*1000:.0f} ms")
print("adjusted", adj)
d1 = back[-1]["result"]; print("after", d1["selectionBounds"], "states", len(d1["history"]), d1["history"][-2:], "canRedo", d1["canRedo"])
print([b.get("error") for b in back])
