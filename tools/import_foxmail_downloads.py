"""整理 Foxmail 批量导出的邮件或附件，不连接邮箱也不要求密码。"""

from __future__ import annotations

import hashlib
import re
import shutil
from datetime import date, datetime
from email import policy
from email.parser import BytesParser
from email.utils import parsedate_to_datetime
from pathlib import Path

from openpyxl import load_workbook


ROOT = Path(__file__).resolve().parents[1]
DOWNLOADS = ROOT / "邮箱附件"
DOWNLOAD_ARCHIVE = DOWNLOADS / "已导入"
REPORT_INBOX = ROOT / "待发布日报"
PK_INBOX = ROOT / "待发布PK"
SUPPORTED_SUFFIXES = {".xlsx", ".xlsm"}
MESSAGE_SUFFIXES = {".eml"}
KEYWORDS = ("三列", "营销", "随销")
MAX_ATTACHMENT_BYTES = 50 * 1024 * 1024


def file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def date_from_text(text: str, reference: date) -> date:
    """从文字提取日报日期；缺少年份时选取最接近邮件日期的年份。"""
    full_patterns = (
        r"(?<!\d)(20\d{2})[年._-](\d{1,2})[月._-](\d{1,2})日?(?!\d)",
        r"(?<!\d)(20\d{2})(\d{2})(\d{2})(?!\d)",
    )
    for pattern in full_patterns:
        match = re.search(pattern, text)
        if match:
            return date(*(int(value) for value in match.groups()))

    partial_patterns = (
        r"(?<!\d)(\d{1,2})[月._-](\d{1,2})日?(?!\d)",
        r"[（(](\d{1,2})[._-](\d{1,2})[）)]",
    )
    match = next(
        (found for pattern in partial_patterns if (found := re.search(pattern, text))),
        None,
    )
    if not match:
        raise ValueError("邮件主题和附件名中没有可识别的日期")

    month, day = (int(value) for value in match.groups())
    candidates: list[date] = []
    for year in (reference.year - 1, reference.year, reference.year + 1):
        try:
            candidates.append(date(year, month, day))
        except ValueError:
            continue
    if not candidates:
        raise ValueError("文件名中的日期无效")
    return min(candidates, key=lambda value: abs((value - reference).days))


def report_date(path: Path) -> date:
    reference = datetime.fromtimestamp(path.stat().st_mtime).date()
    return date_from_text(path.stem, reference)


def report_kind(path: Path, label: str | None = None) -> str:
    """返回 report（三列）或 pk（营销/随销）；组合名称用工作表判断。"""
    name = label or path.stem
    has_report = "三列" in name
    has_marketing = "营销" in name or "随销" in name
    if has_report and not has_marketing:
        return "report"
    if has_marketing and not has_report:
        return "pk"
    if not has_report and not has_marketing:
        raise ValueError("文件名不含“三列”“营销”或“随销”")

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        return "pk" if "加分记录" in workbook.sheetnames else "report"
    finally:
        workbook.close()


def available_destination(folder: Path, name: str) -> Path:
    destination = folder / name
    if not destination.exists():
        return destination
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    candidate = folder / f"{Path(name).stem}_{stamp}{Path(name).suffix}"
    return candidate


def archive_download(source: Path, category: str) -> Path:
    folder = DOWNLOAD_ARCHIVE / category
    folder.mkdir(parents=True, exist_ok=True)
    destination = available_destination(folder, source.name)
    shutil.move(str(source), str(destination))
    return destination


def existing_workbooks(inbox: Path) -> list[Path]:
    paths: list[Path] = []
    if inbox.exists():
        paths.extend(
            path
            for path in inbox.iterdir()
            if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
        )
        published = inbox / "已发布"
        if published.exists():
            paths.extend(
                path
                for path in published.rglob("*")
                if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
            )
    return paths


def same_content_exists(source: Path, inbox: Path) -> bool:
    source_size = source.stat().st_size
    source_digest: str | None = None
    for candidate in existing_workbooks(inbox):
        if candidate.stat().st_size != source_size:
            continue
        if source_digest is None:
            source_digest = file_digest(source)
        if file_digest(candidate) == source_digest:
            return True
    return False


def canonical_name(kind: str, value: date, suffix: str) -> str:
    label = "三列日报" if kind == "report" else "营销日报"
    return f"{value.isoformat()}{label}{suffix.lower()}"


def replace_pending(source: Path, inbox: Path, destination: Path) -> None:
    """同日期附件只保留最新一份，旧待发布版本可在备份目录找回。"""
    date_prefix = destination.name[:10]
    for old in inbox.iterdir() if inbox.exists() else []:
        if not old.is_file() or old.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        if old.name.startswith(date_prefix):
            backup = inbox / "邮件替换备份"
            backup.mkdir(parents=True, exist_ok=True)
            shutil.move(str(old), str(available_destination(backup, old.name)))
    inbox.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)


def source_files() -> list[Path]:
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    for path in DOWNLOADS.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in SUPPORTED_SUFFIXES:
            continue
        if DOWNLOAD_ARCHIVE in path.parents or path.name.startswith("~$"):
            continue
        files.append(path)
    return sorted(files, key=lambda value: (value.stat().st_mtime, value.name))


