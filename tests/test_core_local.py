from __future__ import annotations

import json
from pathlib import Path

from daily_dev_tools.core import local

PORT_KEYS = dict(local.DEFAULT_PORT_KEYS)

POM = """<project>
    <parent>
        <groupId>com.yappy.service.backend</groupId>
        <artifactId>backend-parent</artifactId>
        <version>13.1.1</version>
    </parent>
    <version>1.0.0</version>
</project>
"""

APP = (
    "server.port=${MICROSERVICE_PORT}\r\n"
    "#spring.profiles.active=dev\r\n"
    "yappy.nlb.endpoint=${/config/backend/common/elb/nlb-host}\r\n"
    "yappy.server.account.catalog.host=${yappy.nlb.endpoint}:${/config/backend/catalog/application/port}\r\n"
    "yappy.account.commerce-profile.uri=${yappy.nlb.endpoint}:8402\r\n"
    "yappy.server.trnxd.transaction.limit.host=${yappy.nlb.endpoint}:${/config/backend/transaction-limit/application/port}\r\n"
)

DEV = (
    "server.port=8512\r\n"
    "write.datasource.url=jdbc:mysql://localhost:8100/yappy_payment\r\n"
    "datasource.username=${DB_USER:}\r\n"
    "datasource.password=${DB_PASSWORD:}\r\n"
    "cloudevents.source=http://localhost:8512/v1/ledger/record/health-check\r\n"
    "aws.region=us-west-2\r\n"
    "aws.parameter-store.enable=false\r\n"
    "yappy.nlb.endpoint=http://localhost:3001\r\n"
    "yappy.account.commerce-profile.uri=${yappy.nlb.endpoint}\r\n"
    "yappy.server.account.catalog.host=http://localhost:3001\r\n"
    "yappy.server.trnxd.transaction.limit.host=http://localhost:8540\r\n"
    "yappy.path.catalog=/v1/catalog\r\n"
)

JAVA = """class Db {
    private String dataSourcePassword;
    void a() { x.setPassword(getSecretPassword()); }
    void b() { y.setPassword(getSecretPassword()); }
}
"""


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "svc"
    (repo / "src/main/resources").mkdir(parents=True)
    (repo / "src/main/java/p").mkdir(parents=True)
    (repo / ".circleci").mkdir()
    (repo / "pom.xml").write_text(POM, encoding="utf-8", newline="")
    (repo / "src/main/resources/application.properties").write_bytes(APP.encode())
    (repo / "src/main/resources/application-dev.properties").write_bytes(DEV.encode())
    (repo / "src/main/java/p/Db.java").write_text(JAVA, encoding="utf-8", newline="")
    (repo / ".circleci/parameters.json").write_text(
        json.dumps({"a": {"service_port": "/config/backend/ledger/application/port"}}),
        encoding="utf-8",
    )
    return repo


def plan(repo: Path, steps=local.STEPS):
    return local.plan_repo(
        repo, tuple(steps), profile="dev", region="us-west-1", version="workspace",
        port_keys=PORT_KEYS,
    )


def apply(repo: Path, steps=local.STEPS):
    edits, warnings = plan(repo, steps)
    state: dict = {}
    local.write_edits(edits, state)
    return edits, warnings, state


def dev_props(repo: Path) -> dict[str, str]:
    return local.parse_props(local.read_text(repo / "src/main/resources/application-dev.properties"))


def test_profile_uncomments_only_that_line(tmp_path):
    repo = make_repo(tmp_path)
    apply(repo, ["profile"])
    text = local.read_text(repo / "src/main/resources/application.properties")
    assert text == APP.replace("#spring.profiles.active=dev", "spring.profiles.active=dev")


def test_parent_set_to_workspace_and_project_version_untouched(tmp_path):
    repo = make_repo(tmp_path)
    apply(repo, ["parent"])
    assert local.read_text(repo / "pom.xml") == POM.replace("13.1.1", "workspace")


def test_parent_spring_boot_is_not_touched():
    pom = "<parent><groupId>org.springframework.boot</groupId><version>4.0.0</version></parent>"
    assert local.step_parent(pom, "workspace") == (pom, [])


def test_port_from_parameters_json(tmp_path):
    repo = make_repo(tmp_path)
    apply(repo, ["port"])
    assert dev_props(repo)["server.port"] == "${/config/backend/ledger/application/port}"


def test_db_local_port_and_plain_credentials(tmp_path):
    repo = make_repo(tmp_path)
    apply(repo, ["db"])
    props = dev_props(repo)
    assert props["write.datasource.url"] == "jdbc:mysql://localhost:3306/yappy_payment"
    assert props["datasource.username"] == "root"
    assert props["datasource.password"] == "root"


def test_db_step_ignored_without_local_jdbc():
    text = "datasource.username=abc\ndatasource.password=xyz\n"
    assert local.step_db(text) == (text, [])


