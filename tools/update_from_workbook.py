from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from roster_config import apply_roster, roster_context


ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "dist" / "data" / "report-data.json"
LAST_DATE_FILE = ROOT / ".last-report-date"
LAST_FILES_FILE = ROOT / ".last-report-files.json"
INBOX = ROOT / "待发布日报"
SUPPORTED_SUFFIXES = {".xlsx", ".xlsm"}

# 系统源数据中的历史错名统一归并到正式参赛人员。
NAME_ALIASES: dict[str, str] = {
    "闫红玉": "高建萍",
    "温舒然": "温姝然",
}

# 挽留赛两中心的小组归属修正。仅覆盖已确认人员，避免影响其他名单。
MEMBERSHIP_OVERRIDES: dict[str, dict[str, str]] = {
    "赵丽鸿": {"bigGroup": "虎翼组", "smallGroup": "虎翼组2组"},
    "高冬雪": {"bigGroup": "冯艳丽组", "smallGroup": "扬帆组"},
    "张洁": {"bigGroup": "冯艳丽组", "smallGroup": "扬帆组"},
    "刘洋": {"bigGroup": "冯艳丽组", "smallGroup": "扬帆组"},
    "张晓丽": {"bigGroup": "冯艳丽组", "smallGroup": "扬帆组"},
}

# 班组重名消歧：新媒体（左娜组）下的“扬帆组”与话务大组“扬帆组”同名，
# 网页统一显示为“凌云组”；话务的“扬帆组”保持不变。
GROUP_RENAMES: dict[tuple[str, str], str] = {
    ("冯艳丽组", "扬帆组"): "凌云组",
}

# 按期生效的分组调整：在线/远柜挽留PK赛 2026年11月起启用新小组名单。
# 值为 None 表示该人按组长处理，不再计入小组、大组人均（个人积分仍保留）。
PERIOD_MEMBERSHIP_CHANGES: tuple[str, dict[str, dict[str, str] | None]] = (
    "2026-11-01",
    {
        "张晓丽": {"bigGroup": "冯艳丽组", "smallGroup": "启航组"},
        "左娜": None,
        "韩晶晶": None,
    },
)


def apply_period_membership(days: list[dict]) -> list[dict]:
    start, changes = PERIOD_MEMBERSHIP_CHANGES
    for day_data in days:
        if day_data.get("date", "") < start:
            continue
        for person in day_data.get("personal", []):
            name = canonical_name(person.get("name"))
            if name not in changes:
                continue
            change = changes[name]
            if change is None:
                person["bigGroup"] = "待确认班组"
                person["smallGroup"] = "待确认小组"
                person["matched"] = False
            else:
                person["bigGroup"] = change["bigGroup"]
                person["smallGroup"] = change["smallGroup"]
                person["matched"] = True
    return days


def normalize_group_names(big_group: str, small_group: str) -> tuple[str, str]:
    return big_group, GROUP_RENAMES.get((big_group, small_group), small_group)


def inbox_workbooks() -> list[Path]:
    candidates = [
        path
        for path in INBOX.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
    ] if INBOX.exists() else []
    if not candidates:
        raise FileNotFoundError(f"请先把日报Excel放入：{INBOX}")
    return sorted(
        candidates,
        key=lambda path: (parse_report_date(path, None), path.stat().st_mtime, path.name),
    )


def text(value: object) -> str:
    return "" if value is None else str(value).strip()


def canonical_name(value: object) -> str:
    name = text(value)
    return NAME_ALIASES.get(name, name)


def corrected_membership(name: str, big_group: str, small_group: str) -> tuple[str, str]:
    override = MEMBERSHIP_OVERRIDES.get(name)
    if override:
        big_group, small_group = override["bigGroup"], override["smallGroup"]
    return normalize_group_names(big_group, small_group)


def integer(value: object) -> int:
    if value in (None, ""):
        return 0
    return int(float(value))


