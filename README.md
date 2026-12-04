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

### Ajustes locales de prueba (mlocal)

```bash
cd /c/Development/worktrees/<rama>
mlocal --dry-run                     # muestra cada cambio, sin tocar nada
mlocal                               # aplica a todos los proyectos con pom.xml
mlocal commercial                    # solo los que matcheen
mlocal --only hosts,aws              # solo esos pasos
mlocal --skip password               # todos menos ese paso
mlocal --only ide --debug-port 6000   # solo las configs de IntelliJ, puertos desde 6000
mlocal -C /c/Development/worktrees/<rama>   # directorio base (default: el actual)
mlocal --version 13.1.1              # version del <parent> (default: workspace)
mlocal --revert                      # restaura los originales
mlocal --revert --force              # restaura aunque hayas editado despues
```

Pasos, cada uno toca solo sus claves y es idempotente:

| Paso | Que hace |
|---|---|
| `profile` | descomenta `spring.profiles.active` (valor de `SPRING_PROFILES_ACTIVE`, default `dev`) en `application.properties` |
| `parent` | `<parent>` interno del `pom.xml` en `--version` (default `workspace`); no toca el parent de Spring Boot |
| `port` | `server.port=${<service_port>}` leido de `.circleci/parameters.json` |
| `db` | URLs `jdbc:mysql://localhost:<n>/` al 3306 y `datasource.username/password=root`; solo si el dev tiene jdbc local |
| `password` | `setPassword(getSecretPassword())` -> `setPassword(dataSourcePassword)` en las clases de BD (todas las conexiones) |
| `aws` | `aws.region` (valor de `AWS_REGION`, default `us-west-1`) y `aws.parameter-store.enable=true` |
| `hosts` | hosts de servicios externos a `https://localhost` y puertos `${/config/.../port}` |
| `ide` | crea en `.idea/runConfigurations` una config Remote JVM Debug por app (`debug-<servicio>`) y un Compound `debug-all`, con los mismos puertos que `mrun --debug` (alfabetico desde `--debug-port`, default 5005). Usa el modulo del servicio si existe en `modules.xml`, si no el primero. No toca otras configs. `--revert` borra las que creo (o restaura las que pisó) |

`hosts` copia del `application.properties` base el valor `${var}:${/config/.../port}` de
la misma clave. Si el base trae un puerto literal, lo traduce con un mapa de puertos
conocidos (`DEFAULT_PORT_KEYS` en `core/local.py`); se puede ampliar en el `.env`:

```
LOCAL_PORT_KEYS=8402=/config/backend/commerce-profile/application/port;9000=/config/backend/x/application/port
```

Un puerto literal sin clave se deja como esta y se avisa. No toca las claves que
terminan en `.source` ni las que contienen `cloud-event` (identifican al propio servicio).

Los finales de linea (CRLF/LF) de cada archivo se conservan. Los originales se guardan en
`~/.config/ddt/mlocal-state.json`; `--revert` no pisa un archivo que cambio despues de
`mlocal` salvo que pases `--force`. Nada se commitea.
### Debug de varias apps en IntelliJ

`mrun --debug` levanta cada app con un puerto JDWP distinto:

