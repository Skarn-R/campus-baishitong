# -*- coding: utf-8 -*-
"""前端演示数据。

仅在「演示模式」开启时使用，不代表真实后端数据；默认关闭。
"""
from __future__ import annotations

from typing import Any

DEMO_DOCS: list[dict[str, Any]] = [
    {"文档": "研究生手册（2026）", "部门": "研究生院", "页数": 86, "切块": 312, "生效": "2026-09-01", "状态": "有效"},
    {"文档": "差旅费报销管理办法（2025 修订）", "部门": "财务处", "页数": 14, "切块": 58, "生效": "2025-09-01", "状态": "有效"},
    {"文档": "财务报销指南", "部门": "财务处", "页数": 9, "切块": 41, "生效": "2025-03-01", "状态": "有效"},
    {"文档": "校园卡管理办法", "部门": "后勤处", "页数": 6, "切块": 22, "生效": "2024-11-01", "状态": "已被替代"},
    {"文档": "学生住宿管理规定", "部门": "宿管中心", "页数": 11, "切块": 47, "生效": "2026-09-01", "状态": "有效"},
]

DEMO_NOTICES: list[dict[str, str]] = [
    {"title": "关于 2026 年寒假放假安排的通知", "date": "12-04", "dept": "研究生院"},
    {"title": "研究生国家奖学金评审工作通知", "date": "12-02", "dept": "研究生院"},
    {"title": "校园卡系统升级维护通知", "date": "11-30", "dept": "后勤处"},
]

DEMO_MATTERS: list[dict[str, Any]] = [
    {
        "id": "reimbursement",
        "name": "差旅费报销",
        "steps": [
            "出差前在 OA 提交出差申请，导师审批",
            "出差期间保留行程单、住宿发票、登机牌",
            "回校后 30 日内到财务处窗口交单",
        ],
        "materials": [
            {"item": "出差审批单", "where": "OA 系统提交，导师审批后导出 PDF"},
            {"item": "机票 / 火车票行程单", "where": "购票平台“开具行程单”，1 份"},
            {"item": "住宿费发票", "where": "酒店前台开具，抬头写学校全称"},
            {"item": "登机牌", "where": "值机时打印，或航司 App 下载"},
        ],
        "progress": [
            {"label": "身份", "value": "研究生", "state": "done"},
            {"label": "出差时间", "value": "12/08 — 12/10", "state": "done"},
            {"label": "票据", "value": "电子发票", "state": "done"},
            {"label": "交材料", "value": "未完成", "state": "now"},
        ],
        "timeline": [
            {"date": "12/10", "label": "出差结束", "state": "on"},
            {"date": "12/11", "label": "整理票据", "state": "on"},
            {"date": "01/09", "label": "交单截止", "state": ""},
            {"date": "01/20", "label": "预计到账", "state": ""},
        ],
        "deadline": "出差结束后 30 日内提交",
        "office": "行政楼 201 财务处报销窗口",
        "phone": "0771-XXXXXXX（示例）",
    },
    {
        "id": "card",
        "name": "校园卡补办",
        "steps": [
            "先在“校园卡”小程序挂失，冻结余额",
            "带身份证到卡务中心拍照、填表",
            "现场制卡，约 10 分钟取卡",
        ],
        "materials": [
            {"item": "本人身份证", "where": "原件，需现场核验"},
            {"item": "补卡工本费", "where": "现场扫码支付（金额以现场为准）"},
        ],
        "progress": [
            {"label": "挂失", "value": "已挂失", "state": "done"},
            {"label": "带证件", "value": "身份证", "state": "done"},
            {"label": "现场制卡", "value": "约 10 分钟", "state": "now"},
            {"label": "领卡", "value": "待领取", "state": ""},
        ],
        "timeline": [
            {"date": "当天", "label": "挂失", "state": "on"},
            {"date": "当天", "label": "带证件", "state": "on"},
            {"date": "10 分钟", "label": "制卡", "state": ""},
            {"date": "当天", "label": "领卡", "state": ""},
        ],
        "deadline": "挂失后随时可办，建议当天办",
        "office": "卡务中心（学生服务大厅 1 号窗口）",
        "phone": "0771-XXXXXXX（示例）",
    },
    {
        "id": "exam-delay",
        "name": "缓考申请",
        "steps": [
            "考试前向学院提交书面申请并附证明材料",
            "学院审核后报研究生院备案",
            "按通知参加缓考",
        ],
        "materials": [
            {"item": "缓考申请表", "where": "研究生院网站下载，一式两份"},
            {"item": "证明材料", "where": "医院诊断书等，需盖章"},
        ],
        "progress": [
            {"label": "填表", "value": "缓考申请表", "state": "done"},
            {"label": "附材料", "value": "诊断书", "state": "done"},
            {"label": "学院审核", "value": "待审核", "state": "now"},
            {"label": "参加缓考", "value": "按通知", "state": ""},
        ],
        "timeline": [
            {"date": "考试前", "label": "提交申请", "state": "on"},
            {"date": "3 日内", "label": "补交材料", "state": ""},
            {"date": "待通知", "label": "学院审核", "state": ""},
            {"date": "按通知", "label": "参加缓考", "state": ""},
        ],
        "deadline": "原则上考试前提交，突发情况 3 日内补交",
        "office": "学院研究生教学办公室",
        "phone": "0771-XXXXXXX（示例）",
    },
]

