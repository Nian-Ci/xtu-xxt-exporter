import json
import unittest

from xxt_exporter.client import ChaoxingClient
from xxt_exporter.models import Portal


class DummyResponse:
    def __init__(self, payload=None, text="", status_code=200):
        self._payload = payload
        self.text = text
        self.status_code = status_code
        self.encoding = "utf-8"
        self.url = ""
        self.headers = {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        if self._payload is not None:
            return self._payload
        return json.loads(self.text)


class DummySession:
    def __init__(self, handler=None):
        self.headers = {}
        self.cookies = {}
        self.handler = handler
        self.calls = []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        if self.handler:
            return self.handler(method, url, kwargs)
        return DummyResponse({"status": True})


class ClientTests(unittest.TestCase):
    def test_login_encrypts_username_and_password_separately(self):
        session = DummySession()
        client = ChaoxingClient(session=session)
        client.login("test-user", "test-password")
        method, url, kwargs = session.calls[0]
        self.assertEqual(method, "POST")
        self.assertEqual(url, "https://passport2.chaoxing.com/fanyalogin")
        self.assertEqual(kwargs["data"]["uname"], "+Irq4/vrXQYmBDleZs/0Qg==")
        self.assertEqual(kwargs["data"]["password"], "xZ9dYlVASzFVINL+G69JXA==")
        self.assertEqual(kwargs["data"]["refer"], "https://i.chaoxing.com")
        self.assertNotIn("test-password", str(kwargs["data"]))

    def test_login_failure_message(self):
        session = DummySession(lambda *_: DummyResponse({"status": False, "msg2": "用户名或密码错误"}))
        client = ChaoxingClient(session=session)
        with self.assertRaisesRegex(Exception, "用户名或密码错误"):
            client.login("user", "wrong")

    def test_parses_portal_courses_from_study_app_html(self):
        html = """
        <div class="qtiku_item" onclick="selftestButtonApp('270450869','162482088','enc-token')">
          <div class="qtiku_con">
            <dl class="qtiku_title"><dt> （2026秋）马克思主义基本原理</dt><dd></dd></dl>
            <dl class="qtiku_text"><dt>创建人：示例教师</dt><dd>2026-12-21</dd></dl>
          </div>
        </div>
        """
        session = DummySession(lambda *_: DummyResponse(text=html))
        client = ChaoxingClient(session=session)
        portal = Portal(fid="1", school="湘潭大学", app_name="学生自测", url="https://xtumks.kaoshi.chaoxing.com/tkselftest/stuTkListApp")
        courses = client.get_portal_courses(portal)
        self.assertEqual(len(courses), 1)
        self.assertEqual(courses[0].course_id, "270450869")
        self.assertEqual(courses[0].class_id, "162482088")
        self.assertEqual(courses[0].title, "（2026秋）马克思主义基本原理")
        self.assertEqual(courses[0].creator, "示例教师")
        self.assertEqual(courses[0].created_date, "2026-12-21")
        self.assertEqual(courses[0].enc, "enc-token")

    def test_parses_qbank_directory_counts(self):
        html = """
        <div class="menuFile"><ul>
          <li><div><p>第一章</p></div>
            <ul><li><p><input class="dirCheckNum" dirids="[253812410]"/><span>285</span></p></li></ul>
          </li>
        </ul></div>
        """
        session = DummySession(lambda *_: DummyResponse(text=html))
        client = ChaoxingClient(session=session)
        from xxt_exporter.models import CourseContext
        dirs = client.get_qbank_directories(CourseContext("270450869", "162482088", "608610828"))
        self.assertEqual(len(dirs), 1)
        self.assertEqual(dirs[0].chapter, "第一章")
        self.assertEqual(dirs[0].dir_ids, (253812410,))
        self.assertEqual(dirs[0].count, 285)


if __name__ == "__main__":
    unittest.main()
