# 批量简历生成与投递台账

维护一份已核验的候选人资料，为每个岗位按 JD 选择事实、生成独立版本，再人工审核和投递。命令本身不会搜索招聘网站、发送邮件或提交申请。

## 从虚构示例开始

Windows 安装依赖后，在仓库根目录执行：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run-workflow.ps1
```

脚本在 `.local/workflow/` 初始化虚构资料，先校验再生成。它不会覆盖已有候选人文件。需要个人使用时，替换 `candidate.json`，并通过 `-Root`、`-Jobs` 指定自己的目录和岗位 JSON。自定义路径在切换工作目录前解析。

跨平台直接使用 CLI，在 `backend/` 中执行（Windows 可将 `python` 换为 `..\.venv\Scripts\python.exe`）：

```sh
python -m app.job_workflow --root ../.local/workflow init
python -m app.job_workflow --root ../.local/workflow validate --jobs ../.local/workflow/intake/sample.json
python -m app.job_workflow --root ../.local/workflow intake ../.local/workflow/intake/sample.json --date 2026-11-30
```

`init` 仅适用于新的资料目录；已有个人资料可直接运行 `validate` 和 `intake`。日期由调用方明确传入；Windows 包装脚本默认使用电脑本地日期。本项目没有内置定时任务。

## 输入契约

参考 [`examples/workflow/candidate.json`](../examples/workflow/candidate.json) 和 [`openings.json`](../examples/workflow/openings.json)。这些文件只包含虚构的演示候选人和岗位。

候选人资料包含 `candidate`、`experience`、`projects` 和 `skills`，可附加 `finance_facts` 与 `finance_projects`。事实 ID 必须唯一，章节与技能只能引用已存在的事实。`required_fact_ids` 必须属于该章节且已经核验。未核验事实不会进入简历。每个选中的作品组合至少要有一条属于简历章节的已核验事实。

岗位 JSON 为数组，必要字段为 `company`、`title`、`location`、`source_url`、`description`。`prepare: true` 才生成简历。可选字段：

| 字段 | 含义 |
| --- | --- |
| `apply_url` | 已核实的申请入口 |
| `reference` | 官方招聘编号，用于稳定识别岗位 |
| `resume_language` | `en`（默认）或 `zh`，选择模板与面试题语言 |
| `portfolio` | `general`（默认）或 `finance` |
| `visa` | `sponsored`、`support_unspecified`、`not_stated`、`no_sponsorship` |
| `visa_evidence`、`eligibility_note` | 招聘原文证据和待核对条件 |

离线引擎按原文选取事实，**不会翻译经历**。中文简历请维护中文事实，英文简历请维护英文事实。头像仅写入中文简历。

## 流程与复用

```mermaid
flowchart LR
  A[校验资料和全部所选组合] --> B[岗位去重与读取状态]
  B --> C{输入变化或需要重试?}
  C -->|否| D[复用可用 PDF]
  C -->|是| E[短事务领取生成任务]
  E --> F[匹配事实与生成独立版本]
  F --> G[编译与一页校验]
  G --> H[短事务保存结果]
  H --> I[更新台账与日报]
