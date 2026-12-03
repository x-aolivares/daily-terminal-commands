# daily-dev-tools (ddt)

Shortcuts del día a día para Git Bash. Los clonás donde sea, hacés `pip install -e .`
y te quedan comandos cortos (`gfp`, `gcp`, ...) en la terminal, en cualquier carpeta.

## Instalación

```bash
git clone git@github.com:x-aolivares/daily-dev-tools.git
cd daily-dev-tools
pip install -e .
eval "$(ddt setup)"        # una sola vez: instala bloque + aplica en esta terminal
```

`ddt setup` hace tres cosas:

1. escribe `~/.config/ddt/shortcuts.sh` (los aliases)
2. deja un bloque idempotente en `~/.bashrc` que agrega `Scripts/` al PATH y sourcea ese archivo
3. asegura que `~/.bash_profile` cargue `~/.bashrc` (Git Bash arranca como *login shell*, si no, el bloque nunca corre)

Como un proceso hijo no puede cambiar el entorno de su shell madre, el paso 3 se
aplica con `eval "$(...)"`: el stdout de `ddt setup` es código shell, y toda
salida humana va a stderr. Si lo corrés a pelo (sin `eval`), te imprime el
comando exacto que tenés que correr.

## Uso

```bash
gfp                     # git fetch --prune + git pull (rama actual)
gfp develop             # git pull origin develop (sin tocar tu rama)
gfp develop --checkout  # fetch + checkout develop + pull

gcp develop abc123      # fetch + checkout + pull --rebase + cherry-pick -x
gcp develop abc123 def  # varios commits
gcp develop abc123 --no-pull

gco develop             # git checkout
gco develop -b          # git checkout -b
gsync                   # fetch --prune + pull --rebase
gs                      # git status -sb
gl                      # git log --oneline -n 10
gl 30                   # -n 30

groot                   # cd a la raíz del repo
ggl 5                   # git log --stat de los últimos 5
```

Todos funcionan igual con el prefijo (`ddt gfp develop`): el alias es un wrapper
de una línea, así que no hay forma de que diverjan.

### Worktrees por historia

Un worktree se crea en `<WORKTREES_PATH>/<rama>/<proyecto>`, así que una misma
historia puede tener varios proyectos adentro.

```bash
gaw feature/X                 # crea el worktree desde la rama actual
gaw feature/X develop         # ... desde origin/develop
gaw rm YNC-3250               # borra TODOS los proyectos de la historia
gaw rm YNC-3250 --dry-run     # muestra qué borraría, sin tocar nada
gaw rm YNC-3250 --force       # fuerza worktrees con cambios sin commitear
```

- `WORKTREE_PATH` (en `.env` o variable de entorno) default:
  `C:/Development/worktrees` en Windows, `~/worktrees` en Linux/macOS.
- La historia se resuelve por sufijo: `YNC-3250` encuentra `feature/YNC-3250`.
  Si hay más de una coincidencia, pide la ruta exacta.
- `rm` es palabra reservada (no podés crear una rama llamada así).
- `gaw rm` no borra ramas git: solo worktrees y las carpetas que quedan vacías.

### Worktrees de todos los repos

```bash
gaw-all --work-branch feature/X                 # todos los repos
gaw-all transaction- --work-branch feature/X
gaw-all transaction- --work-branch feature/X --release-branch release/1.0
gaw-all transaction- --work-branch feature/X --from /c/Development/workspaces --dry-run
```

Busca en `WORKSPACE_PATH` (o `--from`) las carpetas que matcheen el patrón y crea
`<WORKTREE_PATH>/<rama>/<proyecto>` en cada repo. Si omitís el patrón, aplica a
todos los repos git. Si la rama release no existe en `origin`, usa
`--default-branch` (default: `master`). Una carpeta que ya existe y no es un
worktree se rechaza salvo que pases `--force`.

### Sincronizar todos los repos

```bash
gsync-all                                          # todos los repos
gsync-all yappy-                                   # solo los yappy-
gsync-all yappy- --update-from performance/upgrade
gsync-all yappy- --work-branch wb/YNC-1
gsync-all yappy- --resolve-stash theirs --abort-on-conflict
```

