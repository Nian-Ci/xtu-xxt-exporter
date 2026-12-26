"""命令行入口：发现自测入口、列出课程、全量导出。"""

from __future__ import annotations

import argparse
import getpass
import os
import sys
from typing import Sequence

import requests

from . import __version__
from .bank import fetch_all_questions
from .client import ChaoxingClient
from .errors import ExportError, XXTError
from .exporters import SUPPORTED_FORMATS, write_exports
from .models import Course, Portal


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="xxt-exporter",
        description="学习通新版题库自测导出工具：按章节抓取整库，核对服务端统计并自动清理临时自测卷。",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def common_auth(sub: argparse.ArgumentParser) -> None:
        sub.add_argument("--username", help="学习通账号（手机号/邮箱）；省略时依次读取 XXT_USERNAME 或交互输入")
        sub.add_argument("--password-env", default="XXT_PASSWORD", help="保存密码的环境变量名，默认 XXT_PASSWORD；未设置时交互隐藏输入")
        sub.add_argument("--timeout", type=float, default=30.0, help="单次 HTTP 请求超时秒数，默认 30")
        sub.add_argument("-v", "--verbose", action="store_true", help="输出清理临时试卷等调试日志")

    p_portals = subparsers.add_parser("list-portals", help="发现当前账号可用的新版题库自测入口")
    common_auth(p_portals)

    p_courses = subparsers.add_parser("list-courses", help="列出新版题库自测入口中的课程")
    common_auth(p_courses)
    p_courses.add_argument("--portal-url", help="手动指定 stuTkListApp 入口 URL；默认自动发现")

    p_export = subparsers.add_parser("export", help="按目录分批抓取整库并导出")
    common_auth(p_export)
    p_export.add_argument("--portal-url", help="手动指定 stuTkListApp 入口 URL；默认自动发现")
    p_export.add_argument("--course-id", help="课程 ID（moocid），如 270450869")
    p_export.add_argument("--course-title", help="按课程名子串选择；匹配多门时需改用 --course-id")
    p_export.add_argument("--output-dir", default="out", help="输出目录，默认 out")
    p_export.add_argument(
        "--format",
        dest="formats",
        nargs="+",
        choices=SUPPORTED_FORMATS,
        default=list(SUPPORTED_FORMATS),
        help="导出格式：qbank json txt xlsx，可多选；默认全部",
    )
    p_export.add_argument("--max-batch-size", type=int, default=500, help="单张临时自测卷最多抽取题数，默认 500")
    p_export.add_argument("--poll-interval", type=float, default=1.2, help="轮询组卷状态的间隔秒数，默认 1.2")
    p_export.add_argument("--max-polls", type=int, default=45, help="每批组卷最多轮询次数，默认 45")
    p_export.add_argument("--max-retries", type=int, default=2, help="每批失败后的最多尝试次数，默认 2")
    return parser


def authenticate(args: argparse.Namespace) -> ChaoxingClient:
    username = (args.username or os.getenv("XXT_USERNAME") or "").strip()
    if not username:
        username = input("学习通账号（手机号/邮箱）: ").strip()
    password = os.getenv(args.password_env) if args.password_env else None
    if password is None:
        password = getpass.getpass("学习通密码（输入不回显）: ")
    if not username or not password:
        raise ExportError("账号和密码不能为空")
    client = ChaoxingClient(timeout=args.timeout)
    client.login(username, password)
    return client


def resolve_portal(client: ChaoxingClient, override_url: str | None) -> Portal:
    if override_url:
        return Portal(fid="", school="", app_name="学生自测", url=override_url.strip())
    portals = client.discover_selftest_portals()
    if len(portals) > 1:
        print("发现多个新版自测入口，默认使用第一个；可用 --portal-url 指定其他入口：", file=sys.stderr)
        for portal in portals[1:]:
            print(f"  其他入口：{portal.url}", file=sys.stderr)
    return portals[0]


