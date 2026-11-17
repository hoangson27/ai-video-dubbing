$ErrorActionPreference = 'Stop'
$scripts = Split-Path -Parent $PSScriptRoot
. (Join-Path $scripts 'install-deps.ps1') -FunctionsOnly
function Assert-GpuSetup([bool]$Condition, [string]$Message) { if (-not $Condition) { throw $Message } }
Assert-GpuSetup ([bool](Get-Command Invoke-AivdWhisperGpuSetup -ErrorAction SilentlyContinue)) 'Project-local GPU runtime setup helper must be available.'
$fixture = Join-Path (Split-Path -Parent $scripts) ('.verification\gpu-setup-tests\' + [guid]::NewGuid().ToString('N') + ' source with spaces')
$engine = Join-Path $fixture 'engine with spaces'
$data = Join-Path $fixture '.dev data'
New-Item -ItemType Directory -Path $engine -Force | Out-Null
$python = Join-Path $data 'venv\Scripts\python.exe'
$script:GpuSetupCalls = [Collections.Generic.List[object]]::new()
$callback = {
    param([string]$Executable, [string[]]$ArgumentList)
    $script:GpuSetupCalls.Add([pscustomobject]@{ executable=$Executable; arguments=@($ArgumentList); directory=(Get-Location).Path })
}
$beforeDirectory = (Get-Location).Path
$beforePath = $env:PATH
$beforeUserProfile = $env:USERPROFILE
foreach ($mode in @('auto','cpu','gpu')) {
    Invoke-AivdWhisperGpuSetup -Python $python -DataDir $data -Mode $mode -EngineDir $engine -RunCommand $callback
    $call = $script:GpuSetupCalls[$script:GpuSetupCalls.Count - 1]
    Assert-GpuSetup ($call.executable -eq $python -and $call.directory -eq $engine) 'Runtime setup must use the selected local Python from the engine directory.'
    Assert-GpuSetup (($call.arguments -join '|') -eq ((@('-X','utf8','-E','-s','-B','-m','dubbing.gpu_runtime','--data-dir',$data,'--mode',$mode)) -join '|')) 'Runtime setup must preserve argument boundaries and explicit mode/data directory.'
    Assert-GpuSetup ((Get-Location).Path -eq $beforeDirectory -and $env:PATH -eq $beforePath -and $env:USERPROFILE -eq $beforeUserProfile) 'Setup must restore location and not edit caller environment.'
}
Write-Output 'PASS: AUTO/CPU/GPU use explicit local paths, argument boundaries and unchanged environment'

$selection = Assert-InstallSettings @{ hardware_mode='cpu'; asr_device='gpu'; tts_device='cpu' }
Invoke-AivdWhisperGpuSetup -Python $python -DataDir $data -Mode $selection.asr_mode -EngineDir $engine -RunCommand $callback
$call = $script:GpuSetupCalls[$script:GpuSetupCalls.Count - 1]
Assert-GpuSetup ($call.arguments[-1] -eq 'gpu' -and $selection.tts_mode -eq 'cpu') 'Whisper GPU preparation must follow ASR rather than TTS selection.'
Invoke-AivdWhisperGpuSetup -Python $python -DataDir $data -Mode 'CPU' -EngineDir $engine -RunCommand $callback
Assert-GpuSetup ($script:GpuSetupCalls[$script:GpuSetupCalls.Count - 1].arguments[-1] -eq 'cpu') 'Mode must be canonical for the Python CLI.'
Write-Output 'PASS: ASR GPU selection remains independent of PyTorch/TTS and modes are canonical'

$message = ''
try { Invoke-AivdWhisperGpuSetup -Python $python -DataDir $data -Mode gpu -EngineDir $engine -RunCommand { throw 'fixture GPU failure' } } catch { $message = $_.Exception.Message }
Assert-GpuSetup ($message -eq 'fixture GPU failure' -and (Get-Location).Path -eq $beforeDirectory) 'GPU setup failure must propagate without hiding the original error or changing directory.'
foreach ($invalid in @('relative', '\\server\share', '')) {
    $rejected = $false
    try { Invoke-AivdWhisperGpuSetup -Python $python -DataDir $invalid -Mode auto -EngineDir $engine -RunCommand $callback } catch { $rejected = $true }
    Assert-GpuSetup $rejected 'GPU runtime setup needs an absolute local data directory.'
}
Write-Output 'PASS: prerequisite errors propagate and invalid data directories are rejected before invoking Python'
