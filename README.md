# xtu-xxt-exporter

湘潭大学学习通 **新版“考试系统题库自测”** 的整库导出工具。按章节抓取、自动核对服务端题量/题型/难度，并导出为 Excel、Qbank、结构化 JSON 和 TXT。

> 仅用于本人有权访问的课程复习与资料整理。工具不会自动答题或提交试卷；它通过账号正常入口进入自测、临时组卷并读取答案页，随后删除自己创建的临时卷。请遵守学校与平台的使用规则，不要公开账号凭据或他人课程资料。

## 为什么需要这个项目

上游项目 [`notnotype/xxt`](https://github.com/notnotype/xxt) 调用的是 `exm-mayuan-ans.chaoxing.com` 的旧版“章节自测 / 模拟考试”接口，只能读取若干张预生成试卷。湘潭大学马克思主义学院账号下实际使用的是新版题库自测：

```text
https://xtumks.kaoshi.chaoxing.com/tkselftest/stuTkListApp
```

新版服务端把题目按章存放在题库目录中，支持自行组卷。实测《马克思主义基本原理》：

| 章节 | 服务端题量 | 导出题量 |
|---|---:|---:|
| 导论 | 67 | 67 |
| 第一章 | 285 | 285 |
| 第二章 | 226 | 226 |
| 第三章 | 192 | 192 |
| 第四章 | 180 | 180 |
| 第五章 | 99 | 99 |
| 第六章 | 82 | 82 |
| 第七章 | 46 | 46 |
| **合计** | **1177** | **1177** |

旧接口在同一账号下只能取得 621 题，容易把“单张预生成试卷解析完整”误认为“整库完整”。本项目改为读取新版题库目录并分批组卷，所有统计均以服务端实时返回为准，不硬编码课程 ID 或题量。

## 功能

- **自动发现新版入口**：登录后从账号所在单位的应用列表中找到 `/tkselftest/` 入口，无需手写域名。
- **列出自测课程**：显示课程名、课程 ID、创建人和创建日期。
- **按章节全量抓取**：把目录规划为不超过单卷上限的批次，每批创建临时自测、轮询组卷、读取答案页。
- **多重完整性校验**：总题量、分章题量、题型统计、难度统计分别与服务端独立统计核对；任何一项不一致都会报错，不静默漏题。
- **自动清理临时试卷**：成功或失败都会清理自己创建的临时卷；结束后再次读取自测列表确认无残留。
- **四种导出格式**：`xlsx`、`json`、`qbank`、`txt`，可任选或全部导出。
- **不在磁盘保存凭据或 Cookie**：默认交互隐藏输入密码，仅在内存中保留本次会话。
- **无第三方中转**：请求直接发往学习通官方域名。

## 安装

需要 Python 3.10 或更高版本。

```powershell
git clone https://github.com/Nian-Ci/xtu-xxt-exporter.git
cd xtu-xxt-exporter
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

也可以使用 `uv`：

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv\Scripts\python.exe -e .
```

Linux / macOS 激活虚拟环境使用 `source .venv/bin/activate`，其余命令相同。

## 使用

安装后提供 `xxt-exporter` 命令，也可以始终用 `python -m xxt_exporter` 调用。

### 1. 发现新版自测入口

```powershell
xxt-exporter list-portals
```

示例输出：

```text
湘潭大学马克思主义学院(学生)	学生自测	fid=115802	https://xtumks.kaoshi.chaoxing.com/tkselftest/stuTkListApp
```

### 2. 查看可导出的课程

```powershell
xxt-exporter list-courses
```

示例输出：

```text
自测入口：湘潭大学马克思主义学院(学生) / 学生自测
[1] （2026秋）马克思主义基本原理	course_id=270450869	创建人：示例教师	2026-12-21
...
```

> 文档与测试只使用虚构的“示例教师”“测试课程”等数据，不包含真实账号、姓名、学号、Cookie 或导出的题库内容。

### 3. 导出整库

按课程 ID：

```powershell
xxt-exporter export --course-id 270450869 --output-dir out
```

按课程名子串：

```powershell
xxt-exporter export --course-title 马克思主义基本原理 --output-dir out
```

省略 `--course-id` 和 `--course-title` 时会进入交互式选课。默认导出全部四种格式，也可以只选需要的：

```powershell
xxt-exporter export --course-id 270450869 --format xlsx json --output-dir out
```

运行过程示例：

```text
正在进入课程：（2026秋）马克思主义基本原理（course_id=270450869）
服务端题库总量：1177 题
分章目录：导论 67 题；第一章 285 题；...；第七章 46 题
题型统计：单选题 558 题；多选题 408 题；判断题 211 题
难度统计：易 728 题；中 323 题；难 126 题
[0/8] 抓取 导论（67 题）
...
抓取完成：共 1177 题，8 个批次；题量、分章、题型与难度均已通过服务端统计核验。
```

### 登录方式

- 默认依次提示输入账号（手机号/邮箱）和密码，密码输入不回显。
- 可以用 `--username` 传入账号，避免重复输入；不要把密码写在命令行参数里。
- 自动化场景可以设置环境变量 `XXT_USERNAME`、`XXT_PASSWORD`；`--password-env` 可改用其他环境变量名。环境变量只对当前进程生效，工具不会将其写入文件。

PowerShell 示例（由密钥管理器或交互输入注入变量，处理完立即移除）：

```powershell
$env:XXT_USERNAME = "你的账号"
$env:XXT_PASSWORD = "由本地密钥管理器临时注入，不要写进脚本或仓库"
try { xxt-exporter list-courses } finally { Remove-Item Env:XXT_USERNAME, Env:XXT_PASSWORD -ErrorAction SilentlyContinue }
```

> 日常使用推荐直接交互输入，让密码通过 `getpass` 隐藏读取，不进入命令行历史或环境变量。

## 导出文件

文件名格式为 `<课程名>_<课程ID>.<扩展名>`。例如 `（2026秋）马克思主义基本原理_270450869.xlsx`。

| 格式 | 说明 |
|---|---|
| `.xlsx` | “题库”工作表含序号、章节、题型、难度、题目、A–D 选项、答案；“统计”工作表含服务端总量与题型/难度/分章分布。 |
| `.qbank.json` | 符合 [HFUT-QuestionBank Schema](https://github.com/Junpgle/HFUT-QuestionBank/blob/main/docs/schemas/question-bank.schema.json)。判断题答案规范为布尔值且不携带选项。 |
| `.json` | 含来源元数据、统计、重复题组和题目列表；保留题型、难度、选项映射、答案、解析（如有）与图片 URL（如有）。临时组卷返回的记录 ID 每次会变化，因此不写入成品。 |
| `.txt` | 按章节分块的可读文本，适合查阅。 |

当前湘潭大学该课程没有填空题或主观题，服务端只返回单选、多选、判断三种题型。若页面出现源题库自带重复题，工具不会擅自去重，以保持与源题库总数一致；统计中会报告语义重复组数量。

## 工作原理

```text
登录 passport2.chaoxing.com（AES-CBC）
        │
        ▼
读取单位/应用列表 ──► 自动发现 /tkselftest/ 新版入口
        │
        ▼
POST addStuToClass ──► 跳转到自测列表并取得 courseId/classId/cpi
        │
        ▼
读取题库题量、目录、题型、难度（服务端独立统计）
        │
        ▼
每个章节：create-self-test → 轮询状态 → 查列表定位临时卷
          → reVersionPaperMarkContentNew 读取答案解析页 → deleteTestNew
        │
        ▼
校验总数/分章/题型/难度 ──► 写出 xlsx / json / qbank / txt
```

主要请求均使用登录后的同一会话，课程、目录、题干和答案的解析与导出完全在本地完成。

## 准确性设计

1. **不按旧版预生成试卷推断题量**：直接读取新版题库的总量与分章目录。
2. **目录必须覆盖总量**：若 `目录合计 < 服务端总量`（存在未归类散题），或单目录超过单批上限，会明确报错而不是输出不完整结果。
3. **每批核对题数**：一个章节返回的题目数量必须等于该目录服务端题数。
4. **全量核对多维统计**：导出总数、各章数量、各题型数量、各难度数量分别与服务端统计比较。
5. **严格解析**：缺题干、缺选项、缺答案、答案越界或无法识别都会抛错，不静默丢弃。
6. **保留原文**：只规范网页排版产生的空白（如“控 制权”→“控制权”、括号内多余空格），不擅自改写文字、选项或答案；源题库中本身的重复字词和重复题原样保留。
7. **临时卷清理复核**：抓取结束后再次读取自测列表，确认本次 `xxt_export_*` 临时卷不存在。

## 常用参数

```text
--portal-url URL       手动指定 stuTkListApp 入口（自动发现失败或存在多个入口时）
--course-id ID         课程 ID（moocid）
--course-title TEXT    按课程名子串选择
--output-dir DIR       输出目录，默认 out
--format ...           qbank json txt xlsx，默认全部
--max-batch-size 500   单张临时自测卷上限
--poll-interval 1.2    轮询组卷状态间隔（秒）
--max-polls 45         每批最大轮询次数
--max-retries 2        每批失败后的最多尝试次数
--timeout 30           单次 HTTP 超时（秒）
-v / --verbose         输出清理临时卷等调试日志
```

查看完整帮助：

```powershell
xxt-exporter --help
xxt-exporter export --help
```

## 限制与排查

- 仅支持入口 URL 中包含 `/tkselftest/` 的新版题库自测；旧版 `exm-mayuan-ans.chaoxing.com/selftest/*` 不在此工具范围内。
- 登录接口使用学习通 2026 年现行 AES-CBC 协议。如平台再次升级加密或页面结构，登录/解析可能失败；`tests/test_crypto.py` 的固定向量可用于定位加密变更。
- 临时组卷依赖平台正常返回并在规定时间内完成。若创建任务超时或失败，工具会尝试取消挂起任务并删除按标题匹配到的临时卷。
- 若提示“当前账号所在单位下未发现新版题库自测入口”，请确认账号单位是否有该应用，或使用 `--portal-url` 指定实际入口。
- 若提示“课程未开通 / 无权限 / 题量为 0”，请确认该账号确实被加入课程题库自测。
- 若页面包含图片，JSON 会保留图片 URL；Excel/TXT 仅保留文本，不下载图片。实测该课程当前题库没有图片题。
- 题库内容可能随教师更新而变化；以导出时服务端返回为准。

## 开发与测试

```powershell
python -m pip install -e ".[dev]"
python -m unittest discover -s tests -v
```

测试使用固定加密向量、脱敏 HTML 夹具和临时目录，不需要真实账号。当前共 21 项单元测试，覆盖：

- 登录 AES-CBC 加密向量与不泄露明文；
- 登录失败处理；
- 新版入口课程 HTML 解析；
- 题库目录 HTML 解析；
- 单选/多选/判断解析、空白规范化、异常答案与缺答案检测；
- 批次规划与超限/未归类保护；
- 总数/分章/题型/难度校验；
- 四种导出格式的内容与结构。

此外，发布前已用真实账号对《马克思主义基本原理》做端到端验证：服务端 1177 题，实际导出 1177 题，8 个批次全部通过统计核验，结束后自测列表无临时卷残留。

## 项目结构

```text
xxt_exporter/
├── __init__.py
├── __main__.py
├── bank.py         批次规划、全量抓取编排、统计核验
├── cli.py          命令行入口
├── client.py       登录、入口发现、组卷、答案解析页访问
├── crypto.py       登录字段 AES-CBC 加密
├── errors.py       可预期错误类型
├── exporters.py    Qbank / JSON / XLSX / TXT 导出
├── models.py       数据模型
└── parser.py       答案解析页文本提取与规范化
tests/              脱敏夹具和离线单元测试
```

## 致谢与许可

- 登录加密思路与旧版自测导出基础来自 [`notnotype/xxt`](https://github.com/notnotype/xxt)。
- 新版题库自测接口流程参考了 [`musan87/Chaoxing-QuizKit`](https://github.com/musan87/Chaoxing-QuizKit) 的开源实现，并在此基础上重写为独立的按目录批次编排与统计校验工具。
- 本项目以 **GPL-3.0** 发布，见 [LICENSE](LICENSE)。

本项目与超星学习通、湘潭大学官方无隶属关系；接口可能随平台更新而变化。