def choose_course(client: ChaoxingClient, portal: Portal, args: argparse.Namespace) -> tuple[Course, list[Course]]:
    courses = client.get_portal_courses(portal)
    if not courses:
        raise ExportError("自测入口中未返回任何课程，请确认账号的题库权限")
    if args.course_id:
        for course in courses:
            if course.course_id == str(args.course_id).strip():
                return course, courses
        raise ExportError(f"未在当前自测入口找到课程 ID：{args.course_id}")
    if args.course_title:
        keyword = args.course_title.strip().lower()
        matches = [course for course in courses if keyword in course.title.lower()]
        if len(matches) == 1:
            return matches[0], courses
        if not matches:
            raise ExportError(f"未找到标题包含 {args.course_title!r} 的课程")
        raise ExportError("课程名匹配到多门课程，请改用 --course-id：" + "、".join(f"{c.title}({c.course_id})" for c in matches))

    print("可选课程：")
    for index, course in enumerate(courses, 1):
        print(f"  [{index}] {course.title}  (course_id={course.course_id})")
    raw = input("请输入课程序号或课程 ID: ").strip()
    if raw.isdigit() and 1 <= int(raw) <= len(courses):
        return courses[int(raw) - 1], courses
    for course in courses:
        if course.course_id == raw:
            return course, courses
    raise ExportError(f"无效的课程选择：{raw!r}")


def _run(args: argparse.Namespace) -> int:
    client = authenticate(args)
    if args.command == "list-portals":
        portals = client.discover_selftest_portals()
        for portal in portals:
            print(f"{portal.school}\t{portal.app_name}\tfid={portal.fid}\t{portal.url}")
        return 0

    portal = resolve_portal(client, getattr(args, "portal_url", None))
    if args.command == "list-courses":
        courses = client.get_portal_courses(portal)
        if portal.school:
            print(f"自测入口：{portal.school} / {portal.app_name}")
        if not courses:
            print("未发现课程。")
            return 0
        for index, course in enumerate(courses, 1):
            creator = f"\t创建人：{course.creator}" if course.creator else ""
            date = f"\t{course.created_date}" if course.created_date else ""
            print(f"[{index}] {course.title}\tcourse_id={course.course_id}{creator}{date}")
        return 0

    assert args.command == "export"
    course, _ = choose_course(client, portal, args)
    print(f"正在进入课程：{course.title}（course_id={course.course_id}）")
    context = client.open_course_context(portal, course)
    preview = client.get_bank_preview(context)
    if preview.total <= 0:
        raise ExportError("该课程新版题库题量为 0，或当前账号没有访问权限")
    print(f"服务端题库总量：{preview.total} 题")
    if preview.directories:
        print("分章目录：" + "；".join(f"{d.chapter} {d.count} 题" for d in preview.directories))
    if preview.types:
        print("题型统计：" + "；".join(f"{d.name} {d.count} 题" for d in preview.types))
    if preview.difficulties:
        print("难度统计：" + "；".join(f"{d.name} {d.count} 题" for d in preview.difficulties))

    def progress(done: int, total: int, message: str) -> None:
        print(f"[{done}/{total}] {message}", file=sys.stderr, flush=True)

    result = fetch_all_questions(
        client,
        context,
        preview,
        max_batch_size=args.max_batch_size,
        poll_interval=args.poll_interval,
        max_polls=args.max_polls,
        max_retries=args.max_retries,
        progress=progress,
    )
    print(
        f"抓取完成：共 {len(result.questions)} 题，{result.batch_count} 个批次；"
        "题量、分章、题型与难度均已通过服务端统计核验。"
    )
    paths = write_exports(
        result.questions,
        context,
        preview,
        args.output_dir,
        args.formats,
        school=portal.school or "湘潭大学",
    )
    for path in paths:
        print(f"输出文件：{path.resolve()}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "verbose", False):
        import logging

        logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        return _run(args)
    except XXTError as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    except requests.RequestException as exc:
        print(f"网络请求失败：{exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\n已取消。", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
