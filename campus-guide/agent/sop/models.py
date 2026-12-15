"""管理员配置和会话共用的事项定义。"""
from datetime import date
import re
from typing import Annotated, Literal, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
_PRIVATE = re.compile(
    r"身份证(号|号码|信息)|学号|工号|银行卡号?|密码|验证码|真实姓名|手机号|电话号码|联系方式|家庭住址|邮箱地址|"
    r"\d{7,}|[\w.+-]+@[\w.-]+\.\w+|(?:student.?id|password|phone.?number|passport.?number)", re.I
)


def check_private(value: str) -> None:
    normalized = re.sub(r"[\s-]", "", value)
    if _PRIVATE.search(normalized):
        raise ValueError("请仅填写非敏感办理条件，避免个人身份、联系方式及账号信息")


class GuideStep(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id: str = Field(default_factory=lambda: uuid4().hex, pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    label: ShortText
    question: str = Field(min_length=1, max_length=200)
    type: Literal["single_choice", "multiple_choice", "text", "number", "date"]
    required: StrictBool = True
    options: list[ShortText] = Field(default_factory=list, max_length=30)
    placeholder: str = Field(default="", max_length=120)

    @model_validator(mode="after")
    def validate_step(self) -> Self:
        for text in [self.label, self.question, self.placeholder, *self.options]:
            check_private(text)
        if self.type in ("single_choice", "multiple_choice"):
            if len(self.options) < 2 or len(set(self.options)) != len(self.options):
                raise ValueError("请提供至少两个不重复的选项")
        elif self.options:
            raise ValueError("只有选择题可以设置选项")
        return self

    def answer(self, raw: str | list[str]) -> str:
        if not raw or isinstance(raw, str) and not raw.strip():
            if self.required:
                raise ValueError("此项必填")
            return ""
        if self.type == "multiple_choice":
            if not isinstance(raw, list) or len(set(raw)) != len(raw) or not set(raw) <= set(self.options):
                raise ValueError("请从提供的选项中选择")
            return "、".join(raw)
        if not isinstance(raw, str):
            raise ValueError("请提供单个值")
        value = raw.strip()
        if self.type == "single_choice" and value not in self.options:
            raise ValueError("请从提供的选项中选择")
        if self.type == "number" and not re.fullmatch(r"-?\d{1,6}(\.\d{1,4})?", value):
            raise ValueError("请输入有效数字，最多六位整数和四位小数")
        if self.type == "date":
            try:
                return date.fromisoformat(value).isoformat()
            except ValueError as exc:
                raise ValueError("日期无效，请使用年-月-日") from exc
        if len(value) > 160:
            raise ValueError("请将回答限制在 160 字内")
        check_private(value)
        return value


class MatterConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=300)
    aliases: list[ShortText] = Field(default_factory=list, max_length=20)
    steps: list[GuideStep] = Field(default_factory=list, max_length=20)
    question_goal: str = Field(default="", max_length=500)
    search_keywords: list[ShortText] = Field(default_factory=list, max_length=20)
    sort_order: int = Field(default=0, ge=0, le=9999)

    @model_validator(mode="after")
    def validate_config(self) -> Self:
        for text in [self.name, self.description, *self.aliases, self.question_goal, *self.search_keywords]:
            check_private(text)
        if len({s.id for s in self.steps}) != len(self.steps) or len({s.label for s in self.steps}) != len(self.steps):
            raise ValueError("同一事项内的步骤标识和信息名称必须唯一")
        self.aliases = list(dict.fromkeys(self.aliases))
        self.search_keywords = list(dict.fromkeys(self.search_keywords))
        return self

    def require_publishable(self) -> None:
        if not self.steps or not self.description or not self.question_goal:
            raise ValueError("发布前请填写简介、提问目标和至少一个步骤")


class Matter(MatterConfig):
    id: str
    status: Literal["draft", "published", "disabled"]
    revision: int
    created_at: str
    updated_at: str
    published_at: str | None