```bash
mstop interbanking          # si ya estaban corriendo sin debug
mrun interbanking --debug
mrun interbanking --debug --debug-port 6000   # primer puerto JDWP
mrun --debug --devtools --fast               # recarga en caliente (ver mas abajo)
mrun "record-ledger$" --reload               # relanza con la config de su ultimo mrun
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

`mrun <patron> --reload` detiene la app (si esta corriendo) y la relanza con las mismas
opciones de su ultimo `mrun`: `--debug` y su puerto exacto, `--devtools`, `--fast` y
`--profile`. Las opciones se guardan en `~/.config/ddt/run-apps.json` (`launches`) y
sobreviven a `mstop`. Con `--reload` esas flags se ignoran; una app que nunca se lanzo con
`mrun` se omite con aviso. Usa `$` al final del patron para no matchear otros repos.
Las apps arrancan con `suspend=n`, así que no esperan al IDE. Los breakpoints
funcionan en cuanto IntelliJ se adjunta. `mstatus` también muestra el puerto de
debug de cada app.

### Recarga en caliente (mrun --devtools + mcompile)

Para probar un cambio sin reconstruir con Maven cada app:

```bash
mrun --debug --devtools --fast       # una sola vez
# ... editas codigo ...
mcompile                             # compila solo los modulos con cambios
```

- `--devtools` agrega `spring-boot-devtools` al classpath de arranque
  (`-Dspring-boot.run.additional-classpath-elements`), **sin tocar ningun pom**.
  El jar se busca en `~/.m2` y, si falta, se baja con `mvn dependency:get`.
  La version se deduce de la cadena de `<parent>` (spring-boot-starter-parent).
  Ademas:
  - Agrega `~/.config/ddt/devtools-classpath` con un `META-INF/spring-devtools.properties`
    (`restart.include`) que mete los jars de Yappy (`/com/yappy/...jar`) en el classloader
    de reinicio. Sin esto, los `@Configuration` de la libreria compartida (ej. `ProviderConfig`
    con `@RefreshScope`) quedan sin inyectar y la app no arranca (NPE). Se cambia con
    `DDT_DEVTOOLS_RESTART_INCLUDE`.
  - Usa un archivo disparador (`spring.devtools.restart.trigger-file=.reloadtrigger`): la app
    solo reinicia cuando `mcompile` termina de compilar, una sola vez. Sin el disparador,
    Maven escribe en tandas y devtools reinicia dos veces.
  - En Boot 3 o anterior desactiva LiveReload (`SPRING_DEVTOOLS_LIVERELOAD_ENABLED=false`)
    para que varias apps no se peleen el puerto 35729. En Boot 4 ya viene apagado y la
    propiedad esta deprecada, asi que no se setea.
- `--fast` pasa `-Dmaven.test.skip=true -Djacoco.skip=true` a Maven: `spring-boot:run`
  compila tambien los tests y prepara jacoco, y eso alarga el arranque.
- `mcompile [patron]` ejecuta `mvn -q compile` solo en las apps cuyas fuentes
  (`src/main` y `pom.xml`) son mas nuevas que `target/classes`, y despues toca el
  disparador. Devtools reinicia **solo esa app**; las demas siguen arriba.
  Medido en `fix-ledger-multiorder`: payment-router 24s (12s compilar + 9s reinicio),
  commercial 48s (su arranque de Spring es de ~29s), contra 2-5 min de un `mrun` completo.
  Solo funciona con apps levantadas con `mrun --devtools` (el disparador se lee al arrancar).
  Si IntelliJ ya compilo la clase en `target/classes` (Ctrl+Shift+F9), `mcompile` no tiene
  nada que compilar pero igual toca el disparador para que devtools reinicie la app: detecta
  que `target/classes` cambio despues del ultimo reinicio.
  `--all` fuerza todas las que matcheen, `--keep-going` sigue si una falla,
  `--dry-run` muestra que compilaria.
- Se combina con `--debug`: el debugger sigue adjunto tras el reinicio.

| Cambio | Que hacer |
|---|---|
| Cuerpo de un metodo | hot swap desde IntelliJ (`Build > Recompile`); no reinicia nada |
| Clases, campos, beans, `application*.properties` | `mcompile` (devtools reinicia la app) |
| Libreria compartida (jar) | `mbuild` de la libreria y reiniciar las apps que la usan |
| Archivos borrados | `mcompile --all` |

Limites: un reinicio recrea el contexto de Spring (consumidores Kafka, pools de
Hikari) y se pierde una transaccion que estuviera a medio procesar. `mcompile` no
detecta archivos borrados. Si no se puede deducir la version de Spring Boot,
define `DDT_DEVTOOLS_VERSION` (ej: `4.2.0`); `DDT_M2_REPO` cambia la ruta del repo local.
### Flujo de trabajo local (de punta a punta)

Todo se corre desde la carpeta del worktree (`cd /c/Development/worktrees/<rama>`).

**1. Preparar (una vez por worktree)**

```bash
mlocal --dry-run     # revisa que va a cambiar
mlocal               # ajustes locales + configs de debug de IntelliJ
```

**2. Antes de levantar:** tuneles abiertos con `yappy web`, Kafka en `localhost:9092`
y MySQL en `3306` (`root/root`).

**3. Levantar (una vez por sesion)**

```bash
mrun --debug --devtools --fast
mstatus              # confirma puertos de app y de debug
```

No uses un `--timeout` corto la primera vez: el tiempo de compilacion entra en el conteo.
En IntelliJ ejecuta `debug-all` en modo Debug.

**4. Probar un cambio**

| Que cambiaste | Que hacer | Tiempo aprox. |
|---|---|---|
| Solo el cuerpo de un metodo | IntelliJ: `Build > Recompile` (Ctrl+Shift+F9) y "Reload changed classes" | segundos, no reinicia |
| Clases, campos, beans, anotaciones (`@Query`, `@Value`...), `application*.properties` | `mcompile` | 20-50s, solo esa app |
| Archivos borrados o renombrados | `mcompile --all <servicio>` | igual |
| Libreria compartida (jar) | `mbuild <libreria>` y luego `mrun <servicios> --reload` | minutos |
| `pom.xml` (dependencias) | `mrun "<servicio>$" --reload` | ~30s-1 min |

El hot swap solo reemplaza el codigo de los metodos. Lo que Spring lee al arrancar (por
ejemplo el texto de un `@Query`, un `@Value` o la definicion de un bean) sigue igual hasta
reiniciar: despues de recompilar en IntelliJ, corre `mcompile` para que devtools reinicie.

Una transaccion a medio procesar se pierde al reiniciar. Espera `Started Application`
en `.run-apps/<servicio>.log` antes de volver a disparar el flujo.

**5. Al terminar**

```bash
mstop
mlocal --revert      # deja los repos como estaban; SIEMPRE antes de commitear
```

`mlocal --revert` evita subir el perfil `dev` activo, el parent `workspace`, las credenciales
`root` y el cambio de `getSecretPassword`. Si editaste un archivo despues de `mlocal`, lo
omite y avisa; revisa su diff antes de usar `--force`, que restaura el original y descarta
tus ediciones en ese archivo.
### Ver un Markdown en el navegador (mdopen)

```bash
mdopen                 # ./README.md; si no hay, el README de ddt
mdopen docs/guia.md    # un archivo concreto
mdopen --ddt           # el README de ddt, desde cualquier carpeta
mdopen --no-open       # solo genera el HTML e imprime la ruta
```

Renderiza el `.md` a HTML (tablas, bloques de codigo, anclas en los titulos, tema
claro/oscuro segun el sistema) y lo abre con el navegador por defecto. El HTML queda en
`~/.config/ddt/md-preview/`; los links e imagenes relativos apuntan a la carpeta del `.md`.
El HTML crudo dentro del Markdown se escapa. Para ver cambios, vuelve a correr `mdopen` y
recarga la pestana.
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
| `mlocal` | aplica / revierte los ajustes locales de prueba |
| `mcompile` | compila solo los modulos con cambios; con `mrun --devtools` reinicia esas apps |
| `mdopen` | abre un Markdown renderizado en el navegador |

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
│   ├── apps.py        # arranque/parada de apps Spring Boot y opciones de lanzamiento (--reload)
│   ├── local.py       # pasos de mlocal, configs de IntelliJ, estado y revert
│   ├── hotreload.py   # devtools: version de Boot, jar, classpath de reinicio y disparador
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
    ├── services.py    # mrun (--debug, --devtools, --fast, --reload), mstop, mstatus
    ├── local.py       # mlocal
    ├── mcompile.py    # mcompile
    ├── mdopen.py      # mdopen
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
- Maven (`mvn`) solo para `mbuild`, `mrun`, `mstop` y `mcompile`
- Dependencias Python (`docs/requirements.txt`): `python-dotenv` y `markdown-it-py` (para `mdopen`)
- Git Bash (probado en Windows; el bloque de `.bashrc` funciona igual en Linux/macOS)
