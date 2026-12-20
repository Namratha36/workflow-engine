# Dot-source in PowerShell: . .\scripts\demo_triggers.ps1
# Then set $WebhookUrl = "http://localhost:8000/hooks/<token>"

function Trigger-Sync {
    param(
        [Parameter(Mandatory=$true)][string]$Url,
        [int]$Amount = 5000,
        [string]$Id = "ord-sync-1",
        [string]$AssigneeEmail = "alice@acme.test"
    )
    $body = @{ id = $Id; amount = $Amount; assignee_email = $AssigneeEmail } | ConvertTo-Json -Compress
    $res = Invoke-RestMethod -Method Post -Uri "$Url`?mode=sync" -ContentType "application/json" -Body $body
    Write-Host "SYNC -> run_id=$($res.run_id) status=$($res.status) output=$($res.output | ConvertTo-Json -Compress)"
    return $res
}

function Trigger-Async {
    param(
        [Parameter(Mandatory=$true)][string]$Url,
        [int]$Amount = 2500,
        [string]$Id = "ord-async-1"
    )
    $body = @{ id = $Id; amount = $Amount } | ConvertTo-Json -Compress
    $res = Invoke-RestMethod -Method Post -Uri "$Url`?mode=async" -ContentType "application/json" -Body $body
    Write-Host "ASYNC -> run_id=$($res.run_id) status=$($res.status) status_url=$($res.status_url)"
    return $res
}

function Trigger-Idempotent {
    param(
        [Parameter(Mandatory=$true)][string]$Url,
        [string]$Key = ("idem-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
    )
    $body = '{"id":"ord-idem","amount":2500}'
    $r1 = Invoke-RestMethod -Method Post -Uri "$Url`?mode=async" -Headers @{ "Idempotency-Key" = $Key } -ContentType "application/json" -Body $body
    $r2 = Invoke-RestMethod -Method Post -Uri "$Url`?mode=async" -Headers @{ "Idempotency-Key" = $Key } -ContentType "application/json" -Body $body
    Write-Host "IDEM [1] -> run_id=$($r1.run_id) status=$($r1.status) deduplicated=$($r1.deduplicated)"
    Write-Host "IDEM [2] -> run_id=$($r2.run_id) status=$($r2.status) deduplicated=$($r2.deduplicated)"
}

function Trigger-RateLimit {
    param(
        [Parameter(Mandatory=$true)][string]$Url,
        [Parameter(Mandatory=$true)][string]$AdminJwt,
        [string]$BaseApi = "http://localhost:8000",
        [int]$LowLimit = 3
    )
    $ah = @{ "Authorization" = "Bearer $AdminJwt" }
    $orig = (Invoke-RestMethod -Uri "$BaseApi/tenant/settings" -Headers $ah).rate_limit_per_min
    Invoke-RestMethod -Method Patch -Uri "$BaseApi/tenant/settings" -Headers $ah -ContentType "application/json" -Body (@{ rate_limit_per_min = $LowLimit } | ConvertTo-Json) | Out-Null
    Write-Host "Set rate_limit_per_min=$LowLimit (was $orig)"
    try {
        for ($i = 1; $i -le ($LowLimit + 1); $i++) {
            try {
                $r = Invoke-RestMethod -Method Post -Uri "$Url`?mode=async" -ContentType "application/json" -Body "{`"id`":`"rl-$i`",`"amount`":100}"
                Write-Host "  Call $i -> 202 run_id=$($r.run_id)"
            } catch {
                $resp = $_.Exception.Response
                $code = [int]$resp.StatusCode
                $retryAfter = $resp.Headers["Retry-After"]
                Write-Host "  Call $i -> HTTP $code (Retry-After=${retryAfter}s)" -ForegroundColor Yellow
            }
        }
    } finally {
        Invoke-RestMethod -Method Patch -Uri "$BaseApi/tenant/settings" -Headers $ah -ContentType "application/json" -Body (@{ rate_limit_per_min = $orig } | ConvertTo-Json) | Out-Null
        Write-Host "Restored rate_limit_per_min=$orig"
    }
}

function Trigger-InvalidPayload {
    param([Parameter(Mandatory=$true)][string]$Url)
    try {
        Invoke-RestMethod -Method Post -Uri "$Url`?mode=async" -ContentType "application/json" -Body "not-json" | Out-Null
    } catch {
        $code = [int]$_.Exception.Response.StatusCode
        Write-Host "INVALID PAYLOAD -> HTTP $code"
    }
}

function Show-Run {
    param(
        [Parameter(Mandatory=$true)][string]$StatusUrl,
        [string]$BaseApi = "http://localhost:8000"
    )
    $full = if ($StatusUrl.StartsWith("http")) { $StatusUrl } else { "$BaseApi$StatusUrl" }
    $res = Invoke-RestMethod -Uri $full
    Write-Host "POLL -> run_id=$($res.run_id) status=$($res.status) error=$($res.error)"
    return $res
}
