#Requires -Version 7.0
<#
.SYNOPSIS
clone / fetch / deploy / apply 共用的内部函数：命令捕获、POSIX 引号、.scratch 定位、ssh:// 解析与远端探测。

.DESCRIPTION
本文件只定义函数，由其他脚本 dot-source 使用，不单独执行。
所有 ssh / scp 调用都通过 Invoke-CommandCapture，便于统一拿到退出码与合并后的输出。
#>

function Invoke-CommandCapture {
    param([string]$Executable, [string[]]$Arguments)

    $output = & $Executable @Arguments 2>&1
    $exitCode = $LASTEXITCODE
    $text = ($output | ForEach-Object { $_.ToString() }) -join "`n"
    return [pscustomobject]@{
        ExitCode = $exitCode
        Text     = $text
    }
}

function ConvertTo-PosixSingleQuoted {
    param([string]$Text)

    return "'" + ($Text -replace "'", "'\''") + "'"
}

function Get-WorkspaceRoot {
    param([string]$Path)

    $separator = [System.IO.Path]::DirectorySeparatorChar
    $normalized = [System.IO.Path]::GetFullPath($Path).Replace([System.IO.Path]::AltDirectorySeparatorChar, $separator)
    $marker = '{0}.scratch{0}' -f $separator
    $index = $normalized.LastIndexOf($marker, [System.StringComparison]::OrdinalIgnoreCase)
    if ($index -lt 1) {
        throw "路径必须位于 workspace 的 .scratch 目录下：$Path"
    }
    $root = $normalized.Substring(0, $index)
    # 盘符根（C:）补分隔符，否则 Join-Path 会把 .trash 拼到当前目录
    if ($root -match '^[A-Za-z]:$') {
        $root += $separator
    }
    return $root
}

function Assert-UnderScratch {
    param([string]$Path)

    Get-WorkspaceRoot -Path $Path | Out-Null
}

function Get-RemoteClientOptions {
    param(
        [int]$Port = 0,
        [switch]$Interactive,
        [switch]$ForScp
    )

    $options = @()
    if ($Port -gt 0) {
        if ($ForScp) {
            $options += @('-P', [string]$Port)
        }
        else {
            $options += @('-p', [string]$Port)
        }
    }
    if (-not $Interactive) {
        $options += @('-o', 'BatchMode=yes')
    }
    $options += @('-o', 'ConnectTimeout=15')
    return $options
}

function Format-CommandLine {
    param([string]$Executable, [string[]]$Arguments)

    $parts = foreach ($argument in $Arguments) {
        if ($argument -match '[\s"]') {
            '"' + ($argument -replace '"', '\"') + '"'
        }
        else {
            $argument
        }
    }
    return ((@($Executable) + @($parts)) -join ' ')
}

# ssh://[user@]host[:port]/绝对路径
# 路径按字面使用，不做百分号解码；Windows 路径必须带盘符，不会被误判为远端
function ConvertFrom-SshUri {
    param([string]$Uri)

    $pattern = '^ssh://(?:(?<user>[A-Za-z0-9._-]+)@)?(?<host>[A-Za-z0-9._-]+)(?::(?<port>[0-9]+))?(?<path>/.*)?$'
    $match = [regex]::Match($Uri, $pattern, [System.Text.RegularExpressions.RegexOptions]::IgnoreCase)
    if (-not $match.Success) {
        throw "无法从 ssh:// 目标解析出主机：$Uri；格式为 ssh://[user@]host[:port]/绝对路径"
    }

    $hostName = if ($match.Groups['user'].Success) {
        '{0}@{1}' -f $match.Groups['user'].Value, $match.Groups['host'].Value
    }
    else {
        $match.Groups['host'].Value
    }
    if ($hostName.StartsWith('-')) {
        throw "ssh:// 目标的主机不能以 - 开头：$Uri"
    }

    $portValue = 0
    if ($match.Groups['port'].Success) {
        $portValue = [int]$match.Groups['port'].Value
        if ($portValue -lt 1 -or $portValue -gt 65535) {
            throw "ssh:// 目标的端口无效：$Uri；端口范围是 1-65535"
        }
    }

    if (-not $match.Groups['path'].Success) {
        throw "ssh:// 目标必须包含远端绝对路径：$Uri"
    }
    $remotePath = $match.Groups['path'].Value
    if ($remotePath -match '[\r\n\t]') {
        throw "ssh:// 目标的远端路径不能包含控制字符：$Uri"
    }
    while ($remotePath.Length -gt 1 -and $remotePath.EndsWith('/')) {
        $remotePath = $remotePath.Substring(0, $remotePath.Length - 1)
    }
    if ($remotePath -eq '/') {
        throw "ssh:// 目标必须指向具体文件或子目录，不能是远端根目录：$Uri"
    }

    return [pscustomobject]@{
        Host       = $hostName
        Port       = $portValue
        RemotePath = $remotePath
    }
}

# 返回 dir / file / link / missing；ssh 自身失败时抛出
function Get-RemotePathKind {
    param(
        [Parameter(Mandatory)][string]$HostName,
        [int]$Port = 0,
        [switch]$Interactive,
        [Parameter(Mandatory)][string]$RemotePath
    )

    $quotedRemote = ConvertTo-PosixSingleQuoted -Text $RemotePath
    $probeCommand = "if [ -L $quotedRemote ]; then printf link; elif [ -d $quotedRemote ]; then printf dir; elif [ -f $quotedRemote ]; then printf file; else printf missing; fi"
    $sshOptions = Get-RemoteClientOptions -Port $Port -Interactive:$Interactive
    $probe = Invoke-CommandCapture -Executable 'ssh' -Arguments ($sshOptions + @($HostName, $probeCommand))
    if ($probe.ExitCode -ne 0) {
        throw "ssh 探测远端路径失败（exit $($probe.ExitCode)）：$($probe.Text)"
    }

    # ssh 可能把主机警告等文本混进输出，取最后一个可识别的类型标记
    $kind = ($probe.Text -split "`n" |
            ForEach-Object { $_.Trim() } |
            Where-Object { $_ -in @('dir', 'file', 'link', 'missing') } |
            Select-Object -Last 1)
    if ($null -eq $kind) {
        throw "ssh 探测输出无法识别：$($probe.Text)"
    }
    return $kind
}
