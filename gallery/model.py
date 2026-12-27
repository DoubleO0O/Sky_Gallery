"""Ordered views keep their own zoom, selection and non-destructive history."""
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(eq=False)
class View:
    files: list[Path]
    index: int = 0
    zoom: float = 0.0
    dx: float = 0.0
    dy: float = 0.0
    lock: bool = False
    part: int = 0
    edits: list = field(default_factory=list)
    redo: list = field(default_factory=list)
    session: str = ""
    revision: int = 0
    original: object = None
    preview: object = None
    paused: bool = False
    rounds: int = 0
    raw_preview: bool = False
    convert_color: bool = True
    last_size: tuple = ()
    stamps: dict = field(default_factory=dict)
    conflict: bool = False
    blocked: dict = field(default_factory=dict)

    def clear_history(self):
        self.edits.clear()
        self.redo.clear()
        self.original = self.preview = None
        self.conflict = False

    def __post_init__(self):
        if not 0 <= self.index < len(self.files):
            raise ValueError("列表或当前项无效")

    @property
    def current(self):
        return self.files[self.index]

    def fit(self):
        self.zoom = self.dx = self.dy = 0.0

    def edit(self, operation):
        self.edits.append(operation)
        self.redo.clear()

    def undo(self):
        if not self.edits:
            return False
        self.redo.append(self.edits.pop())
        return True

    def redo_edit(self):
        if not self.redo:
            return False
        self.edits.append(self.redo.pop())
        return True

    def step(self, change):
        target = self.index + change
        if self.edits or target == self.index or not 0 <= target < len(self.files):
            return False
        self.index = target
        self.part = 0
        self.rounds = 0
        self.paused = False
        self.raw_preview = False
        self.clear_history()
        if not self.lock:
            self.fit()
        return True
