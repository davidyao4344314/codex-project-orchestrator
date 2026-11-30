from notes import NotesStore


def test_save_creates_file(tmp_path):
    NotesStore(tmp_path).save("buy milk")
    assert (tmp_path / "notes.txt").exists()


def test_file_contains_note(tmp_path):
    NotesStore(tmp_path).save("buy milk")
    assert (tmp_path / "notes.txt").read_text() == "buy milk"


def test_reload_returns_note(tmp_path):
    NotesStore(tmp_path).save("buy milk")
    assert NotesStore(tmp_path).load() == ["buy milk"]
