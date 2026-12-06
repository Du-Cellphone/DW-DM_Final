"""将本次分析产生的统计表、图以及运行摘要填入课程 Word 报告。"""
import csv
import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


def _rows(results, name):
    with (results / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def _n(value):
    return f"{int(value):,}"


def _pct(value):
    return f"{float(value):.2%}"


def _font(run, size, *, bold=False, face="宋体", color="161616"):
    run.bold = bold
    run.font.size = Pt(size)
    run.font.name = "Calibri"
    run.font.color.rgb = RGBColor.from_string(color)
    run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), face)


def _format(paragraph, before=0, after=0, spacing=15):
    fmt = paragraph.paragraph_format
    fmt.space_before, fmt.space_after = Pt(before), Pt(after)
    fmt.line_spacing = Pt(spacing)
    # 模板含中文文档网格；显式行距控制表格和说明段落的节奏。
    snap = OxmlElement("w:snapToGrid")
    snap.set(qn("w:val"), "0")
    paragraph._p.get_or_add_pPr().append(snap)


class _Writer:
    def __init__(self, template, results):
        self.doc = Document(template)
        self.results = results
        self.section = self.doc.sections[0]
        self.width = self.section.page_width - self.section.left_margin - self.section.right_margin
        for p in self.doc.paragraphs:
            p._p.getparent().remove(p._p)
        self.doc.core_properties.title = "基于 Apriori 和 K-Means 的零售商品搭配与客户分群分析"
        self.doc.core_properties.subject = "数据仓库与数据挖掘大作业"
        self.doc.core_properties.author = "课程项目组"
        self.section.different_first_page_header_footer = True
        footer = self.section.footer.paragraphs[0]
        footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _font(footer.add_run("数据仓库与数据挖掘  ·  "), 9, color="555555")
        field = OxmlElement("w:fldSimple")
        field.set(qn("w:instr"), "PAGE")
        footer._p.append(field)

    def title(self, text, new_page=True, level=1):
        p = self.doc.add_paragraph(style="Heading 1" if level == 1 else "Normal")
        _format(p, before=0 if new_page else 9, after=9, spacing=24)
        p.paragraph_format.page_break_before = new_page
        p.paragraph_format.keep_with_next = True
        p.paragraph_format.first_line_indent = Pt(0)
        _font(p.add_run(text), 16 if level == 1 else 15, bold=True, face="黑体", color="000000")

    def sub(self, text):
        p = self.doc.add_paragraph()
        _format(p, before=8, after=3, spacing=17)
        p.paragraph_format.keep_with_next = True
        _font(p.add_run(text), 12, bold=True, face="黑体", color="000000")

    def body(self, text):
        p = self.doc.add_paragraph()
        _format(p, after=5, spacing=18)
        _font(p.add_run(text), 11)

    def table(self, headers, rows, weights):
        table = self.doc.add_table(rows=0, cols=len(headers))
        table.autofit = False
        border = OxmlElement("w:tblBorders")
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            edge = OxmlElement(f"w:{side}")
            for key, val in [("val", "single"), ("sz", "4"), ("color", "D9D9D9")]:
                edge.set(qn(f"w:{key}"), val)
            border.append(edge)
        table._tbl.tblPr.append(border)
        widths = [int(self.width * w / sum(weights)) for w in weights]
        for col, width in zip(table.columns, widths):
            col.width = width
        for i, values in enumerate([headers, *rows]):
            row = table.add_row()
            row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
            for cell, value, width in zip(row.cells, values, widths):
                cell.width = width
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                bg = OxmlElement("w:shd")
                bg.set(qn("w:fill"), "26495A" if i == 0 else "F1F5F6" if i % 2 == 0 else "FFFFFF")
                cell._tc.get_or_add_tcPr().append(bg)
                p = cell.paragraphs[0]
                _format(p, before=3, after=3, spacing=14)
                _font(p.add_run(str(value)), 10, bold=i == 0, color="FFFFFF" if i == 0 else "202020")

    def figure(self, filename, caption):
        p = self.doc.add_paragraph()
        _format(p, before=7, after=2)
        p.paragraph_format.line_spacing = 1.0
        p.paragraph_format.keep_with_next = True
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(str(self.results / "figures" / filename), width=int(self.width * .98))
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _format(p, after=6, spacing=13)
        _font(p.add_run(caption), 9, color="3F4A4E")

    def cover(self):
        for text, size, before, after, bold in [
            ("数据仓库与数据挖掘", 24, 85, 6, True),
            ("大作业报告", 24, 0, 35, True),
            ("基于 Apriori 和 K-Means 的", 18, 0, 3, True),
            ("零售商品搭配与客户分群分析", 18, 0, 75, True),
            ("组    员　　组员A {学号}　　组员B {学号}", 12, 0, 9, False),
            ("提交日期　　待填写", 12, 0, 0, False),
        ]:
            p = self.doc.add_paragraph()
            _format(p, before=before, after=after, spacing=size+9)
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _font(p.add_run(text), size, bold=bold, face="黑体" if bold else "宋体", color="000000")