def message_files() -> list[Path]:
    DOWNLOADS.mkdir(parents=True, exist_ok=True)
    return sorted(
        (
            path
            for path in DOWNLOADS.rglob("*")
            if path.is_file()
            and path.suffix.lower() in MESSAGE_SUFFIXES
            and DOWNLOAD_ARCHIVE not in path.parents
        ),
        key=lambda value: (value.stat().st_mtime, value.name),
    )


def safe_attachment_name(value: str, index: int, suffix: str) -> str:
    name = re.split(r"[\\/]", value)[-1]
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name or f"附件{index}{suffix}"


def message_reference(message, source: Path) -> date:
    try:
        parsed = parsedate_to_datetime(str(message.get("Date", "")))
        if parsed:
            return parsed.date()
    except (TypeError, ValueError, OverflowError):
        pass
    return datetime.fromtimestamp(source.stat().st_mtime).date()


def process_workbook(
    source: Path,
    label: str | None = None,
    reference: date | None = None,
) -> str:
    description = label or source.stem
    if not any(keyword in description for keyword in KEYWORDS):
        raise ValueError("邮件主题和附件名不含日报关键词")
    value = date_from_text(
        description,
        reference or datetime.fromtimestamp(source.stat().st_mtime).date(),
    )
    kind = report_kind(source, description)
    inbox = REPORT_INBOX if kind == "report" else PK_INBOX
    if same_content_exists(source, inbox):
        archive_download(source, "重复附件")
        print(f"[重复] {source.name}：已存在相同内容，不再更新")
        return "duplicate"

    destination = inbox / canonical_name(kind, value, source.suffix)
    replace_pending(source, inbox, destination)
    archive_download(source, "已整理")
    report_label = "三列日报" if kind == "report" else "营销日报"
    print(f"[导入] {source.name} -> {report_label} {value.isoformat()}")
    return "imported"


def unpack_messages() -> tuple[int, int, int]:
    """从 Foxmail 批量导出的 EML 中安全解出目标 Excel 附件。"""
    imported = duplicates = skipped = 0
    unpacked_folder = DOWNLOADS / "邮件解包"
    for source in message_files():
        try:
            message = BytesParser(policy=policy.default).parsebytes(source.read_bytes())
            subject = str(message.get("Subject", "")).strip()
            reference = message_reference(message, source)
            candidates = []
            for index, part in enumerate(message.walk(), 1):
                filename = part.get_filename()
                if not filename:
                    continue
                suffix = Path(filename).suffix.lower()
                if suffix not in SUPPORTED_SUFFIXES:
                    continue
                description = f"{subject} {filename}".strip()
                if not any(keyword in description for keyword in KEYWORDS):
                    continue
                try:
                    date_from_text(description, reference)
                except ValueError:
                    continue
                candidates.append((index, part, filename, suffix, description))

            if not candidates:
                if any(keyword in subject for keyword in KEYWORDS):
                    raise ValueError("目标邮件中没有同时带日期的 Excel 附件")
                archive_download(source, "非目标邮件")
                print(f"[略过] {source.name}：不是目标日报邮件")
                continue

            failures: list[str] = []
            for index, part, filename, suffix, description in candidates:
                temporary: Path | None = None
                try:
                    payload = part.get_payload(decode=True)
                    if payload is None:
                        raise ValueError("附件内容为空")
                    if len(payload) > MAX_ATTACHMENT_BYTES:
                        raise ValueError("附件超过 50MB 安全上限")
                    unpacked_folder.mkdir(parents=True, exist_ok=True)
                    name = safe_attachment_name(filename, index, suffix)
                    temporary = available_destination(unpacked_folder, name)
                    temporary.write_bytes(payload)
                    result = process_workbook(temporary, description, reference)
                    if result == "imported":
                        imported += 1
                    else:
                        duplicates += 1
                except Exception as exc:
                    if temporary and temporary.exists():
                        temporary.unlink()
                    failures.append(f"{filename}：{exc}")

            if failures:
                raise ValueError("；".join(failures))
            archive_download(source, "邮件原文")
        except Exception as exc:
            skipped += 1
            print(f"[保留邮件] {source.name}：{exc}")
    return imported, duplicates, skipped


def main() -> int:
    imported, duplicates, skipped = unpack_messages()
    files = source_files()
    if not files and not any((imported, duplicates, skipped)):
        print("没有检测到 Foxmail 导出的 .eml 邮件或 Excel 附件。")
        print("请在 Foxmail 多选目标邮件，右键选择“导出邮件”，保存到：")
        print(DOWNLOADS)
        return 0

    for source in files:
        try:
            result = process_workbook(source)
            if result == "imported":
                imported += 1
            else:
                duplicates += 1
        except Exception as exc:
            skipped += 1
            print(f"[保留] {source.name}：{exc}")

    print(f"附件整理完成：导入 {imported} 个，重复 {duplicates} 个，保留待确认 {skipped} 个。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
