param(
    [string]$EnvFile = "src/.env",
    [string[]]$Keys = @(
        "PROJECT_ENDPOINT",
        "AZURE_AI_CHAT_DEPLOYMENT_NAME",
        "OPENAI_API_VERSION",
        "CHATBOT_DB_PATH",
        "RETRIEVAL_MODE",
        "RETRIEVAL_TOP_K",
        "CHAT_HISTORY_TURNS",
        "ASSISTANT_STYLE",
        "AUTH_REQUIRED",
        "AUTH_MODE",
        "SERVE_FRONTEND_DIST",
        "AZURE_AI_SEARCH_ENDPOINT",
        "AZURE_AI_SEARCH_INDEX_NAME",
        "AZURE_AI_EMBED_DEPLOYMENT_NAME",
        "AZURE_AI_SEARCH_API_KEY",
        "AZURE_OPENAI_ENDPOINT",
        "AZURE_OPENAI_API_KEY",
        "AZURE_EXISTING_AIPROJECT_RESOURCE_ID",
        "AZURE_OPENAI_RESOURCE_ID",
        "AZURE_AI_SEARCH_RESOURCE_ID",
        "AZURE_TENANT_ID",
        "AZURE_CLIENT_ID"
    ),
    [switch]$AllKeys,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Parse-DotEnv {
    param([string]$Path)

    $map = @{}
    $lineNumber = 0
    foreach ($line in Get-Content -Path $Path -Encoding UTF8) {
        $lineNumber += 1
        $trimmed = $line.Trim()
        if ([string]::IsNullOrWhiteSpace($trimmed)) {
            continue
        }
        if ($trimmed.StartsWith("#")) {
            continue
        }

        $match = [regex]::Match($trimmed, "^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$")
        if (-not $match.Success) {
            Write-Warning "Skipping unparsable line ${lineNumber}: $line"
            continue
        }

        $name = $match.Groups[1].Value
        $value = $match.Groups[2].Value.Trim()

        if (
            ($value.Length -ge 2) -and
            (
                ($value.StartsWith('"') -and $value.EndsWith('"')) -or
                ($value.StartsWith("'") -and $value.EndsWith("'"))
            )
        ) {
            $value = $value.Substring(1, $value.Length - 2)
        }

        $map[$name] = $value
    }

    return $map
}

if (-not (Test-Path -Path $EnvFile -PathType Leaf)) {
    throw "Env file not found: $EnvFile"
}

$pairs = Parse-DotEnv -Path $EnvFile
$selectedKeys = if ($AllKeys) { $pairs.Keys } else { $Keys }
$selectedKeys = $selectedKeys | Sort-Object -Unique

$pending = @()
foreach ($key in $selectedKeys) {
    if (-not $pairs.ContainsKey($key)) {
        continue
    }

    $value = [string]$pairs[$key]
    if ([string]::IsNullOrWhiteSpace($value)) {
        continue
    }

    $pending += [PSCustomObject]@{
        Key = $key
        Value = $value
    }
}

if ($pending.Count -eq 0) {
    Write-Host "No values to sync from $EnvFile with the current key selection."
    exit 0
}

Write-Host "Preparing to sync $($pending.Count) setting(s) from $EnvFile to azd environment."

if (-not $DryRun) {
    if (-not (Get-Command azd -ErrorAction SilentlyContinue)) {
        throw "azd is not installed or not on PATH."
    }
}

foreach ($entry in $pending) {
    $previewValue = if ($entry.Key -match "(?i)key|secret|password|token") { "***" } else { $entry.Value }
    if ($DryRun) {
        Write-Host "[DryRun] azd env set $($entry.Key) $previewValue"
        continue
    }

    Write-Host "azd env set $($entry.Key) $previewValue"
    & azd env set $entry.Key $entry.Value | Out-Host
}

if ($DryRun) {
    Write-Host "Dry run completed."
} else {
    Write-Host "Sync completed."
}
