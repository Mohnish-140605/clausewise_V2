from pathlib import Path
from uuid import UUID


class TenderDocumentStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def save(self, company_id: UUID, tender_id: UUID, document_id: UUID, content: bytes) -> str:
        relative_key = Path(str(company_id)) / str(tender_id) / f"{document_id}.pdf"
        destination = self._resolve(relative_key.as_posix())
        destination.parent.mkdir(parents=True, exist_ok=True)
        with destination.open("xb") as document_file:
            document_file.write(content)
        return relative_key.as_posix()

    def path_for(self, storage_key: str) -> Path:
        return self._resolve(storage_key)

    def delete(self, storage_key: str) -> None:
        path = self._resolve(storage_key)
        path.unlink(missing_ok=True)

    def _resolve(self, storage_key: str) -> Path:
        path = (self.root / storage_key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Tender document storage key escaped the private storage directory.")
        return path
