$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$OutZip = Join-Path $RepoRoot "submission.zip"

if (Test-Path $OutZip) {
    Remove-Item -Force $OutZip
}

$ExcludedDirs = @(
    "node_modules", ".venv", "venv", "dist", "build",
    ".git", "__pycache__", ".pytest_cache", "logs"
)

$StageDir = Join-Path $env:TEMP ("wf-zip-stage-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Force -Path $StageDir | Out-Null

try {
    $Files = Get-ChildItem -Path $RepoRoot -Recurse -File -Force | Where-Object {
        $rel = $_.FullName.Substring($RepoRoot.Length + 1)
        $parts = $rel -split '[\\/]'
        $inExcludedDir = $false
        foreach ($p in $parts) {
            if ($ExcludedDirs -contains $p) {
                $inExcludedDir = $true
                break
            }
        }
        if ($inExcludedDir) { return $false }

        $name = $_.Name
        if ($name -eq ".env" -or ($name -like ".env.*" -and $name -ne ".env.example")) {
            return $false
        }
        if ($_.Extension -eq ".zip" -or $_.Extension -eq ".log") {
            return $false
        }
        return $true
    }

    foreach ($f in $Files) {
        $rel = $f.FullName.Substring($RepoRoot.Length + 1)
        $dest = Join-Path $StageDir $rel
        $destDir = Split-Path -Parent $dest
        if (-not (Test-Path $destDir)) {
            New-Item -ItemType Directory -Force -Path $destDir | Out-Null
        }
        Copy-Item -Path $f.FullName -Destination $dest -Force

        # Scan staged file for leaked API keys
        $content = Get-Content -Path $dest -Raw -ErrorAction SilentlyContinue
        if ($content -and ($content -match 'AIza[0-9A-Za-z\-_]{20,}' -or $content -match 'sk-[0-9A-Za-z]{20,}')) {
            throw "SECURITY FAILURE: Possible API key pattern found in $rel"
        }
    }

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::CreateFromDirectory($StageDir, $OutZip)
    $zip = [System.IO.Compression.ZipFile]::OpenRead($OutZip)
    try {
        Write-Host "=== submission.zip contents ==="
        foreach ($entry in $zip.Entries) {
            if ($entry.Name -eq ".env" -or ($entry.Name -like ".env.*" -and $entry.Name -ne ".env.example")) {
                throw "SECURITY FAILURE: Forbidden .env file found in zip: $($entry.FullName)"
            }
            Write-Host "  $($entry.FullName)"
        }
    } finally {
        $zip.Dispose()
    }

    $sizeKB = [math]::Round((Get-Item $OutZip).Length / 1KB, 2)
    Write-Host "`nCreated $OutZip ($sizeKB KB)"
} finally {
    if (Test-Path $StageDir) {
        Remove-Item -Recurse -Force $StageDir
    }
}