DEMO_TASKS: list[dict[str, Any]] = [
    {"文件": "学生手册2026.pdf", "解析": "86 页", "切块": "312 块", "状态": "已完成"},
    {"文件": "后勤服务指南.docx", "解析": "23 页", "切块": "74 块", "状态": "解析中 62%"},
    {"文件": "校历2026.pdf", "解析": "2 页", "切块": "3 块", "状态": "已完成"},
]

DEMO_KPIS: list[dict[str, str]] = [
    {"label": "召回命中率 Top-5", "value": "0.93", "delta": "↑ 0.12（对比纯向量）"},
    {"label": "引用准确率", "value": "0.96", "delta": "↑ 0.24（加校验）"},
    {"label": "正确拒答率", "value": "0.88", "delta": "↑ 0.33（加拒答规则）"},
    {"label": "首字延迟", "value": "1.8 s", "delta": "150 题平均"},
]

DEMO_EVAL: list[dict[str, Any]] = [
    {"方案": "A 纯大模型", "召回命中率": "—", "引用准确率": "—", "答案正确率": "0.48", "正确拒答率": "0.20"},
    {"方案": "B 朴素 RAG", "召回命中率": "0.80", "引用准确率": "0.70", "答案正确率": "0.70", "正确拒答率": "0.55"},
    {"方案": "C 完整方案", "召回命中率": "0.93", "引用准确率": "0.96", "答案正确率": "0.86", "正确拒答率": "0.88"},
]

DEMO_ABLATION: list[dict[str, Any]] = [
    {"方案组合": "完整方案", "召回命中率": "0.93", "引用准确率": "0.96", "结论": "基线"},
    {"方案组合": "去掉重排", "召回命中率": "0.81", "引用准确率": "0.79", "结论": "重排贡献 +0.12"},
    {"方案组合": "去掉 BM25", "召回命中率": "0.84", "引用准确率": "0.81", "结论": "编号类问题明显变差"},
    {"方案组合": "去掉引用校验", "召回命中率": "0.93", "引用准确率": "0.71", "结论": "校验贡献 +0.25"},
]

SUGGESTIONS: list[tuple[str, str, str]] = [
    ("我要报销", "差旅、材料、流程", "我是研一，下周去南宁出差三天，回来怎么报销？"),
    ("校园卡丢了", "补办流程与地点", "校园卡丢了去哪补？"),
    ("缓考怎么申请", "条件、材料、截止时间", "缓考怎么申请？"),
    ("游泳馆几点开", "测试拒答边界", "学校游泳馆几点开门？"),
    ("出差回来报销", "多轮追问与清单", "出差回来怎么报销？"),
    ("住宿费能报多少", "标准与常见驳回", "住宿费能报多少？"),
]


def demo_stats() -> dict[str, Any]:
    """返回演示模式的运行状态。"""
    return {
        "docs": len(DEMO_DOCS),
        "chunks": sum(int(doc["切块"]) for doc in DEMO_DOCS),
        "avg_latency_ms": 1800,
        "llm": True,
        "model": "deepseek-chat",
        "built_at": "演示数据",
    }


