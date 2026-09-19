from __future__ import annotations

import re
from pathlib import Path
from uuid import uuid4

import pymupdf
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from ..agent.graph import CustomerServiceGraph
from ..core.database import get_db
from ..core.security import create_token, get_current_user, require_admin, verify_password
from ..llm.gateway import ModelGateway
from ..models import AuditLog, Conversation, HandoffRequest, Message, Order, Product, RefundRequest, User, utcnow
from ..providers.mock_business import BusinessError, dashboard_counts
from ..rag.service import KnowledgeService
from ..schemas import (
    ChatResponse,
    ConversationCreate,
    ConversationView,
    DashboardView,
    LoginRequest,
    LoginResponse,
    MessageCreate,
    MessageView,
    AdminConversationView,
    OrderView,
    ProductView,
    RefundReviewRequest,
    RefundView,
    UserView,
)


CONTEXT_MESSAGE_LIMIT = 5


def build_router(knowledge: KnowledgeService, model: ModelGateway) -> APIRouter:
    router = APIRouter(prefix="/api/v1")

    @router.get("/demo/accounts")
    def demo_accounts() -> list[dict[str, str]]:
        return [
            {"username": "user_001", "password": "demo123", "label": "用户 A · 林晓"},
            {"username": "user_002", "password": "demo123", "label": "用户 B · 周然"},
            {"username": "admin_001", "password": "admin123", "label": "管理员"},
        ]

    @router.post("/auth/login", response_model=LoginResponse)
    def login(payload: LoginRequest, db: Session = Depends(get_db)) -> LoginResponse:
        user = db.scalar(select(User).where(User.username == payload.username, User.active.is_(True)))
        if user is None or not verify_password(payload.password, user.password_hash):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="账号或密码错误")
        return LoginResponse(access_token=create_token(user), user=UserView.model_validate(user))

    @router.get("/auth/me", response_model=UserView)
    def me(user: User = Depends(get_current_user)) -> User:
        return user

    @router.get("/products", response_model=list[ProductView])
    def products(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[Product]:
        return list(db.scalars(select(Product).order_by(Product.price_cents)))

    @router.get("/orders", response_model=list[OrderView])
    def orders(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[OrderView]:
        rows = list(
            db.scalars(
                select(Order)
                .options(joinedload(Order.product))
                .where(Order.user_id == user.id)
                .order_by(Order.created_at.desc())
            )
        )
        return [
            OrderView(
                order_no=row.order_no,
                product_name=row.product.name,
                quantity=row.quantity,
                amount_cents=row.amount_cents,
                status=row.status,
                created_at=row.created_at,
            )
            for row in rows
        ]

    @router.get("/refunds", response_model=list[RefundView])
    def refunds(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[dict]:
        rows = list(
            db.scalars(
                select(RefundRequest)
                .where(RefundRequest.user_id == user.id)
                .order_by(RefundRequest.created_at.desc())
            )
        )
        return [_refund_view(db, row) for row in rows]

    @router.post("/conversations", response_model=ConversationView)
    def create_conversation(
        payload: ConversationCreate,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> Conversation:
        conversation = Conversation(user_id=user.id, title=payload.title.strip() or "新会话")
        db.add(conversation)
        db.commit()
        db.refresh(conversation)
        return conversation

    @router.get("/conversations", response_model=list[ConversationView])
    def conversations(
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[Conversation]:
        return list(
            db.scalars(
                select(Conversation)
                .where(Conversation.user_id == user.id)
                .order_by(Conversation.updated_at.desc())
            )
        )

    @router.get("/conversations/{conversation_id}/messages", response_model=list[MessageView])
    def messages(
        conversation_id: str,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> list[Message]:
        _owned_conversation(db, conversation_id, user.id)
        return list(
            db.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at)
            )
        )

    @router.post("/conversations/{conversation_id}/messages", response_model=ChatResponse)
    async def send_message(
        conversation_id: str,
        payload: MessageCreate,
        user: User = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> ChatResponse:
        # 请求入口：先校验当前用户只能访问自己的会话。
        conversation = _owned_conversation(db, conversation_id, user.id)

        # 读取最近消息，作为大模型理解追问的短期上下文。
        recent_messages = list(
            db.scalars(
                select(Message)
                .where(Message.conversation_id == conversation.id)
                .order_by(Message.created_at.desc())
                .limit(CONTEXT_MESSAGE_LIMIT)
            )
        )
        conversation_history = []
        for message in reversed(recent_messages):
            if message.role not in {"user", "assistant"}:
                continue
            content = message.content.strip()
            attachment = (message.metadata_json or {}).get("attachment")
            if attachment:
                image_marker = f"[用户发送图片：{attachment.get('name', '图片')}]"
                content = f"{content}\n{image_marker}".strip()
            if content:
                conversation_history.append({"role": message.role, "content": content})

        # 当前消息先持久化，图片以附件元数据保存。
        user_message = Message(conversation_id=conversation.id, role="user", content=payload.content)
        if payload.image_data:
            user_message.metadata_json = {
                "attachment": {
                    "name": payload.image_name or "图片",
                    "data_url": payload.image_data,
                }
            }
        db.add(user_message)
        conversation.updated_at = utcnow()
        if conversation.title == "新会话":
            conversation.title = payload.content[:28] or "图片咨询"
        db.commit()

        # 人工客服已接管时暂停 AI 回复，避免人工与 AI 同时回答。
        active_handoff = _active_handoff(db, conversation.id)
        if conversation.status == "HUMAN" and active_handoff and active_handoff.status == "ASSIGNED":
            _record_admin_audit(
                db,
                user_id=user.id,
                conversation_id=conversation.id,
                event_type="HUMAN_MESSAGE_RECEIVED",
                payload={"message_id": user_message.id},
            )
            db.commit()
            return ChatResponse(message=None, intent="HUMAN_HANDOFF", suggestions=[])

        try:
            # 将消息、最近上下文和图片交给 LangGraph 工作流处理。
            result = await CustomerServiceGraph(db, conversation, knowledge, model).run(
                payload.content,
                conversation_history,
                payload.image_data,
            )
        except BusinessError as exc:
            result = {
                "intent": conversation.active_intent or "BUSINESS_ERROR",
                "content": exc.message,
                "tools": [{"name": "business_guard", "status": "blocked", "summary": exc.code}],
                "suggestions": ["查看我的订单", "转人工"],
            }

        # 保存回答及意图、引用、工具轨迹，供前端展示和后续审计。
        metadata = {
            "intent": result.get("intent", "UNKNOWN"),
            "citations": result.get("citations", []),
            "tools": result.get("tools", []),
            "suggestions": result.get("suggestions", []),
        }
        assistant = Message(
            conversation_id=conversation.id,
            role="assistant",
            content=result.get("content", "暂时无法处理这个问题。"),
            metadata_json=metadata,
        )
        db.add(assistant)
        db.commit()
        db.refresh(assistant)
        return ChatResponse(
            message=MessageView.model_validate(assistant),
            intent=metadata["intent"],
            citations=metadata["citations"],
            tools=metadata["tools"],
            suggestions=metadata["suggestions"],
        )

    @router.get("/admin/conversations", response_model=list[AdminConversationView])
    def admin_conversations(
        _: User = Depends(require_admin),
        db: Session = Depends(get_db),
    ) -> list[dict]:
        rows = list(
            db.scalars(
                select(Conversation)
                .join(User, Conversation.user_id == User.id)
                .where(User.role == "CUSTOMER")
                .order_by(Conversation.updated_at.desc())
            )
        )
        return [_admin_conversation_view(db, conversation) for conversation in rows]

    @router.get("/admin/conversations/{conversation_id}/messages", response_model=list[MessageView])
    def admin_messages(
        conversation_id: str,
        _: User = Depends(require_admin),
        db: Session = Depends(get_db),
    ) -> list[Message]:
        _admin_conversation(db, conversation_id)
        return list(
            db.scalars(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at)
            )
        )

    @router.post("/admin/conversations/{conversation_id}/claim", response_model=AdminConversationView)
    def claim_conversation(
        conversation_id: str,
        admin: User = Depends(require_admin),
        db: Session = Depends(get_db),
    ) -> dict:
        conversation = _admin_conversation(db, conversation_id)
        handoff = _active_handoff(db, conversation.id)
        if handoff is None:
            handoff = HandoffRequest(
                conversation_id=conversation.id,
                user_id=conversation.user_id,
                summary="管理员主动接管会话",
                status="ASSIGNED",
            )
            db.add(handoff)
        else:
            handoff.status = "ASSIGNED"
        conversation.status = "HUMAN"
        conversation.active_intent = None
        conversation.state_data = {}
        _record_admin_audit(
            db,
            user_id=admin.id,
            conversation_id=conversation.id,
            event_type="CONVERSATION_CLAIMED",
            payload={"handoff_id": handoff.id},
        )
        db.commit()
        return _admin_conversation_view(db, conversation)

    @router.post("/admin/conversations/{conversation_id}/release", response_model=AdminConversationView)
    def release_conversation(
        conversation_id: str,
        admin: User = Depends(require_admin),
        db: Session = Depends(get_db),
    ) -> dict:
        conversation = _admin_conversation(db, conversation_id)
        handoff = _active_handoff(db, conversation.id)
        if handoff is not None:
            handoff.status = "RESOLVED"
        conversation.status = "ACTIVE"
        _record_admin_audit(
            db,
            user_id=admin.id,
            conversation_id=conversation.id,
            event_type="CONVERSATION_RELEASED",
            payload={"handoff_id": handoff.id if handoff else None},
        )
        db.commit()
        return _admin_conversation_view(db, conversation)

    @router.post("/admin/conversations/{conversation_id}/messages", response_model=MessageView)
    def admin_send_message(
        conversation_id: str,
        payload: MessageCreate,
        admin: User = Depends(require_admin),
        db: Session = Depends(get_db),
    ) -> Message:
        conversation = _admin_conversation(db, conversation_id)
        handoff = _active_handoff(db, conversation.id)
        if conversation.status != "HUMAN" or handoff is None or handoff.status != "ASSIGNED":
            raise HTTPException(status_code=409, detail="请先接管该会话")
        metadata: dict = {"sender_type": "human", "sender_name": admin.display_name}
        if payload.image_data:
            metadata["attachment"] = {
                "name": payload.image_name or "图片",
                "data_url": payload.image_data,
            }
        message = Message(conversation_id=conversation.id, role="assistant", content=payload.content, metadata_json=metadata)
        db.add(message)
        conversation.updated_at = utcnow()
        _record_admin_audit(
            db,
            user_id=admin.id,
            conversation_id=conversation.id,
            event_type="HUMAN_MESSAGE_SENT",
            payload={"content_length": len(payload.content), "has_image": bool(payload.image_data)},
        )
        db.commit()
        db.refresh(message)
        return message

    @router.get("/admin/refunds", response_model=list[RefundView])
    def admin_refunds(
        _: User = Depends(require_admin),
        db: Session = Depends(get_db),
    ) -> list[dict]:
        rows = list(db.scalars(select(RefundRequest).order_by(RefundRequest.created_at.desc())))
        return [_refund_view(db, row) for row in rows]

    @router.post("/admin/refunds/{refund_id}/review", response_model=RefundView)
    def review_refund(
        refund_id: str,
        payload: RefundReviewRequest,
        admin: User = Depends(require_admin),
        db: Session = Depends(get_db),
    ) -> dict:
        # 管理员只能审核待处理申请，防止重复批准或驳回。
        refund = db.get(RefundRequest, refund_id)
        if refund is None:
            raise HTTPException(status_code=404, detail="退款申请不存在")
        if refund.status != "SUBMITTED":
            raise HTTPException(status_code=409, detail="该退款申请已经审核，不能重复操作")

        order = db.get(Order, refund.order_id)
        refund.status = "APPROVED" if payload.action == "APPROVE" else "REJECTED"
        if payload.action == "APPROVE" and order is not None:
            order.status = "REFUNDED"

        # 审核结果写入最近会话，用户端可以直接收到处理通知。
        conversation = db.scalar(
            select(Conversation)
            .where(Conversation.user_id == refund.user_id)
            .order_by(Conversation.updated_at.desc())
        )
        action_text = "已批准" if payload.action == "APPROVE" else "已驳回"
        if conversation is not None:
            notification = Message(
                conversation_id=conversation.id,
                role="assistant",
                content=(
                    f"您的模拟退款申请 {refund.refund_no} {action_text}。"
                    + (f"\n审核备注：{payload.note.strip()}" if payload.note.strip() else "")
                ),
                metadata_json={
                    "sender_type": "human",
                    "sender_name": admin.display_name,
                    "refund_no": refund.refund_no,
                    "refund_status": refund.status,
                },
            )
            db.add(notification)
            conversation.updated_at = utcnow()

        # 管理员的审核动作同时写入审计日志。
        _record_admin_audit(
            db,
            user_id=admin.id,
            conversation_id=conversation.id if conversation else None,
            event_type="REFUND_APPROVED" if payload.action == "APPROVE" else "REFUND_REJECTED",
            payload={"refund_no": refund.refund_no, "note": payload.note.strip()},
        )
        db.commit()
        return _refund_view(db, refund)

    @router.get("/admin/dashboard", response_model=DashboardView)
    def dashboard(_: User = Depends(require_admin), db: Session = Depends(get_db)) -> dict[str, int]:
        return dashboard_counts(db)

    @router.get("/admin/audit")
    def audit_logs(
        _: User = Depends(require_admin),
        db: Session = Depends(get_db),
    ) -> list[dict]:
        rows = list(db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(100)))
        return [
            {
                "id": row.id,
                "event_type": row.event_type,
                "payload": row.payload,
                "user_id": row.user_id,
                "conversation_id": row.conversation_id,
                "created_at": row.created_at,
            }
            for row in rows
        ]

    @router.get("/admin/knowledge")
    def knowledge_documents(_: User = Depends(require_admin)) -> list[dict[str, str | int]]:
        return [
            {"name": path.name, "title": path.stem, "size": path.stat().st_size, "status": "READY"}
            for path in sorted(knowledge.knowledge_dir.glob("*.md"))
        ]

    @router.post("/admin/knowledge", status_code=status.HTTP_201_CREATED)
    async def upload_knowledge(
        file: UploadFile = File(...),
        _: User = Depends(require_admin),
    ) -> dict[str, str | int]:
        filename = Path(file.filename or "document.txt").name
        suffix = Path(filename).suffix.lower()
        if suffix not in {".md", ".txt", ".pdf"}:
            raise HTTPException(status_code=400, detail="仅支持 PDF、Markdown 和 TXT 文档")
        content = await file.read()
        if not content or len(content) > 10 * 1024 * 1024:
            raise HTTPException(status_code=400, detail="文件不能为空且不能超过 10MB")
        try:
            if suffix == ".pdf":
                document = pymupdf.open(stream=content, filetype="pdf")
                text = "\n\n".join(page.get_text("text") for page in document)
                document.close()
            else:
                text = content.decode("utf-8")
        except (UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="文档解析失败，请确认文件内容有效") from exc
        if not text.strip():
            raise HTTPException(status_code=400, detail="文档中没有可索引的文字")
        safe_stem = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", Path(filename).stem).strip("-") or "document"
        stored_name = f"{safe_stem}-{uuid4().hex[:8]}.md"
        target = knowledge.knowledge_dir / stored_name
        target.write_text(f"# {Path(filename).stem}\n\n{text.strip()}\n", encoding="utf-8")
        knowledge.initialize()
        return {"name": stored_name, "title": Path(filename).stem, "size": target.stat().st_size, "status": "READY"}

    @router.delete("/admin/knowledge/{name}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_knowledge(name: str, _: User = Depends(require_admin)) -> None:
        if Path(name).name != name:
            raise HTTPException(status_code=400, detail="文档名称无效")
        target = knowledge.knowledge_dir / name
        if not target.exists() or target.suffix != ".md":
            raise HTTPException(status_code=404, detail="知识文档不存在")
        target.unlink()
        knowledge.initialize()

    @router.get("/admin/knowledge/search")
    def search_knowledge(q: str, _: User = Depends(require_admin)) -> list[dict]:
        return [item.__dict__ for item in knowledge.retrieve(q)]

    return router


def _owned_conversation(db: Session, conversation_id: str, user_id: str) -> Conversation:
    conversation = db.scalar(
        select(Conversation).where(Conversation.id == conversation_id, Conversation.user_id == user_id)
    )
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="会话不存在")
    return conversation


def _admin_conversation(db: Session, conversation_id: str) -> Conversation:
    conversation = db.scalar(
        select(Conversation)
        .join(User, Conversation.user_id == User.id)
        .where(Conversation.id == conversation_id, User.role == "CUSTOMER")
    )
    if conversation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="客户会话不存在")
    return conversation


def _active_handoff(db: Session, conversation_id: str) -> HandoffRequest | None:
    return db.scalar(
        select(HandoffRequest)
        .where(
            HandoffRequest.conversation_id == conversation_id,
            HandoffRequest.status.in_(["WAITING", "ASSIGNED", "ACTIVE"]),
        )
        .order_by(HandoffRequest.created_at.desc())
    )


def _record_admin_audit(
    db: Session,
    *,
    user_id: str,
    conversation_id: str | None,
    event_type: str,
    payload: dict,
) -> None:
    db.add(
        AuditLog(
            user_id=user_id,
            conversation_id=conversation_id,
            event_type=event_type,
            payload=payload,
        )
    )


def _admin_conversation_view(db: Session, conversation: Conversation) -> dict:
    user = db.get(User, conversation.user_id)
    latest = db.scalar(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.desc())
    )
    handoff = _active_handoff(db, conversation.id)
    return {
        "id": conversation.id,
        "title": conversation.title,
        "status": conversation.status,
        "active_intent": conversation.active_intent,
        "user_id": conversation.user_id,
        "user_display_name": user.display_name if user else "未知用户",
        "user_username": user.username if user else "unknown",
        "last_message": latest.content if latest else "暂无消息",
        "last_message_role": latest.role if latest else None,
        "last_message_at": latest.created_at if latest else None,
        "handoff_status": handoff.status if handoff else None,
        "created_at": conversation.created_at,
        "updated_at": conversation.updated_at,
    }


def _refund_view(db: Session, refund: RefundRequest) -> dict:
    order = db.get(Order, refund.order_id)
    product = db.get(Product, order.product_id) if order else None
    user = db.get(User, refund.user_id)
    return {
        "id": refund.id,
        "refund_no": refund.refund_no,
        "order_no": order.order_no if order else "unknown",
        "product_name": product.name if product else "未知商品",
        "user_id": refund.user_id,
        "user_display_name": user.display_name if user else "未知用户",
        "user_username": user.username if user else "unknown",
        "reason": refund.reason,
        "amount_cents": refund.amount_cents,
        "status": refund.status,
        "created_at": refund.created_at,
    }