def parse_report_date(workbook_path: Path, override: str | None) -> str:
    if override:
        try:
            return datetime.strptime(override, "%Y-%m-%d").strftime("%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("--date 必须使用 YYYY-MM-DD 格式。") from exc

    filename = workbook_path.stem
    patterns = (
        r"(?<!\d)(20\d{2})[年._-](\d{1,2})[月._-](\d{1,2})日?(?!\d)",
        r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)",
    )
    for pattern in patterns:
        match = re.search(pattern, filename)
        if match:
            year, month, day = (int(part) for part in match.groups())
            return date(year, month, day).strftime("%Y-%m-%d")

    chinese_date = re.search(r"(?<!\d)(\d{1,2})月(\d{1,2})日?(?!\d)", filename)
    if chinese_date:
        month, day = (int(part) for part in chinese_date.groups())
        return date(datetime.now().year, month, day).strftime("%Y-%m-%d")

    day_only = re.search(r"(?<!\d)(\d{1,2})日(?!\d)", filename)
    if day_only:
        return date(
            datetime.now().year,
            datetime.now().month,
            int(day_only.group(1)),
        ).strftime("%Y-%m-%d")

    raise ValueError(
        "三列日报文件名中缺少日期。请命名为“2026-09-14三列日报.xlsx”，"
        "或运行时添加 --date 2026-09-14。"
    )


def excluded_names(payload: dict) -> set[str]:
    return {text(name) for name in payload.get("excluded", []) if text(name)}


def roster_from_payload(payload: dict) -> list[dict]:
    if payload.get("rosterVersions"):
        excluded = excluded_names(payload)
        return [dict(p) for p in payload.get("roster", []) if p["name"] not in excluded]
    excluded = excluded_names(payload)
    registry: dict[str, dict] = {}
    for person in payload.get("roster", []):
        name = canonical_name(person.get("name"))
        if name and name not in excluded:
            big_group, small_group = corrected_membership(
                name,
                text(person.get("bigGroup")),
                text(person.get("smallGroup")),
            )
            registry[name] = {
                "name": name,
                "bigGroup": big_group,
                "smallGroup": small_group,
            }

    for day_data in payload.get("days", []):
        for person in day_data.get("personal", []):
            name = canonical_name(person.get("name"))
            if (
                name
                and name not in excluded
                and person.get("matched")
                and name not in registry
            ):
                big_group, small_group = corrected_membership(
                    name,
                    text(person.get("bigGroup")),
                    text(person.get("smallGroup")),
                )
                registry[name] = {
                    "name": name,
                    "bigGroup": big_group,
                    "smallGroup": small_group,
                }
    return list(registry.values())


def apply_membership_overrides(days: list[dict]) -> list[dict]:
    for day_data in days:
        for person in day_data.get("personal", []):
            name = canonical_name(person.get("name"))
            override = MEMBERSHIP_OVERRIDES.get(name)
            if override:
                person["name"] = name
                big_group, small_group = normalize_group_names(
                    override["bigGroup"], override["smallGroup"]
                )
                person["bigGroup"] = big_group
                person["smallGroup"] = small_group
                person["matched"] = True
            elif person.get("matched"):
                # 历史数据中的旧组名统一按正式名单规范化（如左娜组“扬帆组”→“凌云组”）。
                big_group, small_group = normalize_group_names(
                    text(person.get("bigGroup")), text(person.get("smallGroup"))
                )
                person["bigGroup"] = big_group
                person["smallGroup"] = small_group
    return days


def read_detailed_day(workbook, roster: list[dict], excluded: set[str]) -> dict:
    sheet = workbook["计分明细"]
    imported: dict[str, dict] = {}
    roster_by_name = {person["name"]: person for person in roster}
    report_date = ""
    for row in sheet.iter_rows(min_row=4, values_only=True):
        name = canonical_name(row[3])
        if not name or name in excluded:
            continue
        if not report_date:
            date_value = row[0]
            if isinstance(date_value, (date, datetime)):
                report_date = date_value.strftime("%Y-%m-%d")
            else:
                report_date = text(date_value)[:10]
        membership = roster_by_name.get(name)
        if membership:
            big_group = membership["bigGroup"]
            small_group = membership["smallGroup"]
        else:
            big_group, small_group = corrected_membership(
                name,
                text(row[1]) or "待确认班组",
                text(row[2]) or "待确认小组",
            )
        plus = integer(row[4])
        failure = integer(row[5])
        qc = integer(row[6])
        imported[name] = {
            "name": name,
            "bigGroup": big_group,
            "smallGroup": small_group,
            "plus": plus,
            "failure": failure,
            "qc": qc,
            "score": plus - failure - qc,
            "matched": big_group != "待确认班组",
        }

    if not report_date:
        raise ValueError("“计分明细”中没有可用日期。")
    if not imported:
        raise ValueError("“计分明细”中没有人员数据。")

    for person in roster:
        imported.setdefault(
            person["name"],
            {
                **person,
                "plus": 0,
                "failure": 0,
                "qc": 0,
                "score": 0,
                "matched": True,
            },
        )
    return {"date": report_date, "personal": list(imported.values())}


