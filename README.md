# 智能客服验证平台

一个面向 AI 应用开发岗位的完整 MVP：使用 LangGraph 编排客服工作流、LlamaIndex 构建有引用的知识检索，并通过自定义 Python Provider 保证订单权限、退款确认和幂等控制。

## 已实现能力

- 三个演示身份与对象级数据隔离。
- 商品、订单、物流、退款、工单和人工接管模拟业务。
- LangGraph 显式意图分支和多轮退款状态。
- LlamaIndex 文档切片、向量索引和引用展示。
- 无模型密钥可运行的本地 Hash Embedding 与 Mock 回答。
- OpenAI 兼容模型配置入口。
- Vue 3 客服工作台、订单沙盒、工具轨迹和知识引用。
- 管理员统计、知识检索和审计接口。
- 覆盖 RAG、物流、越权、退款确认和人工接管的自动化测试。

## 技术栈

```text
FastAPI + SQLAlchemy + LangGraph + LlamaIndex + LangChain Model Adapter
Vue 3 + TypeScript + Vite + Lucide Icons
SQLite（本地零配置）/ PostgreSQL + pgvector（目标部署）
```

## 本地启动

项目当前位于 `E:\11WORK\kf`。首次安装：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\setup.ps1
```

启动后端：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start-backend.ps1
```

另开终端启动前端：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start-frontend.ps1
```

访问：

- 前端：`http://127.0.0.1:5173`
- API 文档：`http://127.0.0.1:8011/docs`
- 健康检查：`http://127.0.0.1:8011/api/health`

## 演示账号

| 身份 | 账号 | 密码 |
|---|---|---|
| 用户 A | `user_001` | `demo123` |
| 用户 B | `user_002` | `demo123` |
| 管理员 | `admin_001` | `admin123` |

演示账号仅用于本地项目，不能用于生产环境。

## 推荐演示流程

1. 选择用户 A 登录，提问“耳机支持防水吗？”，检查回答引用。
2. 提问“我的耳机到哪里了？”，检查物流工具与时间线。
3. 提问“查看 ORD-20001”，验证跨用户订单被拒绝。
4. 提问“键盘质量有问题，我要退款”，确认系统先展示摘要。
5. 回复“确认退款”，验证系统创建唯一模拟退款单。
6. 提问“转人工”，验证人工接管请求。
7. 使用管理员账号登录，通过 `/docs` 查看统计与审计接口。

## 运行测试

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q
```

前端生产构建：

```powershell
cd frontend
npm.cmd run build
```

## 配置真实模型

复制 `.env.example` 中的配置到当前终端环境或项目运行配置：

```text
LLM_MODE=compatible
LLM_BASE_URL=https://your-provider.example/v1
LLM_API_KEY=your-key
LLM_CHAT_MODEL=your-model
```

业务权限和写操作仍由 Provider 校验，不会因为切换模型而改变。

## 文档

- [产品需求文档](./PRD.md)
- [开发设计文档](./DEVELOPMENT.md)
