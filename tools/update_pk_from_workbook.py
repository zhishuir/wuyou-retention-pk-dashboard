from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook

from update_from_workbook import normalize_group_names
from roster_config import apply_roster, roster_context

ROOT = Path(__file__).resolve().parents[1]
PK_DATA_FILE = ROOT / "dist" / "data" / "pk-data.json"
INBOX = ROOT / "待发布PK"
LAST_DATE_FILE = ROOT / ".last-pk-date"
LAST_FILES_FILE = ROOT / ".last-pk-files.json"
SUPPORTED_SUFFIXES = {".xlsx", ".xlsm"}

NAME_HEADERS = ("姓名", "人名")
PROJECT_HEADERS = ("项目", "项目名称")

# 项目分值固定表：只加分不扣分，不同项目分值不同。
# 新增/调整项目时，在这里修改即可，模板里不需要再填分值。
PROJECT_SCORES: dict[str, int] = {
    "20元20G-7天提速流量包": 1,
    "30元30G-7天提速流量包": 1,
    "9.9元权益包": 1,
    "35元20G连续包月流量包（首月19.9元）": 2,
    "15元10G包月流量包": 2,
    "套餐高迁": 4,
    "天翼智铃基础版": 1,
    "9元10G通用流量权益-202206版": 2,
    "20元20G流量包提速月包（3个月）": 2,
    "30元40G流量包提速月包（3个月）": 2,
    "19元30GB国内提速流量包-24个月": 2,
    # 2026-11-18 起新增销售品
    "积分兑换6G流量包（有效期1月）": 1,
    "积分兑换15G流量包（有效期1月）": 1,
    "积分兑换30G流量包（有效期1月）": 1,
    "积分兑换100分钟（有效期1月）": 1,
    "积分兑换200分钟（有效期1月）": 1,
    "积分兑换300分钟（有效期1月）": 1,
    "5元600M宽带提速月包202504版": 1,
}

# 项目别名：业务上同义的项目名，统一归并到主项目计分。
PROJECT_ALIASES: dict[str, str] = {
    "高改套餐": "套餐高迁",
}

# 扣分（减分记录）配置：每条记录扣多少分，按出现次数累计。
# 业务口径：这 4 类销售品退单/不合规，每条扣 0.5 分。
DEDUCTION_SHEET = "减分记录"
DEDUCTION_HEADERS = ("扣分", "分值", "扣减")
DEDUCTION_RATES: dict[str, float] = {
    "19元30GB国内提速流量包-24个月": 0.5,
    "9元10G通用流量权益-202206版": 0.5,
    "30元40G流量包提速月包（3个月）": 0.5,
    "20元20G流量包提速月包（3个月）": 0.5,
}

MEMBERSHIP_OVERRIDES: dict[str, dict[str, str]] = {
    "赵丽鸿": {"bigGroup": "虎翼组", "smallGroup": "虎翼组2组"},
    "刘永乐": {"bigGroup": "先锋组", "smallGroup": "先锋组2组"},
    "高冬雪": {"bigGroup": "冯艳丽组", "smallGroup": "扬帆组"},
    "张洁": {"bigGroup": "冯艳丽组", "smallGroup": "扬帆组"},
    "刘洋": {"bigGroup": "冯艳丽组", "smallGroup": "扬帆组"},
    "张晓丽": {"bigGroup": "冯艳丽组", "smallGroup": "扬帆组"},
}

NAME_ALIASES: dict[str, str] = {
    "温舒然": "温姝然",
}


def text(value: object) -> str:
    return "" if value is None else str(value).strip()


def canonical_name(value: object) -> str:
    name = text(value)
    return NAME_ALIASES.get(name, name)


def inbox_workbooks() -> list[Path]:
    candidates = [
        path
        for path in INBOX.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
    ] if INBOX.exists() else []
    if not candidates:
        raise FileNotFoundError(f"请先把营销PK赛模板放入：{INBOX}")
    return sorted(
        candidates,
        key=lambda path: (sort_key(path), path.stat().st_mtime, path.name),
    )


def sort_key(path: Path) -> str:
    """营销日报按日期、扣分表按月份排序，无法识别的排在最后。"""
    try:
        return parse_date_from_filename(path)
    except ValueError:
        try:
            return parse_month_from_filename(path)
        except ValueError:
            return "9999-99-99"


def parse_date_from_filename(path: Path) -> str:
    patterns = (
        r"(?<!\d)(20\d{2})[年._-](\d{1,2})[月._-](\d{1,2})日?(?!\d)",
        r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)",
    )
    for pattern in patterns:
        match = re.search(pattern, path.stem)
        if match:
            year, month, day = (int(part) for part in match.groups())
            return date(year, month, day).isoformat()
    raise ValueError(
        "营销日报文件名中缺少日期。请命名为“2026-09-22营销日报.xlsx”。"
    )


