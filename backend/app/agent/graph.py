from __future__ import annotations

import re
from typing import Any, TypedDict
from uuid import uuid4

from sqlalchemy import select
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from ..llm.gateway import ModelGateway
from ..models import Conversation, Message, Order
from ..providers.mock_business import BusinessError, MockBusinessProvider, extract_budget_cents
from ..rag.service import KnowledgeService
from .router import route_intent


class AgentState(TypedDict, total=False):
    message: str
    history: list[dict[str, str]]
    image_data: str | None
    intent: str
    content: str
    citations: list[dict[str, Any]]
    tools: list[dict[str, str]]
    suggestions: list[str]


STATUS_LABELS = {
    "PENDING_PAYMENT": "待付款",
    "PAID": "已付款",
    "SHIPPED": "已发货",
    "IN_TRANSIT": "运输中",
    "DELIVERED": "已签收",
    "CANCELLED": "已取消",
    "REFUNDED": "已退款",
}


class CustomerServiceGraph:
    def __init__(
        self,
        db: Session,
        conversation: Conversation,
        knowledge: KnowledgeService,
        model: ModelGateway,
    ) -> None:
        self.db = db
        self.conversation = conversation
        self.provider = MockBusinessProvider(db, conversation.user_id, conversation.id)
        self.knowledge = knowledge
        self.model = model
        self.graph = self._build_graph()

    def _build_graph(self):
        workflow = StateGraph(AgentState)
        # 每个节点对应一种客服能力，route 节点负责选择后续流程。
        workflow.add_node("route", self._route)
        workflow.add_node("knowledge", self._knowledge)
        workflow.add_node("products", self._products)
        workflow.add_node("orders", self._orders)
        workflow.add_node("logistics", self._logistics)
        workflow.add_node("refund", self._refund)
        workflow.add_node("ticket", self._ticket)
        workflow.add_node("handoff", self._handoff)
        workflow.add_edge(START, "route")
        # 根据识别出的意图进入知识、订单、退款等对应节点。
        workflow.add_conditional_edges(
            "route",
            lambda state: state["intent"],
            {
                "KNOWLEDGE_QA": "knowledge",
                "PRODUCT_SEARCH": "products",
                "ORDER_QUERY": "orders",
                "LOGISTICS_QUERY": "logistics",
                "REFUND_APPLY": "refund",
                "TICKET_CREATE": "ticket",
                "HUMAN_HANDOFF": "handoff",
            },
        )
        for node in ["knowledge", "products", "orders", "logistics", "refund", "ticket", "handoff"]:
            workflow.add_edge(node, END)
        return workflow.compile()

    async def run(
        self,
        message: str,
        history: list[dict[str, str]] | None = None,
        image_data: str | None = None,
    ) -> AgentState:
        # LangGraph 的统一运行入口，状态中同时携带消息、历史和图片。
        result = await self.graph.ainvoke(
            {"message": message, "history": history or [], "image_data": image_data}
        )
        return AgentState(result)

    def _route(self, state: AgentState) -> AgentState:
        # 结合当前消息和未完成的业务状态判断意图。
        intent = route_intent(
            state["message"],
            self.conversation.active_intent,
            self.conversation.state_data or {},
        )
        if state.get("image_data"):
            intent = "KNOWLEDGE_QA"
        self.provider.audit("INTENT_ROUTED", {"intent": intent})
        return {"intent": intent}

    async def _knowledge(self, state: AgentState) -> AgentState:
        # 先检索当前问题；召回不足时再加入最近用户消息补充语境。
        citations = self.knowledge.retrieve(state["message"])
        if not citations:
            recent_user_messages = [
                item["content"]
                for item in state.get("history", [])
                if item.get("role") == "user" and item.get("content")
            ]
            if recent_user_messages:
                contextual_query = "\n".join([*recent_user_messages, state["message"]])
                citations = self.knowledge.retrieve(contextual_query)
        answer = await self.model.answer_with_context(
            state["message"],
            citations,
            state.get("history", []),
            state.get("image_data"),
        )
        self.provider.audit(
            "RAG_RETRIEVED",
            {"query": state["message"], "sources": [item.title for item in citations]},
        )
        tools = [
            {"name": "knowledge_search", "status": "completed", "summary": f"召回 {len(citations)} 条资料"}
        ]
        if state.get("image_data"):
            tools.insert(0, {"name": "analyze_image", "status": "completed", "summary": "视觉模型已分析用户图片"})
        return {
            "content": answer,
            "citations": [item.__dict__ for item in citations],
            "tools": tools,
            "suggestions": ["耳机支持防水吗？", "七天退货需要什么条件？", "退款多久到账？"],
        }

    def _products(self, state: AgentState) -> AgentState:
        message = state["message"]
        budget_cents = extract_budget_cents(message)
        products = self.provider.search_products(message)[:3]
        category = next((word for word in ["耳机", "键盘", "显示器", "鼠标"] if word in message), "商品")

        if not products:
            budget_text = f"¥{budget_cents / 100:.2f}" if budget_cents is not None else "当前条件"
            return {
                "content": (
                    f"当前商品库中没有价格不超过 {budget_text} 的{category}。"
                    "我不会推荐超出预算的商品，你可以提高预算或查看其他品类。"
                ),
                "tools": [{"name": "search_products", "status": "completed", "summary": "没有符合筛选条件的商品"}],
                "suggestions": ["预算 400 元，推荐一款耳机", "查看全部商品"],
            }

        if budget_cents is not None:
            lines = [f"在不超过 ¥{budget_cents / 100:.2f} 的预算内，我找到这些{category}："]
        else:
            lines = ["我从当前商品库中找到这些选项："]
        for product in products:
            lines.append(
                f"- {product.name}：¥{product.price_cents / 100:.2f}，{product.description}（库存 {product.stock}）"
            )
        if budget_cents is None:
            lines.append("你可以补充预算和主要用途，我会进一步缩小范围。")
        elif len(products) == 1:
            lines.append("这款商品符合你的预算要求。")
        else:
            lines.append("以上商品都在你的预算范围内，可以再告诉我主要用途以便继续筛选。")
        return {
            "content": "\n".join(lines),
            "tools": [{"name": "search_products", "status": "completed", "summary": f"返回 {len(products)} 个真实模拟商品"}],
            "suggestions": ["预算 400 元，推荐一款通勤耳机", "对比键盘和鼠标", "查看全部商品"],
        }

    def _orders(self, state: AgentState) -> AgentState:
        text = state["message"]
        if re.search(r"ORD-\d{5}", text, re.IGNORECASE) or any(word in text for word in ["耳机", "键盘", "显示器", "鼠标"]):
            order = self.provider.find_order(text)
            if order is None:
                return self._order_clarification()
            self._remember_order(order)
            content = _format_order(order)
            summary = f"读取订单 {order.order_no}"
        else:
            orders = self.provider.list_orders()
            content = "你的模拟订单如下：\n" + "\n".join(_format_order_line(order) for order in orders)
            summary = f"读取当前用户的 {len(orders)} 个订单"
        return {
            "content": content,
            "tools": [{"name": "get_user_orders", "status": "completed", "summary": summary}],
            "suggestions": ["查询耳机物流", "键盘可以退款吗？", "查看 ORD-10001"],
        }

    def _logistics(self, state: AgentState) -> AgentState:
        order = self._resolve_order(state["message"])
        if order is None:
            return self._order_clarification("请告诉我要查询哪个订单的物流。")
        events = self.provider.logistics(order)
        if not events:
            content = f"订单 {order.order_no} 当前状态为{_status(order.status)}，暂时没有物流节点。"
        else:
            lines = [f"{order.product.name}（{order.order_no}）最新物流："]
            for event in events:
                lines.append(f"- {event.occurred_at:%m-%d %H:%M}  {event.description}")
            lines.append("以上信息来自模拟物流数据，我不会在没有依据时编造送达日期。")
            content = "\n".join(lines)
        return {
            "content": content,
            "tools": [{"name": "get_logistics", "status": "completed", "summary": f"读取订单 {order.order_no} 的物流时间线"}],
            "suggestions": ["物流一直不更新怎么办？", "为这个订单创建工单", "转人工"],
        }

    def _refund(self, state: AgentState) -> AgentState:
        message = state["message"].strip()
        data = dict(self.conversation.state_data or {})
        pending = data.get("refund")

        # 退款状态机：依次补齐订单、退款原因和最终确认。
        if pending and pending.get("stage") == "WAITING_ORDER":
            order = self._resolve_order(message)
            if order is None:
                return self._order_clarification("请告诉我要为哪个订单申请退款。")
            return self._start_refund(order, message, data)

        if pending and pending.get("stage") == "WAITING_REASON":
            if _is_confirm(message):
                return {
                    "content": "请先说明退款原因，例如“商品质量问题”或“不喜欢”，填写原因后再回复“确认退款”。",
                    "suggestions": ["商品质量问题", "不喜欢", "取消"],
                }
            order = self.provider.get_order(pending["order_no"])
            data["refund"] = {**pending, "stage": "WAITING_CONFIRMATION", "reason": message}
            self._save_refund_state(data)
            return self._refund_confirmation(order, message)

        if pending and pending.get("stage") == "WAITING_CONFIRMATION":
            if _is_cancel(message):
                self._clear_refund_state()
                return {"content": "已取消本次退款操作，没有创建退款申请。", "suggestions": ["查看我的订单", "咨询售后政策"]}
            if not _is_confirm(message):
                return {
                    "content": "请明确回复“确认退款”或“取消”，在确认前系统不会创建退款申请。",
                    "suggestions": ["确认退款", "取消"],
                }
            order = self.provider.get_order(pending["order_no"])
            # 只有用户明确确认后，才调用业务层创建退款申请。
            refund = self.provider.create_refund(
                order,
                pending["reason"],
                pending["idempotency_key"],
            )
            self._clear_refund_state()
            return {
                "content": (
                    f"模拟退款申请已创建。\n- 退款单号：{refund.refund_no}\n"
                    f"- 关联订单：{order.order_no}\n- 退款金额：¥{refund.amount_cents / 100:.2f}\n"
                    f"- 当前状态：{refund.status}"
                ),
                "tools": [{"name": "create_refund", "status": "completed", "summary": f"创建退款单 {refund.refund_no}"}],
                "suggestions": ["查看我的订单", "退款多久到账？"],
            }

        order = self._resolve_order(message)
        if order is None:
            data["refund"] = {"stage": "WAITING_ORDER"}
            self._save_refund_state(data)
            return self._order_clarification("请先告诉我要为哪个订单申请退款。")
        return self._start_refund(order, message, data)

    def _start_refund(self, order: Order, message: str, data: dict) -> AgentState:
        data["last_order_no"] = order.order_no
        eligible, reason = self.provider.refund_eligibility(order)
        if not eligible:
            self._clear_refund_state()
            return {
                "content": f"暂时不能为 {order.order_no} 创建退款：{reason.replace(order.status, _status(order.status))}。",
                "tools": [{"name": "check_refund_eligibility", "status": "completed", "summary": reason}],
                "suggestions": ["创建售后工单", "转人工", "查看我的订单"],
            }
        extracted_reason = _extract_refund_reason(message)
        data["refund"] = {
            "stage": "WAITING_CONFIRMATION" if extracted_reason else "WAITING_REASON",
            "order_no": order.order_no,
            "reason": extracted_reason,
            "idempotency_key": f"refund:{self.conversation.id}:{order.order_no}:{uuid4().hex}",
        }
        self._save_refund_state(data)
        if not extracted_reason:
            return {
                "content": f"订单 {order.order_no} 满足演示退款条件。请说明退款原因；在你最终确认前不会创建申请。",
                "tools": [{"name": "check_refund_eligibility", "status": "completed", "summary": reason}],
            }
        return self._refund_confirmation(order, extracted_reason)

    def _ticket(self, state: AgentState) -> AgentState:
        order = self._resolve_order(state["message"], require_specific=True)
        ticket = self.provider.create_ticket(state["message"], order)
        order_text = f"，关联订单 {order.order_no}" if order else ""
        return {
            "content": f"已创建模拟工单 {ticket.ticket_no}{order_text}。当前状态为 OPEN，人工客服可以在管理端继续处理。",
            "tools": [{"name": "create_ticket", "status": "completed", "summary": f"创建工单 {ticket.ticket_no}"}],
            "suggestions": ["查看我的订单", "转人工"],
        }

    def _handoff(self, state: AgentState) -> AgentState:
        handoff = self.provider.create_handoff(f"用户请求人工接管。最近诉求：{state['message'][:160]}")
        return {
            "content": f"已加入模拟人工接管队列，接管编号为 {handoff.id[:8].upper()}，当前状态 {handoff.status}。",
            "tools": [{"name": "transfer_to_human", "status": "completed", "summary": "已创建人工接管请求"}],
            "suggestions": ["继续咨询", "查看我的订单"],
        }

    def _refund_confirmation(self, order: Order, reason: str) -> AgentState:
        return {
            "content": (
                "请确认以下模拟退款申请：\n"
                f"- 订单：{order.order_no}\n- 商品：{order.product.name}\n"
                f"- 金额：¥{order.amount_cents / 100:.2f}\n- 原因：{reason}\n"
                "回复“确认退款”后才会创建申请，也可以回复“取消”。"
            ),
            "tools": [{"name": "check_refund_eligibility", "status": "completed", "summary": "资格校验通过，等待用户确认"}],
            "suggestions": ["确认退款", "取消"],
        }

    def _order_clarification(self, prefix: str = "没有定位到唯一订单，请选择一个订单。") -> AgentState:
        orders = self.provider.list_orders()
        choices = "\n".join(_format_order_line(order) for order in orders)
        return {
            "content": f"{prefix}\n{choices}",
            "tools": [{"name": "get_user_orders", "status": "completed", "summary": "返回候选订单用于澄清"}],
            "suggestions": [order.order_no for order in orders[:3]],
        }

    def _save_refund_state(self, data: dict) -> None:
        self.conversation.active_intent = "REFUND_APPLY"
        self.conversation.state_data = data
        self.db.commit()

    def _clear_refund_state(self) -> None:
        data = dict(self.conversation.state_data or {})
        data.pop("refund", None)
        self.conversation.active_intent = None
        self.conversation.state_data = data
        self.db.commit()

    def _resolve_order(self, message: str, require_specific: bool = True) -> Order | None:
        """优先解析明确订单，再使用当前会话最近操作的订单。"""
        # 优先解析当前消息中的订单，再使用会话记住的最近订单。
        order = self.provider.find_order(message, require_specific=require_specific)
        if order is not None:
            self._remember_order(order)
            return order

        last_order_no = (self.conversation.state_data or {}).get("last_order_no")
        if last_order_no:
            try:
                return self.provider.get_order(last_order_no)
            except BusinessError:
                pass

        # 兼容旧会话：从历史用户消息中恢复最近订单号。
        recent_user_messages = list(
            self.db.scalars(
                select(Message)
                .where(Message.conversation_id == self.conversation.id, Message.role == "user")
                .order_by(Message.created_at.desc())
                .limit(12)
            )
        )
        for previous in recent_user_messages:
            match = re.search(r"ORD-\d{5}", previous.content, re.IGNORECASE)
            if not match:
                continue
            try:
                order = self.provider.get_order(match.group(0).upper())
            except BusinessError:
                continue
            self._remember_order(order)
            return order
        return None

    def _remember_order(self, order: Order) -> None:
        data = dict(self.conversation.state_data or {})
        if data.get("last_order_no") == order.order_no:
            return
        data["last_order_no"] = order.order_no
        self.conversation.state_data = data
        self.db.commit()


def _format_order(order: Order) -> str:
    return (
        f"订单 {order.order_no}\n- 商品：{order.product.name}\n- 数量：{order.quantity}\n"
        f"- 金额：¥{order.amount_cents / 100:.2f}\n- 状态：{_status(order.status)}\n"
        f"- 下单时间：{order.created_at:%Y-%m-%d %H:%M}"
    )


def _format_order_line(order: Order) -> str:
    return f"- {order.order_no} · {order.product.name} · {_status(order.status)} · ¥{order.amount_cents / 100:.2f}"


def _status(status: str) -> str:
    return STATUS_LABELS.get(status, status)


def _is_confirm(message: str) -> bool:
    compact = re.sub(r"\s+", "", message)
    return compact in {"确认", "确认退款", "同意退款", "是的", "确定"}


def _is_cancel(message: str) -> bool:
    return any(word in message for word in ["取消", "不退", "算了", "不要退款"])


def _extract_refund_reason(message: str) -> str | None:
    markers = ["质量", "坏了", "异常", "不喜欢", "买错", "按键", "故障", "破损", "七天无理由"]
    return message if any(marker in message for marker in markers) else None
