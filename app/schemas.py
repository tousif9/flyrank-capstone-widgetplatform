"""Request and response models. Validation happens here, at the boundary, before any business logic."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

WidgetType = Literal["signup", "contact", "cta"]
FieldType = Literal["text", "email", "textarea", "tel"]

HONEYPOT_FIELD = "website"  # hidden input in every widget; humans never fill it

ORIGIN_PATTERN = r"^https?://[A-Za-z0-9.\-]+(:\d{1,5})?$"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class FieldSpec(Strict):
    name: str = Field(pattern=r"^[a-z][a-z0-9_]{0,31}$")
    label: str = Field(min_length=1, max_length=80)
    type: FieldType = "text"
    required: bool = False
    max_length: int = Field(default=200, ge=1, le=2000)
    placeholder: str = Field(default="", max_length=120)


class Display(Strict):
    mode: Literal["inline", "popover"] = "inline"
    theme_color: str = Field(default="#0f766e", pattern=r"^#[0-9a-fA-F]{6}$")
    success_message: str = Field(default="Thanks! We got your details.", min_length=1, max_length=200)


DEFAULT_FIELDS: dict[str, list[dict]] = {
    "signup": [
        {"name": "email", "label": "Email", "type": "email", "required": True, "max_length": 254},
        {"name": "name", "label": "Name", "type": "text", "max_length": 100},
    ],
    "contact": [
        {"name": "name", "label": "Name", "type": "text", "required": True, "max_length": 100},
        {"name": "email", "label": "Email", "type": "email", "required": True, "max_length": 254},
        {"name": "message", "label": "Message", "type": "textarea", "required": True, "max_length": 2000},
    ],
    "cta": [{"name": "email", "label": "Work email", "type": "email", "required": True, "max_length": 254}],
}


def _check_fields(fields: list[FieldSpec] | None) -> list[FieldSpec] | None:
    if fields is None:
        return fields
    names = [f.name for f in fields]
    if len(names) != len(set(names)):
        raise ValueError("field names must be unique")
    if HONEYPOT_FIELD in names:
        raise ValueError(f"'{HONEYPOT_FIELD}' is reserved for the spam trap")
    return fields


class WidgetCreate(Strict):
    type: WidgetType
    title: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    fields: list[FieldSpec] | None = Field(default=None, min_length=1, max_length=10)
    button_text: str = Field(default="Submit", min_length=1, max_length=40)
    display: Display = Display()
    allowed_origins: list[str] = Field(default_factory=list, max_length=20)
    is_active: bool = True

    _fields_ok = field_validator("fields")(_check_fields)

    @field_validator("allowed_origins")
    @classmethod
    def _origins(cls, v: list[str]) -> list[str]:
        import re

        for o in v:
            if not re.match(ORIGIN_PATTERN, o):
                raise ValueError(f"'{o}' is not an origin like https://example.com (no path)")
        return [o.lower() for o in v]

    @model_validator(mode="after")
    def _default_fields(self):
        if self.fields is None:
            self.fields = [FieldSpec(**f) for f in DEFAULT_FIELDS[self.type]]
        return self


class WidgetUpdate(Strict):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    fields: list[FieldSpec] | None = Field(default=None, min_length=1, max_length=10)
    button_text: str | None = Field(default=None, min_length=1, max_length=40)
    display: Display | None = None
    allowed_origins: list[str] | None = Field(default=None, max_length=20)
    is_active: bool | None = None

    _fields_ok = field_validator("fields")(_check_fields)
    _origins_ok = field_validator("allowed_origins")(WidgetCreate._origins.__func__)

    @model_validator(mode="after")
    def _not_empty(self):
        if not self.model_fields_set:
            raise ValueError("send at least one field to change")
        return self


class WidgetOut(BaseModel):
    id: str
    type: WidgetType
    title: str
    description: str
    fields: list[FieldSpec]
    button_text: str
    display: Display
    allowed_origins: list[str]
    is_active: bool
    embed_snippet: str
    created_at: datetime
    updated_at: datetime


class EmbedOut(BaseModel):
    widget_id: str
    snippet: str
    script_url: str


class SubmissionIn(Strict):
    """The envelope a widget POSTs. Field values are checked against the widget's own definition later."""
    widget_id: str = Field(pattern=r"^wgt_[a-z0-9_]{1,40}$")
    fields: dict[str, str] = Field(max_length=20)
    website: str = Field(default="", max_length=500)  # the honeypot

    @field_validator("fields")
    @classmethod
    def _keys(cls, v: dict[str, str]) -> dict[str, str]:
        for key in v:
            if len(key) > 32:
                raise ValueError("field names are at most 32 characters")
        return v


class SubmissionAccepted(BaseModel):
    status: Literal["received"] = "received"
    id: str
    replayed: bool = False


class ChaosUpdate(Strict):
    geo_a_down: bool | None = None
    geo_b_down: bool | None = None
    email_fail: bool | None = None
