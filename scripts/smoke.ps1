$ErrorActionPreference = "Stop"

$login = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8010/api/v1/auth/login" -ContentType "application/json" -Body '{"username":"user_001","password":"demo123"}'
$headers = @{ Authorization = "Bearer $($login.access_token)" }
$conversation = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8010/api/v1/conversations" -Headers $headers -ContentType "application/json" -Body '{"title":"冒烟测试"}'
$knowledge = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8010/api/v1/conversations/$($conversation.id)/messages" -Headers $headers -ContentType "application/json" -Body '{"content":"\u8033\u673a\u652f\u6301\u9632\u6c34\u5417\uff1f"}'
$logistics = Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8010/api/v1/conversations/$($conversation.id)/messages" -Headers $headers -ContentType "application/json" -Body '{"content":"\u6211\u7684\u8033\u673a\u5230\u54ea\u91cc\u4e86\uff1f"}'

[pscustomobject]@{
    health = (Invoke-RestMethod "http://127.0.0.1:8010/api/health").status
    knowledge_intent = $knowledge.intent
    citation_count = $knowledge.citations.Count
    logistics_intent = $logistics.intent
    logistics_contains_order = $logistics.message.content.Contains("ORD-10001")
} | ConvertTo-Json -Compress
