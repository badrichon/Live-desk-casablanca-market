"""Command line parsing, offline."""


def test_cli_out_flag_before_a_command(tmp_path, capsys):
    from atlasdesk import cli
    assert cli.main(["--out", str(tmp_path), "score"]) == 0
    assert "No GO calls" in capsys.readouterr().out


def test_paper_command_with_empty_book(tmp_path, capsys):
    from atlasdesk import cli
    assert cli.main(["--out", str(tmp_path), "paper"]) == 0
    out = capsys.readouterr().out
    assert "100 000.00" in out and "aucune position ouverte" in out
