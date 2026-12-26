"""学习通登录、新版题库自测入口发现、组卷与答案页访问。"""

from __future__ import annotations

import html
import json
import logging
import re
import time
from typing import Any, Callable
from urllib.parse import parse_qs, urljoin, urlparse

import requests
from lxml.etree import HTML

from .crypto import encrypt_login_field
from .errors import ExportError, LoginError, ParseError, PortalNotFoundError
from .models import (
    BankDirectory,
    BankPreview,
    BankTokens,
    Course,
    CourseContext,
    DifficultyCount,
    Portal,
    TypeCount,
)
from .parser import normalize_text

LOGGER = logging.getLogger(__name__)

PASSPORT_LOGIN_URL = "https://passport2.chaoxing.com/fanyalogin"
USER_ORGS_URL = "https://i.chaoxing.com/base/cacheUserOrg"
USER_APPS_URL = "https://mobile3.chaoxing.com/newmobile/getUserApps"
MOOC_BASE = "https://mooc1.chaoxing.com"
EXAM_BASE = "https://mooc1.chaoxing.com/exam-ans"

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class ChaoxingClient:
    """持有内存登录态的轻量同步客户端，不把 Cookie 写入磁盘。"""

    def __init__(self, timeout: float = 30.0, session: requests.Session | None = None):
        self.timeout = float(timeout)
        self.http = session or requests.Session()
        self.http.headers.update(
            {
                "User-Agent": DEFAULT_USER_AGENT,
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
            }
        )

    # ------------------------------------------------------------------ HTTP

    def _request(self, method: str, url: str, **kwargs: Any) -> requests.Response:
        kwargs.setdefault("timeout", self.timeout)
        response = self.http.request(method, url, **kwargs)
        response.raise_for_status()
        return response

    def get(self, url: str, **kwargs: Any) -> requests.Response:
        return self._request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> requests.Response:
        return self._request("POST", url, **kwargs)

    @staticmethod
    def _json(response: requests.Response, description: str) -> Any:
        try:
            return response.json()
        except ValueError as exc:
            raise ParseError(f"{description}返回的不是有效 JSON") from exc

    # ---------------------------------------------------------------- 账号层

    def login(self, username: str, password: str) -> None:
        """使用学习通网页端当前 AES-CBC 协议登录。

        用户名和密码分别加密；凭据仅用于本次请求，不写入磁盘或日志。
        """

        username = (username or "").strip()
        if not username or not password:
            raise LoginError("账号和密码不能为空")
        data = {
            "fid": "-1",
            "uname": encrypt_login_field(username),
            "password": encrypt_login_field(password),
            "refer": "https://i.chaoxing.com",
            "t": "true",
            "forbidotherlogin": "0",
            "validate": "",
            "doubleFactorLogin": "0",
            "independentId": "0",
            "independentNameId": "0",
        }
        response = self.post(
            PASSPORT_LOGIN_URL,
            data=data,
            headers={
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "Referer": "https://passport2.chaoxing.com/login",
                "X-Requested-With": "XMLHttpRequest",
            },
        )
        payload = self._json(response, "登录接口")
        if not isinstance(payload, dict):
            raise LoginError("登录接口返回了未知数据格式")
        if not payload.get("status"):
            message = payload.get("msg2") or payload.get("mes") or payload.get("msg") or "用户名或密码错误"
            raise LoginError(str(message))

    def get_user_orgs(self) -> list[dict[str, Any]]:
        payload = self._json(self.get(USER_ORGS_URL), "学校列表接口")
        sites = payload.get("site") if isinstance(payload, dict) else None
        if not isinstance(sites, list):
            raise ParseError("登录状态失效，或学校列表接口结构已变化")
        return [item for item in sites if isinstance(item, dict) and item.get("fid") and item.get("schoolname")]

    def get_user_apps(self, fid: str, uid: str | None = None) -> list[dict[str, Any]]:
        uid = uid or str(self.http.cookies.get("_uid") or self.http.cookies.get("UID") or "")
        if not uid:
            raise ParseError("Cookie 中缺少 UID，无法读取应用列表")
        payload = self._json(
            self.get(USER_APPS_URL, params={"fid": str(fid), "isMergerMks": "true", "uid": uid}),
            "应用列表接口",
        )
        if not isinstance(payload, list):
            raise ParseError("应用列表接口返回了未知数据格式")
        return [item for item in payload if isinstance(item, dict)]

    def discover_selftest_portals(self) -> list[Portal]:
        """从账号所在单位中发现新版题库自测入口（/tkselftest/）。"""

        portals: list[Portal] = []
        seen: set[str] = set()
        for org in self.get_user_orgs():
            fid = str(org["fid"])
            school = normalize_text(str(org.get("schoolname") or ""))
            for app in self.get_user_apps(fid):
                url = html.unescape(str(app.get("url") or "")).strip()
                if "tkselftest" not in url.lower():
                    continue
                url = urljoin("https://mobile3.chaoxing.com/", url)
                if url in seen:
                    continue
                seen.add(url)
                portals.append(
                    Portal(
                        fid=fid,
                        school=school,
                        app_name=normalize_text(str(app.get("name") or "学生自测")),
                        url=url,
                    )
                )
        if not portals:
            raise PortalNotFoundError(
                "当前账号所在单位下未发现新版题库自测入口。"
                "请确认账号属于已开通该平台的单位，或使用 --portal-url 手动指定入口。"
            )
        return portals

    # -------------------------------------------------------------- 自测入口层

    def get_portal_courses(self, portal: Portal) -> list[Course]:
        response = self.get(portal.url)
        response.encoding = response.encoding or "utf-8"
        document = HTML(response.text)
        courses: list[Course] = []
        pattern = re.compile(
            r"selftestButtonApp\(\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*,\s*['\"]([^'\"]+)['\"]\s*\)"
        )
        for item in document.xpath('//div[contains(concat(" ", normalize-space(@class), " "), " qtiku_item ")]'):
            onclick = str(item.attrib.get("onclick") or "")
            match = pattern.search(onclick)
            if not match:
                continue
            course_id, class_id, enc = match.groups()
            title = normalize_text("".join(item.xpath('.//dl[contains(@class,"qtiku_title")]/dt//text()')))
            creator = normalize_text("".join(item.xpath('.//dl[contains(@class,"qtiku_text")]/dt//text()')))
            creator = re.sub(r"^创建人[：:]\s*", "", creator)
            date = normalize_text("".join(item.xpath('.//dl[contains(@class,"qtiku_text")]/dd//text()')))
            courses.append(
                Course(
                    course_id=course_id,
                    class_id=class_id,
                    title=title or f"course_{course_id}",
                    creator=creator,
                    created_date=date,
                    enc=enc,
                    portal_url=portal.url,
                )
            )
        return courses

    @staticmethod
    def _origin(url: str) -> str:
        parsed = urlparse(url)
        if not parsed.scheme or not parsed.netloc:
            raise ExportError(f"无效的自测入口地址：{url!r}")
        return f"{parsed.scheme}://{parsed.netloc}"

    def open_course_context(self, portal: Portal, course: Course) -> CourseContext:
        """执行网页“进入自测”的进班请求，并解析跳转后的课程参数。"""

        origin = self._origin(portal.url)
        response = self.post(
            origin + "/tkselftest/addStuToClass",
            data={
                "moocid": course.course_id,
                "classid": course.class_id,
                "appflag": "true",
                "enc": course.enc,
            },
            headers={
                "Accept": "application/json, text/javascript, */*; q=0.01",
                "Referer": portal.url,
                "Origin": origin,
                "X-Requested-With": "XMLHttpRequest",
            },
        )
        payload = self._json(response, "进入自测接口")
        if not isinstance(payload, dict) or not payload.get("status"):
            message = payload.get("message") if isinstance(payload, dict) else None
            raise ExportError(f"进入课程自测失败：{message or '未知原因'}")
        jump_url = str(payload.get("url") or "")
        if not jump_url:
            raise ParseError("进入自测接口未返回跳转地址")
        final = self.get(urljoin(origin + "/", jump_url))
        query = parse_qs(urlparse(final.url).query)
        course_id = (query.get("courseId") or [course.course_id])[0]
        class_id = (query.get("classId") or [course.class_id])[0]
        cpi = (query.get("cpi") or [""])[0]
        if not cpi:
            raise ParseError("跳转后的自测页面缺少 cpi 参数")
        return CourseContext(course_id=str(course_id), class_id=str(class_id), cpi=str(cpi), course_title=course.title)

    # --------------------------------------------------------------- 题库元数据

    @staticmethod
    def _bank_params(context: CourseContext) -> dict[str, str]:
        return {"courseId": context.course_id, "classId": context.class_id, "cpi": context.cpi}

    def get_course_tokens(self, context: CourseContext) -> BankTokens:
        response = self.get(
            MOOC_BASE + "/visit/stucoursemiddle",
            params={
                "courseid": context.course_id,
                "clazzid": context.class_id,
                "cpi": context.cpi,
                "ismooc2": "1",
            },
        )
        document = HTML(response.text)

        def hidden_value(element_id: str) -> str:
            values = document.xpath(f'//input[@id="{element_id}"]/@value')
            return str(values[0]).strip() if values else ""

        openc = hidden_value("openc")
        exam_enc = hidden_value("examEnc")
        if not openc or not exam_enc:
            raise ParseError("课程页面缺少 openc 或 examEnc，可能尚未成功进入题库自测")
        timestamp = hidden_value("t") or str(int(time.time() * 1000))
        return BankTokens(openc=openc, exam_enc=exam_enc, t=timestamp)

    def get_qbank_count(self, context: CourseContext) -> int:
        params = self._bank_params(context)
        params.update({"createType": "0", "doNoRepeat": "false"})
        payload = self._json(self.get(EXAM_BASE + "/mooc2/exam/exam-question-count", params=params), "题库题量接口")
        if not isinstance(payload, dict):
            raise ParseError("题库题量接口返回了非对象 JSON")
        if "count" not in payload:
            message = payload.get("msg") or ("无权限" if payload.get("status") is False else "未知返回")
            raise ExportError(f"读取题库题量失败：{message}")
        try:
            return int(payload.get("count") or 0)
        except (TypeError, ValueError) as exc:
            raise ParseError("题库题量接口返回了非数字 count") from exc

    def get_qbank_directories(self, context: CourseContext) -> list[BankDirectory]:
        params = self._bank_params(context)
        params.update({"doNoRepeat": "false", "isPc": "true"})
        response = self.get(EXAM_BASE + "/exam/selftest-qbankdirs-new", params=params)
        if not response.text.strip():
            return []
        document = HTML(response.text)
        top_items = document.xpath('//div[contains(@class, "menuFile")]/ul/li')
        if not top_items:
            top_items = document.xpath("//ul/li")
        directories: list[BankDirectory] = []
        for top in top_items:
            chapter = normalize_text("".join(top.xpath("./div/p//text()")))
            for checkbox in top.xpath('.//input[contains(@class, "dirCheckNum")]'):
                raw_ids = checkbox.attrib.get("dirids", "[]")
                try:
                    ids = tuple(int(value) for value in json.loads(raw_ids))
                except (TypeError, ValueError, json.JSONDecodeError):
                    continue
                following = checkbox.xpath("./following-sibling::span[1]/text()")
                count_text = normalize_text("".join(following))
                if not count_text.isdigit():
                    continue
                count = int(count_text)
                if count <= 0 or not ids:
                    continue
                leaf_name = normalize_text("".join(checkbox.xpath("../../p//text()")))
                directories.append(
                    BankDirectory(
                        chapter=chapter or "默认章节",
                        name=leaf_name or str(ids),
                        dir_ids=ids,
                        count=count,
                    )
                )
        return directories

    def get_qbank_types(self, context: CourseContext) -> list[TypeCount]:
        params = self._bank_params(context)
        params.update({"doNoRepeat": "false", "isPc": "true"})
        response = self.get(EXAM_BASE + "/exam/selftest-qbanktypes", params=params)
        if not response.text.strip():
            return []
        document = HTML(response.text)
        items: list[TypeCount] = []
        for checkbox in document.xpath('//input[contains(@class, "typeQueNum")]'):
            count_text = normalize_text("".join(checkbox.xpath("./following-sibling::span[1]/text()")))
            if not count_text.isdigit() or int(count_text) <= 0:
                continue
            name = normalize_text("".join(checkbox.xpath("../../p//text()")))
            try:
                type_code = int(checkbox.attrib.get("data", 0))
                type_id = int(checkbox.attrib.get("typeid", checkbox.attrib.get("typeId", 0)))
            except ValueError:
                continue
            items.append(TypeCount(name=name, type_code=type_code, count=int(count_text), type_id=type_id))
        return items

    def get_qbank_difficulties(self, context: CourseContext) -> list[DifficultyCount]:
        params = self._bank_params(context)
        params.update({"doNoRepeat": "false", "isPc": "true"})
        response = self.get(EXAM_BASE + "/exam/selftest-qbankeasy", params=params)
        if not response.text.strip():
            return []
        document = HTML(response.text)
        items: list[DifficultyCount] = []
        for checkbox in document.xpath('//input[contains(@class, "easyNum")]'):
            count_text = normalize_text("".join(checkbox.xpath("./following-sibling::span[1]/text()")))
            if not count_text.isdigit() or int(count_text) <= 0:
                continue
            name = normalize_text("".join(checkbox.xpath("../../p//text()")))
            try:
                easy_code = int(checkbox.attrib.get("data", 0))
            except ValueError:
                continue
            items.append(DifficultyCount(name=name, easy_code=easy_code, count=int(count_text)))
        return items

    def get_bank_preview(self, context: CourseContext) -> BankPreview:
        tokens = self.get_course_tokens(context)
        total = self.get_qbank_count(context)
        if total <= 0:
            return BankPreview(total=total, directories=(), types=(), difficulties=(), tokens=tokens)
        return BankPreview(
            total=total,
            directories=tuple(self.get_qbank_directories(context)),
            types=tuple(self.get_qbank_types(context)),
            difficulties=tuple(self.get_qbank_difficulties(context)),
            tokens=tokens,
        )

    # ------------------------------------------------------------- 临时自测卷

    def cancel_pending_self_tasks(self, context: CourseContext) -> None:
        try:
            self.post(
                EXAM_BASE + "/mooc2/exam/cancel-pending-self-task",
                params={**self._bank_params(context), "excludeIds": "0"},
            )
        except requests.RequestException as exc:
            LOGGER.warning("清理挂起自测任务失败：%s", exc)

    def create_self_test(
        self,
        context: CourseContext,
        tokens: BankTokens,
        *,
        title: str,
        select_dirs: list[dict[str, Any]],
        question_num: int,
    ) -> str:
        payload = {
            "courseId": context.course_id,
            "classId": context.class_id,
            "cpi": context.cpi,
            "createType": "0",
            "limitTime": "",
            "openc": tokens.openc,
            "questionNum": str(question_num),
            "selectType": "1",
            "selectDirs": json.dumps(select_dirs, ensure_ascii=False),
            "selectTypes": "[]",
            "selectEasy": "[]",
            "selectTopics": "[]",
            "selectLabels": "[]",
            "doNoRepeat": "false",
            "title": title,
            "selftestMode": "1",
            "recommendSet": "{}",
            "zykCourseId": "0",
            "zykEnc": "",
        }
        response = self.post(
            EXAM_BASE + "/mooc2/exam/create-self-test",
            data=payload,
            headers={"Referer": MOOC_BASE + "/", "X-Requested-With": "XMLHttpRequest"},
        )
        result = self._json(response, "新建自测接口")
        if not isinstance(result, dict) or not result.get("status"):
            message = result.get("msg") if isinstance(result, dict) else "未知原因"
            raise ExportError(f"创建临时自测失败：{message}")
        task_id = result.get("taskId")
        if task_id in (None, ""):
            raise ParseError("新建自测接口未返回 taskId")
        return str(task_id)

    def wait_for_self_test(
        self,
        context: CourseContext,
        task_id: str,
        *,
        poll_interval: float = 1.2,
        max_polls: int = 45,
    ) -> None:
        for _ in range(max(1, int(max_polls))):
            time.sleep(max(0.3, float(poll_interval)))
            payload = self._json(
                self.get(
                    EXAM_BASE + "/mooc2/exam/selftest-autopapertask-status",
                    params={**self._bank_params(context), "taskId": task_id},
                ),
                "组卷状态接口",
            )
            status = str(payload.get("taskStatus") or "").lower() if isinstance(payload, dict) else ""
            if status == "ok":
                return
            if status in {"fail", "failed", "invalid", "error"}:
                raise ExportError(f"临时自测组卷异常：{payload}")
        raise ExportError(f"等待临时自测组卷超时（taskId={task_id}）")

    def _find_created_test(
        self,
        context: CourseContext,
        tokens: BankTokens,
        title: str,
        *,
        attempts: int = 6,
        require_title: bool = True,
    ) -> tuple[str | None, str | None]:
        """在自测列表中找到刚创建的临时试卷，返回 (test_id, relation_id)。"""

        params = {
            "courseid": context.course_id,
            "clazzid": context.class_id,
            "cpi": context.cpi,
            "ut": "s",
            "t": tokens.t,
            "enc": tokens.exam_enc,
            "openc": tokens.openc,
            "type": "1",
        }
        pattern = re.compile(rf"goTest\(['\"]?{re.escape(context.course_id)}['\"]?,(\d+),(\d+),")
        for attempt in range(max(1, attempts)):
            response = self.get(EXAM_BASE + "/mooc2/exam/exam-list", params=params)
            document = HTML(response.text)
            fallback: tuple[str, str] | None = None
            for item in document.xpath("//li"):
                onclick = str(item.attrib.get("onclick") or "".join(item.xpath(".//@onclick")))
                match = pattern.search(onclick)
                if not match:
                    continue
                pair = (match.group(1), match.group(2))
                if fallback is None:
                    fallback = pair
                if title and title in normalize_text("".join(item.xpath(".//text()"))):
                    return pair
            if fallback is not None and not require_title:
                return fallback
            if attempt + 1 < attempts:
                time.sleep(0.6)
        return None, None

    def fetch_paper_html(self, context: CourseContext, tokens: BankTokens, relation_id: str) -> str:
        response = self.get(
            EXAM_BASE + "/exam/test/reVersionPaperMarkContentNew",
            params={
                "courseId": context.course_id,
                "classId": context.class_id,
                "p": "1",
                "id": relation_id,
                "ut": "s",
                "cpi": context.cpi,
                "newMooc": "true",
                "openc": tokens.openc,
            },
        )
        return response.text

    def delete_self_test(self, test_id: str, class_id: str) -> bool:
        try:
            payload = self._json(
                self.get(
                    EXAM_BASE + "/exam/test/deleteTestNew",
                    params={"id": test_id, "classId": class_id, "recyle": "1"},
                ),
                "删除临时自测接口",
            )
            ok = isinstance(payload, dict) and bool(payload.get("status"))
            if not ok:
                LOGGER.warning("删除临时自测 %s 返回异常：%s", test_id, payload)
            return ok
        except (requests.RequestException, ParseError) as exc:
            LOGGER.warning("删除临时自测 %s 失败：%s", test_id, exc)
            return False

    def selftest_list_html(self, context: CourseContext) -> str:
        return self.get(
            MOOC_BASE + "/mooc-ans/exam/phone/selftest-list",
            params=self._bank_params(context),
        ).text

    # ------------------------------------------------------------- 单批抓取

    def fetch_question_batch(
        self,
        context: CourseContext,
        tokens: BankTokens,
        *,
        title: str,
        select_dirs: list[dict[str, Any]],
        expected_count: int,
        chapter: str,
        parser: Callable[[str, str], list[Any]],
        poll_interval: float = 1.2,
        max_polls: int = 45,
        max_retries: int = 2,
    ) -> list[Any]:
        """创建临时卷→等待组卷→读取答案页→无论成功失败均清理临时卷。"""

        last_error: Exception | None = None
        for attempt in range(1, max(1, int(max_retries)) + 1):
            test_id: str | None = None
            try:
                task_id = self.create_self_test(
                    context,
                    tokens,
                    title=title,
                    select_dirs=select_dirs,
                    question_num=expected_count,
                )
                self.wait_for_self_test(
                    context,
                    task_id,
                    poll_interval=poll_interval,
                    max_polls=max_polls,
                )
                test_id, relation_id = self._find_created_test(context, tokens, title)
                if not test_id or not relation_id:
                    raise ExportError("在自测列表中未找到刚创建的临时试卷")
                paper_html = self.fetch_paper_html(context, tokens, relation_id)
                questions = parser(paper_html, chapter)
                if len(questions) != expected_count:
                    raise ExportError(
                        f"批次 [{chapter}] 数量不一致：服务端目录 {expected_count} 题，答案页解析到 {len(questions)} 题"
                    )
                return questions
            except Exception as exc:  # noqa: BLE001 - 必须清理临时任务后再重试
                last_error = exc
                LOGGER.warning("批次 [%s] 第 %s 次尝试失败：%s", chapter, attempt, exc)
                self.cancel_pending_self_tasks(context)
                if test_id is None:
                    # 若任务已完成但标题匹配失败，再给清理一次机会。
                    try:
                        test_id, _ = self._find_created_test(
                            context, tokens, title, attempts=1, require_title=True
                        )
                    except requests.RequestException:
                        test_id = None
                time.sleep(1.0)
            finally:
                if test_id is not None:
                    self.delete_self_test(test_id, context.class_id)
        raise ExportError(f"批次 [{chapter}] 连续失败：{last_error}")
