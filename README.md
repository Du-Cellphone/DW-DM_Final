# Online Retail 商品搭配与客户分群

本仓库使用 UCI Online Retail 原始交易数据完成《数据仓库与数据挖掘》期末实践。运行环境对应当前分支。原始工作簿见 [Online Retail.xlsx](<Online Retail.xlsx>)，来源和引用见 [UCI 数据集页面](https://archive.ics.uci.edu/dataset/352/online+retail)。

## 环境

分析和复核最少需要 **Python 3.11**。项目开发使用的 `.venv` 是 CPython 3.14.2。已在 Windows x64 上用 3.11.0、3.12.14、3.13.1、3.14.2 跑完原始数据分析和独立复核。组员和教师可以用自己已安装的兼容版本创建环境，以下为 Windows PowerShell 在项目根目录运行的示例。

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -VV
```

如有多个解释器，可将建环境的命令写成 `py -3.11 -m venv .venv`，或指定所选版本的完整路径。运行时会调用 Python 3.11 引入的 `hashlib.file_digest` 核验源文件。依赖清单会根据 Python 版本选用适配的 NumPy、SciPy 和 contourpy。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe run.py
.\.venv\Scripts\python.exe verify_results.py
```

## 阅读与复现

- [课程报告 Word](results/在线零售商品搭配与客户分群分析报告.docx) 是课程原模板的直接编辑稿，[PDF](results/在线零售商品搭配与客户分群分析报告.pdf) 是阅读版。请在 Word 或 WPS 中填写封面和分工页的姓名、学号、实际分工及提交日期，然后在编辑器中导出 PDF。
- [结果目录](results/) 含质量审计、规则、客户画像、最后 30 天的留出期验证以及[图表](results/figures/)。本次运行的汇总值在 [summary.json](results/summary.json) 中。概率列按 0 至 1 保存，金额单位为英镑。
- `run.py` 从原始 Excel 开始计算，正式筛选参数和业务定义见[实验口径](docs/SPEC.md)。`verify_results.py` 单独读取 Excel、用不同的计数方法检验表格。可给两个命令指定同一 `--output <目录>` 以复现实验到新位置。
- 分析脚本更新 CSV、JSON 和 PNG。调整数据口径或模型参数后，请在 Word 稿对应位置更新表格、插图和解读。
- 匿名发票可用于共购分析。金额是正向商品购买额，复购指观察窗内再次出现正向购买。估算促销增量需要对照试验。

[开发与文档入口](AGENTS.md) · [本次实施计划](docs/PLAN.md)
