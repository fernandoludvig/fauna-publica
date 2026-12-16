from functools import cache
from pathlib import Path


@cache
def schema_prompt(filename: str = "schema.md") -> str:
    return (Path(__file__).parent / filename).read_text(encoding="utf-8")
