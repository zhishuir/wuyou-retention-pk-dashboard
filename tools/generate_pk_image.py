from __future__ import annotations

import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw

from generate_daily_image import (
    COLORS,
    ROOT,
    SITE_URL,
    draw_rank_section,
    font,
    rank_rows,
    rounded,
)

# 营销PK赛专用配色（区别于挽留考核的蓝绿主题）
COLORS.update(
    {
        "navy": "#005BAC",  # 中国电信蓝
        "navy2": "#003E7E",
        "teal": "#E8840C",  # 橙色主强调
        "teal_soft": "#FFF0DC",
    }
)

DATA_FILE = ROOT / "dist" / "data" / "pk-data.json"
WEB_OUTPUT = ROOT / "dist" / "images" / "reports"
LAST_DATE_FILE = ROOT / ".last-pk-date"


def group_rows(matched: list[dict], field: str) -> list[dict]:
    groups: dict[str, dict] = {}
    for row in matched:
        name = row[field]
        if name not in groups:
            groups[name] = {
                "name": name,
                "bigGroup": row.get("bigGroup", ""),
                "members": set(),
                "score": 0,
                "count": 0,
            }
        group = groups[name]
        group["members"].add(row["name"])
        group["score"] += int(row.get("score", 0))
        group["count"] += int(row.get("count", 0))
    result = []
    for group in groups.values():
        headcount = len(group.pop("members"))
        result.append(
            {
                **group,
                "headcount": headcount,
                "average": group["score"] / headcount if headcount else 0,
            }
        )
    return rank_rows(result, "average")


def build_report(payload: dict, report_date: str) -> dict:
    day = next(
        (item for item in payload.get("days", []) if item.get("date") == report_date),
        None,
    )
    if day is None:
        if payload.get("date") != report_date:
            raise ValueError(f"营销PK数据中找不到 {report_date} 日报。")
        personal_source = payload.get("personal", [])
    else:
        personal_source = day.get("personal", [])
    return report_from_personal(personal_source)


def report_from_personal(personal_source: list[dict]) -> dict:
    personal = rank_rows([dict(row) for row in personal_source], "score")
    for row in personal:
        if row.get("count") is None:
            row["count"] = sum(int(count) for count in (row.get("detail") or {}).values())
    matched = [row for row in personal if row.get("matched") and row.get("bigGroup") != "待确认班组"]
    projects: set[str] = set()
    for row in personal:
        projects.update((row.get("detail") or {}).keys())
    total = round(sum(float(row.get("score", 0)) for row in personal), 2)
    deduct = round(sum(float(row.get("deduct", 0)) for row in personal), 2)
    return {
        "personal": personal,
        "small": group_rows(matched, "smallGroup"),
        "big": group_rows(matched, "bigGroup"),
        "total": total,
        "deduct": deduct,
        "gross": round(total + deduct, 2),
        "count": sum(int(row.get("count", 0)) for row in personal),
        "people": len(personal),
        "projects": len(projects),
        "top": personal[0]["score"] if personal else 0,
    }


def build_month_report(payload: dict, month: str) -> dict:
    people: dict[str, dict] = {}
    for day in payload.get("days", []):
        if not day.get("date", "").startswith(month):
            continue
        for row in day.get("personal", []):
            name = row.get("name")
            if not name:
                continue
            person = people.setdefault(name, {
                "name": name,
                "bigGroup": row.get("bigGroup") or "待确认班组",
                "smallGroup": row.get("smallGroup") or "待确认小组",
                "matched": row.get("matched") is not False,
                "score": 0,
                "count": 0,
                "detail": {},
            })
            person["bigGroup"] = row.get("bigGroup") or person["bigGroup"]
            person["smallGroup"] = row.get("smallGroup") or person["smallGroup"]
            person["matched"] = row.get("matched") is not False and person["bigGroup"] != "待确认班组"
            person["score"] += int(row.get("score") or 0)
            row_count = row.get("count")
            if row_count is None:
                row_count = sum(int(count) for count in (row.get("detail") or {}).values())
            person["count"] += int(row_count)
            for project, count in (row.get("detail") or {}).items():
                person["detail"][project] = person["detail"].get(project, 0) + int(count)
    if not people:
        raise ValueError(f"营销PK数据中找不到 {month} 月报。")
    # 扣分按月份汇总，应用到当月个人净积分。
    month_data = (payload.get("deductions") or {}).get("months", {}).get(month, {})
    deductions = {person["name"]: float(person["points"]) for person in month_data.get("personal", [])}
    for person in people.values():
        deduct = deductions.get(person["name"], 0.0)
        person["deduct"] = deduct
        person["score"] = round(person["score"] - deduct, 2)
    return report_from_personal(list(people.values()))


