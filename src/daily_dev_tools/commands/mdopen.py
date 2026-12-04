"""mdopen - renderiza un Markdown a HTML y lo abre en el navegador.

    mdopen                 # ./README.md (o el README de ddt si no hay)
    mdopen docs/guia.md    # un archivo concreto
    mdopen --ddt           # el README de ddt, desde cualquier carpeta
    mdopen --no-open       # solo genera el HTML e imprime la ruta

El HTML queda en ~/.config/ddt/md-preview/. Los links e imagenes relativos
apuntan a la carpeta del .md original.
"""
from __future__ import annotations

import argparse
import hashlib
import html
import re
import webbrowser
from pathlib import Path

from ..config import CONFIG_DIR, REPO_ROOT, resolve_path
from ..registry import command

PREVIEW_DIR = CONFIG_DIR / "md-preview"

_STYLE = """
:root { color-scheme: light dark; --fg:#1f2328; --bg:#fff; --muted:#59636e; --border:#d1d9e0;
        --code-bg:#f6f8fa; --link:#0969da; }
@media (prefers-color-scheme: dark) {
  :root { --fg:#e6edf3; --bg:#0d1117; --muted:#9198a1; --border:#3d444d; --code-bg:#151b23;
          --link:#4493f8; }
}
body { margin:0; background:var(--bg); color:var(--fg);
       font:16px/1.6 -apple-system,"Segoe UI",Helvetica,Arial,sans-serif; }
main { max-width:980px; margin:0 auto; padding:32px 24px 64px; }
header { color:var(--muted); font-size:13px; border-bottom:1px solid var(--border);
         padding-bottom:8px; margin-bottom:24px; }
h1,h2 { border-bottom:1px solid var(--border); padding-bottom:.3em; }
h1,h2,h3,h4 { margin:1.5em 0 .6em; line-height:1.25; }
a { color:var(--link); text-decoration:none; } a:hover { text-decoration:underline; }
code { font:85% ui-monospace,SFMono-Regular,Consolas,monospace; background:var(--code-bg);
       padding:.2em .4em; border-radius:6px; }
pre { background:var(--code-bg); padding:16px; border-radius:6px; overflow:auto; }
pre code { background:none; padding:0; font-size:85%; }
table { border-collapse:collapse; margin:16px 0; display:block; overflow:auto; }
th,td { border:1px solid var(--border); padding:6px 13px; text-align:left; vertical-align:top; }
tr:nth-child(2n) { background:var(--code-bg); }
blockquote { margin:0; padding:0 1em; color:var(--muted); border-left:4px solid var(--border); }
img { max-width:100%; }
.anchor { margin-left:.3em; opacity:0; font-size:.8em; } h1:hover .anchor,h2:hover .anchor,
h3:hover .anchor,h4:hover .anchor { opacity:.6; }
"""

_TEMPLATE = """<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<base href="{base}">
<style>{style}</style>
</head>
<body><main>
<header>{source}</header>
{body}
</main></body>
</html>
"""


def mdopen_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("file", nargs="?", default=None,
                   help="archivo .md (default: ./README.md o el README de ddt)")
    p.add_argument("--ddt", action="store_true", help="abre el README de ddt")
    p.add_argument("--no-open", action="store_true",
                   help="solo genera el HTML e imprime la ruta")


def _source(a) -> Path:
    if a.ddt:
        return REPO_ROOT / "README.md"
    if a.file:
        path = resolve_path(a.file)
        if path is None or not path.is_file():
            raise SystemExit(f"no existe el archivo: {a.file}")
        return path
    local = Path.cwd() / "README.md"
    return local if local.is_file() else REPO_ROOT / "README.md"


def _slug(text: str, used: dict[str, int]) -> str:
    """Ancla estilo GitHub: minusculas, sin puntuacion, espacios a guiones."""
    slug = re.sub(r"[^\w\- ]", "", text.strip().lower()).replace(" ", "-")
    count = used.get(slug, 0)
    used[slug] = count + 1
    return slug if count == 0 else f"{slug}-{count}"


def render(markdown: str) -> str:
    """Markdown (CommonMark + tablas + tachado) -> HTML con anclas en los titulos."""
    from markdown_it import MarkdownIt

    md = MarkdownIt("commonmark", {"html": False, "linkify": False}).enable(["table", "strikethrough"])
    tokens = md.parse(markdown)
    used: dict[str, int] = {}
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and index + 1 < len(tokens):
            inline = tokens[index + 1]
            text = "".join(child.content for child in (inline.children or [])
                           if child.type in ("text", "code_inline"))
            token.attrSet("id", _slug(text, used))
    body = md.renderer.render(tokens, md.options, {})
    # Icono de ancla al final de cada titulo.
    return re.sub(
        r'(<h([1-6]) id="([^"]+)">)(.*?)(</h\2>)',
        lambda m: f'{m.group(1)}{m.group(4)}<a class="anchor" href="#{m.group(3)}">#</a>{m.group(5)}',
        body,
    )


def build_page(source: Path) -> str:
    text = source.read_text(encoding="utf-8", errors="replace")
    return _TEMPLATE.format(
        title=html.escape(source.name),
        base=html.escape(source.parent.resolve().as_uri() + "/"),
        style=_STYLE,
        source=html.escape(str(source)),
        body=render(text),
    )


def output_path(source: Path) -> Path:
    digest = hashlib.sha1(str(source.resolve()).encode("utf-8")).hexdigest()[:8]
    return PREVIEW_DIR / f"{source.stem}-{digest}.html"


@command(
    "mdopen",
    "renderiza un Markdown a HTML y lo abre en el navegador",
    args=[mdopen_args],
)
def mdopen(a) -> int:
    source = _source(a)
    target = output_path(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(build_page(source), encoding="utf-8")

    print(f"{source}  ->  {target}")
    if not a.no_open:
        if not webbrowser.open(target.as_uri()):
            print("No pude abrir el navegador; abri el archivo de arriba a mano.")
            return 1
    return 0
