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
    # 未完成的退款流程优先继续，避免用户补充原因时被路由到其他节点。
    if active_intent == "REFUND_APPLY" and state_data.get("refund"):
        return "REFUND_APPLY"
    if any(keyword in text for keyword in ["人工", "真人", "转客服", "客服人员"]):
        return "HUMAN_HANDOFF"
    if any(keyword in text for keyword in ["投诉", "工单", "服务太差", "物流异常", "一直没更新"]):
        return "TICKET_CREATE"
    # 只有明确的退款执行意图才进入写操作流程。
    if _is_refund_action(text):
        return "REFUND_APPLY"
    if any(keyword in text for keyword in ["物流", "快递", "到哪", "送到", "配送"]):
        return "LOGISTICS_QUERY"
    if "订单" in text or re.search(r"ord-?\d+", text, re.IGNORECASE):
        return "ORDER_QUERY"
    if any(keyword in text for keyword in ["推荐", "商品", "买什么", "预算", "对比"]):
        return "PRODUCT_SEARCH"
    return "KNOWLEDGE_QA"


def _is_refund_action(text: str) -> bool:
    """区分退款政策咨询与真正的退款申请。"""
    policy_markers = ["如何", "怎么", "怎样", "流程", "条件", "规则", "可以吗", "能否", "是否"]
    strong_action_markers = ["帮我", "请为我", "替我", "立即申请", "现在申请"]
    if any(marker in text for marker in policy_markers) and not any(
        marker in text for marker in strong_action_markers
    ):
        return False

    action_keywords = [
        "申请退款",
        "申请退货",
        "我要退款",
        "我要退货",
        "帮我退款",
        "帮我退货",
        "提交退款",
        "提交退货",
        "发起退款",
        "发起退货",
        "创建退款",
        "创建退货",
        "办理退款",
        "办理退货",
        "退掉",
        "不要了",
    ]
    if any(keyword in text for keyword in action_keywords):
        return True
    return bool(
        re.search(r"(申请|提交|发起|创建|办理|我要|我想|需要).{0,12}(退款|退货)", text)
        or re.search(r"(退款|退货).{0,8}(申请|单)", text)
    )
