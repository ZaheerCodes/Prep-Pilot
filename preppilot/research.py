"""Load Version 1 inputs without exposing the answer key to the reader."""
import json
from pathlib import Path

from preppilot.setup import CourseFiles, Document, Setup


def load_case(folder: Path) -> Setup:
    folder = folder.resolve()
    case = json.loads((folder / "case.json").read_text(encoding="utf-8-sig"))
    if case["format_version"] != 1 or case["case_id"] != folder.name:
        raise ValueError("Expected a Version 1 case with an ID matching the folder")

    def read(relative: str) -> Document:
        path = (folder / relative).resolve()
        if Path(relative).is_absolute() or not path.is_relative_to(folder):
            raise ValueError("Document paths must stay inside the case folder")
        return Document(name=path.name, content=path.read_bytes())

    courses = [
        CourseFiles(
            name=row["name"],
            outline=read(row["outline"]),
            past_papers=[read(path) for path in row["past_papers"]],
        )
        for row in case["courses"]
    ]
    return Setup(
        as_of=case["as_of"], usual_hours=case["usual_hours"], overrides=case["overrides"],
        datesheet=read(case["datesheet"]), courses=courses,
    )
