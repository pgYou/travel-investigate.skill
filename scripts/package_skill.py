#!/usr/bin/env python3
"""Build a clean, installable ZIP of the 去哪玩儿 Skill."""

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
FILES = [
    Path("VERSION"),
    Path("SKILL.md"),
    Path("agents/openai.yaml"),
    Path("assets/cover.png"),
    Path("assets/report_template.html"),
    Path("assets/example.json"),
    Path("references/didian-ai-chat-guide.md"),
    Path("references/document-structure.md"),
    Path("references/output-guide.md"),
    Path("references/research-checklist.md"),
    Path("scripts/render_report.py"),
    Path("scripts/tencentdocs_image_helper.py"),
]


def package(output: Path) -> None:
    photos = sorted((ROOT / "assets/example-photos").glob("*.jpg"))
    files = FILES + [p.relative_to(ROOT) for p in photos]
    missing = [str(path) for path in files if not (ROOT / path).is_file()]
    if missing:
        raise SystemExit("Required Skill files are missing: " + ", ".join(missing))
    if not photos:
        raise SystemExit("No sample photos found in assets/example-photos")

    output.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            archive.write(ROOT / path, Path("where-to-go") / path)
    with ZipFile(output) as archive:
        bad = archive.testzip()
        if bad:
            raise SystemExit("Invalid ZIP member: " + bad)
    print(f"Created {output} with {len(files)} files")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    package(args.output.resolve())


if __name__ == "__main__":
    main()
