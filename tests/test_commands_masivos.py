from daily_dev_tools.cli import build_parser, main

POM = """<project>
  <parent>
    <groupId>com.example</groupId>
    <artifactId>parent</artifactId>
    <version>1.0.0</version>
  </parent>
  <artifactId>demo</artifactId>
  <version>1.0.0</version>
  <properties>
    <backend-parent.version>1.0.0</backend-parent.version>
    <java.version>17</java.version>
  </properties>
</project>
"""


def _repo(tmp_path, name: str):
    repo = tmp_path / name
    repo.mkdir()
    (repo / "pom.xml").write_text(POM, encoding="utf-8")
    return repo


def _fake_maven(monkeypatch, calls):
    from daily_dev_tools.commands import build as build_cmd

    monkeypatch.setattr(build_cmd.maven, "validate_java", lambda settings: None)
    monkeypatch.setattr(build_cmd.maven, "find_mvn", lambda: "mvn")

    def fake_run(repo, *, goals, env, dry_run=False):
        calls.append((repo.name, list(goals), dry_run))
        return 0

    monkeypatch.setattr(build_cmd.maven, "run_maven", fake_run)


# --------------------------------------------------------------- argumentos

def test_mbump_acepta_flags_viejos():
    ns = build_parser().parse_args([
        "mbump",
        "--search_repos_by", "transaction-",
        "--new_version", "2.0.0",
        "--java-version", "25",
        "--dry-run",
    ])
    assert ns.repos == "transaction-"
    assert ns.new_version == "2.0.0"
    assert ns.java_version == "25"
    assert ns.dry_run is True


def test_mbuild_solo_compila_flags():
    ns = build_parser().parse_args([
        "mbuild",
        "--search_repos_by", "transaction-",
        "--tests",
        "--keep-going",
        "--dry-run",
    ])
    assert ns.repos == "transaction-"
    assert ns.tests is True
    assert ns.keep_going is True
    assert ns.dry_run is True
    # Ya no existe el bump dentro de mbuild.
    assert not hasattr(ns, "no_bump")
    assert not hasattr(ns, "no_install")


def test_gaw_all_flags_viejos():
    ns = build_parser().parse_args([
        "gaw-all",
        "--search_repos_by", "transaction-",
        "--work_branch", "feature/X",
        "--release_branch", "release/1.0",
        "--default_branch", "master",
    ])
    assert ns.repos == "transaction-"
    assert ns.work_branch == "feature/X"
    assert ns.release_branch == "release/1.0"
    assert ns.default_branch == "master"


def test_gsync_all_flags_viejos():
    ns = build_parser().parse_args([
        "gsync-all",
        "--search_repos_by", "yappy-",
        "--default_branch", "development",
        "--update_from", "performance/upgrade",
        "--desired_local_branch", "wb/YNC-1",
        "--resolve-stash", "theirs",
    ])
    assert ns.repos == "yappy-"
    assert ns.default_branch == "development"
    assert ns.update_from == "performance/upgrade"
    assert ns.work_branch == "wb/YNC-1"
    assert ns.resolve_stash == "theirs"


def test_mrun_flags():
    ns = build_parser().parse_args([
        "mrun", "transaction-", "--timeout", "400", "--profile", "local",
        "--debug", "--debug-port", "7000",
    ])
    assert ns.pattern == "transaction-"
    assert ns.timeout == 400
    assert ns.profile == "local"
    assert ns.debug is True
    assert ns.debug_port == 7000


def test_mstop_y_mstatus():
    ns = build_parser().parse_args(["mstop", "transaction-"])
    assert ns.pattern == "transaction-"

    ns = build_parser().parse_args(["mstatus"])
    assert ns.pattern is None


def test_gaw_all_sin_work_branch_falla():
    assert main(["gaw-all", "transaction-"]) == 2


def test_mrun_sin_patron_aplica_a_todos(tmp_path, monkeypatch):
    from daily_dev_tools.commands import services as services_cmd

    seen: list[str] = []

    def fake_discover(root, pattern, **kwargs):
        seen.append(pattern.pattern)
        return []

    monkeypatch.setattr(services_cmd, "discover", fake_discover)

    assert main(["mrun", "-C", str(tmp_path)]) == 0
    assert seen == [".*"]


