from pathlib import Path

from daily_dev_tools.core.pom import bump_pom

PROPS = (
    "backend-dependencies.version",
    "backend-library.version",
    "backend-parent.version",
    "cross.model.json.version",
    "backend-cross-model-json.version",
    "backend-model-domain.version",
    "cross.model.json",
)

POM = """<?xml version="1.0" encoding="UTF-8"?>
<project>
  <!-- comentario que debe sobrevivir -->
  <parent>
    <groupId>com.example</groupId>
    <artifactId>parent</artifactId>
    <version>1.0.0</version>
  </parent>
  <groupId>com.example</groupId>
  <artifactId>service</artifactId>
  <version>1.0.0</version>
  <properties>
    <backend-parent.version>1.0.0</backend-parent.version>
    <java.version>17</java.version>
    <otra.propiedad>no tocar</otra.propiedad>
  </properties>
  <dependencies>
    <dependency>
      <groupId>x</groupId>
      <artifactId>y</artifactId>
      <version>1.0.0</version>
    </dependency>
  </dependencies>
</project>
"""


def _write(tmp_path: Path, text: str) -> Path:
    pom = tmp_path / "pom.xml"
    pom.write_text(text, encoding="utf-8", newline="")
    return pom


def test_bump_actualiza_propiedades_parent_y_version_propia(tmp_path):
    pom = _write(tmp_path, POM)

    changes = bump_pom(pom, version="2.0.0", java_version="25", properties=PROPS)

    props = {c.property: c for c in changes}
    assert props["backend-parent.version"].new == "2.0.0"
    assert props["java.version"].new == "25"
    assert props["parent.version"].new == "2.0.0"
    assert props["project.version"].new == "2.0.0"

    content = pom.read_text(encoding="utf-8")
    assert "<!-- comentario que debe sobrevivir -->" in content
    assert "<otra.propiedad>no tocar</otra.propiedad>" in content
    # La versión de una dependencia no se toca.
    assert content.count("<version>2.0.0</version>") == 2
    assert "<backend-parent.version>2.0.0</backend-parent.version>" in content
    assert content.count("<version>1.0.0</version>") == 1


def test_bump_respeta_parent_de_spring_boot(tmp_path):
    pom = _write(
        tmp_path,
        """<project>
  <parent>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-parent</artifactId>
    <version>3.2.0</version>
  </parent>
  <artifactId>app</artifactId>
  <version>1.0.0</version>
</project>
""",
    )

    changes = bump_pom(pom, version="9.9.9", java_version="25", properties=PROPS)
    content = pom.read_text(encoding="utf-8")

    assert "<version>3.2.0</version>" in content
    assert "<version>9.9.9</version>" in content
    assert not any(c.property == "parent.version" for c in changes)


def test_bump_es_idempotente(tmp_path):
    pom = _write(tmp_path, POM)

    bump_pom(pom, version="2.0.0", java_version="25", properties=PROPS)
    second = bump_pom(pom, version="2.0.0", java_version="25", properties=PROPS)

    assert second == []


def test_bump_dry_run_no_escribe(tmp_path):
    pom = _write(tmp_path, POM)
    before = pom.read_text(encoding="utf-8")

    changes = bump_pom(pom, version="2.0.0", java_version="25", properties=PROPS, dry_run=True)

    assert changes
    assert pom.read_text(encoding="utf-8") == before


def test_bump_preserva_crlf(tmp_path):
    pom = _write(tmp_path, POM.replace("\n", "\r\n"))

    bump_pom(pom, version="2.0.0", java_version="25", properties=PROPS)

    raw = pom.read_bytes()
    assert b"\r\n" in raw
    assert b"\n" not in raw.replace(b"\r\n", b"")


def test_bump_acepta_properties_configurables(tmp_path):
    pom = _write(
        tmp_path,
        """<project>
  <artifactId>service</artifactId>
  <version>1.0.0</version>
  <properties>
    <custom.version>1.0.0</custom.version>
    <backend-parent.version>1.0.0</backend-parent.version>
  </properties>
</project>
""",
    )

    changes = bump_pom(
        pom,
        version="2.0.0",
        java_version="25",
        properties=("custom.version",),
    )

    content = pom.read_text(encoding="utf-8")
    assert "<custom.version>2.0.0</custom.version>" in content
    assert "<backend-parent.version>1.0.0</backend-parent.version>" in content
    assert any(c.property == "custom.version" for c in changes)
    assert not any(c.property == "backend-parent.version" for c in changes)


def test_load_settings_lee_pom_version_properties(monkeypatch):
    from daily_dev_tools.config import load_settings

    monkeypatch.setattr("daily_dev_tools.config._env_file_values", lambda: {})
    monkeypatch.delenv("POM_VERSION_PROPERTIES", raising=False)
    assert load_settings().pom_version_properties == ()

    monkeypatch.setenv(
        "POM_VERSION_PROPERTIES",
        "foo.version, bar.version  baz.version",
    )
    assert load_settings().pom_version_properties == (
        "foo.version",
        "bar.version",
        "baz.version",
    )