Para cada repo: `git fetch --prune`, cambia (o crea) la rama de trabajo si la
pediste, guarda cambios en stash, fusiona la rama remota y restaura el stash.
Si hay conflictos, el merge queda sin resolver para que lo arregles a mano
(salvo `--abort-on-conflict`). El log queda en `<root>/sync-all.log`.

### Actualizar versiones de los pom.xml

```bash
mbump transaction- --version 2.0.0
mbump "interbanking-" --version 2.0.0 --java-version 25
mbump "interbanking-" --dry-run
```

`mbump` solo toca los poms: properties de versión, `java.version` y
`maven.compiler.*`, el `<parent>` interno y la versión propia del proyecto.
Preserva comentarios y formato, y no compila nada. Si un pom falla, sigue con
los demás y devuelve exit 1.

Las properties de versión se configuran en el `.env` con
`POM_VERSION_PROPERTIES` (separadas por comas o espacios). Es la única fuente de
verdad: si no está definido, `mbump` falla.

### Compilar e instalar con Maven

```bash
mbuild transaction-
mbuild transaction- --tests          # sin -DskipTests
mbuild transaction- --keep-going     # no corta si un módulo falla
mbuild transaction- --dry-run        # muestra los comandos, no ejecuta
```

`mbuild` no modifica poms: solo ejecuta `mvn clean install -DskipTests` (o sin
`-DskipTests` con `--tests`). Ordena primero los módulos core (`dependencies`,
`library`, `parent`, `cross-model-json`, `model-domain`) y después el resto. Si
un módulo falla, corta salvo `--keep-going`.

### Flujo completo: bump + build

```bash
cd /c/Development/workspaces
mbump "interbanking-" --version 2.0.0 && mbuild "interbanking-"
```

Son comandos independientes a propósito: `mbump` no compila y `mbuild` no cambia
versiones. El `&&` hace que el build solo corra si el bump terminó bien.

### Apps Spring Boot

```bash
mrun                              # todas las apps del root
mrun transaction-                 # solo las que matcheen
mrun transaction- --timeout 600  # timeout por app, desde su lanzamiento
mrun transaction- --profile local
mstop                             # detiene todas
mstop transaction-                # solo las que matcheen
mstatus                           # qué quedó corriendo
```

Las apps se lanzan con `mvn spring-boot:run` en segundo plano y los logs van a
`<root>/.run-apps` (o `RUN_APPS_LOG_DIR`/`--logs`). El estado se guarda en
`~/.config/ddt/run-apps.json`, así que `mstop`/`mstatus` funcionan desde
cualquier carpeta. Además del estado, se buscan procesos Java cuyo
`multiModuleProjectDirectory` apunte al proyecto.

Al terminar, `mrun` muestra cuánto tardó cada app y el tiempo total:

```text
  ✔ OK      transaction-api  (puerto 8505 · 42.3s)
  ⏱️  Tiempo total: 43.1s
```

### Debug de varias apps en IntelliJ

`mrun --debug` levanta cada app con un puerto JDWP distinto:

```bash
mstop interbanking          # si ya estaban corriendo sin debug
mrun interbanking --debug
mrun interbanking --debug --debug-port 6000   # primer puerto JDWP
```

Al terminar muestra los puertos para adjuntar:

```text
🐞 Debug en IntelliJ (Run > Edit Configurations > Remote JVM Debug):
  transaction-interbanking: localhost:5005
  transaction-interbanking-router: localhost:5006
  transaction-refund-interbanking: localhost:5007
  transaction-refund-interbanking-router: localhost:5008
```

En IntelliJ:

1. `Run > Edit Configurations`.
2. `+ > Remote JVM Debug`.
3. Host `localhost`, Port `5005` (uno por app).
4. Podés agruparlas en una `Compound` para adjuntar todas con un click.

Las apps arrancan con `suspend=n`, así que no esperan al IDE. Los breakpoints
funcionan en cuanto IntelliJ se adjunta. `mstatus` también muestra el puerto de
debug de cada app.

## Crear un comando nuevo

```bash
ddt new gdeploy
# → creado commands/gdeploy.py
# escribí ahí y corré:
ddt-reload
gdeploy
```

