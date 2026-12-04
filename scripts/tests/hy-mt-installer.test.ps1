$ErrorActionPreference = 'Stop'
$scripts = Split-Path -Parent $PSScriptRoot
. (Join-Path $scripts 'install-deps.ps1') -FunctionsOnly
function Assert-HyMt([bool]$Condition, [string]$Message) { if (-not $Condition) { throw $Message } }
$fixture = Join-Path (Split-Path -Parent $scripts) ('.verification\hy-mt-installer-tests\' + [guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $fixture -Force
$script:CancelPath = ''
$script:SetupLogPath = ''

# A size mismatch must be rejected even when the digest matches that wrong file.
& {
    $file = Join-Path $fixture 'wrong-size.gguf'
    [IO.File]::WriteAllText($file, 'fixture')
    $hash = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
    function Get-Download { throw 'Offline fixture forbids network.' }
    $rejected = $false
    try { Get-VerifiedDownload 'https://example.invalid/model.gguf' $file 'model' 1 2 -Hash $hash -Bytes 8 } catch { $rejected = $true }
    Assert-HyMt $rejected 'The model size pin must reject an otherwise matching cached digest.'
}
Write-Output 'PASS: pinned byte size is enforced alongside SHA-256'

# External acquisition is replaced; the production selector must pass exact official pins.
& {
    function Get-VerifiedDownload {
        param($Url,$Destination,$Label,$From,$To,$Publisher,$Hash,$Bytes)
        Assert-HyMt ($Url -eq 'https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF/resolve/02969629feae5b30a9c084179517a5de188f8862/Hy-MT3-1.8B-Q8_0.gguf') 'Hy-MT must use the official pinned Tencent revision.'
        Assert-HyMt ($Hash -eq '03e246991a57d31fe01ac203331e032eabd327ffd0098e570411b811f6119af8' -and $Bytes -eq 1908528448) 'Hy-MT download must supply the verified byte size and digest.'
        Assert-HyMt ($Destination -eq (Join-Path $fixture 'fresh\downloads\Hy-MT3-1.8B-Q8_0.gguf')) 'The GGUF must stay in the project data download cache.'
        $null = New-Item -ItemType Directory -Path (Split-Path -Parent $Destination) -Force
        [IO.File]::WriteAllText($Destination, 'offline acquisition boundary')
    }
    $actual = Get-InstallHyMtModelFile (Join-Path $fixture 'fresh')
    Assert-HyMt ($actual -eq (Join-Path $fixture 'fresh\downloads\Hy-MT3-1.8B-Q8_0.gguf')) 'Fresh acquisition must return its verified cache file.'
}
Write-Output 'PASS: fresh GGUF acquisition uses official pins and the project cache'

# Small real files exercise integrity, reuse, repair and import without a 1.9 GB fixture.
$script:HyMtModelBytes = 15
$script:HyMtModelHash = '060b98e297c739999ec19b488882cca7367fdc19d6b76f9502cde209597d726f'
$payload = [Text.Encoding]::UTF8.GetBytes('verified model!')
Assert-HyMt ($payload.Length -eq 15) 'Fixture payload size is wrong.'
$script:Downloads = 0
function Get-Download {
    param($Url,$Destination,$Label,$From,$To)
    $script:Downloads++
    $null = New-Item -ItemType Directory -Path (Split-Path -Parent $Destination) -Force
    [IO.File]::WriteAllBytes($Destination + '.part', $payload)
    Move-Item -LiteralPath ($Destination + '.part') -Destination $Destination -Force
}
foreach ($location in @('models\experimental\hy-mt3\Hy-MT3-1.8B-Q8_0.gguf', ('models\ollama\blobs\sha256-' + $script:HyMtModelHash), 'downloads\Hy-MT3-1.8B-Q8_0.gguf')) {
    $data = Join-Path $fixture ([guid]::NewGuid().ToString('N'))
    $file = Join-Path $data $location
    $null = New-Item -ItemType Directory -Path (Split-Path -Parent $file) -Force
    [IO.File]::WriteAllBytes($file, $payload)
    $actual = Get-InstallHyMtModelFile $data
    Assert-HyMt ($actual -eq $file -and $script:Downloads -eq 0) 'A verified project GGUF, blob or cache must be reused without downloading or copying weights.'
}
Write-Output 'PASS: verified experimental GGUF, Ollama blob and download cache are reused'

$data = Join-Path $fixture 'partial'
$cache = Join-Path $data 'downloads\Hy-MT3-1.8B-Q8_0.gguf'
$null = New-Item -ItemType Directory -Path (Split-Path -Parent $cache) -Force
[IO.File]::WriteAllText($cache, 'broken model!!!')
[IO.File]::WriteAllText($cache + '.part', 'incomplete')
$actual = Get-InstallHyMtModelFile $data
Assert-HyMt ($actual -eq $cache -and $script:Downloads -eq 1 -and -not (Test-Path -LiteralPath ($cache + '.part'))) 'Wrong hash and partial downloads must be repaired before model import.'
Assert-HyMt ((Get-FileHash -LiteralPath $cache -Algorithm SHA256).Hash -eq $script:HyMtModelHash) 'Repair must return verified weights.'
Write-Output 'PASS: corrupt and partial GGUF cache is repaired before import'

$script:Commands = [Collections.Generic.List[object]]::new()
function Invoke-InstallCommand {
    param($Executable,$Arguments)
    $script:Commands.Add(@{ executable=$Executable; arguments=@($Arguments) })
}
$emptyInventory = [pscustomobject]@{ models=@() }
Install-SelectedOllamaModel 'fixture-ollama.exe' 'hy-mt3:1.8b-q8_0' $data $emptyInventory
Assert-HyMt ($script:Commands.Count -eq 1 -and ($script:Commands[0].arguments -join '|') -eq ('create|hy-mt3:1.8b-q8_0|-f|' + (Join-Path $data 'models\hy-mt3\Modelfile'))) 'The canonical Hy-MT model must be imported locally, without an Ollama library pull.'
$manifest = [IO.File]::ReadAllText((Join-Path $data 'models\hy-mt3\Modelfile'))
Assert-HyMt ($manifest.Trim() -eq ('FROM "' + $cache.Replace('\','/') + '"')) 'Import must reference only the verified GGUF and retain the inferred model template.'
$script:Commands.Clear()
Install-SelectedOllamaModel 'fixture-ollama.exe' 'hy-mt3:1.8b-q8_0' $data ([pscustomobject]@{models=@([pscustomobject]@{name='hy-mt3:1.8b-q8_0';size=15})})
Install-SelectedOllamaModel 'fixture-ollama.exe' 'example/local-translator:latest' $data ([pscustomobject]@{models=@([pscustomobject]@{name='example/local-translator';size=10})})
Assert-HyMt ($script:Commands.Count -eq 0) 'Existing default and explicit custom models must remain untouched.'
Install-SelectedOllamaModel 'fixture-ollama.exe' 'qwen2.5:1.5b' $data $emptyInventory
Assert-HyMt ($script:Commands.Count -eq 1 -and ($script:Commands[0].arguments -join '|') -eq 'pull|qwen2.5:1.5b') 'Explicit absent Qwen selections must keep their supported pull behavior.'
$script:Commands.Clear()
$rejected = $false
try { Install-SelectedOllamaModel 'fixture-ollama.exe' 'example/missing:latest' $data $emptyInventory } catch { $rejected = $true }
Assert-HyMt ($rejected -and $script:Commands.Count -eq 0) 'Unavailable arbitrary custom models must not trigger an unrequested pull.'
Write-Output 'PASS: local Hy-MT import and explicit other model selections are preserved'

& {
    function Get-Download { throw [OperationCanceledException]::new('fixture cancelled') }
    $rejected = $false
    try { Install-SelectedOllamaModel 'fixture-ollama.exe' 'hy-mt3:1.8b-q8_0' (Join-Path $fixture 'cancelled') $emptyInventory } catch [OperationCanceledException] { $rejected = $true }
    Assert-HyMt ($rejected -and $script:Commands.Count -eq 0) 'Cancelled acquisition must propagate without creating a model.'
}
& {
    function Get-Download { param($Url,$Destination); $null = New-Item -ItemType Directory -Path (Split-Path -Parent $Destination) -Force; [IO.File]::WriteAllText($Destination, 'wrong payload!!') }
    $rejected = $false
    try { Install-SelectedOllamaModel 'fixture-ollama.exe' 'hy-mt3:1.8b-q8_0' (Join-Path $fixture 'bad-download') $emptyInventory } catch { $rejected = $true }
    Assert-HyMt ($rejected -and $script:Commands.Count -eq 0) 'A failed downloaded digest must prevent Ollama import.'
}
Write-Output 'PASS: cancellation and invalid downloads prevent model creation'
