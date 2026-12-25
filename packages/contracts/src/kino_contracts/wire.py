"""ADR-028 synthetic frames. Authentication and correlation belong to the receiver."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    RootModel,
    field_validator,
    model_validator,
)

Id = Annotated[
    str, Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
]
Counter = Annotated[int, Field(ge=0, le=9007199254740991)]
Positive = Annotated[int, Field(gt=0, le=9007199254740991)]
Sheet = Annotated[str, Field(pattern=r"^sheet_[0-9]{1,12}$")]


def valid_time(value: str) -> str:
    datetime.fromisoformat(value)
    return value


Utc = Annotated[
    str,
    Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?Z$"),
    AfterValidator(valid_time),
]
Surface = Literal["order_editor", "order_ledger", "kitchen"]
Action = Literal["open_order_window", "highlight_item", "show_notification"]


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @field_validator("visible", "capabilities", "changed_fields", "fields", check_fields=False)
    @classmethod
    def unique_hints(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("duplicate hint")
        return values


class Window(Closed):
    surface: Surface
    visible: list[Surface] = Field(
        min_length=1, max_length=3, json_schema_extra={"uniqueItems": True}
    )

    @model_validator(mode="after")
    def active_is_visible(self) -> Self:
        if self.surface not in self.visible:
            raise ValueError("active surface must be visible")
        return self


class DeviceHint(Closed):
    type: Literal["pos", "mobile"]
    capabilities: list[Action] = Field(max_length=3, json_schema_extra={"uniqueItems": True})


class RecentAction(Closed):
    event: Literal[
        "order_item.selected",
        "order.selected",
        "draft.created",
        "task.interrupted",
        "task.resumed",
        "draft.saved",
    ] = Field(description="ASCII allowlist, at most 32 bytes", json_schema_extra={"maxLength": 32})
    seconds_ago: int = Field(ge=0, le=300)


class SavedOrder(Closed):
    type: Literal["order"]
    id: Id
    version: Positive | None
    selected_item_id: Id | None


class DraftEntity(Closed):
    type: Literal["draft"]
    line_key: Annotated[str, Field(pattern=r"^line_[0-9]{1,12}$")] | None


class SheetState(Closed):
    sheet_id: Sheet
    draft_revision: Counter
    dirty: bool
    changed_fields: list[Literal["quantity", "menu", "options"]] = Field(
        max_length=3, json_schema_extra={"uniqueItems": True}
    )

    @model_validator(mode="after")
    def check_dirty(self) -> Self:
        if self.dirty != bool(self.changed_fields):
            raise ValueError("dirty must match changed_fields")
        return self


class EditSheet(SheetState):
    mode: Literal["edit"]


class NewSheet(SheetState):
    mode: Literal["new"]


class Snapshot(Closed):
    message: Literal["이거 한 판 더 추가하면 얼마야?", "이 주문 보여줘", "방금 받은 주문은?"]
    captured_at: Utc
    completeness: Literal["complete", "partial", "unknown"]
    window: Window
    recent_actions: list[RecentAction] = Field(max_length=10)
    device: DeviceHint


class SavedSnapshot(Snapshot):
    entity: SavedOrder
    task: EditSheet


class DraftSnapshot(Snapshot):
    entity: DraftEntity
    task: NewSheet


class EmptySnapshot(Snapshot):
    entity: None
    task: None


class ContextSnapshot(RootModel[SavedSnapshot | DraftSnapshot | EmptySnapshot]):
    pass


class ContextRef(Closed):
    context_id: Id
    sheet_id: Sheet
    draft_revision: Counter


class ContextRequest(ContextRef):
    fields: list[Literal["menu_id", "options", "quantity"]] = Field(
        min_length=3, max_length=3, json_schema_extra={"uniqueItems": True}
    )
    expires_at: Utc


class QuoteOption(Closed):
    option_id: Id
    quantity: int = Field(ge=1, le=10)


class QuoteLine(Closed):
    menu_id: Id
    options: list[QuoteOption] = Field(max_length=32)
    quantity: int = Field(ge=1, le=999)

    @field_validator("options")
    @classmethod
    def distinct_options(cls, values: list[QuoteOption]) -> list[QuoteOption]:
        if len({item.option_id for item in values}) != len(values):
            raise ValueError("duplicate option")
        return values


class QuoteContext(ContextRef):
    status: Literal["ok"]
    values: list[QuoteLine] = Field(min_length=1, max_length=100)


class UnavailableContext(ContextRef):
    status: Literal["stale", "denied", "expired"]
    values: list[QuoteLine] = Field(max_length=0)


class Delta(Closed):
    seq: Positive
    text: Literal["주문", "을 확인했습니다.", "43번 주문을 열게요."]


class ResponseBase(Closed):
    as_of: Utc
    basis: Literal["latest_accepted", "selection", "draft", "unknown"]


class Answer(ResponseBase):
    response_type: Literal["answer", "clarification", "proposal"]
    message: Literal["주문을 확인했습니다.", "어떤 주문인가요?", "주문을 열까요?"]


class ActionResponse(ResponseBase):
    response_type: Literal["action"]
    message: Literal["43번 주문을 열게요.", "항목을 강조할게요.", "알림을 표시할게요."]
    action_id: Id


class ErrorResponse(ResponseBase):
    response_type: Literal["error"]
    message: Literal["확인할 수 없습니다."]
    code: Literal["unavailable", "stale", "denied"]


class AgentResponse(RootModel[Answer | ActionResponse | ErrorResponse]):
    pass


class Cancel(Closed):
    pass


class VersionedTarget(SavedOrder):
    version: Positive


class ActionBase(Closed):
    action_id: Id
    name: Action
    target: VersionedTarget
    expires_at: Utc


class SheetAction(ActionBase):
    sheet_id: Sheet
    draft_revision: Counter


class UnsheetedAction(ActionBase):
    sheet_id: None
    draft_revision: None


class ActionRequest(RootModel[SheetAction | UnsheetedAction]):
    pass


class SuccessfulAction(Closed):
    action_id: Id
    status: Literal["succeeded"]
    code: Literal["ok"]


class UnconfirmedAction(Closed):
    action_id: Id
    status: Literal["failed", "rejected", "expired", "unknown"]
    code: Literal["unavailable", "stale", "denied", "expired", "unknown"]


class ActionResult(RootModel[SuccessfulAction | UnconfirmedAction]):
    pass


class ChangeHint(Closed):
    event_id: Id
    entity_id: Id
    version: Positive
    occurred_at: Utc


class Notification(Closed):
    kind: Literal["order_accepted", "kitchen_ready"]
    entity_id: Id
    expires_at: Utc


class Envelope(Closed):
    schema_version: Literal["1.0"]
    message_id: Id


class Correlated(Envelope):
    request_id: Id
    conversation_id: Id
    window_id: str = Field(pattern=r"^win_[0-9]{1,12}$")
    focus_epoch: Counter


class AgentQueryFrame(Correlated):
    type: Literal["agent.query"]
    payload: ContextSnapshot


class ContextRequestFrame(Correlated):
    type: Literal["context.request"]
    payload: ContextRequest


class ContextResponseFrame(Correlated):
    type: Literal["context.response"]
    payload: QuoteContext | UnavailableContext


class AgentDeltaFrame(Correlated):
    type: Literal["agent.delta"]
    payload: Delta


class AgentCompletedFrame(Correlated):
    type: Literal["agent.completed"]
    payload: AgentResponse


class AgentCancelFrame(Correlated):
    type: Literal["agent.cancel"]
    payload: Cancel


class ActionRequestFrame(Correlated):
    type: Literal["action.request"]
    payload: ActionRequest


class ActionResultFrame(Correlated):
    type: Literal["action.result"]
    payload: ActionResult


class OrderChangedFrame(Envelope):
    type: Literal["order.changed"]
    payload: ChangeHint


class KitchenChangedFrame(Envelope):
    type: Literal["kitchen.changed"]
    payload: ChangeHint


class NotificationFrame(Envelope):
    type: Literal["notification"]
    payload: Notification


class WireFrame(
    RootModel[
        Annotated[
            AgentQueryFrame
            | ContextRequestFrame
            | ContextResponseFrame
            | AgentDeltaFrame
            | AgentCompletedFrame
            | AgentCancelFrame
            | ActionRequestFrame
            | ActionResultFrame
            | OrderChangedFrame
            | KitchenChangedFrame
            | NotificationFrame,
            Field(discriminator="type"),
        ]
    ]
):
    model_config = ConfigDict(
        json_schema_extra={
            "x-kino-proposal": True,
            "description": "Synthetic GUI/Host v1.0 only. Production text requires a new version.",
        }
    )