def compact_sheet(workbook):
    for sheet in workbook.worksheets:
        headers = [text(sheet.cell(row=1, column=column).value) for column in range(1, 4)]
        if (
            "成功" in headers[0]
            and ("失败" in headers[1] or "降档" in headers[1])
            and "质检" in headers[2]
        ):
            return sheet
    raise ValueError(
        "未识别到三列日报。第一行请依次填写：成功加分、失败扣分、质检扣分。"
    )


def names_in_cell(value: object) -> list[str]:
    if value is None:
        return []
    return [part.strip() for part in re.split(r"[\r\n]+", str(value)) if part.strip()]


def read_compact_day(
    workbook,
    workbook_path: Path,
    roster: list[dict],
    excluded: set[str],
    report_date_override: str | None,
) -> dict:
    if not roster:
        raise ValueError("网页数据中没有正式人员名单，无法匹配大组和小组。")

    sheet = compact_sheet(workbook)
    plus_names: Counter[str] = Counter()
    failure_names: Counter[str] = Counter()
    qc_names: Counter[str] = Counter()
    for row in sheet.iter_rows(min_row=2, max_col=3, values_only=True):
        plus_names.update(canonical_name(name) for name in names_in_cell(row[0]))
        failure_names.update(canonical_name(name) for name in names_in_cell(row[1]))
        qc_names.update(canonical_name(name) for name in names_in_cell(row[2]))

    roster_by_name = {person["name"]: person for person in roster}
    event_names = (set(plus_names) | set(failure_names) | set(qc_names)) - excluded
    ordered_names = [person["name"] for person in roster]
    ordered_names.extend(sorted(event_names - set(ordered_names)))

    people: list[dict] = []
    for name in ordered_names:
        matched = name in roster_by_name
        membership = roster_by_name.get(
            name,
            {"bigGroup": "待确认班组", "smallGroup": "待确认小组"},
        )
        plus = plus_names[name]
        failure = failure_names[name]
        qc = qc_names[name]
        people.append(
            {
                "name": name,
                "bigGroup": membership["bigGroup"],
                "smallGroup": membership["smallGroup"],
                "plus": plus,
                "failure": failure,
                "qc": qc,
                "score": plus - failure - qc,
                "matched": matched,
            }
        )

    return {
        "date": parse_report_date(workbook_path, report_date_override),
        "personal": people,
    }


def read_day(
    workbook_path: Path,
    payload: dict,
    report_date_override: str | None = None,
) -> dict:
    if not workbook_path.is_file():
        raise FileNotFoundError(f"找不到日报文件：{workbook_path}")
    if workbook_path.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise ValueError("日报文件必须是 .xlsx 或 .xlsm 格式。")

    workbook = load_workbook(workbook_path, data_only=True, read_only=True)
    versioned = bool(payload.get("rosterVersions"))
    legacy_period = False
    if payload.get("rosterVersions"):
        report_date = (next((text(row[0])[:10] for row in workbook["计分明细"].iter_rows(min_row=4, max_col=1, values_only=True) if row[0]), "")
                       if "计分明细" in workbook.sheetnames
                       else parse_report_date(workbook_path, report_date_override))
        payload = roster_context(payload, report_date)
        legacy_period = payload.get("effectiveFrom") == ""
    roster = roster_from_payload(payload)
    excluded = excluded_names(payload)
    if "计分明细" in workbook.sheetnames:
        result = read_detailed_day(workbook, roster, excluded)
    else:
        result = read_compact_day(
            workbook, workbook_path, roster, excluded, report_date_override,
        )
    workbook.close()
    if versioned and legacy_period:
        apply_period_membership([result])
    return result


def update_roster(payload: dict, day_data: dict) -> list[dict]:
    if payload.get("rosterVersions"):
        return [dict(p) for p in payload["roster"]]
    roster = roster_from_payload(payload)
    known_names = {person["name"] for person in roster}
    for person in day_data["personal"]:
        if person.get("matched") and person["name"] not in known_names:
            roster.append(
                {
                    "name": person["name"],
                    "bigGroup": person["bigGroup"],
                    "smallGroup": person["smallGroup"],
                }
            )
            known_names.add(person["name"])
    return roster


