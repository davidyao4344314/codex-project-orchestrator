from pathlib import Path


class NotesStore:
    def __init__(self, directory: Path):
        self.directory = directory

    def save(self, note: str) -> None:
        (self.directory / "notes.txt").write_text(note)

    def load(self) -> list[str]:
        # Deliberate fixture defect: the saved file is not read.
        return []