def read_records(workbook) -> tuple[dict, dict, set[str]]:
    if "加分记录" not in workbook.sheetnames:
        raise ValueError("模板中缺少「加分记录」工作表。")
    sheet = workbook["加分记录"]

    header_row = next(sheet.iter_rows(min_row=1, max_row=1, max_col=3, values_only=True), None)
    headers = [text(cell) for cell in (header_row or [])]
    index = {"name": -1, "project": -1}
    for position, header in enumerate(headers):
        if header in NAME_HEADERS and index["name"] == -1:
            index["name"] = position
        elif header in PROJECT_HEADERS and index["project"] == -1:
            index["project"] = position
    if -1 in index.values():
        raise ValueError("表头需包含「姓名」和「项目」两列。")

    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    pieces: dict[str, int] = defaultdict(int)
    unknown_projects: set[str] = set()
    for row in sheet.iter_rows(min_row=2, max_col=max(index.values()) + 1, values_only=True):
        name = canonical_name(row[index["name"]])
        project = text(row[index["project"]])
        if not name:
            continue
        if not project:
            continue
        project = PROJECT_ALIASES.get(project, project)
        if project not in PROJECT_SCORES:
            unknown_projects.add(project)
            continue
        # 件数与积分口径一致：只统计分值表内的有效加分记录，未配置分值的项目（如积分兑换）不计件。
        pieces[name] += 1
        counts[name][project] += 1
    return dict(counts), dict(pieces), unknown_projects


def roster_from_marketing(payload: dict) -> dict[str, dict]:
    excluded = {text(name) for name in payload.get("excluded", []) if text(name)}
    roster: dict[str, dict] = {}
    for person in payload.get("roster", []):
        name = text(person.get("name"))
        if name and name not in excluded:
            override = None if payload.get("rosterVersions") else MEMBERSHIP_OVERRIDES.get(name)
            big_group = override["bigGroup"] if override else text(person.get("bigGroup")) or "待确认班组"
            small_group = override["smallGroup"] if override else text(person.get("smallGroup")) or "待确认小组"
            big_group, small_group = normalize_group_names(big_group, small_group)
            roster[name] = {
                "name": name,
                "bigGroup": big_group,
                "smallGroup": small_group,
            }
    return roster


def apply_membership_overrides(days: list[dict], roster: dict[str, dict]) -> list[dict]:
    for day in days:
        for person in day.get("personal", []):
            name = canonical_name(person.get("name"))
            membership = roster.get(name)
            if not membership:
                continue
            person["name"] = name
            person["bigGroup"] = membership["bigGroup"]
            person["smallGroup"] = membership["smallGroup"]
            person["matched"] = True
    return days


def excluded_names(payload: dict) -> set[str]:
    return {text(name) for name in payload.get("excluded", []) if text(name)}


def piece_count(person: dict) -> int:
    value = person.get("count")
    if value is None:
        value = sum(int(count) for count in (person.get("detail") or {}).values())
    return int(value)


def build_personal(counts: dict, roster: dict, pieces: dict | None = None) -> list[dict]:
    people: list[dict] = []
    for name, detail in counts.items():
        total = sum(count * PROJECT_SCORES[project] for project, count in detail.items())
        membership = roster.get(name)
        people.append(
            {
                "name": name,
                "bigGroup": membership["bigGroup"] if membership else "待确认班组",
                "smallGroup": membership["smallGroup"] if membership else "待确认小组",
                "matched": membership is not None,
                "score": total,
                "count": int(pieces.get(name, 0)) if pieces is not None else sum(detail.values()),
                "detail": dict(sorted(detail.items())),
            }
        )
    people.sort(key=lambda person: (-person["score"], person["name"]))
    for index, person in enumerate(people):
        person["rank"] = index + 1
    return people


def build_project_scores() -> list[dict]:
    return [
        {"name": name, "score": score}
        for name, score in sorted(PROJECT_SCORES.items(), key=lambda item: (-item[1], item[0]))
    ]


def aggregate_personal(days: list[dict], roster: dict[str, dict]) -> list[dict]:
    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    pieces: dict[str, int] = defaultdict(int)
    for day in days:
        for person in day.get("personal", []):
            name = text(person.get("name"))
            if not name:
                continue
            pieces[name] += piece_count(person)
            for project, count in (person.get("detail") or {}).items():
                if project in PROJECT_SCORES:
                    counts[name][project] += int(count)
    return build_personal(dict(counts), roster, dict(pieces))


