# -*- coding: utf-8 -*-
"""Generate all flowchart figures used by the two documents."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from figlib import *  # noqa

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "figs")


# ---------------------------------------------------------------- fig 1 时间轴
def fig_timeline():
    c = Canvas(1500, 420)
    c.text(60, 44, "官方节点（上）与我们该做的事（下）", 17, "hei", GRAY_TXT, anchor="lm")
    axis_y = 235
    c.line([(70, axis_y), (1430, axis_y)], GRAY_E, 3)

    nodes = [
        (150, "立项与分工", "12月2日", "定题、建群、建仓库、分工到人", YELLOW, YEL_E),
        (380, "报名表提交", "12月8日截止", "12月6日定稿，留两天缓冲", RED, RED_E),
        (610, "系统内测可用", "12月10日", "能完整演示一条主线", BLUE, BLUE_E),
        (840, "作品提交", "12月15日截止", "申报书＋PPT＋视频＋代码", RED, RED_E),
        (1070, "线上初审", "12月16—20日", "材料可读、链接可访问", GRAY, GRAY_E),
        (1300, "线下答辩", "12月下旬", "现场演示＋15问预案", GREEN, GREEN_E),
    ]
    for x, name, date, action, fill, edge in nodes:
        c.rr(x - 100, 92, 200, 56, fill, edge, 9, 2)
        c.wrap(x - 92, 120, 184, name, 16, "hei", INK, anchor_top=False)
        c.line([(x, axis_y - 0), (x, 148)], edge, 2, dash=6)
        c.d.ellipse([(x - 9) * S, (axis_y - 9) * S, (x + 9) * S, (axis_y + 9) * S],
                    fill=WHITE, outline=edge, width=3 * S)
        c.text(x, axis_y + 34, date, 15, "hei", RED_E if edge == RED_E else INK)
        c.wrap(x - 105, 285, 210, action, 13, "song", GRAY_TXT, anchor_top=True)
    c.text(1430, axis_y - 22, "时间", 13, "song", GRAY_TXT, anchor="rm")
    return c.save(os.path.join(OUT, "fig1_timeline.png"))


# ---------------------------------------------------------------- fig 2 架构
def fig_arch():
    c = Canvas(1500, 980)
    layers = [
        ("入\n口\n层", "微信 H5／网页端　·　文字提问　·　拍照提问　·　语音提问（选做）　·　管理后台", BLUE, BLUE_E),
        ("编\n排\n层", None, ORANGE, ORANGE_E),
        ("检\n索\n层", None, PURPLE, PURPLE_E),
        ("知\n识\n层", None, GREEN, GREEN_E),
        ("模型\n与\n工具", None, TEAL, TEAL_E),
    ]
    inner = {
        1: ["意图识别与路由", "办事向导 SOP", "追问澄清", "回答卡片组装", "拒答与转人工"],
        2: ["查询改写", "BM25 关键词召回", "向量语义召回", "RRF 融合去重", "交叉重排 Rerank", "引用校验＋置信度"],
        3: ["文档解析与 OCR", "清洗与切块", "元数据打标", "向量库", "倒排索引", "生效日期／版本"],
        4: ["大模型（生成）", "Embedding 模型", "重排模型", "天气 API", "校历／空教室", "常用电话与地点"],
    }
    y0, lh, gap = 70, 140, 18
    for i, (label, single, fill, edge) in enumerate(layers):
        y = y0 + i * (lh + gap)
        c.rr(40, y, 1420, lh, fill, edge, 12, 2)
        # label tab
        c.d.rounded_rectangle([40 * S, y * S, 132 * S, (y + lh) * S], radius=12 * S, fill=edge)
        c.d.rectangle([120 * S, y * S, 132 * S, (y + lh) * S], fill=edge)
        c.wrap(46, y + lh / 2, 78, label, 17, "hei", WHITE, anchor_top=False)
        if i == 0:
            c.wrap(160, y + lh / 2, 1260, single, 17, "hei", INK, anchor_top=False)
        else:
            xs = 160
            n = len(inner[i])
            avail = 1440 - xs - 14 * (n - 1)
            bw = avail / n
            for j, t in enumerate(inner[i]):
                bx = xs + j * (bw + 14)
                c.rr(bx, y + 26, bw, lh - 52, WHITE, edge, 9, 2)
                c.wrap(bx + 8, y + lh / 2, bw - 16, t, 14, "song", INK, anchor_top=False)

    # vertical connectors between layers
    for i in range(4):
        yb = y0 + i * (lh + gap) + lh
        c.arrow((750, yb), (750, yb + gap), GRAY_E, 3, 10)

    # bottom bar
    yb = y0 + 5 * (lh + gap) + 6
    c.rr(40, yb, 1420, 56, GRAY, GRAY_E, 10, 2)
    c.wrap(56, yb + 28, 1390,
           "贯穿全程：150 题评测集　·　指标看板（命中率／引用准确率／拒答率／延迟）　·　日志埋点　·　数据增量更新与版本管理",
           14, "song", GRAY_TXT, anchor_top=False)
    c.text(1500 - 60, 40, "评估与运维不单独一层，而是横切所有层", 13, "song", GRAY_TXT, anchor="rm")
    return c.save(os.path.join(OUT, "fig2_arch.png"))


# ---------------------------------------------------------------- fig 3 主流程
def fig_arch_flow():
    c = Canvas(1500, 910)
    mx, mw = 360, 440
    steps = [
        ("用户提问（文字／截图）", "带上学号身份、所在学院等上下文"),
        ("意图识别与路由", "分三类：知识问答／办事流程／无效问题"),
        ("查询改写", "口语“报销咋整” → 制度用语“差旅费报销流程”"),
        ("双路召回", "BM25 关键词 ＋ 向量语义，各取 Top-20"),
        ("融合去重＋交叉重排", "RRF 合并后用重排模型挑出最相关的 5 段"),
        ("生成回答", "只允许依据检索到的原文作答，并标注 [1][2]"),
        ("引用校验＋置信度分档", "逐句核对出处；无依据则降级为“不确定”"),
        ("回答卡片", "结论／步骤／材料／出处／追问建议"),
    ]
    ys = [50 + i * 106 for i in range(len(steps))]
    for i, (t, d) in enumerate(steps):
        fill, edge = (ORANGE, ORANGE_E) if i == 1 else (BLUE, BLUE_E)
        c.rr(mx, ys[i], mw, 78, fill, edge, 9, 2)
        c.wrap(mx + 12, ys[i] + 27, mw - 24, t, 16, "hei", INK, anchor_top=False)
        c.wrap(mx + 12, ys[i] + 58, mw - 24, d, 12, "song", GRAY_TXT, anchor_top=False)
        if i:
            c.arrow((mx + mw / 2, ys[i] - 26), (mx + mw / 2, ys[i] - 2), GRAY_E, 2.5, 8)

    # 办事向导 branch
    bx, bw = 860, 590
    bh = 330
    c.rr(bx, ys[1] + 4, bw, bh, ORANGE, ORANGE_E, 14, 2)
    c.wrap(bx + 18, ys[1] + 24, bw - 36, "办事向导（SOP 子 Agent）", 15, "hei", ORANGE_E)
    c.wrap(bx + 18, ys[1] + 56, bw - 36, "把“问答”升级为“陪你办完事”", 13, "song", ORANGE_E)
    sub = ["① 事项识别：报销／补卡／缓考／报修",
           "② 槽位收集：身份、时间、金额、材料",
           "③ 缺项追问：一次只问一个问题",
           "④ 生成材料清单（可勾选、可导出）",
           "⑤ 时间线、办理地点、经办电话",
           "⑥ 截止提醒与进度回访"]
    for j, s in enumerate(sub):
        c.text(bx + 26, ys[1] + 96 + j * 38, s, 13, "song", INK, anchor="lm")
    c.arrow((mx + mw, ys[1] + 39), (bx - 4, ys[1] + 39), ORANGE_E, 2.5, 9)
    c.text((mx + mw + bx) / 2, ys[1] + 22, "办事类", 12, "song", ORANGE_E)
    # branch back into answer card
    c.poly_arrow([(bx + 170, ys[1] + bh + 6), (bx + 170, ys[7] + 39), (mx + mw + 4, ys[7] + 39)],
                 ORANGE_E, 2.5, 9)
    c.text(bx + 184, 600, "清单卡", 12, "song", ORANGE_E, anchor="lm")

    # low confidence branch
    c.rr(50, ys[6] - 4, 260, 86, RED, RED_E, 10, 2)
    c.wrap(62, ys[6] + 24, 236, "置信度低：主动追问澄清", 13, "hei", RED_E, anchor_top=False)
    c.wrap(62, ys[6] + 58, 236, "仍不确定 → 给窗口电话", 11, "song", GRAY_TXT, anchor_top=False)
    c.arrow((mx, ys[6] + 39), (312, ys[6] + 39), RED_E, 2.5, 9)
    c.text(318, ys[6] + 20, "不确信", 12, "song", RED_E, anchor="lm")
    return c.save(os.path.join(OUT, "fig3_flow.png"))


# ---------------------------------------------------------------- fig 4 数据流水线
def fig_pipeline():
    c = Canvas(1500, 540)
    stages = [
        ("① 采集", "官网、学生手册、教务处通知、\n后勤制度、食堂菜单、校园地图", BLUE, BLUE_E),
        ("② 解析", "PDF／Word 文字层直接抽；\n扫描件走 OCR；保留页码", BLUE, BLUE_E),
        ("③ 清洗", "去页眉页脚水印、统一全角\n半角、去重复、改正 OCR 错字", PURPLE, PURPLE_E),
        ("④ 切块", "按章节标题切，400～600 字一块，\n重叠 80 字；表格单独成块", PURPLE, PURPLE_E),
        ("⑤ 打标", "部门、生效日期、适用人群、\n来源网址、页码、权限等级", GREEN, GREEN_E),
        ("⑥ 建索引", "向量化写入向量库，同时建\nBM25 倒排索引", GREEN, GREEN_E),
        ("⑦ 质检", "抽 50 条回查原文；问 20 个\n问题看能否检索到正确段落", ORANGE, ORANGE_E),
        ("⑧ 上线运", "增量更新、旧版本标注“已失效”、\n每周复核一次", ORANGE, ORANGE_E),
    ]
    w, h, gap = 310, 104, 46
    xs = [60, 60 + w + gap, 60 + 2 * (w + gap), 60 + 3 * (w + gap)]
    for i, (t, d, fill, edge) in enumerate(stages):
        row, col = divmod(i, 4)
        x = xs[col]
        y = 80 + row * 190
        c.rr(x, y, w, h, fill, edge, 10, 2)
        c.wrap(x + 12, y + 26, w - 24, t, 17, "hei", INK, anchor_top=False)
        c.wrap(x + 12, y + 62, w - 24, d, 12, "song", GRAY_TXT, anchor_top=False)
        if col < 3:
            c.arrow((x + w + 6, y + h / 2), (x + w + gap - 8, y + h / 2), edge, 2.5, 9)
    # serpentine connector row1 last -> row2 first
    c.poly_arrow([(xs[3] + w / 2, 80 + h + 6), (xs[3] + w / 2, 250), (60 + w / 2, 250), (60 + w / 2, 270)],
                 BLUE_E, 2.5, 9, dash=None)
    # row2 flows right-to-left
    for col in (3, 2, 1):
        c.arrow((xs[col] - 6, 270 + h / 2), (xs[col] - gap + 8, 270 + h / 2), ORANGE_E, 2.5, 9)
    c.rr(60, 430, 1420, 62, YELLOW, YEL_E, 10, 2)
    c.wrap(76, 461, 1390,
           "每一步都要留痕：原始文件、解析后的纯文本、切块后的 JSONL、入库日志——答辩时评委要能顺着一条答案回到 PDF 的某一页。",
           14, "song", INK, anchor_top=False)
    return c.save(os.path.join(OUT, "fig4_pipeline.png"))


# ---------------------------------------------------------------- fig 5 路线图
def fig_roadmap():
    c = Canvas(1500, 600)
    x0, x1 = 250, 1440
    days = 14  # 12/2 - 12/15
    dw = (x1 - x0) / days

    def dx(d):
        return x0 + (d - 2) * dw

    lanes = ["数据与知识库", "检索与评测", "Agent 与前端", "材料与演示"]
    lane_y = [96, 200, 304, 408]
    colors = [(GREEN, GREEN_E), (PURPLE, PURPLE_E), (BLUE, BLUE_E), (ORANGE, ORANGE_E)]
    bars = {
        0: [(2, 5, "采集＋解析"), (5, 8, "切块＋打标＋入库"), (9, 13, "增量与质检")],
        1: [(4, 6, "最小 RAG"), (6, 10, "双路召回＋重排"), (10, 14, "评测与调优")],
        2: [(5, 8, "路由＋SOP"), (8, 10, "工具调用"), (10, 13, "前端卡片")],
        3: [(2, 6, "报名表"), (10, 15, "申报书／PPT／视频")],
    }
    for i, name in enumerate(lanes):
        y = lane_y[i]
        c.rr(40, y - 12, 1420, 64, (250, 251, 252), (228, 231, 236), 8, 1)
        c.text(56, y + 20, name, 15, "hei", INK, anchor="lm")
        fill, edge = colors[i]
        for (a, b, label) in bars[i]:
            bx, bw = dx(a), dx(b) - dx(a) - 6
            c.rr(bx, y + 2, bw, 44, fill, edge, 8, 2)
            c.wrap(bx + 6, y + 24, bw - 12, label, 13, "hei", INK, anchor_top=False)

    # axis
    ay = 500
    c.line([(x0, ay), (x1, ay)], GRAY_E, 2)
    for d in range(2, 16):
        c.line([(dx(d), ay), (dx(d), ay + 7)], GRAY_E, 2)
        if d % 2 == 0:
            c.text(dx(d), ay + 24, f"12/{d}", 12, "song", GRAY_TXT)
    c.text(dx(15), ay + 24, "12/15", 12, "song", RED_E)

    # milestones
    ms = [(6, "报名表定稿", 0), (8, "报名截止", 1), (10, "内测可用", 0), (15, "提交截止", 1)]
    for d, label, lvl in ms:
        x = dx(d)
        c.line([(x, 70), (x, ay)], RED_E if lvl else GRAY_E, 2, dash=7)
        c.text(x, 56 - lvl * 0, label, 13, "hei", RED_E if lvl else GRAY_TXT)
    c.text(x1, ay + 52, "灰色虚线＝内部检查点　红色虚线＝官方截止日", 12, "song", GRAY_TXT, anchor="rm")
    return c.save(os.path.join(OUT, "fig5_roadmap.png"))


# ---------------------------------------------------------------- fig 6 状态机
def fig_sop():
    c = Canvas(1500, 540)
    w, h = 268, 100
    xs = [40, 40 + w + 32, 40 + 2 * (w + 32), 40 + 3 * (w + 32)]
    ys = [110, 340]
    r1 = [("用户：我要报销差旅费", "口语、信息不全"),
          ("事项识别：差旅费报销", "命中 SOP，加载该事项槽位"),
          ("槽位检查", "身份／金额／发票类型／出差时间"),
          ("缺口追问", "一次只问一个：发票是专票吗？")]
    r2 = [("材料清单（7 项）", "每项带“在哪开、找谁开”"),
          ("办理指引", "时间线、地点、电话、驳回原因"),
          ("截止提醒与回访", "在截止前 2 天推送提醒"),
          ("结束：可导出、可分享", "清单发到微信，截止日加日历")]
    for i, (t, d) in enumerate(r1):
        c.rr(xs[i], ys[0], w, h, BLUE, BLUE_E, 9, 2)
        c.wrap(xs[i] + 10, ys[0] + 30, w - 20, t, 15, "hei", INK, anchor_top=False)
        c.wrap(xs[i] + 10, ys[0] + 64, w - 20, d, 11, "song", GRAY_TXT, anchor_top=False)
        if i:
            c.arrow((xs[i] - 30, ys[0] + h / 2), (xs[i] - 4, ys[0] + h / 2), BLUE_E, 2.5, 8)
    for i, (t, d) in enumerate(r2):
        col = 3 - i
        c.rr(xs[col], ys[1], w, h, ORANGE, ORANGE_E, 9, 2)
        c.wrap(xs[col] + 10, ys[1] + 30, w - 20, t, 15, "hei", INK, anchor_top=False)
        c.wrap(xs[col] + 10, ys[1] + 64, w - 20, d, 11, "song", GRAY_TXT, anchor_top=False)
        if i:
            c.arrow((xs[col] + w + 30, ys[1] + h / 2), (xs[col] + w + 4, ys[1] + h / 2), ORANGE_E, 2.5, 8)
    # down link
    c.arrow((xs[3] + w / 2, ys[0] + h + 6), (xs[3] + w / 2, ys[1] - 6), ORANGE_E, 2.5, 9)
    c.text(xs[3] + w / 2 + 12, (ys[0] + h + ys[1]) / 2, "信息齐全", 12, "song", ORANGE_E, anchor="lm")
    # loop back
    c.poly_arrow([(xs[3] + w / 2, ys[0] - 6), (xs[3] + w / 2, 60), (xs[2] + w / 2, 60), (xs[2] + w / 2, ys[0] - 6)],
                 BLUE_E, 2.5, 9)
    c.text((xs[2] + xs[3]) / 2 + w / 2, 46, "仍缺项：继续问，最多两轮，然后给人工通道", 12, "song", BLUE_E)
    c.text(40, 470, "状态机把“一次性问答”变成“有记忆的多轮办事”。每个事项一套槽位，答案可复用、可统计、可增补。",
           13, "song", GRAY_TXT, anchor="lm")
    return c.save(os.path.join(OUT, "fig6_sop.png"))


# ---------------------------------------------------------------- fig 7 评测集构成
def fig_eval():
    c = Canvas(1500, 500)
    c.text(60, 52, "150 题评测集的构成（建议）", 18, "hei", INK, anchor="lm")
    data = [("单跳事实题\n（一问一答，答案在单页）", 60, BLUE, BLUE_E),
            ("跨文档对比题\n（“新旧两版差在哪”）", 35, PURPLE, PURPLE_E),
            ("办事流程题\n（多步、需追问）", 30, ORANGE, ORANGE_E),
            ("应当拒答题\n（校内根本没规定）", 25, RED, RED_E)]
    x0, y0, rowh = 60, 110, 76
    maxv = 70
    barw = 560
    for i, (name, v, fill, edge) in enumerate(data):
        y = y0 + i * rowh
        c.wrap(x0, y + 22, 320, name, 13, "song", INK, anchor_top=False)
        bw = barw * v / maxv
        c.rr(x0 + 330, y + 6, bw, 32, fill, edge, 6, 2)
        c.text(x0 + 330 + bw + 18, y + 22, f"{v} 题", 14, "hei", edge, anchor="lm")
    for g in range(0, maxv + 1, 10):
        x = x0 + 330 + barw * g / maxv
        c.line([(x, y0 - 8), (x, y0 + 4 * rowh - 14)], (235, 238, 242), 1)
    # right cards
    cards = [("召回命中率（Top-5）", "正确原文有没有进前 5 段"), ("引用准确率", "答案里 [n] 指向的段落对不对"),
             ("答案正确率", "人工或模型裁判打分"), ("正确拒答率", "没依据时敢不敢说“不知道”"),
             ("首字延迟", "从发问到出现第一个字"), ("人工兜底率", "需要转人工的比例")]
    cx, cy, cw, ch = 1000, 104, 470, 56
    for i, (k, v) in enumerate(cards):
        x = cx
        y = cy + i * (ch + 8)
        c.rr(x, y, cw, ch, GRAY, GRAY_E, 8, 1)
        c.text(x + 14, y + 20, k, 13, "hei", BLUE_D, anchor="lm")
        c.text(x + 14, y + 41, v, 11, "song", GRAY_TXT, anchor="lm")
    return c.save(os.path.join(OUT, "fig7_eval.png"))


# ---------------------------------------------------------------- doc2 fig1 分工
def fig_team():
    c = Canvas(1500, 760)
    # hub
    hx, hy, hw, hh = 380, 300, 740, 160
    c.rr(hx, hy, hw, hh, YELLOW, YEL_E, 14, 3)
    c.wrap(hx + 20, hy + 30, hw - 40, "共享契约层：把“各司其职”变成可对接的接口", 17, "hei", INK, anchor_top=False)
    lines = ["① 三个接口的 JSON 格式：检索 / 问答 / 工具",
             "② 知识库 JSONL 字段规范（出处、页码、生效日期）",
             "③ 评测集与指标口径（同一套题、同一个算法）",
             "④ Git 仓库 main 分支与提交规范"]
    for j, s in enumerate(lines):
        c.text(hx + 34, hy + 74 + j * 22, s, 12, "song", INK, anchor="lm")
    roles = [
        ("成员 A｜知识库与检索", "数据、切块、向量化、双路召回、\n重排、引用溯源、评测集", 40, 90, GREEN, GREEN_E),
        ("成员 B｜队长·Agent 与后端", "意图路由、SOP 状态机、工具调用、\n拒答策略、API 与部署", 820, 90, BLUE, BLUE_E),
        ("成员 C｜前端与演示", "对话界面、出处高亮、清单导出、\n指标看板、录屏与现场演示", 40, 500, ORANGE, ORANGE_E),
        ("成员 D｜文档与呈现", "申报书、PPT、视频剪辑、格式规范、\n人工评测与体验走查", 820, 500, PURPLE, PURPLE_E),
    ]
    for name, desc, x, y, fill, edge in roles:
        w, h = 400, 118
        c.rr(x, y, w, h, fill, edge, 12, 2)
        c.wrap(x + 14, y + 30, w - 28, name, 16, "hei", INK, anchor_top=False)
        c.wrap(x + 14, y + 66, w - 28, desc, 11, "song", GRAY_TXT, anchor_top=False)
    # arrows to hub
    c.arrow((400, 208), (555, 296), GREEN_E, 2, 8)
    c.arrow((860, 208), (940, 296), BLUE_E, 2, 8)
    c.arrow((400, 500), (555, 458), ORANGE_E, 2, 8)
    c.arrow((860, 500), (940, 458), PURPLE_E, 2, 8)
    # side arrows between implementers (接口调用)
    c.text(750, 40, "A → B：检索结果 JSON（含出处、页码、分值）", 12, "song", GRAY_TXT)
    c.text(750, 62, "B → C：答案 JSON（含引用、清单、置信度）", 12, "song", GRAY_TXT)
    c.text(750, 700, "C、B → D：可复现的截图、录屏、指标数据", 12, "song", GRAY_TXT)
    c.text(40, 700, "四人各管一段，靠契约对接；任何一个人请假，别人能顶上", 12, "song", GRAY_TXT, anchor="lm")
    return c.save(os.path.join(OUT, "fig8_team.png"))


# ---------------------------------------------------------------- doc2 fig2 交接
def fig_handoff():
    c = Canvas(1500, 330)
    y = 200
    c.line([(70, y), (1430, y)], GRAY_E, 3)
    nodes = [
        (170, "12/3 接口冻结", "A、B、C 三人先定 JSON 格式，\n再各自开工", BLUE, BLUE_E),
        (520, "12/6 报名表定稿", "D 收齐信息，队长签字提交", ORANGE, ORANGE_E),
        (880, "12/10 联调通过", "三人各自模块合成一条主线，\n可完整演示", PURPLE, PURPLE_E),
        (1230, "12/15 全部提交", "D 统稿、转 PDF、打包上传", GREEN, GREEN_E),
    ]
    for x, t, d, fill, edge in nodes:
        c.rr(x - 150, y - 110, 300, 66, fill, edge, 10, 2)
        c.wrap(x - 140, y - 77, 280, t, 16, "hei", INK, anchor_top=False)
        c.line([(x, y - 44), (x, y - 9)], edge, 2)
        c.d.ellipse([(x - 9) * S, (y - 9) * S, (x + 9) * S, (y + 9) * S],
                    fill=WHITE, outline=edge, width=3 * S)
        c.wrap(x - 145, y + 26, 290, d, 12, "song", GRAY_TXT, anchor_top=True)
    return c.save(os.path.join(OUT, "fig9_handoff.png"))


if __name__ == "__main__":
    for fn in [fig_timeline, fig_arch, fig_arch_flow, fig_pipeline, fig_roadmap,
               fig_sop, fig_eval, fig_team, fig_handoff]:
        print(fn())
