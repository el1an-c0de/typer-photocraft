import json, os, time
from pcclient import PhotoCraftClient, pipeline, cmd
c = PhotoCraftClient()
W = os.path.abspath("work")
def call(m, p=None):
    try: r = c.call(m, p or {}); print(m, json.dumps(p), "->", json.dumps(r, ensure_ascii=False)[:250]); return r
    except Exception as e: print(m, json.dumps(p), "ERROR", e)
call("app.save", {"path": "page_01.png"})
call("app.save", {"path": W + "/page_02.png"})
call("app.save", {"path": "/tmp/outside.png"})
t = time.perf_counter(); r = call("app.open", {"path": "page_01.png"}); print(f"open {(time.perf_counter()-t)*1000:.0f}ms")
s = c.run("session.inspect"); print(json.dumps(s, ensure_ascii=False)[:600])
