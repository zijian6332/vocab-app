# Build the pinned fsrs-rs adapter, using either a private or system Rust install.
[CmdletBinding()]
param([switch]$Offline)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$rust = Join-Path $root '.build\fsrs-rust'
$target = Join-Path $root '.build\fsrs-fit-target'
$manifest = Join-Path $PSScriptRoot 'Cargo.toml'
$old = @{}
foreach ($name in 'CARGO_HOME','RUSTUP_HOME','CARGO_TARGET_DIR','Path') {
    $old[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
try {
    if (Test-Path -LiteralPath "$rust\cargo\bin\cargo.exe") {
        $env:CARGO_HOME = "$rust\cargo"
        $env:RUSTUP_HOME = "$rust\rustup"
        $bin = "$env:RUSTUP_HOME\toolchains\stable-x86_64-pc-windows-gnu\lib\rustlib\x86_64-pc-windows-gnu\bin\self-contained"
        $env:Path = "$rust\mingw64\bin;$bin;$env:CARGO_HOME\bin;$env:Path"
    }
    $env:CARGO_TARGET_DIR = $target
    $cargo = (Get-Command cargo.exe -CommandType Application | Select-Object -First 1).Source
    $options = @('build','--manifest-path',$manifest,'--locked','--release')
    if ($Offline) { $options += '--offline' }
    & $cargo @options
    if ($LASTEXITCODE -ne 0) { throw 'FSRS Rust build failed' }
    $exe = Join-Path $target 'release\fsrs_fit.exe'
    $result = '{"items":[]}' | & $exe | ConvertFrom-Json
    if ($LASTEXITCODE -ne 0 -or $result.engine -ne 'fsrs-rs-6.6.2' -or $result.status -ne 'insufficient') {
        throw 'FSRS Rust smoke test failed'
    }
    Write-Output $exe
} finally {
    foreach ($name in $old.Keys) {
        [Environment]::SetEnvironmentVariable($name, $old[$name], 'Process')
    }
}
