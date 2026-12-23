$url='http://147.93.68.9:3000/api/mcp/395c4669529215dc6141a87513f7001fd3fa5d4c02d9e2fc02746bfa7e14066c'
function Call-Mcp($id,$method,$params){ $body=@{jsonrpc='2.0';id=$id;method=$method;params=$params}|ConvertTo-Json -Depth 12 -Compress; (Invoke-WebRequest -Uri $url -Method POST -ContentType 'application/json' -Headers @{'Accept'='application/json, text/event-stream'} -Body $body -TimeoutSec 60 -UseBasicParsing).Content }

Write-Output "=== list ==="
Call-Mcp 1 'tools/call' @{name='execute_query'; arguments=@{procedure='listProjectsAndServices'; input=@{}}} | ConvertFrom-Json | ForEach-Object { $_.result.structuredContent.result.services | ForEach-Object { "$($_.projectName) / $($_.name) [$($_.type)]" } }
