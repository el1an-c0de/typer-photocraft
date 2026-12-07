import json, time
from pcclient import PhotoCraftClient
c = PhotoCraftClient(); c.connect()
# pipelined: send N requests at once, then read N replies
N=10
t=time.perf_counter()
for i in range(N):
    c.sock.sendall((json.dumps({"id":1000+i,"method":"engine.execute","params":{"command":"document.inspect"}})+"\n").encode())
got=0
while got<N:
    while b"\n" not in c.buf: c.buf+=c.sock.recv(1<<16)
    raw,c.buf=c.buf.split(b"\n",1); got+=1
print(f"pipelined {N}: {(time.perf_counter()-t)*1000:.0f} ms")
t=time.perf_counter()
for i in range(N): c.run("document.inspect")
print(f"sequential {N}: {(time.perf_counter()-t)*1000:.0f} ms")
t=time.perf_counter(); c.call("ui.inspect"); print(f"ui.inspect {(time.perf_counter()-t)*1000:.0f} ms")
c.run("history.selectState", **{}) if False else None