def _reimbursement_answer() -> dict[str, Any]:
    return {
        "route": "procedure",
        "matter": {"name": "差旅费报销"},
        "confidence": {"level": "high", "reason": "3 条材料直接支撑"},
        "answer": "研究生出差回来报销，走的是差旅费流程：先审批、再出差、回来 30 天内交单。",
        "steps": [
            "出差前在 OA 提交出差申请，导师审批",
            "保留机票或火车票行程单、住宿发票、登机牌",
            "回校后 30 日内到行政楼 201 报销窗口交单",
        ],
        "checklist": [
            {"item": "出差审批单", "where": "OA 系统提交，导师审批后导出 PDF"},
            {"item": "机票 / 火车票行程单", "where": "购票平台“开具行程单”，1 份"},
            {"item": "住宿费发票", "where": "抬头写学校全称"},
            {"item": "登机牌", "where": "值机时打印，或航司 App 下载"},
        ],
        "citations": [
            {
                "idx": 1,
                "doc_title": "差旅费报销管理办法（2025 修订）",
                "section": "第三章 第二节",
                "page": 12,
                "snippet": "出差人员乘坐飞机应当选择经济舱，凭行程单和登机牌报销；未附登机牌的，按票面金额的 80% 报销。",
                "source": "data/raw/财务处-差旅费报销办法-2025.pdf",
            },
            {
                "idx": 2,
                "doc_title": "财务报销指南",
                "section": "一、报销时限",
                "page": 3,
                "snippet": "出差结束后 30 日内提交报销申请；逾期需附情况说明，经所在单位负责人签字后方可受理。",
                "source": "data/raw/财务处-报销指南-2025.pdf",
            },
        ],
        "followups": ["住宿费能报多少？", "需要提前几天审批？", "生成可勾选的清单"],
        "problems": [],
        "latency_ms": 1800,
    }


def _card_answer() -> dict[str, Any]:
    return {
        "route": "procedure",
        "matter": {"name": "校园卡补办"},
        "confidence": {"level": "high", "reason": "2 条材料直接支撑"},
        "answer": "校园卡丢了先挂失冻结余额，再带身份证去卡务中心补办，现场制卡约 10 分钟。",
        "steps": [
            "在“校园卡”小程序挂失，冻结余额",
            "带身份证到卡务中心拍照、填表",
            "现场制卡并领取",
        ],
        "checklist": [
            {"item": "本人身份证", "where": "原件，需现场核验"},
            {"item": "补卡工本费", "where": "现场扫码支付（金额以现场为准）"},
        ],
        "citations": [
            {
                "idx": 1,
                "doc_title": "校园卡管理办法",
                "section": "第四章 挂失与补办",
                "page": 6,
                "snippet": "校园卡遗失后应当立即挂失；补办需本人携带有效身份证件到卡务中心办理。",
                "source": "data/raw/后勤处-校园卡管理办法-2024.pdf",
            }
        ],
        "followups": ["补办要多少钱？", "临时卡怎么用？", "卡务中心在哪？"],
        "problems": [],
        "latency_ms": 1200,
    }


def _exam_answer() -> dict[str, Any]:
    return {
        "route": "procedure",
        "matter": {"name": "缓考申请"},
        "confidence": {"level": "medium", "reason": "材料部分支撑，需按学院要求确认"},
        "answer": "缓考原则上要在考试前向学院提交书面申请，并附医院诊断书等证明材料；突发情况 3 日内补交。",
        "steps": [
            "填写缓考申请表，一式两份",
            "附证明材料，交学院研究生教学办公室",
            "学院审核后报研究生院备案，按通知参加缓考",
        ],
        "checklist": [
            {"item": "缓考申请表", "where": "研究生院网站下载，一式两份"},
            {"item": "证明材料", "where": "医院诊断书等，需盖章"},
        ],
        "citations": [
            {
                "idx": 1,
                "doc_title": "研究生手册（2026）",
                "section": "第六章 考试与缓考",
                "page": 41,
                "snippet": "学生因病因事不能按时参加考试的，应当在考试前提出缓考申请，并附相关证明材料。",
                "source": "data/raw/研究生院-研究生手册-2026.pdf",
            }
        ],
        "followups": ["突发情况来不及申请怎么办？", "缓考成绩怎么算？", "找谁签字？"],
        "problems": [],
        "latency_ms": 1600,
    }


def _refusal_answer() -> dict[str, Any]:
    return {
        "route": "qa",
        "matter": None,
        "confidence": {"level": "low", "reason": "知识库中没有相关内容"},
        "answer": "这个我暂时没查到相关规定。建议直接咨询后勤处，或换一个说法再问一次。",
        "steps": [],
        "checklist": [],
        "citations": [],
        "followups": ["学校有哪些体育场馆？", "怎么联系后勤处？"],
        "problems": [],
        "latency_ms": 900,
    }


def demo_answer(query: str) -> dict[str, Any]:
    """按问题返回一条演示回答。"""
    if "游泳馆" in query:
        return _refusal_answer()
    if "校园卡" in query or "卡丢" in query:
        return _card_answer()
    if "缓考" in query or "请假" in query:
        return _exam_answer()
    return _reimbursement_answer()
