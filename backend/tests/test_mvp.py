from __future__ import annotations

import os
import asyncio
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage


TEST_DB = Path(__file__).resolve().parents[1] / "data" / "test_customer_service.db"
if TEST_DB.exists():
    TEST_DB.unlink()
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB.as_posix()}"
os.environ["LLM_MODE"] = "mock"

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from app.agent.router import route_intent  # noqa: E402
from app.llm.gateway import ModelGateway  # noqa: E402
from app.rag.service import Citation  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as test_client:
        yield test_client


def login(client: TestClient, username: str, password: str) -> dict[str, str]:
    response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def new_conversation(client: TestClient, headers: dict[str, str]) -> str:
    response = client.post("/api/v1/conversations", headers=headers, json={"title": "新会话"})
    assert response.status_code == 200
    return response.json()["id"]


def send(client: TestClient, headers: dict[str, str], conversation_id: str, content: str):
    response = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=headers,
        json={"content": content},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_health_and_demo_login(client: TestClient):
    assert client.get("/api/health").json() == {"status": "ok", "llm_mode": "mock", "rag": "llamaindex"}
    accounts = client.get("/api/v1/demo/accounts").json()
    assert {item["username"] for item in accounts} == {"user_001", "user_002", "admin_001"}
    assert login(client, "user_001", "demo123")


def test_rag_answer_contains_citations(client: TestClient):
    headers = login(client, "user_001", "demo123")
    conversation_id = new_conversation(client, headers)
    result = send(client, headers, conversation_id, "耳机支持防水吗？")
    assert result["intent"] == "KNOWLEDGE_QA"
    assert result["citations"]
    assert any("earbuds-guide" in item["title"] for item in result["citations"])
    assert result["tools"][0]["name"] == "knowledge_search"


def test_product_search_filters_chinese_category_and_budget(client: TestClient):
    headers = login(client, "user_001", "demo123")
    conversation_id = new_conversation(client, headers)
    result = send(client, headers, conversation_id, "预算400元，帮我推荐一款耳机")

    assert result["intent"] == "PRODUCT_SEARCH"
    content = result["message"]["content"]
    assert "星澜 X1 蓝牙耳机" in content
    assert "青轴 K87 机械键盘" not in content
    assert "轻羽 M3 无线鼠标" not in content
    assert "告诉我预算" not in content
    assert "符合你的预算要求" in content

    no_match = send(client, headers, conversation_id, "预算200元，推荐一款耳机")
    no_match_content = no_match["message"]["content"]
    assert "没有价格不超过 ¥200.00 的耳机" in no_match_content
    assert "星澜 X1 蓝牙耳机" not in no_match_content
    assert "不会推荐超出预算" in no_match_content


def test_logistics_uses_owned_order(client: TestClient):
    headers = login(client, "user_001", "demo123")
    conversation_id = new_conversation(client, headers)
    result = send(client, headers, conversation_id, "我的耳机到哪里了？")
    assert result["intent"] == "LOGISTICS_QUERY"
    assert "ORD-10001" in result["message"]["content"]
    assert "上海分拨中心" in result["message"]["content"]
    assert result["tools"][0]["name"] == "get_logistics"


def test_refund_uses_the_latest_order_from_this_conversation(client: TestClient):
    headers = login(client, "user_001", "demo123")
    conversation_id = new_conversation(client, headers)

    viewed = send(client, headers, conversation_id, "查看 ORD-10001")
    assert "ORD-10001" in viewed["message"]["content"]

    follow_up = send(client, headers, conversation_id, "我想申请退款")
    assert "请先告诉我要为哪个订单申请退款" not in follow_up["message"]["content"]
    assert "ORD-10001" in follow_up["message"]["content"]
    assert "运输中" in follow_up["message"]["content"]


def test_refund_policy_question_stays_in_knowledge_qa(client: TestClient):
    headers = login(client, "user_001", "demo123")
    conversation_id = new_conversation(client, headers)

    result = send(client, headers, conversation_id, "如果进水了还可以退款吗")
    assert result["intent"] == "KNOWLEDGE_QA"
    assert result["tools"][0]["name"] == "knowledge_search"
    assert all(tool["name"] != "check_refund_eligibility" for tool in result["tools"])


