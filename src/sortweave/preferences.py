"""Small portable preferences; never stores document text or approvals."""

import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from .storage import data_directory, state_directory


@dataclass
class Preferences:
    model: str = ""
    folder: str = ""
    images_enabled: bool = True


def default_path() -> Path:
    return data_directory() / "preferences.json"


class PreferenceStore:
    def __init__(self, path: Path | None = None):
        self.path = path if path is not None else default_path()
        self.portable = path is None
        self.warning = ""

    def load(self) -> Preferences:
        self.warning = ""
        try:
            if self.path.stat().st_size > 16_384:
                self.warning = "The preferences file is too large. Defaults were restored. Select your model and folder again. No document was modified."
                return Preferences()
            obj = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(obj, dict):
                self.warning = "Invalid preferences. Defaults were restored. Select your model and folder again."
                return Preferences()
            model, folder, visual = (
                obj.get("model", ""),
                obj.get("folder", ""),
                obj.get("images_enabled", obj.get("visual_check", True)),
            )
            if (
                not isinstance(model, str)
                or len(model) > 300
                or not isinstance(folder, str)
                or len(folder) > 4096
                or type(visual) is not bool
            ):
                self.warning = "Invalid preferences. Defaults were restored. Select your model and folder again."
                return Preferences()
            return Preferences(model, folder, visual)
        except FileNotFoundError:
            return Preferences()
        except (OSError, ValueError, UnicodeError):
            self.warning = "Preferences could not be read. Defaults were restored. Check permissions and select your model and folder again."
            return Preferences()

    def save(self, preferences: Preferences):
        if self.portable:
            with state_directory(self.path.parent):
                self._save(preferences)
        else:
            self._save(preferences)

    def _save(self, preferences: Preferences):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=self.path.parent,
                prefix=".preferences-",
                suffix=".tmp",
                delete=False,
            ) as stream:
                temporary = Path(stream.name)
                json.dump(asdict(preferences), stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary and temporary.exists():
                temporary.unlink()
