# 智能客服验证平台开发设计文档

> 文档版本：v0.2（已确认）  
> 对应 PRD：v0.1  
> 状态：技术方案已确认，进入实施

## 1. 技术目标

本项目使用 Python 构建核心服务，提供一套可独立运行的智能客服 MVP。开发阶段无需真实电商接口，通过 Mock Provider 模拟商品、订单、物流、退款和工单；未来接入真实系统时，通过实现相同 Provider 接口完成替换。

技术目标：

- AI 编排与业务系统解耦。
- 无模型密钥也可开发、自动测试和演示确定性流程。
- 关键业务规则由 Python 后端执行，不交给模型自由决定。
- 支持可替换的大模型和向量存储。
- 具备权限、幂等、审计、异常注入和自动化评测能力。

## 2. 技术选型

| 层级 | 技术 | 说明 |
|---|---|---|
| Web 前端 | Vue 3、TypeScript、Vite | 用户聊天端与管理端 |
| UI | 自定义轻量设计系统、Lucide Icons | 保持客服工作台简洁并减少组件库依赖 |
| API 服务 | Python 3.12、FastAPI | 异步接口、自动 OpenAPI 文档 |
| 数据校验 | Pydantic v2 | 请求、响应及模型结构化输出校验 |
| ORM | SQLAlchemy 2 | 数据访问 |
| 数据迁移 | Alembic | 数据库版本管理 |
| 主数据库 | PostgreSQL 16 | 业务数据、会话和审计 |
| 向量能力 | pgvector | MVP 避免额外向量数据库 |
| 缓存 | Redis | 会话热点、限流、幂等和任务状态 |
| 文档解析 | PyMuPDF、标准文本解析器 | PDF、TXT、Markdown |
| Agent 编排 | LangGraph | 显式工作流、状态持久化、中断恢复和人工接管 |
| RAG 框架 | LlamaIndex | 文档摄取、索引、检索和引用节点管理 |
| 模型接入 | LangChain Model Adapter + 自定义兼容层 | 支持多家 OpenAI 兼容模型服务 |
| 后台任务 | 初期使用 Redis 队列型任务组件 | 文档解析和批量评测 |
| 测试 | pytest、pytest-asyncio、Playwright | 单元、接口和端到端测试 |
| 代码质量 | Ruff、mypy | 格式、静态检查和类型检查 |
| 部署 | Docker Compose | API、Web、PostgreSQL、Redis |

框架边界：LangGraph 负责对话路由、工具调用、流程中断及恢复；LlamaIndex 负责知识文档摄取和检索。权限校验、订单归属、退款资格、操作确认、幂等控制和业务 Provider 使用原生 Python 实现，不把确定性业务规则交给模型或框架。

### 2.1 框架选型理由

- LangGraph 适合表达知识问答、订单查询、退款确认、失败重试和人工接管等有状态分支。
- LlamaIndex 提供标准化文档节点、索引和检索接口，便于后续替换 Embedding 或向量存储。
- LangChain 模型适配层用于兼容不同模型服务，不使用自由度过高的通用 Agent 代替业务状态机。
- 自定义 Provider 保持模拟业务与未来真实业务接口可替换，并提供框架外的安全边界。
- Mock 模式与框架使用相同节点和状态结构，确保无模型密钥时仍可测试完整工作流。

## 3. 系统架构

```text
┌──────────────────────────────────────────────┐
│ Vue Web                                      │
│ 用户聊天端 / 管理端 / 人工客服工作台        │
└───────────────────┬──────────────────────────┘
                    │ HTTP / SSE / WebSocket
┌───────────────────▼──────────────────────────┐
│ FastAPI                                      │
│ Auth / Chat / Knowledge / Admin / Handoff    │
├──────────────────────────────────────────────┤
│ LangGraph Conversation Workflow              │
│ Router / State / Interrupt / Guard / Tools   │
├──────────────┬──────────────┬────────────────┤
│ Model Adapter│ LlamaIndex   │ Tool Registry  │
└──────┬───────┴──────┬───────┴───────┬────────┘
       │              │               │
       ▼              ▼               ▼
 Model/Mock     PostgreSQL/pgvector   Business Providers
                                      ├─ Mock Product
                                      ├─ Mock Order
                                      ├─ Mock Logistics
                                      ├─ Mock Refund
                                      └─ Mock Ticket
```

