import pytest

from maatik_engine.test_environment import check_deploy_environment as check


def test_deploy_needs_the_test_environment():
    with pytest.raises(SystemExit):
        check(["/usr/bin/modal", "deploy", "modal_app.py"], {}, local=True)
    with pytest.raises(SystemExit):
        check(["/usr/bin/modal", "deploy", "modal_app.py"], {"MODAL_ENVIRONMENT": "main"}, local=True)
    check(["/usr/bin/modal", "deploy", "modal_app.py"], {"MODAL_ENVIRONMENT": "maatik-test"}, local=True)


def test_flag_wins_over_variable():
    with pytest.raises(SystemExit):
        check(["modal", "deploy", "--env", "main", "x.py"], {"MODAL_ENVIRONMENT": "maatik-test"}, local=True)
    with pytest.raises(SystemExit):
        check(["modal", "run", "-e", "main", "x.py"], {"MODAL_ENVIRONMENT": "maatik-test"}, local=True)
    check(["modal", "run", "--env=maatik-test", "x.py"], {}, local=True)


def test_other_cases_pass():
    check(["pytest", "-q"], {}, local=True)  # tests import modal_app
    check(["/usr/bin/modal", "deploy", "x.py"], {}, local=False)  # inside a container
    check(["/usr/bin/modal", "secret", "list"], {}, local=True)
