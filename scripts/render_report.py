#!/usr/bin/env python3
"""Fill the travel booklet and export one self-contained HTML or PDF file."""
import argparse
import base64
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
from html import escape
from pathlib import Path
from string import Template
from urllib.parse import urlsplit

try:
    from PIL import Image
except ImportError:
    Image = None

TEMPLATE = Path(__file__).resolve().parents[1] / "assets" / "report_template.html"


def field(record, key):
    value = record.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"请填写文本字段 {key}")
    return escape(value.strip())


def sources(record):
    links = []
    for source in record.get("sources", []):
        label = field(source, "label")
        if "url" in source:
            url = source["url"]
            parsed = urlsplit(url)
            if parsed.scheme not in ("https", "http") or not parsed.hostname or any(c.isspace() for c in url):
                raise ValueError(f"请检查来源网址 {label}")
            label = f'<a href="{escape(url)}">{label}</a>'
        links.append(label)
    if not links:
        raise ValueError("请为条目或照片填写 sources")
    return " · ".join(links)


def photo(record, folder, seen):
    path = (folder / record["file"]).resolve()
    if folder not in path.parents:
        raise ValueError("请把照片放在数据文件所在目录或其子目录中")
    raw = path.read_bytes()
    if raw.startswith(b"\xff\xd8\xff") and b"\xff\xd9" in raw:
        mime = "jpeg"
    elif raw.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND\xaeB`\x82" in raw:
        mime = "png"
    elif (raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
          and 12 < int.from_bytes(raw[4:8], "little") + 8 <= len(raw)):
        mime = "webp"
    else:
        raise ValueError(f"照片须为完整的 JPEG、PNG 或 WebP 文件：{path.name}")
    if Image is not None:
        with Image.open(io.BytesIO(raw)) as img:
            img.load()
    digest = hashlib.sha256(raw).digest()
    if digest in seen:
        raise ValueError(f"照片重复：{path.name} 和 {seen[digest]}，请换用不同实拍")
    seen[digest] = path.name
    if record.get("user_provided") is not True and not any(
        source.get("url") for source in record.get("sources", [])
    ):
        raise ValueError(f"缺少照片原帖或来源页链接：{path.name}")
    caption = field(record, "caption")
    data = base64.b64encode(raw).decode("ascii")
    return (f'<figure><img src="data:image/{mime};base64,{data}" alt="{caption}">'
            f'<figcaption>{caption} · {sources(record)}</figcaption></figure>')


def article(item, folder, rows, seen):
    name = field(item, "name")
    kind = field(item, "kind")
    anchor = ""
    if "overview" in item:
        overview = item["overview"]
        area, play, duration = (field(overview, k) for k in ("area", "play", "duration"))
        number = f"{len(rows) + 1:02}"
        anchor = f' id="a{number}"'
        rows.append(f'<tr><td><a href="#a{number}"><b>{number}</b>{area}</a></td>'
                    f'<td>{name}</td><td>{play}</td><td>{duration}</td></tr>')
        kind = f'<b>{number}</b>{area} · {kind} · {duration}'
    parts = [f'<article{anchor}>',
             f'<div class="entry"><h3>{name}</h3><span class="kind">{kind}</span></div>',
             f'<p>{field(item, "text")}</p>']
    if item.get("info"):
        parts.append(f'<p class="info">{field(item, "info")}</p>')
    parts.append(f'<p class="sources">出处　{sources(item)}</p>')
    if item.get("photos"):
        images = "".join(photo(pic, folder, seen) for pic in item["photos"])
        if len(item["photos"]) == 1:
            parts.insert(1, f'<div class="single">{images}</div>')
        else:
            parts.append(f'<div class="photos">{images}</div>')
    return "".join(parts) + "</article>"


def render(report, folder, *, allow_missing_photos=False):
    template = TEMPLATE.read_text(encoding="utf-8")
    fields = {key: field(report, key) for key in
              ("title", "subtitle", "scope", "research", "edition", "verdict", "reason")}
    choices = "".join(f'<p><b>{field(tip, "label")}</b>{field(tip, "text")}</p>'
                      for tip in report["choices"])
    toc, chapters, rows = [], [], []
    seen, missing = {}, []
    if not report["chapters"]:
        raise ValueError("至少需要一章")
    for index, chapter in enumerate(report["chapters"], 1):
        name = field(chapter, "name")
        mark = chr(64 + index) if index <= 26 else str(index)
        toc.append(f'<a href="#ch{index}"><b>{mark}</b>{name}</a>')
        featured = [item for item in chapter["items"] if "overview" in item]
        missing.extend(field(item, "name") for item in featured if not item.get("photos"))
        if not featured and not any(item.get("photos") for item in chapter["items"]):
            missing.append(name)
        items = "".join(article(item, folder, rows, seen) for item in chapter["items"])
        if not items:
            raise ValueError(f"请补充章节内容：{name}")
        note = ""
        if chapter.get("tip"):
            note = f'<aside><b>记在出发前</b>{field(chapter, "tip")}</aside>'
        chapters.append(f"""<section id="ch{index}">
<header><b>去哪玩儿</b><span>{fields['title']}　/　{fields['edition']}</span></header>
<div class="heading"><span class="number">{mark}</span><h2>{name}</h2></div>
<p class="lede">{field(chapter, 'intro')}</p>
{items}{note}
<a class="return" href="#start">回到目录 ↑</a></section>""")
    if not rows or not choices:
        raise ValueError("请填写首页速查条目 overview 和总结 choices")
    if missing:
        names = "、".join(missing)
        if not allow_missing_photos:
            raise ValueError(f"缺少实拍：{names}。请先补图，或请用户确认是否接受缺图。")
        fields["research"] += " · " + ("部分未配图" if seen else "纯文字版")
    print(f"速查 {len(rows)} 组，内嵌 {len(seen)} 张图片，缺图 {len(missing)} 项")
    return Template(template).substitute(fields, rows="".join(rows), choices=choices,
                                         toc="".join(toc), chapters="".join(chapters))


def browser_path():
    candidates = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
                  "microsoft-edge", "msedge"]
    for app in ("Google Chrome", "Chromium", "Microsoft Edge"):
        candidates.append(f"/Applications/{app}.app/Contents/MacOS/{app}")
    for root in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if root in os.environ:
            for exe in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
                candidates.append(str(Path(os.environ[root]) / exe))
    for name in candidates:
        if shutil.which(name):
            return shutil.which(name)
    raise ValueError("找不到可用于打印的浏览器，请指定 --browser 路径或先导出 .html")


def print_pdf(html, browser):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        page = root / "report.html"
        page.write_text(html, encoding="utf-8")
        pdf = root / "report.pdf"
        result = subprocess.run([
            browser, "--headless", "--disable-extensions", "--no-first-run",
            "--disable-background-networking", f"--user-data-dir={root / 'profile'}",
            "--no-pdf-header-footer", f"--print-to-pdf={pdf}", page.as_uri()
        ], capture_output=True, timeout=90)
        if result.returncode or not pdf.is_file():
            raise ValueError("打印失败 " + result.stderr.decode(errors="replace")[-500:])
        data = pdf.read_bytes()
        if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
            raise ValueError("浏览器未生成完整 PDF")
        return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="JSON 数据文件")
    parser.add_argument("output", type=Path, help="新文件路径，扩展名 .pdf 或 .html")
    parser.add_argument("--browser", help="Chrome、Chromium 或 Edge 可执行文件路径")
    parser.add_argument("--allow-missing-photos", action="store_true",
                        help="仅在用户明确同意缺图或纯文字版时使用，仍检查已有图片及出处")
    args = parser.parse_args()
    try:
        ext = args.output.suffix.lower()
        if ext not in (".pdf", ".html"):
            parser.error("输出文件请用 .pdf 或 .html")
        if args.output.exists():
            parser.error("文件已存在，请另选文件名")
        report = json.loads(args.data.read_text(encoding="utf-8-sig"))
        html = render(report, args.data.resolve().parent,
                      allow_missing_photos=args.allow_missing_photos)
        data = print_pdf(html, args.browser or browser_path()) if ext == ".pdf" else html.encode()
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("xb") as file:
            file.write(data)
        print(args.output.resolve())
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