El archivo que te deja es este:

```python
"""gdeploy — descripción corta."""

from ..registry import command
# from ..params import branch, checkout


@command(
    "gdeploy",
    "Qué hace (aparece en `ddt list` y en `ddt --help`)",
    # args=[branch],
)
def gdeploy(a) -> int:
    print("TODO: implementar gdeploy")
    return 1
```

No hay que tocar `pyproject.toml`, ni `cli.py`, ni el `.bashrc`. Los módulos de
`commands/` se importan solos.

### Dos tipos de comando

| | `@command(...)` | `shell(...)` |
|---|---|---|
| Lógica en | Python (proceso hijo) | bash (la misma shell) |
| Para | git, flags, validación, mensajes | `cd`, `export`, `source` |
| Se invoca como | `ddt foo` y alias `foo` | solo alias `foo` |

```python
# commands/nav.py — un proceso hijo no le puede hacer cd a tu terminal
shell(
    "groot",
    "cd a la raíz del repo",
    bash='cd "$(git rev-parse --show-toplevel)"',
)
```

Argumentos compartidos viven en `params.py` (`branch`, `target_branch`, `create`,
`checkout`, `remote`, `commits`, `no_pull`, `limit`) y se reutilizan con
`args=[branch, checkout]`.

## Comandos de ddt

| | |
|---|---|
| `ddt setup` | instala integración (ver arriba) |
| `ddt-reload` | regenera aliases y los recarga en la terminal |
| `ddt new <nombre>` | crea un comando nuevo |
| `ddt list [--all]` | qué shortcuts hay |
| `ddt doctor` | diagnóstico: git, PATH, bloque, archivo |
| `ddt teardown` | desinstala todo (`eval "$(ddt teardown)"` limpia la sesión) |
| `gaw-all` | crea worktrees de todos los repos que matcheen un patrón |
| `gsync-all` | sincroniza todos los repos que matcheen un patrón |
| `mbump` | actualiza versiones y properties de los `pom.xml` |
| `mbuild` | `mvn clean install` en orden de dependencia |
| `mrun` / `mstop` | levanta / detiene apps Spring Boot con Maven |
| `mstatus` | muestra las apps levantadas por `ddt` |

En todos los comandos masivos, si omitís el patrón se aplica a todos los
proyectos del scope correspondiente: repos git, repos con `pom.xml` o apps
Spring Boot.

## Estructura

```
src/daily_dev_tools/
├── registry.py        # @command y shell(): un comando = un bloque
├── params.py          # argumentos reutilizables
├── git.py             # helpers: git(), must(), current_branch()
├── cli.py             # el dispatcher ddt (armado desde el registro)
├── scaffold.py        # ddt new
├── config.py          # rutas, .env y settings compartidos
├── core/              # librería de los comandos masivos
│   ├── repos.py       # descubrir repos por patrón
│   ├── pom.py         # editar pom.xml sin perder formato
│   ├── maven.py       # orden de módulos y entorno Java/Maven
│   ├── apps.py        # arranque/parada de apps Spring Boot
│   └── report.py      # resultados por proyecto y resumen
├── shell/
│   ├── block.py       # bloque idempotente con marcadores >>> ddt >>>
│   ├── generate.py    # escribe ~/.config/ddt/shortcuts.sh (100% derivado)
│   └── install.py     # setup / reload / teardown
└── commands/          # acá vive todo lo tuyo
    ├── git.py         # gfp, gcp, gco, gsync, gs, gl
    ├── worktree.py    # gaw: crear y limpiar worktrees por historia
    ├── workspace.py   # gaw-all, gsync-all
    ├── build.py       # mbump, mbuild
    ├── services.py    # mrun, mstop, mstatus
    ├── nav.py         # groot, ggl (nativos de shell)
    └── admin.py       # setup, new, list, doctor...
```

## Desinstalar

```bash
eval "$(ddt teardown)"
pip uninstall daily-dev-tools
```

## Requisitos

- Python >= 3.14
- git
- Maven (`mvn`) solo para `mbuild`, `mrun` y `mstop`
- Git Bash (probado en Windows; el bloque de `.bashrc` funciona igual en Linux/macOS)
