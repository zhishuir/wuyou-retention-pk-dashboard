"""按生效日期选择正式名单，保留旧月份的人员归属。"""

from copy import deepcopy

MEDIA_GROUPS = {"左娜组", "晶晶组", "冯艳丽组", "韩晶晶组"}


def version_for_date(payload: dict, report_date: str) -> dict | None:
    versions = [v for v in payload.get("rosterVersions", []) if v["effectiveFrom"] <= report_date]
    return max(versions, key=lambda v: v["effectiveFrom"]) if versions else None


def roster_context(payload: dict, report_date: str) -> dict:
    version = version_for_date(payload, report_date)
    return {**payload, **version} if version else payload


def apply_roster(day: dict, payload: dict) -> dict:
    version = version_for_date(payload, day["date"])
    if not version or not version["effectiveFrom"]:
        return day
    known = {p["name"]: p for p in version["roster"]}
    excluded = set(version.get("excluded", []))
    people = []
    seen = set()
    for source in day.get("personal", []):
        name = source["name"]
        if name in excluded:
            continue
        person = deepcopy(source)
        if name in known:
            person.update(known[name], matched=True)
        else:
            person.update(bigGroup="待确认班组", smallGroup="待确认小组", matched=False)
        people.append(person)
        seen.add(name)
    marketing = "projectScores" in payload
    for name, membership in known.items():
        if name not in seen:
            values = {"count": 0, "detail": {}} if marketing else {"plus": 0, "failure": 0, "qc": 0}
            people.append({**membership, **values, "score": 0, "matched": True})
    if marketing:
        people.sort(key=lambda p: (-p["score"], p["name"]))
        for rank, person in enumerate(people, 1):
            person["rank"] = rank
    return {**day, "personal": people}


def period_days(payload: dict, days: list[dict]) -> list[dict]:
    """跨分组生效日的报表使用周期末名单；只转换报表副本。"""
    if not days:
        return days
    last_date = max(day["date"] for day in days)
    version = version_for_date(payload, last_date)
    if not version or not version["effectiveFrom"] or all(day["date"] >= version["effectiveFrom"] for day in days):
        return days
    return [{**apply_roster({**day, "date": last_date}, payload), "date": day["date"]} for day in days]