def update_data(
    workbook_path: Path,
    report_date_override: str | None = None,
    data_file: Path = DATA_FILE,
) -> dict:
    if data_file.exists():
        payload = json.loads(data_file.read_text(encoding="utf-8"))
    else:
        payload = {"updatedAt": "", "roster": [], "days": []}

    day_data = read_day(workbook_path, payload, report_date_override)
    # 同日期重复导入会整日覆盖，这里记录旧值以便提示，避免历史数据被静默替换。
    existing_day = next(
        (item for item in payload.get("days", []) if item.get("date") == day_data["date"]),
        None,
    )
    days = [item for item in payload.get("days", []) if item.get("date") != day_data["date"]]
    if not payload.get("rosterVersions"):
        days = apply_membership_overrides(days)
    if payload.get("rosterVersions"):
        day_data = apply_roster(day_data, payload)
    days.append(day_data)
    days.sort(key=lambda item: item["date"])
    if not payload.get("rosterVersions"):
        apply_period_membership(days)
    roster = update_roster(payload, day_data)
    result = {
        **payload,
        "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "excluded": sorted(excluded_names(payload)),
        "roster": roster,
        "days": days,
    }
    data_file.parent.mkdir(parents=True, exist_ok=True)
    data_file.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    people = day_data["personal"]
    result = {
        "date": day_data["date"],
        "people": len(people),
        "plus": sum(person["plus"] for person in people),
        "failure": sum(person["failure"] for person in people),
        "qc": sum(person["qc"] for person in people),
        "unmatched": [person["name"] for person in people if not person["matched"]],
        "overwrite": None,
    }
    if existing_day is not None:
        before = {
            key: sum(int(person.get(key, 0)) for person in existing_day.get("personal", []))
            for key in ("plus", "failure", "qc")
        }
        after = {key: result[key] for key in ("plus", "failure", "qc")}
        if before != after:
            result["overwrite"] = {"before": before, "after": after}
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="把三列姓名日报或计分明细日报更新到网页数据文件。"
    )
    parser.add_argument(
        "workbook",
        nargs="?",
        type=Path,
        help="日报 Excel 路径；省略时按日期读取“待发布日报”目录中的全部文件。",
    )
    parser.add_argument(
        "--date",
        help="三列日报对应日期，格式为 YYYY-MM-DD；省略时从文件名识别。",
    )
    parser.add_argument(
        "--data-file",
        type=Path,
        default=DATA_FILE,
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args()
    try:
        if args.workbook:
            workbook_paths = [args.workbook.resolve()]
        else:
            if args.date:
                raise ValueError("批量导入时日期从文件名识别，不能同时使用 --date。")
            workbook_paths = inbox_workbooks()

        summaries = []
        processed_paths = []
        failures = []
        data_file = args.data_file.resolve()
        for workbook_path in workbook_paths:
            try:
                summary = update_data(workbook_path, args.date, data_file)
            except Exception as exc:
                if args.workbook:
                    raise
                failures.append((workbook_path, str(exc)))
                print(f"[跳过] {workbook_path.name}：{exc}")
                continue
            summaries.append(summary)
            processed_paths.append(workbook_path)
            print(
                f"已更新 {summary['date']} 日报：成功加分 {summary['plus']} 次，"
                f"失败扣分 {summary['failure']} 次，质检扣分 {summary['qc']} 次，"
                f"名单共 {summary['people']} 人。"
            )
            if summary["unmatched"]:
                print("待确认名单：" + "、".join(summary["unmatched"]))
            if summary.get("overwrite"):
                before = summary["overwrite"]["before"]
                after = summary["overwrite"]["after"]
                print(
                    f"[警告] {summary['date']} 已存在旧日报，本次导入覆盖了历史数据："
                    f"加分 {before['plus']}→{after['plus']}、"
                    f"失败 {before['failure']}→{after['failure']}、"
                    f"质检 {before['qc']}→{after['qc']}。"
                    "如非更正数据，请从“已发布”找回原文件重新导入。"
                )

        if not summaries:
            raise ValueError("没有成功导入任何日报文件，请检查上方错误提示。")

        if data_file == DATA_FILE.resolve():
            report_dates = list(dict.fromkeys(summary["date"] for summary in summaries))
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
            f"批量导入完成：成功 {len(summaries)} 个，"
            f"跳过 {len(failures)} 个。"
        )
        if failures:
            print("未处理文件会保留在“待发布日报”文件夹，请修复后再次运行。")
        return 0
    except Exception as exc:
        print(f"更新失败：{exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
