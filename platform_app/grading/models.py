from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Document:
    path: Path
    text: str
    tables: tuple[tuple[tuple[str, ...], ...], ...] = ()
    images: tuple[str, ...] = ()
    image_labels: tuple[str, ...] = ()
    blocks: tuple[dict, ...] = ()