def test_gaw_all_y_gsync_all_sin_patron_aplican_a_todos(tmp_path, monkeypatch):
    from daily_dev_tools.commands import workspace as workspace_cmd

    seen: list[str] = []

    def fake_discover(root, pattern, **kwargs):
        seen.append(pattern.pattern)
        return []

    monkeypatch.setattr(workspace_cmd, "discover", fake_discover)

    assert main([
        "gaw-all",
        "--work-branch", "wb/X",
        "--from", str(tmp_path),
        "--to", str(tmp_path / "wt"),
    ]) == 0
    assert main(["gsync-all", "-C", str(tmp_path)]) == 0
    assert seen == [".*", ".*"]


# ------------------------------------------------------------------ mbump

def test_mbump_actualiza_pom_en_disco(tmp_path):
    repo = _repo(tmp_path, "demo")

    code = main([
        "mbump", "demo", "-C", str(tmp_path),
        "--version", "2.0.0", "--java-version", "25",
    ])

    assert code == 0
    content = (repo / "pom.xml").read_text(encoding="utf-8")
    assert "<version>2.0.0</version>" in content
    assert "<java.version>25</java.version>" in content
    assert "<backend-parent.version>2.0.0</backend-parent.version>" in content


def test_mbump_dry_run_no_escribe(tmp_path):
    repo = _repo(tmp_path, "demo")

    code = main(["mbump", "demo", "-C", str(tmp_path), "--dry-run"])

    assert code == 0
    assert (repo / "pom.xml").read_text(encoding="utf-8") == POM


# ----------------------------------------------------------------- mbuild

def test_mbuild_no_hace_bump_y_respeta_el_pom(tmp_path, monkeypatch):
    repo = _repo(tmp_path, "demo")
    calls: list[tuple[str, list[str], bool]] = []
    _fake_maven(monkeypatch, calls)

    code = main(["mbuild", "demo", "-C", str(tmp_path)])

    assert code == 0
    assert (repo / "pom.xml").read_text(encoding="utf-8") == POM
    assert calls == [("demo", ["clean", "install", "-DskipTests"], False)]


def test_mbuild_tests_no_agrega_skip(tmp_path, monkeypatch):
    _repo(tmp_path, "demo")
    calls: list[tuple[str, list[str], bool]] = []
    _fake_maven(monkeypatch, calls)

    assert main(["mbuild", "demo", "-C", str(tmp_path), "--tests"]) == 0

    assert calls == [("demo", ["clean", "install"], False)]


def test_mbuild_dry_run_no_ejecuta_ni_toca_nada(tmp_path, monkeypatch):
    repo = _repo(tmp_path, "demo")
    calls: list[tuple[str, list[str], bool]] = []
    _fake_maven(monkeypatch, calls)

    code = main(["mbuild", "demo", "-C", str(tmp_path), "--dry-run"])

    assert code == 0
    assert calls == [("demo", ["clean", "install", "-DskipTests"], True)]
    assert (repo / "pom.xml").read_text(encoding="utf-8") == POM


def test_mbump_y_mbuild_encadenados(tmp_path, monkeypatch):
    service = _repo(tmp_path, "interbanking-api")
    _repo(tmp_path, "library")
    calls: list[tuple[str, list[str], bool]] = []
    _fake_maven(monkeypatch, calls)

    pattern = "interbanking-|library"
    assert main(["mbump", pattern, "-C", str(tmp_path), "--version", "2.0.0"]) == 0
    assert main(["mbuild", pattern, "-C", str(tmp_path)]) == 0

    # library es core: se compila antes que el servicio.
    assert [name for name, _, _ in calls] == ["library", "interbanking-api"]
    assert all(not dry_run for _, _, dry_run in calls)
    assert "<version>2.0.0</version>" in (service / "pom.xml").read_text(encoding="utf-8")
