# Spikes de la fase 0 (desechables)

Pruebas de viabilidad de TypeR para PhotoCraft 0.23.1 (Flatpak). Resultados en `../../CLAUDE.md`.

```bash
./launch.sh "$PWD/work"        # PhotoCraft con canal de control en 127.0.0.1:7878, raíz = work/
python3 s1_bubble.py           # documento de prueba con globo con cola + cuadro negro, varita en el globo
python3 s4b.py                 # secuencia de selección de TypeR + borrado de los pasos temporales
python3 s5_paste.py            # capa de texto de párrafo en el globo
python3 s6_finish.py           # ajustar caja, centrar, trazo, todo con `coalesce`
python3 s7_onestep.py          # pegado completo = 1 paso de historial; deshacer
python3 s8_misc.py             # runs (Markdown), fuente inexistente, XMP, tamaño, texto de punto
python3 s9_pages.py            # app.save / app.open dentro de la raíz
python3 pcclient.py document.inspect   # cualquier comando a mano
```

`pcclient.py` (cliente con autenticación HMAC y `pipeline()`) es la base del cliente definitivo.
`work/` contiene capturas y archivos generados.
