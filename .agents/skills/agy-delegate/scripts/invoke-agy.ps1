[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("general", "ui")]
    [string]$Lane,

    [Parameter(Mandatory = $true)]
    [string]$PromptFile,

    [Parameter(Mandatory = $true)]
    [string]$ProjectRoot,

    [ValidatePattern("^[1-9][0-9]*(s|m|h)$")]
    [string]$Timeout = "15m",

    [string]$OutputFile
)

$ErrorActionPreference = "Stop"

try {
    $resolvedPrompt = (Resolve-Path -LiteralPath $PromptFile).Path
    $resolvedProject = (Resolve-Path -LiteralPath $ProjectRoot).Path
    $agyExecutable = Join-Path $env:LOCALAPPDATA "agy\bin\agy.exe"

    if (-not (Test-Path -LiteralPath $agyExecutable -PathType Leaf)) {
        throw "AGY executable not found at '$agyExecutable'. Install AGY for the current Windows user first."
    }

    $prompt = Get-Content -Raw -LiteralPath $resolvedPrompt
    if ([string]::IsNullOrWhiteSpace($prompt)) {
        throw "The delegation brief is empty: '$resolvedPrompt'."
    }

    $model = switch ($Lane) {
        "general" { "gemini-3.1-pro-high" }
        "ui" { "gemini-3.5-flash-high" }
    }

    $startInfo = [System.Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = $agyExecutable
    $startInfo.WorkingDirectory = $resolvedProject
    $startInfo.UseShellExecute = $false
    $startInfo.RedirectStandardOutput = $true
    $startInfo.RedirectStandardError = $true
    $startInfo.CreateNoWindow = $true

    @(
        "-p", $prompt,
        "--output-format", "json",
        "--mode", "accept-edits",
        "--model", $model,
        "--effort", "high",
        "--print-timeout", $Timeout,
        "--sandbox",
        "--disable-slash-commands"
    ) | ForEach-Object { [void]$startInfo.ArgumentList.Add($_) }

    $process = [System.Diagnostics.Process]::new()
    $process.StartInfo = $startInfo
    if (-not $process.Start()) {
        throw "AGY failed to start."
    }

    $stdoutTask = $process.StandardOutput.ReadToEndAsync()
    $stderrTask = $process.StandardError.ReadToEndAsync()
    $process.WaitForExit()
    $stdout = $stdoutTask.GetAwaiter().GetResult()
    $stderr = $stderrTask.GetAwaiter().GetResult()

    try {
        $result = $stdout | ConvertFrom-Json
    }
    catch {
        throw "AGY returned invalid JSON (exit $($process.ExitCode)). Diagnostics: $stderr"
    }

    if ($process.ExitCode -ne 0 -or $result.status -ne "SUCCESS") {
        $reason = if ($result.error) { $result.error } elseif ($stderr) { $stderr } else { "Unknown AGY failure" }
        throw "AGY delegation failed (exit $($process.ExitCode), status '$($result.status)'): $reason"
    }

    $json = $result | ConvertTo-Json -Depth 100 -Compress
    if ($OutputFile) {
        $outputParent = Split-Path -Parent $OutputFile
        if ($outputParent -and -not (Test-Path -LiteralPath $outputParent)) {
            New-Item -ItemType Directory -Path $outputParent | Out-Null
        }
        Set-Content -LiteralPath $OutputFile -Value $json -Encoding utf8
    }

    $json
}
catch {
    Write-Error $_
    exit 1
}
