from __future__ import annotations

import re
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from ..models import (
    AuditLog,
    HandoffRequest,
    LogisticsEvent,
    Order,
    Product,
    RefundRequest,
    Ticket,
)


ORDER_PATTERN = re.compile(r"ORD-\d{5}", re.IGNORECASE)


class BusinessError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


class MockBusinessProvider:
    def __init__(self, db: Session, user_id: str, conversation_id: str | None = None) -> None:
        self.db = db
        self.user_id = user_id
        self.conversation_id = conversation_id

    def search_products(self, query: str = "") -> list[Product]:
        statement = select(Product).order_by(Product.price_cents)
        products = list(self.db.scalars(statement))
        normalized_query = re.sub(r"\s+", "", query.lower())
        if not normalized_query:
            return products

        # 中文推荐语通常没有空格，按商品别名提取类别，避免整句匹配失败后返回全部商品。
        matched = [
            product
            for product in products
            if any(alias.lower() in normalized_query for alias in _product_aliases(product.name))
        ]

        budget_cents = extract_budget_cents(query)
        if budget_cents is not None:
            # 用户给出预算后必须严格过滤，空结果也不能退回超预算商品。
            return [product for product in (matched or products) if product.price_cents <= budget_cents]

        return matched or products

    def list_orders(self) -> list[Order]:
        # 所有订单查询都限定为当前登录用户。
        return list(
            self.db.scalars(
                select(Order)
                .options(joinedload(Order.product))
                .where(Order.user_id == self.user_id)
                .order_by(Order.created_at.desc())
            )
        )

    def find_order(self, message: str, require_specific: bool = True) -> Order | None:
        number_match = ORDER_PATTERN.search(message.upper())
        if number_match:
            return self.get_order(number_match.group(0).upper())

        orders = self.list_orders()
        matched = [order for order in orders if any(part in message for part in _product_aliases(order.product.name))]
        if len(matched) == 1:
            return matched[0]
        if len(orders) == 1 or (not require_specific and orders):
            return orders[0]
        return None

    def get_order(self, order_no: str) -> Order:
        order = self.db.scalar(
            select(Order).options(joinedload(Order.product)).where(Order.order_no == order_no)
        )
        if order is None:
            raise BusinessError("ORDER_NOT_FOUND", "没有找到这个订单")
        # 即使知道订单号，也不能访问其他用户的订单。
        if order.user_id != self.user_id:
            self.audit("SECURITY_ORDER_ACCESS_DENIED", {"order_no": order_no})
            self.db.commit()
            raise BusinessError("ORDER_ACCESS_DENIED", "该订单不属于当前账号，无法查看")
        return order

    def logistics(self, order: Order) -> list[LogisticsEvent]:
        return list(
            self.db.scalars(
                select(LogisticsEvent)
                .where(LogisticsEvent.order_id == order.id)
                .order_by(LogisticsEvent.occurred_at.desc())
            )
        )

    def refund_eligibility(self, order: Order) -> tuple[bool, str]:
        # 写操作前再次校验重复申请和订单状态。
        existing = self.db.scalar(select(RefundRequest).where(RefundRequest.order_id == order.id))
        if existing is not None:
            return False, f"该订单已有退款申请 {existing.refund_no}，当前状态为 {existing.status}"
        if order.status == "REFUNDED":
            return False, "该订单已经退款，不能重复申请"
        if order.status != "DELIVERED":
            return False, f"订单当前状态为 {order.status}，演示规则仅允许已签收订单申请退款"
        return True, "订单满足演示退款条件"

    def create_refund(self, order: Order, reason: str, idempotency_key: str) -> RefundRequest:
        # 幂等键避免重复点击或网络重试产生多张退款单。
        existing = self.db.scalar(
            select(RefundRequest).where(RefundRequest.idempotency_key == idempotency_key)
        )
        if existing is not None:
            return existing
        eligible, message = self.refund_eligibility(order)
        if not eligible:
            raise BusinessError("REFUND_NOT_ELIGIBLE", message)
        refund = RefundRequest(
            refund_no=f"RF-{datetime.now(timezone.utc):%Y%m%d}-{uuid4().hex[:6].upper()}",
            order_id=order.id,
            user_id=self.user_id,
            reason=reason,
            amount_cents=order.amount_cents,
            idempotency_key=idempotency_key,
        )
        self.db.add(refund)
        self.audit("REFUND_CREATED", {"refund_no": refund.refund_no, "order_no": order.order_no})
        self.db.commit()
        return refund

    def create_ticket(self, summary: str, order: Order | None = None) -> Ticket:
        ticket = Ticket(
            ticket_no=f"TK-{datetime.now(timezone.utc):%Y%m%d}-{uuid4().hex[:6].upper()}",
            user_id=self.user_id,
            order_id=order.id if order else None,
            summary=summary,
        )
        self.db.add(ticket)
        self.audit("TICKET_CREATED", {"ticket_no": ticket.ticket_no})
        self.db.commit()
        return ticket

    def create_handoff(self, summary: str) -> HandoffRequest:
        if not self.conversation_id:
            raise BusinessError("CONVERSATION_REQUIRED", "转人工需要有效会话")
        existing = self.db.scalar(
            select(HandoffRequest).where(
                HandoffRequest.conversation_id == self.conversation_id,
                HandoffRequest.status.in_(["WAITING", "ASSIGNED", "ACTIVE"]),
            )
        )
        if existing:
            return existing
        handoff = HandoffRequest(
            conversation_id=self.conversation_id,
            user_id=self.user_id,
            summary=summary,
        )
        self.db.add(handoff)
        self.audit("HANDOFF_CREATED", {"handoff_id": handoff.id})
        self.db.commit()
        return handoff

    def audit(self, event_type: str, payload: dict) -> None:
        # 记录关键业务与安全事件，便于管理员追踪。
        self.db.add(
            AuditLog(
                user_id=self.user_id,
                conversation_id=self.conversation_id,
                event_type=event_type,
                payload=payload,
            )
        )


def dashboard_counts(db: Session) -> dict[str, int]:
    from ..models import Conversation

    return {
        "products": db.scalar(select(func.count(Product.id))) or 0,
        "orders": db.scalar(select(func.count(Order.id))) or 0,
        "conversations": db.scalar(select(func.count(Conversation.id))) or 0,
        "refunds": db.scalar(select(func.count(RefundRequest.id))) or 0,
        "tickets": db.scalar(select(func.count(Ticket.id))) or 0,
        "handoffs": db.scalar(select(func.count(HandoffRequest.id))) or 0,
    }


def _product_aliases(name: str) -> list[str]:
    aliases = [name]
    for alias in ["耳机", "键盘", "显示器", "鼠标"]:
        if alias in name:
            aliases.append(alias)
    return aliases


def extract_budget_cents(text: str) -> int | None:
    """提取“预算400元”“400以内”等常见价格上限。"""
    normalized = re.sub(r"\s+", "", text.lower())
    patterns = [
        r"(?:预算|不超过|不高于|低于|小于)(\d+(?:\.\d+)?)\s*(?:元|块|人民币|rmb)?",
        r"(\d+(?:\.\d+)?)\s*(?:元|块|人民币|rmb)?(?:以内|以下)",
    ]
    for pattern in patterns:
        match = re.search(pattern, normalized)
        if match:
            return int(float(match.group(1)) * 100)
    return None
