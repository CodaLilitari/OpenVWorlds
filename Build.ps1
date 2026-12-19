# Windows x64. Microsoft Research Source License, see license.txt.
# Built with Virtual Worlds technology developed by Microsoft Research and
# contributors (http://www.vworlds.org/).
[CmdletBinding()]
param(
    [string]$Scratch = [IO.Path]::GetTempPath(),
    [string]$Runtime,
    [switch]$DesignOnly,
    [switch]$Fetch
)
$ErrorActionPreference = 'Stop'
if ($Runtime -and $DesignOnly) { throw 'The world check needs a full build. Omit -DesignOnly.' }
if (-not [Environment]::Is64BitProcess -or $env:OS -ne 'Windows_NT') {
    throw 'Run in an x64 Windows developer PowerShell with Rust and the MSVC build tools.'
}
$parent = Get-Item -LiteralPath $Scratch
if ($parent -isnot [IO.DirectoryInfo]) { throw 'Choose an existing external scratch folder.' }
for ($node = $parent; $node; $node = $node.Parent) {
    if ($node.FullName -eq $PSScriptRoot -or (Test-Path -LiteralPath (Join-Path $node.FullName '.git'))) {
        throw 'Keep scratch outside source folders and Git checkouts.'
    }
    if ($node.Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'Choose a local scratch path without a junction or symbolic link.'
    }
}
if ($Runtime) {
    $Runtime = (Get-Item -LiteralPath $Runtime).FullName
    foreach ($name in 'runtime.exe','runtime.manifest','vwsystem.dll','openvworlds_view.exe') {
        if (-not (Test-Path -LiteralPath (Join-Path $Runtime $name) -PathType Leaf)) {
            throw "Incomplete Lab runtime. Missing $name"
        }
    }
}
$cargo = (Get-Command cargo.exe -CommandType Application | Select-Object -First 1).Source
$work = Join-Path $parent.FullName ('openvworlds-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $work | Out-Null
$target = Join-Path $work 'target'
$out = Join-Path $work 'bin'
Write-Output "Build folder $work"
$names = @('openvworlds-design')
$selection = @()
if ($DesignOnly) {
    $selection = @('--lib','--bin','openvworlds-design')
} else {
    $names += 'openvworlds-host','openvworlds-lab-check','openvworlds-walk'
}
Push-Location -LiteralPath $PSScriptRoot
try {
    if ($Fetch) {
        & $cargo fetch --locked
        if ($LASTEXITCODE) { throw 'Could not fetch the locked dependencies.' }
    }
    & $cargo test --release --frozen --target-dir $target @selection
    if ($LASTEXITCODE) { throw 'Rust tests failed. For an empty Cargo cache use -Fetch on the first run.' }
    & $cargo build --release --frozen --target-dir $target @selection
    if ($LASTEXITCODE) { throw 'Rust build failed.' }
    New-Item -ItemType Directory -Path $out | Out-Null
    foreach ($name in $names) {
        Copy-Item -LiteralPath (Join-Path $target "release\$name.exe") -Destination $out
    }
    Copy-Item -LiteralPath 'license.txt','THIRD-PARTY.txt' -Destination $out
    $version = & (Join-Path $out 'openvworlds-design.exe') --version
    if ($LASTEXITCODE -or $version -ne 'OVW-DOCUMENT/1') { throw 'Converter launch failed.' }
    if ($Runtime) {
        & (Join-Path $out 'openvworlds-lab-check.exe') $Runtime $work
        if ($LASTEXITCODE) { throw 'Lab check failed. Keep the scratch logs for diagnosis.' }
    }
    Write-Output "Tools $out"
} finally {
    Pop-Location
}