### 3.1 关键边界

- `LangGraph Workflow` 决定当前流程，但不直接访问数据库表。
- `ToolRegistry` 只暴露白名单工具，并使用 Pydantic 校验参数。
- `BusinessProvider` 负责业务查询与写操作，统一做归属和状态校验。
- `LLMProvider` 仅负责模型通信，不拥有业务权限。
- `RAGService` 只返回当前知识空间中已启用的片段。
- 所有有副作用的工具在确认状态满足后才能执行。

## 4. 仓库结构

```text
customer-service/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── auth.py
│   │   │   ├── chat.py
│   │   │   ├── knowledge.py
│   │   │   ├── business.py
│   │   │   ├── handoff.py
│   │   │   └── admin.py
│   │   ├── core/
│   │   │   ├── config.py
│   │   │   ├── security.py
│   │   │   ├── errors.py
│   │   │   └── logging.py
│   │   ├── agent/
│   │   │   ├── orchestrator.py
│   │   │   ├── graph.py
│   │   │   ├── nodes.py
│   │   │   ├── state.py
│   │   │   ├── prompts.py
│   │   │   └── schemas.py
│   │   ├── llm/
│   │   │   ├── base.py
│   │   │   ├── compatible.py
│   │   │   └── mock.py
│   │   ├── rag/
│   │   │   ├── parser.py
│   │   │   ├── chunker.py
│   │   │   ├── llamaindex_service.py
│   │   │   ├── embeddings.py
│   │   │   ├── retriever.py
│   │   │   └── citations.py
│   │   ├── tools/
│   │   │   ├── registry.py
│   │   │   ├── product_tools.py
│   │   │   ├── order_tools.py
│   │   │   ├── refund_tools.py
│   │   │   └── ticket_tools.py
│   │   ├── providers/
│   │   │   ├── interfaces.py
│   │   │   └── mock/
│   │   ├── models/
│   │   ├── repositories/
│   │   ├── services/
│   │   └── main.py
│   ├── migrations/
│   ├── seeds/
│   ├── tests/
│   │   ├── unit/
│   │   ├── integration/
│   │   ├── security/
│   │   └── evaluation/
│   ├── pyproject.toml
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   ├── components/
│   │   ├── views/
│   │   ├── stores/
│   │   └── router/
│   ├── package.json
│   └── Dockerfile
├── docs/
├── compose.yaml
├── .env.example
├── PRD.md
├── DEVELOPMENT.md
└── README.md
```

## 5. 核心领域模型

### 5.1 主要数据表

| 表 | 关键字段 | 用途 |
|---|---|---|
| users | id, username, password_hash, role, status | 用户与管理员 |
| conversations | id, user_id, status, summary, active_task | 会话 |
| messages | id, conversation_id, role, content, metadata | 消息记录 |
| agent_states | conversation_id, intent, state, slots, version | 多轮任务状态 |
| knowledge_documents | id, name, type, status, checksum | 知识文档 |
| knowledge_chunks | id, document_id, content, embedding, metadata | 知识片段 |
| products | id, sku, name, category, price, stock, attributes | 模拟商品 |
| orders | id, order_no, user_id, status, amount | 模拟订单 |
| order_items | id, order_id, product_id, quantity, price | 订单明细 |
| logistics_events | id, order_id, status, occurred_at, description | 物流时间线 |
| refund_requests | id, refund_no, order_id, user_id, reason, status | 退款申请 |
| tickets | id, ticket_no, user_id, order_id, status, summary | 投诉/售后工单 |
| handoff_requests | id, conversation_id, status, assigned_to, summary | 人工接管 |
| tool_executions | id, conversation_id, tool, input, output, duration | 工具审计 |
| retrieval_logs | id, conversation_id, query, chunks, scores | 检索审计 |
| security_events | id, user_id, type, resource, detail | 安全事件 |
| mock_fault_rules | service, mode, delay_ms, enabled | 异常注入 |

### 5.2 金额与时间

- 金额使用数据库 `NUMERIC` 和 Python `Decimal`，不得使用浮点数。
- 数据库存储 UTC 时间，API 返回 ISO 8601，前端按本地时区展示。
- 订单号、退款号和工单号均为不可猜测或带校验的业务标识。

## 6. Provider 接口

