from daily_dev_tools.core.report import Report, Result, Status


def test_reporte_sin_errores_sale_cero():
    report = Report()
    report.add(Result("a", Status.OK))
    report.add(Result("b", Status.SKIP))
    report.add(Result("c", Status.DRY))

    assert report.exit_code() == 0


def test_reporte_con_error_sale_uno():
    report = Report()
    report.add(Result("a", Status.OK))
    report.add(Result("b", Status.FAIL))
    report.add(Result("c", Status.TIMEOUT))

    assert report.exit_code() == 1
    assert len(report.failed) == 2
