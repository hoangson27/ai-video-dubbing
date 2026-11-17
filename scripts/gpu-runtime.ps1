# Shared explicit setup entry point. Dot-sourcing never probes or installs a runtime.
function Invoke-AivdWhisperGpuSetup {
    param(
        [string]$Python,
        [string]$DataDir,
        [ValidateSet('auto','cpu','gpu')][string]$Mode = 'auto',
        [string]$EngineDir,
        [scriptblock]$RunCommand
    )
    if (-not $DataDir -or $DataDir -notmatch '^[A-Za-z]:[\\/]' -or $DataDir.Contains([char]0)) {
        throw 'Whisper GPU runtime data directory must be an absolute local path.'
    }
    if (-not $Python -or -not $RunCommand) { throw 'Whisper GPU runtime setup needs Python and a checked command runner.' }
    $resolvedData = [IO.Path]::GetFullPath($DataDir)
    $arguments = @('-X','utf8','-E','-s','-B','-m','dubbing.gpu_runtime','--data-dir',$resolvedData,'--mode',$Mode.ToLowerInvariant())
    Push-Location -LiteralPath $EngineDir
    try { & $RunCommand $Python $arguments }
    finally { Pop-Location }
}