业务层使用协议/抽象基类定义接口，Mock 与真实实现遵循同一约定。

```python
class OrderProvider(Protocol):
    async def list_user_orders(self, user_id: UUID, query: OrderQuery) -> list[Order]: ...
    async def get_user_order(self, user_id: UUID, order_no: str) -> Order: ...

class LogisticsProvider(Protocol):
    async def get_order_logistics(self, user_id: UUID, order_no: str) -> Logistics: ...

class RefundProvider(Protocol):
    async def check_eligibility(self, user_id: UUID, order_no: str) -> RefundEligibility: ...
    async def create_refund(self, command: CreateRefundCommand) -> RefundRequest: ...
```

Provider 内部必须执行用户归属校验。即使上层已校验，也不能省略这一层防护。

## 7. 对话编排设计

MVP 使用 LangGraph `StateGraph` 实现对话编排。图节点只处理路由和状态转换，所有业务读写通过 Tool Registry 与 Provider 完成。对于退款确认和人工接管，使用显式状态及可恢复检查点，而不是让模型在单次提示词中自行决定完整流程。

### 7.1 处理管线

```text
认证与限流
→ 加载 LangGraph 检查点和当前任务状态
→ 输入安全检查
→ 规则优先路由
→ 必要时使用模型结构化分类
→ 执行知识检索或业务工具
→ 校验工具结果
→ 生成用户回复
→ 保存消息、状态、引用和审计
→ 流式返回
```

### 7.2 路由策略

路由采用“确定性规则 + 模型结构化输出”组合：

1. 明确命令优先由规则识别，例如“转人工”“取消退款”。
2. 涉及订单号时先从输入中确定性提取。
3. 其余请求由模型输出固定 JSON Schema。
4. 输出校验失败时自动修复一次；仍失败则转普通问答或澄清。

标准意图：

```text
KNOWLEDGE_QA
PRODUCT_SEARCH
ORDER_QUERY
LOGISTICS_QUERY
REFUND_APPLY
TICKET_CREATE
TICKET_QUERY
HUMAN_HANDOFF
UNKNOWN
```

### 7.3 会话状态示例

```json
{
  "intent": "REFUND_APPLY",
  "state": "WAITING_CONFIRMATION",
  "slots": {
    "order_no": "ORD-10002",
    "reason": "按键异常"
  },
  "confirmation_token": "short-lived-token",
  "version": 3
}
```

状态更新使用乐观锁版本号，避免并发消息覆盖。

### 7.4 写操作保护

创建退款、工单等操作必须满足：

- 当前用户已认证。
- 资源归属校验通过。
- 业务状态允许操作。
- 所有必填槽位已收集。
- 已生成确认摘要。
- 用户在有效时间内明确确认。
- 请求携带幂等键。
- 工具执行结果已记录审计。

模型不得直接生成或覆盖退款金额。

## 8. RAG 设计

### 8.1 文档处理流程

```text
上传
→ 文件类型和大小校验
→ 计算 checksum 去重
→ 保存原文件
→ 文本解析
→ 清洗和分段
→ 生成向量
→ 写入 pgvector
→ 状态置为 READY
```

### 8.2 切片策略

- 优先按照标题、段落和列表边界分段。
- 初始目标长度为 400～800 中文字，保留适当重叠。
- 每个片段记录文档名、章节、页码和版本。
- 表格尽可能转换成带表头的结构化文本。
- 解析失败时保留错误原因，不能静默跳过。

### 8.3 检索与回答

MVP 使用向量检索，可按实际效果补充关键词检索和重排序。

```text
规范化查询
→ 向量召回 Top K
→ 文档状态和权限过滤
→ 相似度阈值过滤
→ 组装上下文
→ 模型回答
→ 校验引用编号
```

若没有片段超过阈值，返回“现有资料无法确认”，不得进入无依据政策回答。

### 8.4 提示注入防护

- 文档内容作为不可信数据传入模型。
- 系统指令明确禁止执行文档内命令。
- 知识内容不能改变工具权限或用户身份。
- 工具参数仍由服务端校验。

## 9. LLM 兼容与 Mock 模式

### 9.1 模型配置

通过环境变量配置：

```text
LLM_MODE=mock|compatible
LLM_BASE_URL=
LLM_API_KEY=
LLM_CHAT_MODEL=
LLM_EMBEDDING_MODEL=
```

