# TypeR para PhotoCraft

Port de **TypeR 2.5.0** (panel de Photoshop para rotular manga y cómics) a
[PhotoCraft](https://github.com/storytold/photocraft).

> **Hecho y probado solo en CachyOS** (Arch) con **KDE Plasma 6.8 en Wayland**, Python 3.14, GTK 4.24 y
> libadwaita 1.10, con PhotoCraft **0.24.2 nativo** (`yay -S photocraft-bin`) y antes con **0.23.1 en
> Flatpak** de usuario. En otras distribuciones o escritorios debería funcionar lo esencial, pero:
>
> - Los nombres de los paquetes cambian.
> - Los atajos registrados por TypeR necesitan el portal `GlobalShortcuts`, que tienen KDE Plasma 6 y GNOME
>   recientes.
> - El PhotoCraft nativo necesita la versión 0.24 o posterior (la que tiene *Integraciones de IA*).

> Selección en el globo → atajo → la línea del guion se pega con su estilo, centrada en el globo → la
> siguiente línea queda lista.

PhotoCraft no tiene paneles para plug‑ins, así que TypeR es una **ventana aparte** que controla PhotoCraft
por su canal de control local (`127.0.0.1`, autenticado con un token que nunca sale de tu equipo).

## Requisitos

- PhotoCraft **nativo 0.24 o posterior** (en CachyOS: `yay -S photocraft-bin`) o el **Flatpak**
  `ai.storyteller.photocraft`.
- Python 3 con PyGObject, GTK 4 y libadwaita. En CachyOS/Arch:

  ```bash
  sudo pacman -S --needed python-gobject gtk4 libadwaita
  ```

  En CachyOS ya vienen con el escritorio KDE. Usa el Python del sistema, no uno de `pyenv`/`conda`, que no
  trae PyGObject.

## Instalación

Con PhotoCraft **cerrado**, desde la carpeta de TypeR:

```bash
./install.sh
```

No copia nada: TypeR se ejecuta desde esta carpeta (si la mueves, vuelve a ejecutar `./install.sh`). El
instalador añade:

- La entrada **TypeR for PhotoCraft** al menú de aplicaciones, con una acción por orden (pegar,
  aplicar...). KDE permite asignar atajos a esas acciones. El `.desktop` también hace falta para que el
  escritorio reconozca a TypeR en el portal de atajos globales.
- El icono y el enlace `~/.local/bin/typer-pc`.
- La **conexión de PhotoCraft con TypeR**, para que PhotoCraft la abra siempre, lo abras como lo abras
  (menú, lanzador de TypeR, un archivo). Así TypeR se conecta al PhotoCraft que ya tienes abierto y nunca
  abre otro:
  - **PhotoCraft nativo:** activa *Editar › Preferencias › Integraciones de IA* en
    `~/.config/photocraft/config.toml` (`connectAgents`, `controlPort`, `readRoot` y `writeRoot`). Guarda
    antes tus valores en `~/.config/typer-photocraft/photocraft-integrations.json` y deja una copia del
    archivo en `config.toml.typer-bak`. PhotoCraft publica entonces la conexión en
    `~/.config/photocraft/agent-connection.json`, y TypeR la lee de ahí. El token lo crea PhotoCraft
    (`agent-control.token`, permisos `0600`) y nunca pasa por la línea de órdenes.
  - **Flatpak:** un *override* con las variables `PHOTOCRAFT_CONTROL_*`.

  Si PhotoCraft está abierto, el instalador te pide que lo cierres y lo ejecutes otra vez, para que
  PhotoCraft no pise el cambio al cerrarse. Para no tocar PhotoCraft: `./install.sh --no-photocraft`.

  La carpeta en la que PhotoCraft podrá abrir y guardar páginas es `TYPER_PC_ROOT` (por defecto
  `~/Documents`, que tiene que existir; tus capítulos tienen que estar dentro), y el puerto `TYPER_PC_PORT`
  (7878). Si los cambias, vuelve a ejecutar el instalador con ellos:

  ```bash
  TYPER_PC_ROOT="$HOME/Pictures/Manga" ./install.sh
  ```

**Si cambias de PhotoCraft** (por ejemplo, del Flatpak al nativo), vuelve a ejecutar `./install.sh`.

### Desinstalar

```bash
./uninstall.sh
```

Quita la entrada del menú, el icono y el enlace, y deja las preferencias de PhotoCraft como estaban antes
de instalar. Tus estilos y ajustes se conservan en `~/.config/typer-photocraft/`.

## Uso

Abre **TypeR for PhotoCraft** desde el menú, o:

```bash
bin/typer-photocraft
```

Abre la ventana de TypeR. Si PhotoCraft está cerrado, lo abre también; si ya está abierto, **no abre
otro**: se conecta al tuyo. Si ese PhotoCraft se abrió antes de instalar TypeR (sin el canal de control),
TypeR te avisa: ejecuta `./install.sh`, cierra PhotoCraft y vuelve a abrirlo.

El punto de la barra de título indica la conexión: verde = conectado, rojo = sin conexión (clic para
reintentar; TypeR también reintenta solo cada 5 s). Los atajos no abren otro PhotoCraft: con TypeR cerrado,
`typer-pc show` abre TypeR (y PhotoCraft solo si estaba cerrado) y los demás no hacen nada.

1. Pulsa ✎ en **Guion** y pega el texto; vuelve a pulsarlo para ver la lista de líneas. Las líneas `## …`
   se ignoran, `Page N` separa páginas, y un prefijo de estilo (p. ej. `N:`) elige el estilo y no se
   pega. `//` repite el estilo de la línea anterior.
2. Crea estilos con **+** en **Estilos** y carpetas con el botón de carpeta. El editor tiene todos los
   campos de TypeR y **Copiar estilo de la capa** (la capa de texto activa de PhotoCraft, con su trazo).
   Arriba, una **vista previa** dibuja la línea actual con la fuente y los ajustes que vas eligiendo
   (aproximada: el tamaño se adapta al recuadro), y la lista de fuentes muestra cada una con su letra.
   Un ⚠ indica que la fuente no está instalada en PhotoCraft. En cada estilo: el ojo activa o desactiva
   sus prefijos, − / + cambia el tamaño, ⋯ duplica, marca por defecto, sube/baja o elimina.
3. En PhotoCraft selecciona el globo (varita mágica, lazo...) y pulsa **Pegar** (o el atajo global).
4. Con capas de texto seleccionadas en PhotoCraft:
   - **Aplicar** pone el texto y el estilo de la línea actual en ellas y pasa a la siguiente línea.
   - El icono de pegar al lado de cada línea del guion pone solo el texto de esa línea; la capa conserva su
     estilo.
   - En el menú ⋯ de un estilo, **Aplicar estilo a la capa actual** cambia solo el estilo, y hay otra
     opción para conservar el tamaño.
   - Cada capa mantiene su centro.
5. **Alinear** centra la capa de texto en la selección. Si no hay selección, usa la varita sobre el globo
   que está a la izquierda de la capa, igual que TypeR. − / + cambia el tamaño de las capas seleccionadas
   en los puntos que indica el campo del medio.

Páginas: con el botón de imágenes de la barra de título elige las páginas del capítulo (PSD, PSB, PNG,
JPEG o `.pcraft`). Se ordenan por número, y la imagen N corresponde a la línea `Page N` del guion. Al
cambiar de línea, TypeR abre en PhotoCraft la página de esa línea (si ya está abierta, la trae al frente).
Pegar la última línea de una página no avanza: pasa a la siguiente página con ▼ o con el botón de
siguiente página. Con **Cerrar automáticamente el PSD**, al abrir una página nueva se guarda y cierra la
anterior que abrió TypeR. Las páginas PNG o JPEG se guardan como un `.psd` a su lado (PhotoCraft no puede
guardar capas de texto en PNG) y, desde entonces, TypeR abre ese PSD. Las páginas tienen que estar dentro de
`TYPER_PC_ROOT`.

Multiglobo (**MB** en la barra de título):

1. Selecciona los globos uno a uno; cada selección nueva se guarda con la línea actual y pasa a la
   siguiente.
2. **Pegar** llena todos los globos guardados de una vez, en un solo paso de deshacer.
3. − quita la última selección; si lo mantienes pulsado 1 s, las quita todas. + guarda la selección actual.

TypeR guarda los límites tal cual (sin el suavizado del pegado normal), igual que en Photoshop.

Ajustes (⚙):

- **General:** idioma, texto de punto o de párrafo, margen interno, escala global del texto, paso del tamaño,
  Markdown (`**negrita**`, `*cursiva*`), derecha a izquierda, modo Oriente Medio, redimensionar la caja al
  centrar, etiquetas ignoradas y estilo por defecto.
- **Atajos:** atajos globales (ver más abajo).
- **Datos:** estados guardados; importar y exportar bibliotecas en el **mismo JSON que TypeR**, así que puedes intercambiarlas con
  quien use TypeR en Photoshop. Se importan carpetas exportadas, bibliotecas y archivos de ajustes.

Variables de entorno:

- `TYPER_PC_ROOT`: carpeta en la que PhotoCraft podrá abrir y guardar páginas. Por defecto es
  `~/Documents` y tiene que estar dentro de Documentos o Imágenes.
- `TYPER_PC_PORT`: puerto del canal de control (por defecto 7878).

## Atajos globales

En Wayland una app no puede leer el teclado mientras PhotoCraft tiene el foco, así que los atajos de TypeR
son **atajos del escritorio**. Hay dos formas:

1. **Que TypeR los registre** (recomendado; KDE Plasma 6). En *Ajustes → Atajos* activa **Dejar que TypeR
   registre sus atajos**. KDE muestra una vez su diálogo para aceptar o cambiar las teclas; desde entonces
   funcionan con cualquier ventana delante, mientras TypeR esté abierto. **Cambiar las teclas en las
   preferencias del sistema** abre la configuración de KDE. Requiere haber ejecutado `./install.sh`.
   Si ya tienes atajos creados a mano con las mismas teclas, quítalos.
2. **A mano**: *Preferencias del sistema → Teclado → Accesos rápidos → Añadir nuevo → Orden o script* con
   `typer-pc <acción>`, o asigna teclas a las acciones de la entrada *TypeR for PhotoCraft*. *Ajustes →
   Atajos* lista las órdenes con un botón para copiarlas.

| Acción | Orden | Tecla propuesta |
| --- | --- | --- |
| Pegar | `typer-pc paste` | `Meta+Ctrl+V` |
| Aplicar texto y estilo | `typer-pc apply` | `Meta+Shift+V` |
| Insertar solo el texto | `typer-pc insert` | `Meta+Alt+V` |
| Centrar / alinear | `typer-pc center` | `Meta+Alt+C` |
| Línea siguiente | `typer-pc next` | `Meta+Ctrl+N` |
| Línea anterior | `typer-pc prev` | `Meta+Ctrl+B` |
| Tamaño + / − | `typer-pc size-up` / `size-down` | `Meta+Ctrl++` / `Meta+Ctrl+-` |
| Página siguiente | `typer-pc next-page` | `Meta+Ctrl+AvPág` |
| Multiglobo sí/no | `typer-pc multi` | `Ctrl+Alt+M` |
| Mostrar TypeR | `typer-pc show` | — |

Los atajos de TypeR en Photoshop son solo modificadores (`Win+Ctrl`), y KDE no los acepta, así que cada uno
lleva una tecla.

Dentro de la ventana de TypeR:

- `Ctrl+Enter` o `Ctrl+↓`: línea siguiente.
- `Ctrl+↑`: línea anterior.
- `Ctrl+Shift+Enter`: pegar.
- `Ctrl+Alt+Enter`: aplicar.
- `Ctrl+Alt+C`: centrar.
- `Ctrl+Shift++` / `Ctrl+Shift+-`: tamaño.
- `Ctrl+Shift+AvPág`: siguiente página.
- `Ctrl+Alt+M`: multiglobo.

Consejo: KDE puede mantener TypeR siempre encima con una *regla de ventana*. No tapes del todo la ventana
de PhotoCraft: en Wayland deja de atender al canal de control mientras no se ve.

## Estado

Versión 1.0.0: todas las funciones de TypeR 2.5.0 que PhotoCraft permite. Diferencias:

- Ventana aparte en vez de panel acoplado: PhotoCraft no tiene paneles para extensiones.
- Atajos del escritorio en vez de leer el teclado; no hay atajos de solo modificadores.
- Las páginas PNG/JPEG se guardan como PSD al cerrarlas automáticamente.
- Sin aviso de "suelta Shift" en el multiglobo.
- Sin temas CSS de TypeR: se usa el tema claro/oscuro del sistema.
- Sin actualizador automático.
- Los campos de Oriente Medio (`diacXOffset`, `markYDistFromBaseline`) se guardan en el JSON, pero
  PhotoCraft no los usa.

Ajustes → Datos → **Estados** guarda instantáneas con nombre del guion, las páginas, la línea y el estilo
actuales, como en TypeR.

Datos: `~/.config/typer-photocraft/storage.json` (mismas claves que TypeR).

## Desarrollo

```bash
python3 -m unittest discover -s tests
```

## Licencia

MIT. Basado en TypeR 2.5.0, © 2017 Swirt (Swirt & SeanR & Sakushi), MIT; sus traducciones se usan sin
cambios. Ver `LICENSE`.
