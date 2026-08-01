from __future__ import annotations

import re


INTENTS = {
    "KNOWLEDGE_QA",
    "PRODUCT_SEARCH",
    "ORDER_QUERY",
    "LOGISTICS_QUERY",
    "REFUND_APPLY",
    "TICKET_CREATE",
    "HUMAN_HANDOFF",
}


def route_intent(message: str, active_intent: str | None, state_data: dict) -> str:
    text = re.sub(r"\s+", "", message.lower())
    if active_intent == "REFUND_APPLY" and state_data.get("refund"):
        return "REFUND_APPLY"
    if any(keyword in text for keyword in ["人工", "真人", "转客服", "客服人员"]):
        return "HUMAN_HANDOFF"
    if any(keyword in text for keyword in ["投诉", "工单", "服务太差", "物流异常", "一直没更新"]):
        return "TICKET_CREATE"
    if any(keyword in text for keyword in ["退款", "退货", "退掉", "不要了"]):
        return "REFUND_APPLY"
    if any(keyword in text for keyword in ["物流", "快递", "到哪", "送到", "配送"]):
        return "LOGISTICS_QUERY"
    if "订单" in text or re.search(r"ord-?\d+", text, re.IGNORECASE):
        return "ORDER_QUERY"
    if any(keyword in text for keyword in ["推荐", "商品", "买什么", "预算", "对比"]):
        return "PRODUCT_SEARCH"
    return "KNOWLEDGE_QA"