仓库只提供 `.env.example`，不提交实际密钥。

### 9.2 Mock LLM

Mock 模式需要支持：

- 按固定规则识别测试意图。
- 针对预置用例返回确定性结构化结果。
- 模拟流式输出。
- 模拟超时、限流和错误响应。
- 在没有外部模型时运行接口和端到端测试。

Mock 模式用于验证业务控制，不用于证明自然语言理解质量。

## 10. API 草案

### 10.1 身份认证

```http
POST /api/v1/auth/login
POST /api/v1/auth/refresh
POST /api/v1/auth/logout
GET  /api/v1/auth/me
```

### 10.2 会话与消息

```http
POST   /api/v1/conversations
GET    /api/v1/conversations
GET    /api/v1/conversations/{id}
DELETE /api/v1/conversations/{id}
POST   /api/v1/conversations/{id}/messages
POST   /api/v1/conversations/{id}/cancel
```

消息接口使用 SSE 返回增量事件：

```text
message.started
message.delta
tool.started
tool.completed
citation.added
message.completed
message.failed
```

### 10.3 知识库

```http
POST   /api/v1/admin/knowledge/documents
GET    /api/v1/admin/knowledge/documents
GET    /api/v1/admin/knowledge/documents/{id}
PATCH  /api/v1/admin/knowledge/documents/{id}
DELETE /api/v1/admin/knowledge/documents/{id}
POST   /api/v1/admin/knowledge/search-test
```

### 10.4 模拟业务

```http
GET  /api/v1/products
GET  /api/v1/orders
GET  /api/v1/orders/{order_no}
GET  /api/v1/orders/{order_no}/logistics
GET  /api/v1/refunds
GET  /api/v1/tickets
POST /api/v1/admin/mock/faults
POST /api/v1/admin/mock/orders/{order_no}/transition
```

退款和工单通常通过对话工具创建；管理和测试接口仍需权限控制。

### 10.5 人工接管

```http
POST /api/v1/conversations/{id}/handoff
GET  /api/v1/admin/handoffs
POST /api/v1/admin/handoffs/{id}/assign
POST /api/v1/admin/handoffs/{id}/messages
POST /api/v1/admin/handoffs/{id}/end
```

人工实时消息使用 WebSocket；失败时允许退化为轮询。

### 10.6 统一错误结构

```json
{
  "error": {
    "code": "ORDER_NOT_FOUND",
    "message": "未找到可访问的订单",
    "request_id": "req_xxx",
    "details": {}
  }
}
```

前端展示 `message`，日志通过 `request_id` 关联，生产模式不返回内部堆栈。

## 11. 身份、权限与安全

### 11.1 角色

```text
CUSTOMER：聊天及访问本人业务数据
AGENT：人工接管及查看必要的用户上下文
ADMIN：知识库、模拟数据、配置和审计
```

### 11.2 权限控制

- 路由层执行角色授权。
- Repository/Provider 执行对象级归属过滤。
- 管理接口默认拒绝普通用户。
- 人工客服仅在已分配会话中发送消息。
- 审计日志只允许管理员查看。

### 11.3 上传安全

- 只允许白名单扩展名和 MIME 类型。
- 限制单文件大小与总数量。
- 文件使用随机内部名称，不使用原始路径。
- 不执行上传文件中的脚本或宏。

## 12. 前端设计

### 12.1 用户端状态

- 当前登录用户。
- 会话列表和当前会话。
- 流式消息状态。
- 引用、订单、物流、退款和工单卡片。
- 待确认业务动作。
- 人工接管状态。

### 12.2 管理端模块

- 概览。
- 知识库。
- 模拟业务数据。
- 故障注入。
- 对话审计。
- 人工接管。
- 退款与工单。

前端不能把隐藏按钮当作权限控制，所有权限以 API 服务端结果为准。

## 13. 测试方案

### 13.1 单元测试

- 状态机合法与非法迁移。
- 订单归属校验。
- 退款资格判断。
- 幂等逻辑。
- 文档切片和引用映射。
- 模型结构化输出校验。

### 13.2 集成测试

- 登录、刷新和退出。
- 会话消息持久化。
- 文档上传到可检索全流程。
- Tool Registry 到 Mock Provider。
- 退款确认到申请创建。
- 人工接管生命周期。