def _source(w, q):
    w.title("1　分析数据集概述")
    w.body(f"UCI Online Retail 记录一家英国线上礼品零售商从 {q['start_date']} 至 {q['end_date']} 的交易。顾客中包括批发采购者。原始 Excel 工作簿为 23,715,344 字节，工作表 Online Retail 共 {_n(q['raw_rows'])} 行、{q['fields']} 列，含 {_n(q['raw_invoices'])} 个发票号、{_n(q['unique_stock_codes'])} 个商品或收费编码和 {_n(q['raw_customers'])} 个可辨认客户编号。来源与原始下载地址见第 7 节。")
    w.sub("属性名称、分析类型与业务含义")
    dictionary = [
        ("InvoiceNo", "标识／名义", "发票号；同一发票可有多行，C 开头为取消单。"),
        ("StockCode", "标识／名义", "商品或收费编码；按字符串识别，保留字母。"),
        ("Description", "文本／名义", "商品名称，用于展示和解释商品搭配。"),
        ("Quantity", "整数／计数", "本行数量，负值可出现在退订或调整记录。"),
        ("InvoiceDate", "日期时间", "交易开票时间，划分历史期与观察期。"),
        ("UnitPrice", "连续数值", "英镑单价，乘数量得到本行金额。"),
        ("CustomerID", "标识／名义", "将可识别客户的多张发票归到同一人。"),
        ("Country", "类别／名义", "客户所在国家。"),
    ]
    counts = {r["field"]: r for r in _rows(w.results, "field_quality.csv")}
    w.table(["字段", "分析类型", "业务含义", "缺失行／占比"], [
        [key, kind, meaning, f"{_n(counts[key]['missing'])} / {_pct(counts[key]['missing_rate'])}"]
        for key, kind, meaning in dictionary], [22,18,40,20])
    w.sub("同一张发票的两行原始数据")
    sample = _rows(w.results, "raw_sample.csv")[:2]
    first = sample[0]
    w.body(f"下面两行均来自发票 {first['InvoiceNo']}，开票时间 {first['InvoiceDate']}，客户 {first['CustomerID']}，国家 {first['Country']}。它们在购物篮分析中属于同一篮，在客户购买次数中计作一单。")
    w.table(["商品编码", "商品名称", "数量", "单价（£）"],
            [[r["StockCode"],r["Description"],r["Quantity"],r["UnitPrice"]] for r in sample], [17,55,12,16])
    numeric = {r["field"]:r for r in _rows(w.results,"raw_numeric_distribution.csv")}
    qty,price = numeric["Quantity"],numeric["UnitPrice"]
    w.body(f"全表 Quantity 的中位数为 {_n(qty['50%'])}，第 99 百分位为 {_n(qty['99%'])}，范围为 {_n(qty['min'])} 至 {_n(qty['max'])}。UnitPrice 中位数 £{float(price['50%']):.2f}，第 99 百分位 £{float(price['99%']):.2f}，最低值 £{float(price['min']):,.2f}。原始金额与数量含有退订或账项记录，进入商品建模前需查明其业务含义。")


