import socket

import run


def test_already_running_detects_listener():
    with socket.socket() as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen()
        port = srv.getsockname()[1]
        assert run.already_running(port=port)
    assert not run.already_running(port=port)


def test_second_start_exits_with_warning(monkeypatch, capsys):
    monkeypatch.setattr(run, "already_running", lambda *a, **k: True)
    monkeypatch.setattr("sys.argv", ["run.py", "--no-browser"])
    try:
        run.main()
    except SystemExit as e:
        assert e.code == run.ALREADY_RUNNING_EXIT_CODE
    else:
        raise AssertionError("expected exit")
    assert "ALREADY RUNNING" in capsys.readouterr().out
