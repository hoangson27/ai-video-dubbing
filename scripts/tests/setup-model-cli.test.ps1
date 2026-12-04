$ErrorActionPreference = 'Stop'
$scripts = Split-Path -Parent $PSScriptRoot
. (Join-Path $scripts 'dependency-inventory.ps1')
function Assert-ModelCli([bool]$Condition, [string]$Message) { if (-not $Condition) { throw $Message } }
$fixture = Join-Path (Split-Path -Parent $scripts) ('.verification\model-cli-tests\' + [guid]::NewGuid().ToString('N') + ' with spaces')
$null = New-Item -ItemType Directory -Path (Join-Path $fixture 'scripts'), (Join-Path $fixture 'engine'), (Join-Path $fixture 'data\venv\Scripts') -Force
Copy-Item -LiteralPath (Join-Path $scripts 'setup-deps.ps1'), (Join-Path $scripts 'check-deps.ps1') -Destination (Join-Path $fixture 'scripts')
[IO.File]::WriteAllText((Join-Path $fixture 'engine\requirements.txt'), '# offline fixture')
$fakePython = Join-Path $fixture 'data\venv\Scripts\python.exe'
Add-Type -OutputAssembly $fakePython -OutputType ConsoleApplication -TypeDefinition @'
using System;
using System.IO;
public static class OfflineDependencyTool {
    public static int Main(string[] args) {
        File.AppendAllText(Environment.GetEnvironmentVariable("AIVD_TEST_COMMAND_LOG"), string.Join("|", args) + Environment.NewLine);
        return 0;
    }
}
'@
$stub = @'
param([switch]$FunctionsOnly)
. '__INSTALLER__' -FunctionsOnly
function Get-Command { param($Name,$ErrorAction); [pscustomobject]@{Source=$env:AIVD_TEST_FAKE_TOOL} }
function Get-LocalOllamaResponse {
    $models = @()
    if ($env:AIVD_TEST_LOCAL_MODEL) { $models += [pscustomobject]@{name=$env:AIVD_TEST_LOCAL_MODEL;size=10} }
    [pscustomobject]@{models=$models}
}
function Get-VerifiedDownload {
    param($Url,$Destination,$Label,$From,$To,$Publisher,$Hash,$Bytes)
    if ($Url -ne 'https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/02969629feae5b30a9c084179517a5de188f8862/Hy-MT3-1.8B-Q8_0.gguf' -or $Hash -ne '03e246991a57d31fe01ac203331e032eabd327ffd0098e570411b811f6119af8' -or $Bytes -ne 1908528448) { throw 'CLI default lost the official GGUF pins.' }
    $null = New-Item -ItemType Directory -Path (Split-Path -Parent $Destination) -Force
    [IO.File]::WriteAllText($Destination, 'offline model fixture')
}
'@
$stub = $stub.Replace('__INSTALLER__', (Join-Path $scripts 'install-deps.ps1').Replace("'", "''"))
[IO.File]::WriteAllText((Join-Path $fixture 'scripts\install-deps.ps1'), $stub, [Text.UTF8Encoding]::new($false))
[IO.File]::WriteAllText((Join-Path $fixture 'scripts\dependency-inventory.ps1'), @'
function Invoke-DependencyInventory {
    param($Request)
    [IO.File]::WriteAllText($env:AIVD_TEST_REQUEST_FILE, ($Request | ConvertTo-Json -Depth 8))
    [pscustomobject]@{ready=$true;checks=@();hardware=@{}}
}
function Stop-AivdOwnedServer { param($Server); if ($Server) { throw 'Release CLI must not own a real fixture server.' } }
'@, [Text.UTF8Encoding]::new($false))
$powershell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$saved = @{}
foreach ($name in @('AIVD_DEV_MODE','AIVD_TEST_COMMAND_LOG','AIVD_TEST_FAKE_TOOL','AIVD_TEST_LOCAL_MODEL','AIVD_TEST_REQUEST_FILE')) { $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
try {
    $env:AIVD_DEV_MODE = $null
    $env:AIVD_TEST_COMMAND_LOG = Join-Path $fixture 'commands.log'
    $env:AIVD_TEST_FAKE_TOOL = $fakePython
    $env:AIVD_TEST_REQUEST_FILE = Join-Path $fixture 'inventory-request.json'
    $env:AIVD_TEST_LOCAL_MODEL = $null
    $arguments = @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',(Join-Path $fixture 'scripts\setup-deps.ps1'),'-ReleaseProfile','-DownloadModels','-DataDir',(Join-Path $fixture 'data'))
    $run = Invoke-InventoryProcess $powershell $arguments -TimeoutMs 30000
    Assert-ModelCli ($run.exit_code -eq 0) "Offline default setup CLI failed: $($run.stderr) $($run.stdout)"
    $commands = @(Get-Content -LiteralPath $env:AIVD_TEST_COMMAND_LOG)
    Assert-ModelCli ([bool]($commands | Where-Object { $_ -eq ('create|hy-mt3:1.8b-q8_0|-f|' + (Join-Path $fixture 'data\models\hy-mt3\Modelfile')) })) 'The setup CLI must import the verified default GGUF.'
    Assert-ModelCli (-not [bool]($commands | Where-Object { $_ -like 'pull|*' })) 'The default setup CLI must never pull Hy-MT from the Ollama library.'
    $request = Get-Content -LiteralPath $env:AIVD_TEST_REQUEST_FILE -Raw | ConvertFrom-Json
    Assert-ModelCli ($request.settings.ollama_model -eq 'hy-mt3:1.8b-q8_0') 'Post-setup inventory must check the model selected for installation.'
    Write-Output 'PASS: setup CLI imports pinned default GGUF and checks the same model without real installations'

    [IO.File]::WriteAllText($env:AIVD_TEST_COMMAND_LOG, '')
    $env:AIVD_TEST_LOCAL_MODEL = 'example/local-translator:latest'
    $run = Invoke-InventoryProcess $powershell ($arguments + @('-OllamaModel','example/local-translator')) -TimeoutMs 30000
    Assert-ModelCli ($run.exit_code -eq 0) "Offline custom model CLI failed: $($run.stderr) $($run.stdout)"
    $commands = @(Get-Content -LiteralPath $env:AIVD_TEST_COMMAND_LOG)
    Assert-ModelCli (-not [bool]($commands | Where-Object { $_ -match '^(create|pull)\|' })) 'The setup CLI must reuse an explicit installed custom model.'
    $request = Get-Content -LiteralPath $env:AIVD_TEST_REQUEST_FILE -Raw | ConvertFrom-Json
    Assert-ModelCli ($request.settings.ollama_model -eq 'example/local-translator:latest') 'The setup CLI must preserve the normalized custom selection through its final check.'
    Write-Output 'PASS: setup CLI preserves and reuses explicit custom local models'

    $run = Invoke-InventoryProcess $powershell @('-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',(Join-Path $fixture 'scripts\check-deps.ps1'),'-ReleaseProfile','-Json','-DataDir',(Join-Path $fixture 'data')) -TimeoutMs 10000
    Assert-ModelCli ($run.exit_code -eq 0 -and ($run.stdout | ConvertFrom-Json).ready) "Offline default check CLI failed: $($run.stderr) $($run.stdout)"
    $request = Get-Content -LiteralPath $env:AIVD_TEST_REQUEST_FILE -Raw | ConvertFrom-Json
    Assert-ModelCli ($request.settings.ollama_model -eq 'hy-mt3:1.8b-q8_0') 'Standalone dependency checks must select the same Hy-MT default.'
    Write-Output 'PASS: standalone check CLI defaults to canonical Hy-MT'
} finally {
    foreach ($name in $saved.Keys) { [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process') }
}