```

岗位 ID 由公司、招聘编号（缺省时使用标题）和地点确定。香港中英文地名统一，来源 URL 的追踪参数不影响 ID。维持同一招聘编号和官方写法；其他地区的名称不会自动翻译或合并。

输入指纹覆盖所选候选人资料、章节、技能、JD、语言、模板和生成代码。PDF、LaTeX、ZIP、证据文件完整且指纹相同时直接复用；输入变化、文件缺失或指定 `--refresh` 时生成新版本。`needs_pdf`、`error` 在下次导入时重试。`submitted`、`skipped` 保留原岗位和简历快照。

生成与编译发生在 SQLite 写事务之外。15 分钟生成租约阻止并行运行重复编译，中断后的过期任务可被下一次运行接管。生成期间人工记录的投递结果优先，旧任务不会覆盖它。旧台账首次打开时会自动增加所需字段，保留已有记录。

## 输出和失败恢复

| 路径 | 内容 |
| --- | --- |
| `queue.md` | 所有岗位、状态、申请入口及当前可用简历 |
| `daily/YYYY-MM-DD.md` | 首次发现于该日期的岗位 |
| `queue.sqlite3` | 私人投递台账、指纹和任务租约 |
| `resumes/<岗位 ID>/<版本>/` | `main.tex`、Overleaf ZIP、证据及可用时的 PDF |
| `evidence.json` | 选中的事实 ID、岗位映射、缺口和输出语言 |

每次 CLI 运行会打印状态计数。岗位生成错误会在保留报告后返回非零退出码，便于脚本识别。无编译器和多页 PDF 标记为 `needs_pdf`，仍可使用 ZIP；不会把未通过单页校验的 PDF 标记为可提交。

重做失败或新版本等待编译时，上一份完整可用的 PDF 仍保留在清单中，并显示失败说明。后续运行会再次尝试更新。生成版本均保留在目录内，可手动检查。

```sh
python -m app.job_workflow --root ../.local/workflow intake ../.local/workflow/intake/sample.json --date 2026-11-30 --refresh <岗位ID>
python -m app.job_workflow --root ../.local/workflow mark <岗位ID> submitted --note '官网确认成功，申请号 ABC123'
python -m app.job_workflow --root ../.local/workflow mark <岗位ID> skipped --note '岗位条件不符'
```

只有取得确认页、申请编号、已发送邮件或用户确认记录后，才标记已投递。

## 金融作品组合

`portfolio: "finance"` 使用金融项目与对应事实，并保留通用经历。所有金融项目都会参与每个排版版本，不会为了压到一页而裁成两个；示例包含 Filing Evidence Lab、Quant Research Lab 和 Strategy Replay Lab 三项。按 JD 相关性排序，只写实际输入、处理流程与输出。

合成数据实验应明确标注合成数据，不能作为真实市场表现。若自己的作品复用了 FinRobot、Qlib、FinRL 等上游代码，在相应项目材料中保留来源、版本、许可证和适用的 NOTICE。CareerForge 不包含这些外部项目，也不会自动下载它们。

## 隐私和验证

把个人资料和输出放到 `.local/` 或仓库之外。Git 默认排除本地资料、台账、生成简历、日志、数据库和密钥文件；提交前仍需检查自己新增的路径。网页默认资料是虚构示例，用户自己的浏览器草稿保存在该浏览器本地，不随 Git 上传。

后端回归覆盖资料引用、去重、指纹失效、文件缺失、旧 PDF 保留、并发运行、人工状态优先、租约过期、旧台账迁移、中英文与金融三项目保留。测试使用临时数据和模拟编译；真实 PDF 需要另行安装 XeLaTeX/latexmk 或 Tectonic。

## 每日 12:00 定时搜岗与人工审批（0 Token）

仓库内置 `.github/workflows/daily-job-scout.yml`（每天北京时间 12:00 / UTC 04:00 运行，也支持在 GitHub Actions 页面手动触发）和跨平台 CLI `backend/app/job_scout.py`：

- 仅通过公开招聘接口（Greenhouse / Lever / Ashby / Remotive）和可选的本地 CSV（如飞书多维表格导出的 CSV）拉取岗位，全程 **0 LLM Token 消耗**。
- 面向应届/校招/实习岗位，按 **深圳优先 > 香港 > 大陆其他城市 > 澳大利亚 > 远程** 排序，跨天去重后输出 `daily_report.md` 与 `openings.json`。
- 所有搜寻结果默认 **`prepare: false`**，不会自动生成简历。经人工查看日报并确认岗位 ID 后，在本机执行审批并生成：

```bash
cd backend
python -m app.job_scout run --config ../examples/workflow/scout_config.json --out ../.local/scout --csv /path/to/feishu_export.csv
python -m app.job_scout approve --openings ../.local/scout/openings.json --ids <ID1>,<ID2> --run-intake --root ../.local/workflow
```
