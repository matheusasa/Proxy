$url='http://147.93.68.9:3000/api/mcp/395c4669529215dc6141a87513f7001fd3fa5d4c02d9e2fc02746bfa7e14066c'
function Call-Mcp($id,$method,$params){ $body=@{jsonrpc='2.0';id=$id;method=$method;params=$params}|ConvertTo-Json -Depth 12 -Compress; (Invoke-WebRequest -Uri $url -Method POST -ContentType 'application/json' -Headers @{'Accept'='application/json, text/event-stream'} -Body $body -TimeoutSec 120 -UseBasicParsing).Content }

Write-Output "=== createPostgres ==="
Call-Mcp 10 'tools/call' @{name='execute_mutation'; arguments=@{procedure='createPostgresService'; input=@{projectName='pedro-teste'; serviceName='claude-proxy-db'; databaseName='claudeproxy'; user='claude'; password='claude-proxy-2026'; exposedPort=5432}}}
Write-Output "`n=== createApp api ==="
Call-Mcp 11 'tools/call' @{name='execute_mutation'; arguments=@{procedure='createAppService'; input=@{projectName='pedro-teste'; serviceName='api'; source=@{type='git'; repo='https://github.com/matheusasa/Proxy.git'; ref='main'; path='/'}; build=@{type='dockerfile'; file='backend/Dockerfile'}; ports=@(@{protocol='tcp'; published=8080; target=8080}); env="DATABASE_URL=postgresql://claude:claude-proxy-2026@claude-proxy-db:5432/claudeproxy`nADMIN_USERNAME=admin`nADMIN_PASSWORD=admin123`nUPSTREAM_BASE_URL=https://ghostcli.cloud`nUPSTREAM_API_KEY=gcli_z7gGrOu5Lxax6l_WF5KfuFggU7Io11wt`nALLOWED_IPS=0.0.0.0/0,::/0"}}}
Write-Output "`n=== createApp front ==="
Call-Mcp 12 'tools/call' @{name='execute_mutation'; arguments=@{procedure='createAppService'; input=@{projectName='pedro-teste'; serviceName='front'; source=@{type='git'; repo='https://github.com/matheusasa/Proxy.git'; ref='main'; path='/'}; build=@{type='dockerfile'; file='frontend/Dockerfile'}; ports=@(@{protocol='tcp'; published=80; target=80})}}}
