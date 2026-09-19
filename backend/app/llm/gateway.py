from __future__ import annotations

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from ..core.config import settings
from ..rag.service import Citation


class ModelGateway:
    def __init__(self) -> None:
        # 通过 OpenAI 兼容协议统一适配百炼文本模型和视觉模型。
        self.mode = settings.llm_mode
        self.model: ChatOpenAI | None = None
        self.vision_model: ChatOpenAI | None = None
        if self.mode != "mock" and settings.llm_api_key and settings.llm_chat_model:
            self.model = ChatOpenAI(
                api_key=settings.llm_api_key,
                base_url=settings.llm_base_url or None,
                model=settings.llm_chat_model,
                temperature=0.2,
                timeout=25,
            )
            if settings.llm_vision_model:
                self.vision_model = ChatOpenAI(
                    api_key=settings.llm_api_key,
                    base_url=settings.llm_base_url or None,
                    model=settings.llm_vision_model,
                    temperature=0.2,
                    timeout=25,
                )

    async def answer_with_context(
        self,
        question: str,
        citations: list[Citation],
        conversation_history: list[dict[str, str]] | None = None,
        image_data: str | None = None,
    ) -> str:
        if not citations and not image_data:
            return "现有知识资料中没有足够依据回答这个问题。你可以换一种说法，或者让我为你创建人工处理请求。"
        context = "\n\n".join(f"[{i + 1}] {item.excerpt}" for i, item in enumerate(citations))
        active_model = self.vision_model if image_data and self.vision_model else self.model
        if active_model is None:
            if citations:
                return self._mock_answer(question, citations)
            return "当前模型未配置图片理解能力，请先配置视觉模型后再发送图片。"
        # System Prompt 约束模型只基于资料回答，不能自行声明业务操作成功。
        messages = [
            SystemMessage(
                content=(
                    "你是智能客服。只能根据知识资料、用户图片和最近对话回答，不得虚构政策、价格、库存或承诺。"
                    "收到图片时先描述图片中明确可见的事实，再结合知识资料给出建议；不能仅凭图片执行退款或其他业务操作。"
                    "知识问答节点只能解释规则，不得声称已经创建、提交、发起或完成退款、退货、工单等业务操作；"
                    "只有后端业务工具返回成功结果后，系统才能告知用户操作已经完成。"
                    "结合最近对话理解用户追问，回答简洁清楚，并在对应句末标注引用编号，例如[1]。"
                    "资料不足时明确说明。"
                )
            )
        ]
        # 仅携带最近 5 条消息，并限制单条长度以控制 Token 和上下文干扰。
        for item in (conversation_history or [])[-5:]:
            content = str(item.get("content") or "").strip()[:1000]
            if not content:
                continue
            if item.get("role") == "user":
                messages.append(HumanMessage(content=content))
            elif item.get("role") == "assistant":
                messages.append(AIMessage(content=content))
        prompt = f"用户当前问题：{question or '请分析这张图片，并结合资料给出客服建议。'}\n\n可用资料：\n{context or '暂无可用知识资料，请明确说明依据不足。'}"
        if image_data:
            # 图片咨询使用多模态消息格式，并优先选择视觉模型。
            messages.append(
                HumanMessage(
                    content=[
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": image_data}},
                    ]
                )
            )
        else:
            messages.append(HumanMessage(content=prompt))
        # 真正发起模型请求并返回自然语言回答。
        response = await active_model.ainvoke(messages)
        return str(response.content)

    @staticmethod
    def _mock_answer(question: str, citations: list[Citation]) -> str:
        excerpt = citations[0].excerpt
        cleaned = " ".join(line.strip("# ") for line in excerpt.splitlines() if line.strip())
        if len(cleaned) > 190:
            cleaned = cleaned[:190].rstrip("，。；; ") + "。"
        return f"根据当前知识资料：{cleaned} [1]"
