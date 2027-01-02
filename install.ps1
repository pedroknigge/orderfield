# Install Orderfield on Windows. Finds Python 3.11+ and runs install.py.
$ErrorActionPreference = "Stop"

function Find-Python {
    $tries = New-Object System.Collections.Generic.List[object]
    if (Get-Command py -ErrorAction SilentlyContinue) { [void]$tries.Add(@("py", "-3")) }
    foreach ($name in @("python", "python3")) {
        if (Get-Command $name -ErrorAction SilentlyContinue) { [void]$tries.Add(@($name)) }
    }
    foreach ($cmd in $tries) {
        try {
            $prefix = @()
            if ($cmd.Count -gt 1) { $prefix = @($cmd[1]) }
            $out = & $cmd[0] @prefix -c "import sys; print(sys.version_info[0]); print(sys.version_info[1])" 2>$null
            if ($LASTEXITCODE -eq 0 -and @($out).Count -ge 2) {
                $major = [int]@($out)[0]; $minor = [int]@($out)[1]
                if ($major -gt 3 -or ($major -eq 3 -and $minor -ge 11)) { return $cmd }
            }
        } catch { }
    }
    throw "Orderfield needs Python 3.11+. Install it, then run this installer again. Tried: py -3, python, python3."
}

function Invoke-Python($cmd, [string[]]$more) {
    if ($cmd.Count -eq 1) { & $cmd[0] @more }
    else { & $cmd[0] $cmd[1] @more }
}

$py = Find-Python
$here = ""
if ($MyInvocation.MyCommand.Path) { $here = Split-Path -Parent $MyInvocation.MyCommand.Path }
$local = if ($here) { Join-Path $here "install.py" } else { "" }
$tmp = $null
if (-not ($local -and (Test-Path $local))) {
    $installed = Join-Path $env:USERPROFILE ".agents\skills\orderfield\install.py"
    if (($args.Count -gt 0 -and $args[0] -eq "doctor") -and (Test-Path $installed)) {
        $local = $installed
    } else {
        $tmp = Join-Path ([System.IO.Path]::GetTempPath()) ("orderfield-install-" + [guid]::NewGuid().ToString("n"))
        New-Item -ItemType Directory -Path $tmp | Out-Null
        $local = Join-Path $tmp "install.py"
        $base = if ($env:ORDERFIELD_RELEASE_BASE) { $env:ORDERFIELD_RELEASE_BASE.TrimEnd("/") } else { "https://github.com/pedroknigge/orderfield/releases/latest/download" }
        Invoke-WebRequest -UseBasicParsing -Uri "$base/install.py" -OutFile $local
        $sums = Join-Path $tmp "SHA256SUMS"
        Invoke-WebRequest -UseBasicParsing -Uri "$base/SHA256SUMS" -OutFile $sums
        $want = ""
        foreach ($line in Get-Content $sums) {
            $parts = ($line -split "\s+") | Where-Object { $_ }
            if ($parts.Count -ge 2 -and $parts[-1].TrimStart("*") -eq "install.py") { $want = $parts[0].ToLower() }
        }
        if (-not $want) { throw "SHA256SUMS has no entry for install.py" }
        $sha = [System.Security.Cryptography.SHA256]::Create()
        try {
            $got = ([BitConverter]::ToString($sha.ComputeHash([System.IO.File]::ReadAllBytes($local)))).Replace("-", "").ToLower()
        } finally {
            $sha.Dispose()
        }
        if ($got -ne $want) { throw "SHA-256 mismatch for install.py" }
    }
}
try {
    $more = if ($args.Count -gt 0 -and $args[0] -eq "doctor") {
        @($local) + @($args)
    } else {
        @($local, "--global", "--from-release") + @($args)
    }
    Invoke-Python $py $more
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $bin = Join-Path $env:USERPROFILE ".local\bin"
    $parts = @($env:PATH -split ";" | Where-Object { $_ })
    if (-not ($parts | Where-Object { $_.TrimEnd("\").ToLower() -eq $bin.TrimEnd("\").ToLower() })) {
        $env:PATH = "$bin;" + $env:PATH
    }
} finally {
    if ($tmp) { Remove-Item -Recurse -Force $tmp }
}
