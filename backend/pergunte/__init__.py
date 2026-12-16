from functools import cache
from pathlib import Path


@cache
def schema_prompt() -> str:
    return (Path(__file__).parent / "schema.md").read_text(encoding="utf-8")
