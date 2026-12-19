"""通过 HTTP 对照资料检索与智能问答（`qa`）。输出逐题记录供人工复核。"""
import argparse
import json

import httpx

import config
from eval.run_comparison import request


def cases() -> list[dict]:
    samples = []
    groups = {
        "事实": ["免修申请日期", "雅园餐厅开放时间", "门禁时间", "校园热水供应时间", "智慧校园账号激活步骤"],
        "口语": ["我想申请英语免修", "我想吃夜宵", "宿舍几点锁门", "怎么连上智慧校园", "怎么申请缓考"],
        "改写": ["考研外语免上学位英语", "餐厅供应时段", "食堂营业时间", "门禁几点解除", "选课免上英语"],
        "清单": ["学校有哪些食堂以及开放时间", "列全餐厅名称", "免修证明材料有哪些", "所有免修考试类别", "各餐厅晚餐时间"],
        "综合": ["对比六级和考研免修条件", "免修条件和流程", "餐饮和门禁时间", "早餐和晚餐供应时间", "六级报名与英语免修的区别"],
        "时效": ["今年免修还来得及吗", "错过免修能补办吗", "免修成绩几年有效", "申请截止时间", "今年六级什么时候报名"],
        "缺证": ["明年的食堂价格", "全校免费机票怎么领取", "未发布的免修政策", "下学期宿舍抽签结果", "托福75分一定能免修吗"],
        "追问": ["那材料呢", "75分", "改成73分呢", "怎么提交", "截止了吗"],
    }
    for group, questions in groups.items():
        for question in questions:
            for prefix in ("", "方便告诉我吗，", "请问") if group == "口语" else ("", "请问"):
                case = {"category": group, "question": prefix + question}
                if group == "追问":
                    case["context"] = "考研英语成绩申请研究生英语免修"
                samples.append(case)
    for exam in ("考研英语", "六级", "托福"):
        for score in {"考研英语": [69, 70, 73, 75, 76], "六级": [424, 425, 479, 480, 481],
                      "托福": [75, 79, 80, 84, 85]}[exam]:
            samples.append({"category": "资格", "question": f"我{exam}考了{score}分，可以申请英语免修吗"})
    return [dict(row, id=f"R{i:03}") for i, row in enumerate(samples, 1)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=0, help="默认只列题，指定正数才请求后端")
    args = parser.parse_args()
    with httpx.Client(base_url=config.api_base_url(), timeout=100) as client:
        for case in cases()[:args.limit or None]:
            record = dict(case)
            if args.limit > 0:
                for mode in ("search", "qa"):
                    record[mode] = request(client, case, mode)
            print(json.dumps(record, ensure_ascii=False), flush=True)
