"""增量更新报表、生成受影响图片并推送 GitHub。"""

from __future__ import annotations

import subprocess
import sys
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
REPORT_INBOX = ROOT / "待发布日报"
PK_INBOX = ROOT / "待发布PK"
LAST_REPORT_DATE = ROOT / ".last-report-date"
SUPPORTED_SUFFIXES = {".xlsx", ".xlsm"}


def run(command: list[str], label: str, check: bool = True) -> int:
    print(f"\n[{label}]", flush=True)
    result = subprocess.run(command, cwd=ROOT)
    if check and result.returncode:
        raise RuntimeError(f"{label}失败，退出码 {result.returncode}。")
    return result.returncode


def run_python(script: str, *arguments: str, label: str) -> int:
    return run([sys.executable, str(TOOLS / script), *arguments], label)


def pending_files(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    return sorted(
        path
        for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
    )


def read_dates(path: Path) -> list[str]:
    if not path.exists():
        return []
    result: list[str] = []
    for value in path.read_text(encoding="utf-8").splitlines():
        try:
            result.append(date.fromisoformat(value.strip()).isoformat())
        except ValueError:
            continue
    return list(dict.fromkeys(result))


def affected_weeks(values: list[str]) -> list[str]:
    selected: dict[tuple[int, int], str] = {}
    for value in values:
        parsed = date.fromisoformat(value)
        iso = parsed.isocalendar()
        key = iso.year, iso.week
        if key not in selected or value > selected[key]:
            selected[key] = value
    return [selected[key] for key in sorted(selected)]


def publish() -> None:
    run(
        [
            "git",
            "add",
            "dist/data/report-data.json",
            "dist/data/pk-data.json",
            "dist/images/reports",
        ],
        "整理发布内容",
    )
    has_changes = subprocess.run(
        ["git", "diff", "--cached", "--quiet"], cwd=ROOT
    ).returncode != 0
    if has_changes:
        run(["git", "commit", "-m", "data: update ranking"], "生成版本记录")
        push_code = run(["git", "push"], "推送 GitHub", check=False)
        if push_code:
            run_python("push_safely.py", label="安全同步并推送 GitHub")
    else:
        print("\n[发布] 数据与图片没有变化，无需新建版本。")
    run_python("archive_processed_reports.py", label="归档本批成功文件")


def main() -> int:
    try:
        reports = pending_files(REPORT_INBOX)
        marketing = pending_files(PK_INBOX)
        if not reports and not marketing:
            print("\n没有遗漏或需要替换的日报，本次无需更新。")
            return 0

        if reports:
            print(f"\n发现 {len(reports)} 个待发布三列日报。")
            run_python("update_from_workbook.py", label="导入三列日报")
            run_python("generate_daily_image.py", label="生成本批三列日报及月报图片")
            run_python("generate_vs_image.py", label="生成本批新媒体 PK 日/周/月图片")
            for report_date in affected_weeks(read_dates(LAST_REPORT_DATE)):
                run_python(
                    "generate_weekly_image.py",
                    "--date",
                    report_date,
                    label=f"生成 {report_date} 所在周的周报图片",
                )

        if marketing:
            print(f"\n发现 {len(marketing)} 个待发布营销日报。")
            run_python("update_pk_from_workbook.py", label="导入营销日报")
            run_python("generate_pk_image.py", label="生成本批营销日报及月报图片")

        publish()
        print("\n增量更新和推送已完成。")
        return 0
    except Exception as exc:
        print(f"\n自动更新失败：{exc}")
        print("未成功处理的 Excel 会继续保留在待发布目录。")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
