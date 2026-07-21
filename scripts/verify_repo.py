from __future__ import annotations

from pathlib import Path

from agent_platform.config.loader import validate_directory


def main() -> None:
    required = [
        "README.md",
        "pyproject.toml",
        "docker-compose.yml",
        "configs",
        "src",
        "tests",
        "ui",
    ]
    missing = [item for item in required if not Path(item).exists()]
    if missing:
        raise SystemExit(f"missing required paths: {missing}")
    definitions = validate_directory(Path("configs"))
    if len(definitions) < 8:
        raise SystemExit("expected at least eight declarative definitions")
    print(f"repository structure verified; {len(definitions)} definitions valid")


if __name__ == "__main__":
    main()