def _design(w, q, a, c):
    w.title("2　分析目标")
    w.body("商品运营需要决定顾客选定一件商品时，哪些商品适合在详情页或购物车同时展示。以单张发票为观察对象，比较同篮商品的共同出现率、方向和覆盖量，并检验这些搭配在随后一个月能否重现。")
    w.body("客户运营需要决定谁适合试验新品推荐、谁适合低成本唤回。以客户为观察对象，用历史交易的最近购买间隔、频次与金额刻画客户，并用随后 30 天的实际购买行为评价分群的业务意义。")
    w.title("3　分析流（Python 程序）设计", new_page=False)
    w.figure("pipeline.png", "图 1　从发票商品明细分别构建购物篮与客户表")
    w.table(["程序", "输入与处理", "主要输出"], [
        ["quality.py", "原始 Excel；检查字段、无效行、收费项与重复记录", "商品明细及质量审计表"],
        ["basket.py", "按发票去重商品；生成频繁二项集及双向规则", "全期规则与时间留出结果"],
        ["cluster.py", "按客户计算 RFM；缩放、比较簇数并验证复购", "客户画像、归属与复购率"],
        ["figures.py／report.py", "读取统计表和摘要，绘图并写入课程模板", "图表、可编辑 Word 报告"],
    ], [25,46,29])
    w.body(f"run.py 串联各步骤。全期商品分析有 {_n(a['baskets'])} 张发票。历史分群只使用截至 {c['history_end']} 的 {_n(c['n_customers'])} 名客户，验证期交易单独用于观察结果。两个模型各自使用与问题匹配的分母。")


def _quality(w, q):
    w.title("4　分析流（Python 程序）实现")
    w.sub("4.1　从原始交易到可建模样本")
    w.body("read_source 以 pandas.read_excel 读取原始工作表，对标识字段指定 string。audit 通过 isna、duplicated、布尔筛选与逐步计数检验数据。图 2 以原始行数为分母；同一行可能触发多个质量标记。")
    w.figure("quality.png", "图 2　原始明细中各类质量标记所占比例")
    steps = _rows(w.results, "quality_steps.csv")
    w.table(["筛选阶段","明细行","发票数","已知客户数"],
            [[r["step"],_n(r["rows"]),_n(r["invoices"]),_n(r["customers"])] for r in steps], [40,21,19,20])
    w.body(f"保留标识齐全、非取消、数量和单价均为正的销售。再剔除运费、礼券、手续费等 {_n(q['admin_rows_removed'])} 行，最后对全部原始字段相同的商品行保留第一条，剔除 {_n(q['duplicate_rows_removed'])} 行。计入模型的商品金额由 £{q['gross_before_dedup_gbp']:,.2f} 降为 £{q['gross_amount_gbp']:,.2f}；完全相同的两行也可能确属重复购买，这是去重带来的不确定性。")
    ex = _rows(w.results, "extreme_sales.csv")[:2]
    w.body("最大两笔正向商品数量分别为 " + " 和 ".join(_n(r["quantity"]) for r in ex) + "，各自可找到同客户、同商品、同价、相反数量的后续冲销。保留原销售与对应核查记录，M 解释为正向商品购买额。计算净收入还需对退货与原销售逐笔核销。")
    w.body(f"客户编号缺失的 {_n(q['missing_customer'])} 行仍可凭发票归篮。已知客户对应 {_n(q['known_rows'])} 行、{_n(q['known_invoices'])} 张商品发票；客户聚类只覆盖能持续识别的顾客。")
    coverage = {v["customer_id_status"]:v for v in _rows(w.results,"customer_id_coverage.csv")}
    anon,known = coverage["匿名"],coverage["具名"]
    w.body(f"匿名发票共 {_n(anon['invoices'])} 张，每单商品种数中位数为 {_n(anon['median_distinct_products'])}，订单金额中位数为 £{float(anon['median_order_gbp']):,.2f}。具名发票这两项分别为 {_n(known['median_distinct_products'])} 种和 £{float(known['median_order_gbp']):,.2f}。两类订单构成有差别，不宜将具名客户的画像外推到匿名买家。")


