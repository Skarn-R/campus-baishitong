"""读取网页导出文本及 Markdown 文头的标量字段，不访问外部链接。"""
import re
import unicodedata
from dataclasses import dataclass, field
from html import unescape
from urllib.parse import urlsplit

from kb.metadata import dates
from kb.metadata.departments import department_candidate
from kb.metadata.models import Candidate

# 统一忽略字段名的大小写、空格、下划线和连字符。正文不做近似匹配。
_ALIASES = {
    "department": (
        "部门", "发布部门", "发布单位", "发布机构", "发文部门", "发文机关", "发文单位", "印发单位",
        "制发机关", "来源部门", "供稿单位", "department", "dept", "publisher", "issuingagency",
        "issuingdepartment", "issuingauthority", "publishingdepartment", "departmentname", "deptname",
        "issuingunit", "issuingoffice", "publishingunit", "发布机关", "发布者单位", "发文机构",
    ),
    "publish": (
        "发布日期", "发布日", "发布时间", "发布", "发文日期", "刊发日期", "publishdate", "publishedat",
        "发布于", "发文时间", "published", "publishat", "publishedtime", "issuedate", "issuedat",
        "publisheddate", "publicationdate", "publishtime", "publishedon", "datepublished", "pubdate",
    ),
    "effective": ("生效日期", "生效时间", "施行日期", "实施日期", "执行日期", "effectivedate",
                  "effectivefrom", "effectiveat", "validfrom", "commencementdate"),
    "expiration": ("失效日期", "失效时间", "废止日期", "expirationdate", "expirydate", "expiredate",
                   "expirytime", "expirationtime", "expiresat", "expireson"),
    "date": ("日期", "date"),
    "source": ("来源", "信息来源", "文章来源", "source"),
    "id": ("来源标识", "sourceid"),
    "url": ("链接", "原文", "原文链接", "来源链接", "url", "sourceurl", "link", "originalurl"),
    "title": ("标题", "主标题", "文章标题", "文章题目", "文件标题", "文件名称", "文档标题", "通知标题",
              "公文标题", "网页标题", "题名", "title", "headline", "articletitle", "documenttitle",
              "pagetitle", "noticetitle", "newstitle", "doctitle"),
}
_KEYS = {alias: name for name, aliases in _ALIASES.items() for alias in aliases}
# 对照同一批采集文件中明确给出的部门、来源标识与官网路径。
_SOURCE_IDS = {"guet_gra": "研究生院", "guet_jwc": "教务处", "guet_xgb": "学工部"}
_SITE_PATHS = {"gra": "研究生院", "utsc": "教务处", "xjzx": "学工部"}
_MAX_HEADER_LINES = 40
_DATE_TIME = re.compile(rf"({dates.DATE})(?:[ T]\d{{1,2}}:\d{{2}}(?::\d{{2}}(?:\.\d+)?)?(?:Z|[+-]\d\d:?\d\d)?)?")


def _site_department(value: str) -> str | None:
    try:
        url = urlsplit(value)
        if url.scheme not in {"http", "https"} or url.hostname not in {"www.guet.edu.cn", "guet.edu.cn"}:
            return None
        if url.username is not None or url.port not in {None, 80, 443}:
            return None
    except ValueError:
        return None
    return _SITE_PATHS.get(url.path.strip("/").partition("/")[0].lower())


def _key(key: str) -> str:
    return re.sub(r"[\s_-]", "", key.strip("'\"")).casefold()


def is_header_key(key: str) -> bool:
    return _key(key) in _KEYS


def _parse_field(raw: str) -> tuple[str, str] | None:
    line = unescape(raw).strip().strip("\\").strip()
    line = re.sub(r"\\([:./_-])", r"\1", line.replace("**", ""))
    # 只归一化字段名，标题里的全角标点、引号和空格属于原文。
    if line.startswith(("（", "(")) and line.endswith(("）", ")")):
        line = line[1:-1]
    parts = re.split("[:：]", line, maxsplit=1)
    if len(parts) != 2:
        return None
    key, value = parts
    name = _KEYS.get(_key(unicodedata.normalize("NFKC", key)))
    value = value.strip()
    if name == "title":
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1].strip()
    else:
        value = unicodedata.normalize("NFKC", value).strip("'\"‘’“”").strip()
    if not name or not value or value.lower() in {"null", "none", "~"}:
        return None
    return name, value


@dataclass
class Header:
    titles: list[Candidate] = field(default_factory=list)
    departments: list[Candidate] = field(default_factory=list)
    publications: list[Candidate] = field(default_factory=list)
    generic_dates: list[Candidate] = field(default_factory=list)
    effective: list[Candidate] = field(default_factory=list)
    expiration: list[Candidate] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    context_blocks: set[int] = field(default_factory=set)
    lines: int = 0

    def read(self, raw: str, index: int, page: int | None) -> bool:
        self.lines += 1
        if self.lines > _MAX_HEADER_LINES:
            return False
        pair = _parse_field(raw)
        if not pair:
            return False
        name, value = pair
        candidate = Candidate(value=None, text=raw[:500], block_index=index, page=page, confidence="high")
        if name in {"title", "source", "url", "id", "department"}:
            self.context_blocks.add(index)
        if name in {"publish", "date", "effective", "expiration"}:
            match = _DATE_TIME.fullmatch(value)
            if not match:
                # 含“自发布之日”等完整条款的行交给正文规则。
                return False
            try:
                candidate.value = dates.parse_date(match[1]).isoformat()
            except ValueError:
                if name != "date":
                    self.warnings.append("文头日期无效，请核对原文")
                return True
            target = {"publish": self.publications, "date": self.generic_dates,
                      "effective": self.effective, "expiration": self.expiration}
            target[name].append(candidate)
            return True

        if name == "title":
            if len(value) > 300:
                self.warnings.append("文头标题超过 300 字，请核对标题")
            else:
                candidate.value = value
                candidate.reason = "文头标题字段"
                self.titles.append(candidate)
            return True
        if name == "department":
            unit = department_candidate("发布部门:" + value, index, page, at_end=False)
            if unit:
                unit.text = raw
                self.departments.append(unit)
            return not re.search("生效|失效|施行|有效期|发布日期", value)
        if name == "id":
            candidate.value = _SOURCE_IDS.get(value.lower())
            candidate.reason = "按采集来源标识推断"
        elif name == "url" or "://" in value:
            candidate.value = _site_department(value)
            candidate.reason = "按桂电官网栏目路径推断"
        else:
            source = re.split(r"[-·|—]", value)[0].strip()
            if re.fullmatch(r"[\u4e00-\u9fff]{1,35}(?:院|处|部|馆|办公室|中心|委员会)", source):
                candidate.value = source
                candidate.reason = "按来源栏目推断"
        if candidate.value:
            candidate.confidence = "medium"
            self.departments.append(candidate)
        return True

    def publication_candidates(self) -> list[Candidate]:
        # 单独的日期常见于正文表单。只有网页头中的日期可充当发布日期。
        results = self.publications.copy()
        for item in self.generic_dates:
            if item.block_index is not None and any(abs(item.block_index - i) <= 2 for i in self.context_blocks):
                item.confidence = "medium"
                item.reason = "网页文头日期"
                results.append(item)
        return results