def update_data(workbook_path: Path, data_file: Path = PK_DATA_FILE) -> dict:
    workbook = load_workbook(workbook_path, data_only=True, read_only=True)
    counts, pieces, unknown_projects = read_records(workbook)
    if data_file.exists():
        existing = json.loads(data_file.read_text(encoding="utf-8"))
    else:
        existing = {}
    report_date = parse_date_from_filename(workbook_path)
    context = roster_context(existing, report_date)
    roster = roster_from_marketing(context)
    if not roster:
        raise ValueError("营销赛名单尚未配置，请先同步营销赛分组表。")
    excluded = excluded_names(context)
    counts = {name: detail for name, detail in counts.items() if name not in excluded}
    pieces = {name: value for name, value in pieces.items() if name not in excluded}
    if not counts and not pieces:
        raise ValueError("「加分记录」表中没有有效数据。")
    day_personal = build_personal(counts, roster, pieces)
    days = [item for item in existing.get("days", []) if item.get("date") != report_date]
    days.append(
        {
            "date": report_date,
            "personal": day_personal,
            "totalCount": sum(person["count"] for person in day_personal),
        }
    )
    days.sort(key=lambda item: item["date"])
    if existing.get("rosterVersions"):
        days = [apply_roster(day, existing) if day["date"] == report_date else day for day in days]
        roster = roster_from_marketing(existing)
        personal = aggregate_personal(
            [{**day, "personal": [p for p in day["personal"] if p["name"] in roster]} for day in days], roster
        )
        present = {p["name"] for p in personal}
        personal.extend({**p, "matched": True, "score": 0, "count": 0, "detail": {}}
                        for name, p in roster.items() if name not in present)
        personal.sort(key=lambda p: (-p["score"], p["name"]))
        for rank, person in enumerate(personal, 1):
            person["rank"] = rank
    else:
        days = apply_membership_overrides(days, roster)
        personal = aggregate_personal(days, roster)
    payload = {
        **existing,
        "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "date": days[-1]["date"],
        "excluded": sorted(excluded_names(existing) if existing.get("rosterVersions") else excluded),
        "roster": list(roster.values()),
        "projectScores": build_project_scores(),
        "days": days,
        "personal": personal,
    }
    data_file.parent.mkdir(parents=True, exist_ok=True)
    data_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    unmatched = [person["name"] for person in day_personal if not person["matched"]]
    return {
        "date": report_date,
        "people": len(day_personal),
        "total": sum(person["score"] for person in day_personal),
        "count": sum(person["count"] for person in day_personal),
        "unmatched": unmatched,
        "unknown_projects": sorted(unknown_projects),
    }


def parse_month_from_filename(path: Path) -> str:
    patterns = (
        r"(?<!\d)(20\d{2})[年._-]?(\d{1,2})月",
        r"(?<!\d)(20\d{2})[年._-](\d{1,2})[月._-]",
        r"(?<!\d)(20\d{2})(\d{2})(?!\d)",
    )
    for pattern in patterns:
        match = re.search(pattern, path.stem)
        if match:
            year, month = (int(part) for part in match.groups())
            if 1 <= month <= 12:
                return f"{year:04d}-{month:02d}"
    raise ValueError(
        "扣分表文件名中缺少月份。请命名为“2026-11月营销扣减.xlsx”。"
    )


def is_deduction_workbook(path: Path) -> bool:
    workbook = load_workbook(path, data_only=True, read_only=True)
    try:
        return DEDUCTION_SHEET in workbook.sheetnames
    finally:
        workbook.close()


def read_deductions(workbook) -> tuple[dict[str, dict], float, int, set[str]]:
    if DEDUCTION_SHEET not in workbook.sheetnames:
        raise ValueError("扣分表中缺少「减分记录」工作表。")
    sheet = workbook[DEDUCTION_SHEET]
    header_row = next(sheet.iter_rows(min_row=1, max_row=1, max_col=3, values_only=True), None)
    headers = [text(cell) for cell in (header_row or [])]
    index = {"name": -1, "project": -1}
    for position, header in enumerate(headers):
        if header in NAME_HEADERS and index["name"] == -1:
            index["name"] = position
        elif header in PROJECT_HEADERS and index["project"] == -1:
            index["project"] = position
    if -1 in index.values():
        raise ValueError("扣分表表头需包含「姓名」和「项目」两列。")

    counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    unknown_projects: set[str] = set()
    records = 0
    for row in sheet.iter_rows(min_row=2, max_col=max(index.values()) + 1, values_only=True):
        name = canonical_name(row[index["name"]])
        project = text(row[index["project"]])
        if not name or not project:
            continue
        project = PROJECT_ALIASES.get(project, project)
        if project not in DEDUCTION_RATES:
            unknown_projects.add(project)
            continue
        counts[name][project] += 1
        records += 1

    people: dict[str, dict] = {}
    total_points = 0.0
    for name, detail in counts.items():
        points = round(sum(DEDUCTION_RATES[project] * count for project, count in detail.items()), 2)
        people[name] = {
            "name": name,
            "count": sum(detail.values()),
            "points": points,
            "detail": dict(sorted(detail.items())),
        }
        total_points += points
    return people, round(total_points, 2), records, unknown_projects