def _association(w, a):
    w.title("4.2　Apriori 商品搭配规则", level=2)
    w.body(f"全期共有 {_n(a['baskets'])} 个购物篮，其中 {_n(a['multi_item_baskets'])} 个至少含两种商品。analyze_baskets 以同一发票内的不同 StockCode 组成集合，单品发票保留在分母。_apriori_pairs 先保留达到最低支持度的单品，再求其发票集合的交集，计数后生成双向的“一个商品 → 另一个商品”规则。")
    w.figure("rules.png", "图 3　阈值对规则数的影响与玫瑰款茶杯碟的出现率")
    w.sub("提高置信度会失去多少有覆盖面的组合")
    settings = _rows(w.results, "association_sensitivity.csv")
    joint = {}
    for row in settings:
        support = float(row["min_support"])
        joint.setdefault(support, {})[float(row["min_confidence"])] = row
    w.table(["最低共同支持度","最少同篮发票","置信度 ≥ 60%","置信度 ≥ 90%"], [
        [f"{s:.0%}",_n(by[.6]["min_joint_count"]),_n(by[.6]["rules_after_lift_gt_1"]),
         _n(by[.9]["rules_after_lift_gt_1"])] for s,by in joint.items()], [26,24,25,25])
    w.body("表中规则均要求提升度大于 1。高支持度优先保留大范围搭配，但商品种类分散，20% 的门槛会筛空候选。取 1% 和 60% 作为发现阈值，再依据覆盖发票数、商品含义和跨期表现筛选测试方案。")
    t = a["tea_example"]
    w.sub("复算一条规则　绿色 Regency 茶杯碟 → 玫瑰款")
    w.body(f"含绿色款 {t['antecedent']} 的发票 {_n(t['antecedent_count'])} 张，含玫瑰款 {t['consequent']} 的 {_n(t['consequent_count'])} 张，两者同篮 {_n(t['joint_count'])} 张。前项覆盖率为 {_pct(t['antecedent_support'])}，共同支持度为 {_n(t['joint_count'])} / {_n(a['baskets'])} = {_pct(t['support'])}，置信度为 {_n(t['joint_count'])} / {_n(t['antecedent_count'])} = {_pct(t['confidence'])}。相对于玫瑰款的基准出现率 {_pct(t['consequent_support'])}，提升度为 {t['lift']:.2f}。")


def _rule_validation(w, a, x):
    w.title("4.3　搭配规则的跨期检验", level=2)
    w.body(f"时间切分模拟规则上线后的场景。先用 {_n(a['train_baskets'])} 张历史发票独立发现 {_n(a['train_rules'])} 条规则并固定方向，再用 {a['holdout_start']} 至 {a['holdout_end']} 的 {_n(a['holdout_baskets'])} 张发票重新计数。留出期有 {_n(a['holdout_rules_with_antecedent'])} 条规则的前项出现，{_n(a['holdout_rules_passing'])} 条仍同时通过共同支持度、置信度、提升度三项门槛。")
    held = _rows(w.results, "association_holdout.csv")
    tea = next(r for r in held if r["antecedent"]=="22697" and r["consequent"]=="22699")
    marker = next(r for r in held if r["antecedent"]=="22916" and r["consequent"]=="22917")
    w.table(["组合及时间窗","同现／前项","共同支持度","置信度","提升度"], [
        [f"{name} · {time}",f"{r[p+'_joint_count']} / {r[p+'_antecedent_count']}",
         _pct(r[p+'_support']),_pct(r[p+'_confidence']),f"{float(r[p+'_lift']):.2f}"]
        for name,r in [("绿色杯碟 → 玫瑰款",tea),("百里香插牌 → 迷迭香插牌",marker)]
        for time,p in [("历史","train"),("后续","holdout")]], [34,19,18,16,13])
    w.body(f"两组搭配都能在商品外观或用途上得到解释。香草插牌在后续时期有 {marker['holdout_antecedent_count']} 张发票买入百里香款，全部包含迷迭香款，但它们仅覆盖所有发票的 {_pct(marker['holdout_support'])}。这个组合适合小范围陈列，采购数量仍要结合客流与库存。")
    w.sub("商品推荐发生在什么时候")
    w.body(f"同篮规则描述正在结账的订单。若改做跨订单营销，目标人群和分母都会改变。以验证期开始前买过绿色款、从未买过玫瑰款的具名客户为候选，共 {_n(x['eligible'])} 人，随后 30 天内自然买入玫瑰款的有 {_n(x['buyers_next30d'])} 人。历史期和留出期的同篮置信度分别为 {_pct(x['training_confidence'])} 与 {_pct(x['holdout_confidence'])}，均不能直接代入邮件营销转化预测。")
    w.body("商品运营可在绿色款详情页或加购后展示玫瑰款，对符合展示条件的顾客随机分组。记录两组可展示订单数、实际加购率、成交毛利及退货率，以增量效果决定是否扩大推荐。")


