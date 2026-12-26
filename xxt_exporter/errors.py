"""可向命令行用户直接展示的异常类型。"""


class XXTError(RuntimeError):
    """本项目所有可预期错误的基类。"""


class LoginError(XXTError):
    """学习通登录失败。"""


class PortalNotFoundError(XXTError):
    """当前账号下未发现新版题库自测入口。"""


class ParseError(XXTError):
    """学习通返回的页面结构与预期不符。"""


class ExportError(XXTError):
    """组卷、抓取、校验或导出失败。"""