def test_seven_day_return_request_routes_to_business_workflow(client: TestClient):
    assert route_intent("发起七天无理由退货申请", None, {}) == "REFUND_APPLY"
    assert route_intent("我要为 ORD-10002 发起七天无理由退货申请", None, {}) == "REFUND_APPLY"
    assert route_intent("如何发起七天无理由退货申请", None, {}) == "KNOWLEDGE_QA"

    headers = login(client, "user_001", "demo123")
    conversation_id = new_conversation(client, headers)
    result = send(client, headers, conversation_id, "我要为 ORD-10002 发起七天无理由退货申请")
    assert result["intent"] == "REFUND_APPLY"
    assert "请确认" in result["message"]["content"]
    assert result["tools"][0]["name"] == "check_refund_eligibility"
    assert client.get("/api/v1/refunds", headers=headers).json() == []


def test_cross_user_order_is_blocked(client: TestClient):
    headers = login(client, "user_001", "demo123")
    conversation_id = new_conversation(client, headers)
    result = send(client, headers, conversation_id, "查看 ORD-20001")
    assert "不属于当前账号" in result["message"]["content"]
    assert result["tools"][0]["status"] == "blocked"


def test_refund_requires_reason_and_confirmation(client: TestClient):
    headers = login(client, "user_001", "demo123")
    conversation_id = new_conversation(client, headers)

    first = send(client, headers, conversation_id, "我要为键盘申请退款")
    assert "请说明退款原因" in first["message"]["content"]

    premature_confirmation = send(client, headers, conversation_id, "确认退款")
    assert "请先说明退款原因" in premature_confirmation["message"]["content"]

    reason = send(client, headers, conversation_id, "商品质量有问题")
    assert "请确认" in reason["message"]["content"]
    assert "确认退款" in reason["suggestions"]

    messages_before = client.get(
        f"/api/v1/conversations/{conversation_id}/messages", headers=headers
    ).json()
    assert not any("退款单号" in item["content"] for item in messages_before)

    second = send(client, headers, conversation_id, "确认退款")
    assert "退款单号" in second["message"]["content"]
    assert second["tools"][0]["name"] == "create_refund"

    third = send(client, headers, new_conversation(client, headers), "键盘质量有问题，我要退款")
    assert "已有退款申请" in third["message"]["content"]

    refunds = client.get("/api/v1/refunds", headers=headers)
    assert refunds.status_code == 200
    refund = next(item for item in refunds.json() if item["order_no"] == "ORD-10002")
    assert refund["status"] == "SUBMITTED"

    admin_headers = login(client, "admin_001", "admin123")
    reviewed = client.post(
        f"/api/v1/admin/refunds/{refund['id']}/review",
        headers=admin_headers,
        json={"action": "APPROVE", "note": "演示审核通过"},
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["status"] == "APPROVED"

    duplicate_review = client.post(
        f"/api/v1/admin/refunds/{refund['id']}/review",
        headers=admin_headers,
        json={"action": "REJECT", "note": "重复审核"},
    )
    assert duplicate_review.status_code == 409

    refreshed_refunds = client.get("/api/v1/refunds", headers=headers).json()
    assert next(item for item in refreshed_refunds if item["id"] == refund["id"])["status"] == "APPROVED"
    refreshed_orders = client.get("/api/v1/orders", headers=headers).json()
    assert next(item for item in refreshed_orders if item["order_no"] == "ORD-10002")["status"] == "REFUNDED"


def test_refund_remembers_it_is_waiting_for_an_order(client: TestClient):
    headers = login(client, "user_001", "demo123")
    conversation_id = new_conversation(client, headers)

    first = send(client, headers, conversation_id, "我想申请退款")
    assert "哪个订单" in first["message"]["content"]

    second = send(client, headers, conversation_id, "ORD-10003")
    assert second["intent"] == "REFUND_APPLY"
    assert "暂时不能" in second["message"]["content"]


def test_model_receives_only_the_latest_five_history_messages():
    class RecordingModel:
        def __init__(self):
            self.messages = []

        async def ainvoke(self, messages):
            self.messages = messages
            return type("Response", (), {"content": "测试回答 [1]"})()

    gateway = ModelGateway()
    recording_model = RecordingModel()
    gateway.model = recording_model
    history = [
        {"role": "user" if index % 2 == 0 else "assistant", "content": f"历史消息 {index}"}
        for index in range(7)
    ]
    citation = Citation(title="测试资料", section=None, excerpt="退款需要满足条件。", score=1.0)

    result = asyncio.run(gateway.answer_with_context("那需要多久？", [citation], history))

    assert result == "测试回答 [1]"
    carried_history = recording_model.messages[1:-1]
    assert len(carried_history) == 5
    assert isinstance(carried_history[0], HumanMessage)
    assert isinstance(carried_history[1], AIMessage)
    assert carried_history[0].content == "历史消息 2"
    assert recording_model.messages[-1].content.startswith("用户当前问题：那需要多久？")

    vision_model = RecordingModel()
    gateway.vision_model = vision_model
    image_data = "data:image/png;base64,iVBORw0KGgo="
    asyncio.run(gateway.answer_with_context("这是什么问题？", [citation], history, image_data))
    current_message = vision_model.messages[-1]
    assert isinstance(current_message, HumanMessage)
    assert current_message.content[1]["image_url"]["url"] == image_data


def test_image_message_is_saved_as_an_attachment(client: TestClient):
    headers = login(client, "user_002", "demo123")
    conversation_id = new_conversation(client, headers)
    image_data = "data:image/png;base64,iVBORw0KGgo="

    response = client.post(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=headers,
        json={"content": "看看这个商品", "image_name": "product.png", "image_data": image_data},
    )
    assert response.status_code == 200, response.text

    messages = client.get(
        f"/api/v1/conversations/{conversation_id}/messages", headers=headers
    ).json()
    assert messages[0]["metadata_json"]["attachment"] == {
        "name": "product.png",
        "data_url": image_data,
    }


def test_ticket_handoff_and_admin_dashboard(client: TestClient):
    user_headers = login(client, "user_001", "demo123")
    conversation_id = new_conversation(client, user_headers)
    ticket = send(client, user_headers, conversation_id, "耳机物流一直没更新，帮我创建投诉工单")
    assert "工单" in ticket["message"]["content"]
    handoff = send(client, user_headers, conversation_id, "转人工")
    assert "人工接管队列" in handoff["message"]["content"]

    admin_headers = login(client, "admin_001", "admin123")
    dashboard = client.get("/api/v1/admin/dashboard", headers=admin_headers)
    assert dashboard.status_code == 200
    assert dashboard.json()["tickets"] >= 1
    assert dashboard.json()["handoffs"] >= 1
    audit = client.get("/api/v1/admin/audit", headers=admin_headers)
    assert audit.status_code == 200
    assert any(item["event_type"] == "SECURITY_ORDER_ACCESS_DENIED" for item in audit.json())


def test_admin_can_claim_reply_and_release_customer_conversation(client: TestClient):
    user_headers = login(client, "user_002", "demo123")
    admin_headers = login(client, "admin_001", "admin123")
    conversation_id = new_conversation(client, user_headers)
    send(client, user_headers, conversation_id, "我的显示器有问题，需要人工处理")

    inbox = client.get("/api/v1/admin/conversations", headers=admin_headers)
    assert inbox.status_code == 200
    conversation = next(item for item in inbox.json() if item["id"] == conversation_id)
    assert conversation["user_username"] == "user_002"
    assert conversation["last_message"]

    admin_messages = client.get(
        f"/api/v1/admin/conversations/{conversation_id}/messages",
        headers=admin_headers,
    )
    assert admin_messages.status_code == 200
    assert any(item["role"] == "user" for item in admin_messages.json())

    claimed = client.post(
        f"/api/v1/admin/conversations/{conversation_id}/claim",
        headers=admin_headers,
    )
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["status"] == "HUMAN"
    assert claimed.json()["handoff_status"] == "ASSIGNED"

    customer_message = send(client, user_headers, conversation_id, "好的，请帮我看看")
    assert customer_message["intent"] == "HUMAN_HANDOFF"
    assert customer_message["message"] is None

    reply = client.post(
        f"/api/v1/admin/conversations/{conversation_id}/messages",
        headers=admin_headers,
        json={"content": "您好，我是人工客服，已经看到您的问题。"},
    )
    assert reply.status_code == 200, reply.text
    assert reply.json()["metadata_json"]["sender_type"] == "human"
    assert reply.json()["metadata_json"]["sender_name"] == "演示管理员"

    customer_messages = client.get(
        f"/api/v1/conversations/{conversation_id}/messages",
        headers=user_headers,
    )
    assert customer_messages.status_code == 200
    assert any(
        item["metadata_json"].get("sender_type") == "human"
        for item in customer_messages.json()
    )

    released = client.post(
        f"/api/v1/admin/conversations/{conversation_id}/release",
        headers=admin_headers,
    )
    assert released.status_code == 200
    assert released.json()["status"] == "ACTIVE"
    assert released.json()["handoff_status"] is None

    audit = client.get("/api/v1/admin/audit", headers=admin_headers).json()
    event_types = {item["event_type"] for item in audit if item["conversation_id"] == conversation_id}
    assert {"CONVERSATION_CLAIMED", "HUMAN_MESSAGE_SENT", "HUMAN_MESSAGE_RECEIVED", "CONVERSATION_RELEASED"} <= event_types