def _rfm_results(w, c):
    w.title("4.4　RFM 客户特征与 K-Means 聚类", level=2)
    w.body(f"训练样本仅含 {c['history_end']} 及以前发生购买的 {_n(c['n_customers'])} 名具名客户。以 {c['recency_reference']} 为参考日，R 为距上次购买的天数，F 为不同发票号数量，M 为正向商品购买额。CustomerID 用于汇总，每名客户只进入模型一次。")
    e = c["manual_check"]
    w.body(f"例如客户 {e['CustomerID']} 的两笔发票金额分别为" + "、".join(f"£{v['gbp']:,.2f}" for v in e["invoices"]) + f"，最近购买日期为 {max(v['date'] for v in e['invoices'])}。由此可复算 R={e['recency_days']} 天，F={e['frequency']} 单，M=£{e['monetary_gbp']:,.2f}。")
    w.body("对 R、F、M 分别作 numpy.log1p，再用 StandardScaler 平衡三项特征的尺度。KMeans 使用 k-means++ 初始化、20 个初始解、最多 300 次迭代、容差 0.0001 和随机种子 42；对 K=2 至 6 的候选解计算训练客户的全样本轮廓系数，选择得分最高的解。")
    w.figure("clusters.png","图 4　候选簇数的轮廓系数与选定分群的人数")
    w.table(["簇数 K","轮廓系数","簇内平方和","最小簇人数"],[[v["k"],f"{v['silhouette']:.4f}",f"{v['inertia']:,.1f}",_n(v["smallest_cluster_n"])] for v in c["k_candidates"]],[22,26,27,25])
    w.body(f"K={c['selected_k']} 的轮廓系数为 {c['silhouette']:.4f}。再把三项训练特征分别限制在各自第 99 百分位，按同一 K 重训，两套归属的调整兰德指数为 {c['winsorized_99_ari']:.4f}（1 表示完全一致）。")


def _profiles(w, c):
    w.title("4.5　从簇中心到客户画像",level=2)
    w.body("簇号按模型中心的购买额从低至高排列。中心由标准化空间逆变换至天、单、英镑。由于训练前使用了对数变换，还原的中心与原始数据的算术均值不同。中心反映典型位置，运营预算仍应结合群内实际金额分布。")
    w.table(["客群","人数（占比）","R 中心／天","F 中心／单","M 中心／英镑","M 均值／英镑"],
            [[v["cluster"],f"{v['customers']:,}（{v['share']:.1%}）",f"{v['recency_days_center']:.1f}",f"{v['frequency_center']:.2f}",f"{v['monetary_gbp_center']:,.2f}",f"{v['monetary_gbp_mean']:,.2f}"] for v in c["profiles"]],[10,23,15,15,18,19])
    w.figure("profile.png","图 5　训练客户的中位数与中间 50% 范围")
    low,high=c["profiles"]
    w.body(f"群 1 的购买频次中位数为 {low['frequency_median']:.0f} 单，距上次购买的中位数为 {low['recency_days_median']:.0f} 天。将这批客户描述为低频低额群；其中既有近期首次购买者，也有较久没有回访的客户，唤回活动应再看 R 的具体取值。")
    w.body(f"群 2 的购买频次中位数为 {high['frequency_median']:.0f} 单，购买额中位数为 £{high['monetary_gbp_median']:,.2f}，距上次购买的中位数为 {high['recency_days_median']:.0f} 天。对近期高频客户可先测试补货提醒或新品预览，比较新增毛利与触达成本。")


def _external(w,c):
    w.title("4.6　后续复购与分群有效性",level=2)
    w.body(f"冻结训练期客户归属后，在 {c['holdout_start']} 至 {c['holdout_end']} 的可观测记录中，统计每名训练客户是否再次购买。分母包括所有训练客户，共 {_n(c['n_customers'])} 人；分子为 {_n(c['n_repurchasers'])} 人。最后一条交易时间为 12 月 9 日 12:50，观察只覆盖数据可见的时段。")
    w.figure("holdout.png","图 6　两个客户群的 30 天复购率与 Wilson 95% 区间")
    w.table(["群","复购／训练客户","30 天复购率","95% 区间"],[[r["cluster"],f"{r['repurchasers']:,} / {r['customers']:,}",_pct(r["repurchase_rate"]),f"{_pct(r['ci_low'])} 至 {_pct(r['ci_high'])}"] for r in c["validation"]],[11,31,25,33])
    chi=c["chi_square"]
    diff=c["validation"][1]["repurchase_rate"]-c["validation"][0]["repurchase_rate"]
    w.body(f"后续复购率相差 {diff*100:.2f} 个百分点。按群别和是否复购构成 2×2 列联表，Pearson χ²({chi['df']})={chi['statistic']:.2f}，p={chi['p_value']:.2e}，最小期望频数 {chi['min_expected']:.2f}。Cramér’s V={chi['cramers_v']:.3f}，说明分群与后续购买有关联。单个节日窗口内的观察不能估计营销干预的因果效果。")
    w.body(f"在 {c['current_reference']} 用相同缩放器和已训练模型对全期客户打分，覆盖 {_n(c['current_customers'])} 人，其中 {c['current_new_customers']} 人在留出期首次出现。运营可使用这份期末名单；这些新客户未计入上表的验证分母。")