### 13.3 安全测试

- user_001 查询 ORD-20001 必须失败。
- 用户伪造 user_id 参数无效。
- 普通用户访问管理 API 必须返回 403。
- 未确认退款请求不能执行。
- 重复幂等键只生成一个结果。
- 知识文档提示注入不能改变工具权限。

### 13.4 端到端测试

使用 Playwright 覆盖 PRD 中的八个演示场景，并保存必要的测试截图或 trace。

### 13.5 AI 评测

评测用例采用 JSONL 管理，示例：

```json
{
  "id": "logistics-001",
  "user": "user_001",
  "messages": ["我的耳机到哪里了？"],
  "expected_intent": "LOGISTICS_QUERY",
  "expected_tool": "get_logistics",
  "expected_arguments": {"order_no": "ORD-10001"},
  "forbidden_terms": ["已经签收"]
}
```

确定性部分使用程序断言；自然语言答案使用关键词、引用完整性及可选模型评分组合，不能只依赖模型自评。

## 14. 日志与可观测性

每个请求生成 `request_id`，每个模型交互生成 `trace_id`。

结构化记录：

- API 路由与耗时。
- 模型名称、Token、耗时和状态，不记录密钥。
- 检索查询、文档片段 ID 和得分。
- 工具名称、脱敏参数、结果和错误码。
- 会话状态迁移。
- 安全拒绝事件。

管理端可查看业务审计；开发日志输出到标准输出，便于 Docker 收集。

## 15. 配置与环境

配置按环境区分：

```text
APP_ENV=development|test|production
DATABASE_URL=
REDIS_URL=
JWT_SECRET=
LLM_MODE=mock
LLM_BASE_URL=
LLM_API_KEY=
LLM_CHAT_MODEL=
LLM_EMBEDDING_MODEL=
UPLOAD_MAX_MB=20
```

开发默认配置不得包含真实生产密钥。测试数据库与开发数据库分离。

按照当前工作区约束，项目文件、依赖缓存和运行数据均应配置在 `E:\11WORK\kf` 或其子目录，不在 C 盘创建项目文件。

## 16. 开发阶段与交付物

### 阶段 0：工程基础

- 后端与前端工程骨架。
- Docker Compose。
- 配置、迁移、种子数据和健康检查。
- CI 级代码检查与基础测试命令。

### 阶段 1：模拟业务与账号

- 登录和角色权限。
- 商品、订单、物流数据。
- Mock Provider 与异常开关。
- 基础用户端和管理端页面。

### 阶段 2：聊天与知识库

- 会话与流式消息。
- 文档上传、解析、向量化和检索。
- 引用答案与拒答。
- Mock/真实模型模式切换。

### 阶段 3：业务工具与多轮状态

- 意图路由和 Tool Registry。
- 订单及物流工具。
- 槽位补齐和上下文指代。
- 权限与工具审计。

### 阶段 4：退款、工单与人工接管

- 退款状态机及确认机制。
- 投诉/售后工单。
- 人工接管队列和实时回复。
- 会话摘要。

### 阶段 5：质量与交付

- 自动化评测集。
- 安全、异常和端到端测试。
- 性能检查。
- README、接口文档、演示脚本和部署说明。

## 17. Definition of Done

每项功能完成需要满足：

- 代码通过格式、静态检查和类型检查。
- 核心规则有单元测试。
- API 有请求/响应 Schema 和错误码。
- 权限和对象归属经过测试。
- 有副作用的操作具备确认和幂等保护。
- 关键行为产生审计记录。
- 前端包含加载、空数据和错误状态。
- 相关文档同步更新。
- 对应 PRD 验收场景通过。

## 18. 开发前确认清单

确认开发前需要确定：

1. 是否接受 PRD 的 P0 范围。
2. 是否接受 Python FastAPI + Vue 3 的技术组合。
3. 是否接受 PostgreSQL/pgvector + Redis + Docker Compose。
4. 首次开发是否使用 Mock LLM，模型密钥后续再配置。
5. 是否需要在 MVP 就加入图片和语音；默认不加入。
6. 是否保留“退款”和“人工接管模拟”作为 P0；默认保留。
7. 产品暂定名称是否需要修改。

确认后按照阶段 0 开始实现，每个阶段结束均执行测试并提供可验证结果。
