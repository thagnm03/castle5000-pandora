"""Create text-only KIS cases from the workbook and the supplied image directory."""
import argparse
import json
from pathlib import Path

from openpyxl import load_workbook


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", type=Path)
    parser.add_argument("images", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    images = {p.name for p in args.images.iterdir() if p.suffix.lower() == ".jpg"}
    if not images:
        parser.error("The image directory contains no JPEG files.")
    workbook = load_workbook(args.workbook, read_only=True, data_only=True, keep_links=False)
    cases = {}
    omitted = []
    current = None
    try:
        for identifier, question, _, answer in workbook["KIS"].iter_rows(
            min_row=2, max_col=4, values_only=True
        ):
            if identifier is not None:
                identifier = str(int(identifier))
                if not isinstance(question, str) or not question.strip() or identifier in cases:
                    parser.error(f"Invalid or duplicate KIS question {identifier}.")
                question = question.strip()
                current = {
                    "id": identifier, "baseline_text": question,
                    "advanced": {"text": question, "parse_text": False}, "targets": [],
                }
                cases[identifier] = current
            if answer is None:
                continue
            if current is None:
                parser.error("An answer appears before the first KIS question.")
            filename = str(answer).strip().removesuffix(".jpg") + ".jpg"
            if filename not in images:
                omitted.append((current["id"], filename))
            elif filename not in current["targets"]:
                current["targets"].append(filename)
    finally:
        workbook.close()
    ready = [case for case in cases.values() if case["targets"]]
    if not ready:
        parser.error("No question has an answer image in this directory.")
    args.output.write_text(json.dumps(ready, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(ready)} cases written. Missing image labels: {omitted}")


if __name__ == "__main__":
    main()