def generate(report: dict, report_date: str, *, kind: str = "日报") -> Image.Image:
    image = Image.new("RGB", (1242, 2000), COLORS["canvas"])
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, 1242, 278), fill=COLORS["navy"])
    draw.rectangle((0, 270, 1242, 278), fill=COLORS["teal"])
    draw.text((56, 42), "中国电信", font=font(20), fill="#b9c8d8")
    draw.text((56, 80), f"营销PK赛{kind}", font=font(50, True), fill="#ffffff")
    date_parts = report_date.split("-")
    date_text = f"{date_parts[0]}年{int(date_parts[1])}月"
    if kind == "日报":
        date_text += f"{int(date_parts[2])}日"
    draw.text((1186, 96), date_text, font=font(26, True), fill="#ffffff", anchor="ra")
    draw.text((1186, 140), "个人、小组及大组积分排名", font=font(19), fill="#b9c8d8", anchor="ra")

    def fmt(value: float) -> str:
        number = float(value)
        return str(int(number)) if number == int(number) else f"{number:g}"

    if kind == "月报":
        kpis = [
            ("本月加分", fmt(report.get("gross", report["total"])), COLORS["teal"], "分"),
            ("本月扣分", ("-" + fmt(report["deduct"])) if report.get("deduct") else "0", COLORS["red"], "分"),
            ("本月净积分", fmt(report["total"]), COLORS["amber"], "分"),
            ("参赛人数", report["people"], COLORS["navy2"], "人"),
        ]
    else:
        kpis = [
            ("当日总加分", fmt(report["total"]), COLORS["teal"], "分"),
            ("当日营销件数", report["count"], COLORS["amber"], "件"),
            ("参赛人数", report["people"], COLORS["navy2"], "人"),
            ("最高个人积分", fmt(report["top"]), COLORS["navy2"], "分"),
        ]
    card_width, gap, y = 270, 16, 208
    for index, (label, value, accent, unit) in enumerate(kpis):
        x = 56 + index * (card_width + gap)
        rounded(draw, (x, y, x + card_width, y + 154), COLORS["paper"], 16)
        draw.rectangle((x, y, x + 6, y + 154), fill=accent)
        draw.text((x + 24, y + 20), label, font=font(19, True), fill=COLORS["muted"])
        draw.text((x + 24, y + 55), str(value), font=font(45, True), fill=COLORS["ink"])
        draw.text((x + 24, y + 119), unit, font=font(15), fill=COLORS["muted"])

    draw.text((56, 396), "计分口径：加分按项目固定分值；四类销售品每条扣 0.5 分；件数按营销办理记录统计。", font=font(18), fill=COLORS["muted"])
    draw_rank_section(draw, 452, "个人积分排名", report["personal"], "personal")
    draw_rank_section(draw, 856, "小组人均积分排名", report["small"], "small")
    draw_rank_section(draw, 1260, "大组人均积分排名", report["big"], "big")

    draw.line((56, 1714, 1186, 1714), fill=COLORS["line"], width=2)
    draw.text((56, 1744), "说明", font=font(22, True), fill=COLORS["ink"])
    draw.text((56, 1786), "小组、大组按参赛人数计算人均分；待确认人员不计入班组均分。", font=font(18), fill=COLORS["muted"])
    draw.text((56, 1822), "件数为当日营销办理记录数；完整排名请查看网页报表。", font=font(18), fill=COLORS["muted"])
    rounded(draw, (56, 1874, 1186, 1940), COLORS["navy"], 14)
    draw.text((82, 1892), "营销PK赛排名通报", font=font(20, True), fill="#ffffff")
    draw.text((1160, 1892), SITE_URL, font=font(16), fill="#c9d6e2", anchor="ra")
    return image


def main() -> int:
    parser = argparse.ArgumentParser(description="生成营销PK赛日报PNG图片。")
    parser.add_argument(
        "--date",
        action="append",
        help="日报日期，格式 YYYY-MM-DD；可重复填写。默认只生成最近一次导入的日期。",
    )
    parser.add_argument("--all", action="store_true", help="重新生成全部历史日期和月份。")
    args = parser.parse_args()
    try:
        payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
        all_dates = [item.get("date") for item in payload.get("days", [])]
        if not all_dates and payload.get("date"):
            all_dates = [payload.get("date")]
        if args.all:
            report_dates = all_dates
        elif args.date:
            report_dates = args.date
        elif LAST_DATE_FILE.exists():
            report_dates = [
                value.strip()
                for value in LAST_DATE_FILE.read_text(encoding="utf-8").splitlines()
                if value.strip()
            ]
        else:
            report_dates = all_dates
        known_dates = set(all_dates)
        report_dates = [value for value in dict.fromkeys(report_dates) if value in known_dates]
        if not report_dates:
            raise ValueError("没有找到日报日期。")
        WEB_OUTPUT.mkdir(parents=True, exist_ok=True)
        generated = 0
        for report_date in report_dates:
            report = build_report(payload, report_date)
            image = generate(report, report_date)
            web_path = WEB_OUTPUT / f"pk-{report_date}.png"
            image.save(web_path, format="PNG", optimize=True)
            generated += 1
            print(f"已生成营销PK赛图片：{web_path}")
        months = sorted({value[:7] for value in report_dates})
        for month in months:
            report = build_month_report(payload, month)
            image = generate(report, month, kind="月报")
            web_path = WEB_OUTPUT / f"pk-month-{month}.png"
            image.save(web_path, format="PNG", optimize=True)
            print(f"已生成营销PK赛月报图片：{web_path}")
        print(f"营销PK赛日报图片生成完成，共 {generated} 张。")
        return 0
    except Exception as exc:
        print(f"PK赛图片生成失败：{exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