def update_deductions(workbook_path: Path, data_file: Path = PK_DATA_FILE) -> dict:
    workbook = load_workbook(workbook_path, data_only=True, read_only=True)
    people, total_points, records, unknown_projects = read_deductions(workbook)
    if not people:
        raise ValueError("「减分记录」表中没有有效数据。")
    month = parse_month_from_filename(workbook_path)
    existing = json.loads(data_file.read_text(encoding="utf-8")) if data_file.exists() else {}
    roster_names = {text(person.get("name")) for person in existing.get("roster", [])}
    payload = dict(existing)
    deductions = dict(payload.get("deductions") or {})
    months = dict(deductions.get("months") or {})
    months[month] = {
        "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "source": workbook_path.name,
        "records": records,
        "points": total_points,
        "personal": sorted(people.values(), key=lambda item: (-item["points"], item["name"])),
    }
    deductions["months"] = dict(sorted(months.items()))
    payload["deductions"] = deductions
    payload["updatedAt"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    data_file.parent.mkdir(parents=True, exist_ok=True)
    data_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "month": month,
        "people": len(people),
        "records": records,
        "points": total_points,
        "unmatched": sorted(name for name in people if name not in roster_names),
        "unknown_projects": sorted(unknown_projects),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="把营销PK赛模板(姓名+项目)更新到网页数据文件。")
    parser.add_argument(
        "workbooks",
        nargs="*",
        type=Path,
        help="模板 Excel 路径；省略时按日期读取“待发布PK”目录中的全部文件。",
    )
    parser.add_argument("--data-file", type=Path, default=PK_DATA_FILE, help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        workbook_paths = (
            [path.resolve() for path in args.workbooks]
            if args.workbooks
            else inbox_workbooks()
        )
        workbook_paths.sort(key=lambda path: (sort_key(path), path.name))
        summaries = []
        processed_paths = []
        failures = []
        data_file = args.data_file.resolve()
        for workbook_path in workbook_paths:
            try:
                if is_deduction_workbook(workbook_path):
                    summary = update_deductions(workbook_path, data_file)
                    summaries.append(summary)
                    processed_paths.append(workbook_path)
                    print(
                        f"已更新营销扣分（{summary['month']}）：{summary['people']} 人、"
                        f"{summary['records']} 条记录，共扣 {summary['points']} 分。"
                    )
                    if summary["unknown_projects"]:
                        print(
                            "警告：以下项目未配置扣分标准，已忽略："
                            + "、".join(summary["unknown_projects"])
                        )
                    if summary["unmatched"]:
                        print("不在营销名单：" + "、".join(summary["unmatched"]))
                    continue
                summary = update_data(workbook_path, data_file)
            except Exception as exc:
                if args.workbooks:
                    raise
                failures.append((workbook_path, str(exc)))
                print(f"[跳过] {workbook_path.name}：{exc}")
                continue
            summaries.append(summary)
            processed_paths.append(workbook_path)
            print(
                f"已更新营销PK赛（{summary['date']}）：{summary['people']} 人参赛，"
                f"营销 {summary['count']} 件，当日加分 {summary['total']} 分。"
            )
            if summary["unknown_projects"]:
                print(
                    "警告：以下项目不在固定分值表中，已忽略："
                    + "、".join(summary["unknown_projects"])
                )
            if summary["unmatched"]:
                print("待确认名单：" + "、".join(summary["unmatched"]))

        if not summaries:
            raise ValueError("没有成功导入任何营销日报文件，请检查上方错误提示。")
        if data_file == PK_DATA_FILE.resolve():
            report_dates = list(
                dict.fromkeys(summary["date"] for summary in summaries if "date" in summary)
            )
            if report_dates:
                LAST_DATE_FILE.write_text("\n".join(report_dates), encoding="utf-8")
            LAST_FILES_FILE.write_text(
                json.dumps(
                    [str(path.resolve()) for path in processed_paths],
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
        print(
            f"营销日报批量导入完成：成功 {len(summaries)} 个，"
            f"跳过 {len(failures)} 个。"
        )
        if failures:
            print("未处理文件会保留在“待发布PK”文件夹，请修复后再次运行。")
        return 0
    except Exception as exc:
        print(f"PK赛更新失败：{exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
