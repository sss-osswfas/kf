from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class LoginRequest(BaseModel):
    username: str
    password: str


class UserView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    username: str
    display_name: str
    role: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserView


class ProductView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    sku: str
    name: str
    category: str
    price_cents: int
    stock: int
    description: str
    attributes: dict[str, Any]


class OrderView(BaseModel):
    order_no: str
    product_name: str
    quantity: int
    amount_cents: int
    status: str
    created_at: datetime


class RefundView(BaseModel):
    id: str
    refund_no: str
    order_no: str
    product_name: str
    user_id: str
    user_display_name: str
    user_username: str
    reason: str
    amount_cents: int
    status: str
    created_at: datetime


class RefundReviewRequest(BaseModel):
    action: Literal["APPROVE", "REJECT"]
    note: str = Field(default="", max_length=500)


class LogisticsEventView(BaseModel):
    status: str
    description: str
    occurred_at: datetime


class ConversationCreate(BaseModel):
    title: str = "新会话"


class ConversationView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    status: str
    active_intent: str | None
    created_at: datetime
    updated_at: datetime


class MessageCreate(BaseModel):
    content: str = Field(default="", max_length=4000)
    image_data: str | None = Field(default=None, max_length=8_000_000)
    image_name: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def require_content_or_image(self) -> "MessageCreate":
        if not self.content.strip() and not self.image_data:
            raise ValueError("消息内容或图片至少填写一项")
        if self.image_data and (
            not self.image_data.startswith("data:image/") or ";base64," not in self.image_data[:100]
        ):
            raise ValueError("图片数据格式不正确")
        return self


class MessageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    role: str
    content: str
    metadata_json: dict[str, Any]
    created_at: datetime


class CitationView(BaseModel):
    title: str
    section: str | None = None
    excerpt: str
    score: float


class ToolTraceView(BaseModel):
    name: str
    status: str
    summary: str


class ChatResponse(BaseModel):
    message: MessageView | None = None
    intent: str
    citations: list[CitationView] = []
    tools: list[ToolTraceView] = []
    suggestions: list[str] = []


class AdminConversationView(BaseModel):
    id: str
    title: str
    status: str
    active_intent: str | None
    user_id: str
    user_display_name: str
    user_username: str
    last_message: str
    last_message_role: str | None
    last_message_at: datetime | None
    handoff_status: str | None
    created_at: datetime
    updated_at: datetime


class DashboardView(BaseModel):
    products: int
    orders: int
    conversations: int
    refunds: int
    tickets: int
    handoffs: int
