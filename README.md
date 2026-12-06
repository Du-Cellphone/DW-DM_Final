# Online Retail 商品搭配与客户分群

本仓库使用 UCI Online Retail 原始交易数据完成《数据仓库与数据挖掘》期末实践。运行环境对应当前分支。原始工作簿见 [Online Retail.xlsx](<Online Retail.xlsx>)，来源和引用见 [UCI 数据集页面](https://archive.ics.uci.edu/dataset/352/online+retail)。

## 环境

在项目根目录，用 Python 3.14.2 建立独立环境。Windows PowerShell 示例：

```powershell
py -3.14 -VV
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -VV
```

确认最后一行显示 3.14.2。如果启动器选择了其他补丁版本，改用 3.14.2 解释器的完整路径创建环境。以下命令始终调用项目自己的解释器。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe run.py
.\.venv\Scripts\python.exe verify_results.py
```

## 阅读与复现

- [课程报告 Word](results/在线零售商品搭配与客户分群分析报告.docx) 与 [PDF](results/在线零售商品搭配与客户分群分析报告.pdf) 对应课程模板七节。首页与分工页保留小组约定的姓名、学号占位。手动填写前请另存一份，重新运行将生成新的 Word。
- [结果目录](results/) 含质量审计、规则、客户画像、最后 30 天的留出期验证以及[图表](results/figures/)。本次运行的汇总值在 [summary.json](results/summary.json) 中。概率列按 0 至 1 保存，金额单位为英镑。
- `run.py` 从原始 Excel 开始计算，正式筛选参数和业务定义见[实验口径](docs/SPEC.md)。`verify_results.py` 单独读取 Excel、用不同的计数方法检验表格。可给两个命令指定同一 `--output <目录>` 以复现实验到新位置。
- Windows 上如安装桌面版 WPS，可以在运行后执行 `.\export_pdf.ps1`，从刚生成的 Word 导出 PDF。自定义结果目录使用 `.\export_pdf.ps1 -Results <目录>`。分析脚本本身生成 Word、CSV、JSON 和 PNG。
- 匿名发票可用于共购分析。金额是正向商品购买额，复购指观察窗内再次出现正向购买。估算促销增量需要对照试验。

[开发与文档入口](AGENTS.md) · [本次实施计划](docs/PLAN.md)
