"""从 UCI 原始工作簿重新生成分析表、报告图和课程报告。"""
import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from basket import analyze_baskets
from cluster import analyze_customers
from cross_sell import evaluate_cross_sell
from figures import make_figures
from quality import audit, read_source
from report import build_report

ROOT = Path(__file__).resolve().parent
REPORT_NAME = "在线零售商品搭配与客户分群分析报告.docx"


def publish(stage, out):
    """替换本次生成的文件。如果报告被打开而无法替换，恢复此前已替换的结果。"""
    out.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix="results-staging-backup-", dir=out.parent) as backup:
        changed = []
        try:
            for path in sorted(stage.rglob("*")):
                if not path.is_file():
                    continue
                relative = path.relative_to(stage)
                dest = out / relative
                dest.parent.mkdir(exist_ok=True, parents=True)
                old = None
                if dest.exists():
                    if not dest.is_file():
                        raise IsADirectoryError(dest)
                    old = Path(backup) / relative
                    old.parent.mkdir(exist_ok=True, parents=True)
                    os.replace(dest, old)
                changed.append((dest, old))
                os.replace(path, dest)
        except OSError:
            for dest, old in reversed(changed):
                if old is None:
                    dest.unlink(missing_ok=True)
                else:
                    os.replace(old, dest)
            raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results", help="本次结果目录")
    args = parser.parse_args()
    if sys.version_info[:3] != (3,14,2):
        parser.error("课程复现实验约定使用 CPython 3.14.2")
    out = args.output.resolve()
    if out == ROOT or out in ROOT.parents:
        parser.error("请选择独立的结果目录")
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(prefix="results-staging-",dir=out.parent) as work:
        stage = Path(work)
        raw = read_source(ROOT / "Online Retail.xlsx")
        clean, quality = audit(raw,stage)
        print(f"质量审计：{quality['raw_rows']:,} 条明细 → {len(clean):,} 条商品记录", flush=True)
        baskets = analyze_baskets(clean,stage)
        print(f"Apriori：{baskets['baskets']:,} 张发票，{baskets['rules']} 条规则",flush=True)
        clusters = analyze_customers(clean,stage)
        print(f"K-Means：{clusters['n_customers']:,} 名训练客户，选取 K={clusters['selected_k']}",flush=True)
        cross_sell = evaluate_cross_sell(clean,stage,baskets)
        summary = {"quality":quality,"baskets":baskets,"clusters":clusters,"cross_sell":cross_sell}
        (stage/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2,allow_nan=False)+"\n", encoding="utf-8")
        make_figures(stage,summary)
        build_report(ROOT / "秋DW_DM大作业报告模板.docx", stage, stage / REPORT_NAME)
        # 所有计算和排版完成后才发布文件，其他用户文件保留。
        publish(stage, out)
    print(f"报告与实测表格：{out}")


if __name__ == "__main__":
    main()
