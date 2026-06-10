from pathlib import Path
from collections import defaultdict


SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR
OUTPUT_DIR = ROOT / "txt_exports"

EXCLUDED_DIRS = {
    "__pycache__",
    ".git",
    ".venv",
    "venv",
    "env",
    ".idea",
    ".vscode",
}


def safe_output_name(root: Path, directory: Path) -> str:
    rel_dir = directory.relative_to(root)

    if rel_dir == Path("."):
        return f"{root.name}.txt"

    return f"{directory.name}.txt"


def collect_python_files(root: Path):
    grouped = defaultdict(list)

    for py_file in root.rglob("*.py"):
        if not py_file.is_file():
            continue

        if any(part in EXCLUDED_DIRS for part in py_file.parts):
            continue

        grouped[py_file.parent].append(py_file)

    return grouped


def write_grouped_txt_files(root: Path, output_dir: Path):
    grouped = collect_python_files(root)
    output_dir.mkdir(parents=True, exist_ok=True)

    for directory, files in sorted(grouped.items(), key=lambda x: str(x[0])):
        output_name = safe_output_name(root, directory)
        output_path = output_dir / output_name
        files = sorted(files, key=lambda p: str(p.relative_to(root)))

        with output_path.open("w", encoding="utf-8") as out:
            for i, file_path in enumerate(files):
                rel_path = file_path.relative_to(root).as_posix()
                out.write(f"# {rel_path}\n\n")

                try:
                    content = file_path.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    content = file_path.read_text(encoding="utf-8", errors="replace")

                out.write(content.rstrip())
                out.write("\n")

                if i != len(files) - 1:
                    out.write("\n\n")

        print(f"Created: {output_path}")


if __name__ == "__main__":
    write_grouped_txt_files(ROOT, OUTPUT_DIR)