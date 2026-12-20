import pytest

from olist_pipeline.migrate_to_mongo import main


@pytest.mark.parametrize(
    "argv",
    [
        ["--batch-size", "0"],
        ["--batch-size", "-5"],
        ["--limit", "0"],
        ["--resume"],
        ["--checkpoint", ""],
        ["--checkpoint", "x", "--drop"],
        ["--checkpoint", "x", "--limit", "10"],
        ["--drop", "--limit", "10"],
    ],
)
def test_invalid_arguments_are_rejected(monkeypatch, argv):
    monkeypatch.setattr("sys.argv", ["migrate_to_mongo.py", *argv])
    with pytest.raises(SystemExit) as exc:
        main()
    assert exc.value.code == 2