from __future__ import annotations

from daily_dev_tools.commands import mdopen


def test_render_tables_code_and_anchors():
    out = mdopen.render(
        "# Titulo\n\n## Flujo de trabajo local (de punta a punta)\n\n"
        "| a | b |\n|---|---|\n| 1 | 2 |\n\n```bash\nmrun --debug\n```\n\n## Titulo\n"
    )
    assert '<h1 id="titulo">' in out
    assert '<h2 id="flujo-de-trabajo-local-de-punta-a-punta">' in out
    assert '<h2 id="titulo-1">' in out  # duplicado
    assert "<table>" in out and "<td>1</td>" in out
    assert '<code class="language-bash">mrun --debug' in out
    assert 'class="anchor" href="#titulo"' in out


def test_raw_html_is_escaped():
    assert "<script>" not in mdopen.render("<script>alert(1)</script>\n")


def test_build_page_sets_base_to_source_dir(tmp_path):
    source = tmp_path / "docs" / "guia.md"
    source.parent.mkdir()
    source.write_text("# Hola\n\n![img](img/a.png)\n", encoding="utf-8")
    page = mdopen.build_page(source)
    assert f'<base href="{source.parent.resolve().as_uri()}/">' in page
    assert '<img src="img/a.png"' in page
    assert "<title>guia.md</title>" in page


def test_output_path_is_stable_per_file(tmp_path):
    a, b = tmp_path / "a" / "README.md", tmp_path / "b" / "README.md"
    assert mdopen.output_path(a) == mdopen.output_path(a)
    assert mdopen.output_path(a) != mdopen.output_path(b)
    assert mdopen.output_path(a).suffix == ".html"