def _finish(w,s):
    w.title("5　数据分析总结")
    b=s["baskets"]
    w.body(f"在 {_n(b['baskets'])} 张商品发票中得到 {b['rules']} 条全期搭配规则。只从历史期发现的 {b['train_rules']} 条规则中，随后仍达标的有 {b['holdout_rules_passing']} 条。商品运营应以覆盖量、季节与库存变化为依据更新推荐清单。客户运营则可依照已验证的两群差异安排分组试验。")
    w.body("本次实验中最影响解释的是观察单位。缺客户号的订单仍然提供商品搭配信息，但无法构成可追踪的客户历史。商品页面的搭配推荐可以从同单规律出发，跨期触达和客户维护则需要单独观察之后的行为。")
    w.figure("run_evidence.png","图 7　CPython 查询本次 summary.json 的交互回显（s 为运行摘要）")
    w.sub("业务边界与后续检验")
    w.body("对于商品推荐，先跟踪展示量、搭配点击率、成单及退货，设置随机对照并比较每次展示的增量毛利。对于客户维护，先区分近期首次购买与长期低活跃客户，再测试两类不同的信息。原始表缺少活动曝光与成本，当前结果支持选定测试对象。")
    w.body("该数据来自单一商家的历史记录，包含批发购买。匿名发票与具名发票的规模有差别，客户画像只覆盖可识别群体。验证时间跨越节日购物期，建议在其他季节独立复核规则覆盖率与分群复购差异，再决定推广范围。")
    w.body("复现时执行 run.py 生成全部图表和统计表，再执行 verify_results.py。后者用稀疏矩阵独立重算同购次数，按发票重新汇总各客户的 R、F、M，并核对留出期指标。两种计算路径可定位清洗、分母或时间窗选择造成的差异。")
    w.title("6　分工说明")
    w.table(["成员","拟分工（提交前按实际工作确认）","贡献比例"],[
        ["组员A {学号}","数据收集与质量审计、购物篮构建、Apriori 规则分析与解释","50%"],
        ["组员B {学号}","RFM 分群、时间留出验证、图表与报告整合","50%"]],[23,59,18])
    w.title("7　参考文献",new_page=False)
    for item in [
        "Chen D. Online Retail [Data set]. UCI Machine Learning Repository, 2015. DOI 10.24432/C5BW33. 数据许可 CC BY 4.0。",
        "数据页　https://archive.ics.uci.edu/dataset/352/online+retail",
        "原始下载　https://archive.ics.uci.edu/static/public/352/online+retail.zip",
        "Chen D., Sain S. L., Guo K. Data mining for the online retail industry: A case study of RFM model-based customer segmentation using data mining. Journal of Database Marketing & Customer Strategy Management, 2012, 19. DOI 10.1057/dbm.2012.17.",
        "Agrawal R., Srikant R. Fast Algorithms for Mining Association Rules. Proceedings of VLDB, 1994.",
        "Rousseeuw P. J. Silhouettes: A graphical aid to the interpretation and validation of cluster analysis. Journal of Computational and Applied Mathematics, 1987, 20, 53–65.",
        "于艳华.《关联规则挖掘实践：基于 SPSS Modeler 及 Python》. 数据仓库与数据挖掘课程讲义，第 5、13、15、20–21 页，课件未注明出版年份。",
        "于艳华.《实践3：聚类挖掘》. 数据仓库与数据挖掘课程讲义，第 11–13、18 页，课件未注明出版年份。"]:
        w.body(item)


def build_report(template: Path, results: Path, filename: Path):
    s=json.loads((results/"summary.json").read_text(encoding="utf-8"))
    w=_Writer(template,results)
    w.cover()
    _source(w,s["quality"])
    _design(w,s["quality"],s["baskets"],s["clusters"])
    _quality(w,s["quality"])
    _association(w,s["baskets"])
    _rule_validation(w,s["baskets"],s["cross_sell"])
    _rfm_results(w,s["clusters"])
    _profiles(w,s["clusters"])
    _external(w,s["clusters"])
    _finish(w,s)
    w.doc.save(filename)