def test_aws_region_and_parameter_store(tmp_path):
    repo = make_repo(tmp_path)
    apply(repo, ["aws"])
    props = dev_props(repo)
    assert props["aws.region"] == "us-west-1"
    assert props["aws.parameter-store.enable"] == "true"


def test_hosts_use_main_placeholder_literal_map_and_base_https(tmp_path):
    repo = make_repo(tmp_path)
    _, warnings, _ = apply(repo, ["hosts"])
    props = dev_props(repo)
    assert props["yappy.nlb.endpoint"] == "https://localhost"
    assert props["yappy.server.account.catalog.host"] == (
        "${yappy.nlb.endpoint}:${/config/backend/catalog/application/port}")
    assert props["yappy.account.commerce-profile.uri"] == (
        "${yappy.nlb.endpoint}:${/config/backend/commerce-profile/application/port}")
    assert props["yappy.server.trnxd.transaction.limit.host"] == (
        "${yappy.nlb.endpoint}:${/config/backend/transaction-limit/application/port}")
    assert props["cloudevents.source"] == "http://localhost:8512/v1/ledger/record/health-check"
    assert props["yappy.path.catalog"] == "/v1/catalog"
    assert warnings == []


def test_hosts_unknown_literal_port_warns_and_keeps_value():
    dev = "yappy.x.uri=${yappy.nlb.endpoint}:9999\n"
    text, changes, warnings = local.step_hosts(dev, {}, PORT_KEYS)
    assert text == dev and changes == []
    assert warnings and "9999" in warnings[0]


def test_password_java_replaced_in_every_connection(tmp_path):
    repo = make_repo(tmp_path)
    apply(repo, ["password"])
    java = local.read_text(repo / "src/main/java/p/Db.java")
    assert "getSecretPassword" not in java
    assert java.count("setPassword(dataSourcePassword)") == 2


def test_password_java_skipped_without_field():
    text = "x.setPassword(getSecretPassword());"
    assert local.step_password_java(text) == (text, [])


def test_crlf_is_preserved(tmp_path):
    repo = make_repo(tmp_path)
    apply(repo)
    raw = (repo / "src/main/resources/application-dev.properties").read_bytes()
    assert raw.count(b"\r\n") == DEV.count("\r\n")
    assert b"\n" not in raw.replace(b"\r\n", b"")


def test_idempotent(tmp_path):
    repo = make_repo(tmp_path)
    apply(repo)
    edits, warnings = plan(repo)
    assert edits == []
    assert warnings == []


def test_revert_restores_originals(tmp_path):
    repo = make_repo(tmp_path)
    before = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    _, _, state = apply(repo)
    apply_again, _ = plan(repo)
    assert apply_again == []

    results = local.revert_repo(repo, state, force=False, dry_run=False)
    assert results and all(status == "OK" for _, status, _ in results)
    assert {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()} == before
    assert state == {}


def test_revert_does_not_overwrite_later_edits(tmp_path):
    repo = make_repo(tmp_path)
    _, _, state = apply(repo)
    dev = repo / "src/main/resources/application-dev.properties"
    edited = local.read_text(dev) + "mine=1\r\n"
    local.write_text(dev, edited)

    results = local.revert_repo(repo, state, force=False, dry_run=False)
    skipped = [r for r in results if r[0] == dev]
    assert skipped and skipped[0][1] == "SKIP"
    assert local.read_text(dev) == edited

    forced = local.revert_repo(repo, state, force=True, dry_run=False)
    assert any(r[0] == dev and r[1] == "OK" for r in forced)
    assert local.read_text(dev) == DEV


def test_rerun_keeps_true_original(tmp_path):
    repo = make_repo(tmp_path)
    state: dict = {}
    local.write_edits(plan(repo)[0], state)
    dev = repo / "src/main/resources/application-dev.properties"
    local.write_text(dev, local.read_text(dev))  # sin cambios: el estado no se toca
    local.write_edits(plan(repo)[0], state)
    local.revert_repo(repo, state, force=False, dry_run=False)
    assert local.read_text(dev) == DEV


def test_dry_run_revert_does_not_write(tmp_path):
    repo = make_repo(tmp_path)
    _, _, state = apply(repo)
    after = {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()}
    local.revert_repo(repo, state, force=False, dry_run=True)
    assert {p: p.read_bytes() for p in repo.rglob("*") if p.is_file()} == after
    assert state


def test_parse_port_keys():
    assert local.parse_port_keys("8402=/config/a/port; 9000=/config/b/port,bad=x") == {
        "8402": "/config/a/port", "9000": "/config/b/port"}


# ------------------------------------------------------------------- ide

MODULES_XML = """<?xml version="1.0" encoding="UTF-8"?>
<project version="4">
  <component name="ProjectModuleManager">
    <modules>
      <module fileurl="file://$PROJECT_DIR$/.idea/ws.iml" filepath="$PROJECT_DIR$/.idea/ws.iml" />
    </modules>
  </component>
</project>
"""

