import json, time
from pcclient import PhotoCraftClient, pipeline, cmd
c = PhotoCraftClient()
def show(label, rep): print(label, "->", (rep.get("error") if not rep["ok"] else json.dumps(rep["result"], ensure_ascii=False)[:300]))
layers = c.run("layer.list")["layers"]; tid = [l["id"] for l in layers if l["kind"] == "Type"][0]
d0 = c.run("document.inspect"); n0 = len(d0["history"])
K = "typer-apply"
res = pipeline(c, [
  cmd("type.edit", layer=tid, text="**¡Hola!** esto es *cursiva* normal", coalesce=K),
  cmd("type.setStyle", layer=tid, range=[0, 6], fauxBold=True, coalesce=K),
  cmd("type.setStyle", layer=tid, range=[16, 23], fauxItalic=True, coalesce=K),
  cmd("type.setStyle", layer=tid, leading=40, tracking=50, horizontalScale=95, coalesce=K),
  cmd("type.info", layer=tid),
  cmd("document.inspect"),
])
for i, r in enumerate(res[:4]): show(f"step{i}", r)
print("runs", [(r["start"], r["end"], r["style"]["faux_bold"], r["style"]["faux_italic"], r["style"]["leading_pt"], r["style"]["tracking"]) for r in res[4]["result"]["runs"]])
print("history+", res[5]["result"]["history"][n0:])
# missing font
show("missing font", pipeline(c, [cmd("type.setStyle", layer=tid, font="TahomaDoesNotExist")])[0])
show("tahoma", pipeline(c, [cmd("type.create", x=10, y=50, text="x", font="Tahoma", size=12)])[0])
pipeline(c, [cmd("history.undo")])
# metadata
show("xmp set", pipeline(c, [cmd("layer.xmpMetadata", layer=tid, rawData='<x:xmpmeta xmlns:x="adobe:ns:meta/"><typer line="3" style="abc"/></x:xmpmeta>')])[0])
show("xmp get", pipeline(c, [cmd("layer.xmpMetadata", layer=tid)])[0])
show("history", pipeline(c, [cmd("document.inspect")])[0]["result"]["history"][-3:] and pipeline(c,[cmd("document.inspect")])[0])
# size +/- and convert
show("incSize", pipeline(c, [cmd("type.increaseSize")])[0])
show("toPoint", pipeline(c, [cmd("type.convertToPointText")])[0])
show("info", pipeline(c, [cmd("type.info", layer=tid)])[0])
# stroke read back
show("layer effects?", pipeline(c, [cmd("layer.layerStyle.defaultFor", kind="stroke")])[0])