APPS = ["yappy-trnxd-backend-commercial", "yappy-trnxd-backend-payment-router",
        "yappy-trnxd-backend-record-ledger"]


def make_ide(tmp_path: Path, modules: str = MODULES_XML) -> Path:
    root = tmp_path / "ws"
    (root / ".idea").mkdir(parents=True)
    (root / ".idea/modules.xml").write_text(modules, encoding="utf-8")
    return root


def apply_ide(root: Path, apps=APPS, start=5005):
    edits, warnings = local.plan_ide(root, apps, start)
    state: dict = {}
    local.write_edits(edits, state)
    return edits, warnings, state


def test_ide_creates_one_config_per_app_with_mrun_ports_and_compound(tmp_path):
    root = make_ide(tmp_path)
    edits, warnings, _ = apply_ide(root)
    assert warnings == [] and len(edits) == 4
    directory = root / ".idea/runConfigurations"
    expected = {"debug_commercial.xml": "5005", "debug_payment_router.xml": "5006",
                "debug_record_ledger.xml": "5007"}
    for name, port in expected.items():
        text = (directory / name).read_text(encoding="utf-8")
        assert f'<option name="PORT" value="{port}" />' in text
        assert f'<option name="DEBUG_PORT" value="{port}" />' in text
        assert '<module name="ws" />' in text
    compound = (directory / "debug_all.xml").read_text(encoding="utf-8")
    for name in ("debug-commercial", "debug-payment-router", "debug-record-ledger"):
        assert f'<toRun name="{name}" type="Remote" />' in compound


def test_ide_custom_start_port(tmp_path):
    root = make_ide(tmp_path)
    apply_ide(root, APPS[:1], start=6000)
    text = (root / ".idea/runConfigurations/debug_commercial.xml").read_text(encoding="utf-8")
    assert 'name="PORT" value="6000"' in text


def test_ide_uses_service_module_when_maven_modules_are_imported(tmp_path):
    xml = MODULES_XML.replace("ws.iml", "commercial.iml")
    root = make_ide(tmp_path, xml)
    apply_ide(root, APPS[:1])
    text = (root / ".idea/runConfigurations/debug_commercial.xml").read_text(encoding="utf-8")
    assert '<module name="commercial" />' in text


def test_ide_is_idempotent(tmp_path):
    root = make_ide(tmp_path)
    apply_ide(root)
    edits, warnings = local.plan_ide(root, APPS, 5005)
    assert edits == [] and warnings == []


def test_ide_warns_without_idea_dir(tmp_path):
    edits, warnings = local.plan_ide(tmp_path, APPS, 5005)
    assert edits == [] and warnings and "ide:" in warnings[0]


def test_ide_does_not_touch_other_run_configurations(tmp_path):
    root = make_ide(tmp_path)
    other = root / ".idea/runConfigurations/core_p2m.xml"
    other.parent.mkdir(parents=True)
    other.write_text("<mine/>", encoding="utf-8")
    apply_ide(root)
    assert other.read_text(encoding="utf-8") == "<mine/>"


def test_ide_revert_deletes_created_files(tmp_path):
    root = make_ide(tmp_path)
    _, _, state = apply_ide(root)
    results = local.revert_ide(root, APPS, state, force=False, dry_run=False)
    assert all(status == "OK" for _, status, _ in results) and len(results) == 4
    assert list((root / ".idea/runConfigurations").glob("*.xml")) == []
    assert state == {}


def test_ide_revert_restores_preexisting_file(tmp_path):
    root = make_ide(tmp_path)
    mine = root / ".idea/runConfigurations/debug_commercial.xml"
    mine.parent.mkdir(parents=True)
    mine.write_text("<mine/>", encoding="utf-8")
    _, _, state = apply_ide(root)
    assert mine.read_text(encoding="utf-8") != "<mine/>"
    local.revert_ide(root, APPS, state, force=False, dry_run=False)
    assert mine.read_text(encoding="utf-8") == "<mine/>"


def test_ide_partial_revert_keeps_compound_until_last(tmp_path):
    root = make_ide(tmp_path)
    _, _, state = apply_ide(root)
    directory = root / ".idea/runConfigurations"
    local.revert_ide(root, APPS[:1], state, force=False, dry_run=False)
    assert not (directory / "debug_commercial.xml").exists()
    assert (directory / "debug_all.xml").exists()
    local.revert_ide(root, APPS[1:], state, force=False, dry_run=False)
    assert not (directory / "debug_all.xml").exists()


def test_ide_revert_skips_file_edited_later(tmp_path):
    root = make_ide(tmp_path)
    _, _, state = apply_ide(root)
    target = root / ".idea/runConfigurations/debug_commercial.xml"
    local.write_text(target, local.read_text(target) + "<!-- mio -->")
    results = local.revert_ide(root, APPS[:1], state, force=False, dry_run=False)
    assert results[0][1] == "SKIP" and target.exists()