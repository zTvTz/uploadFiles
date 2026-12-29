$ErrorActionPreference = "Stop"

$ReportPath = "D:\杂物\uploadFiles\rigby2d-v43c-cross-project-audit-fixed-20261229-221758.txt"
$Agent = "D:\AIProjects\Rigby2D-Agent"
$Mcp = "D:\AIProjects\Rigby2D-MCP"
$Rigby = "D:\AIProjects\Rigby2D"

$Lines = New-Object System.Collections.Generic.List[string]
$Comparison = [System.StringComparison]::OrdinalIgnoreCase

function Add-Line([string]$Text) {
    $Lines.Add($Text)
}

function Test-LiteralPatterns(
    [string]$Text,
    [string[]]$Patterns
) {
    foreach ($pattern in $Patterns) {
        if ($Text.IndexOf($pattern, $Comparison) -ge 0) {
            return $true
        }
    }
    return $false
}

function Inspect-File(
    [string]$Project,
    [string]$RelativePath,
    [string]$FullPath,
    [string[]]$Patterns
) {
    if (!(Test-Path -LiteralPath $FullPath -PathType Leaf)) {
        Add-Line "[MISSING] $Project\$RelativePath"
        return
    }

    $Hash = (Get-FileHash -LiteralPath $FullPath -Algorithm SHA256).Hash

    Add-Line ""
    Add-Line "===== $Project\$RelativePath ====="
    Add-Line "SHA256: $Hash"

    $Content = [System.IO.File]::ReadAllLines($FullPath)
    $Hits = 0

    for ($i = 0; $i -lt $Content.Length; $i++) {
        if (Test-LiteralPatterns $Content[$i] $Patterns) {
            $Hits++
            Add-Line ("{0,5}: {1}" -f ($i + 1), $Content[$i].TrimEnd())
        }
    }

    if ($Hits -eq 0) {
        Add-Line "[NO MATCH]"
    }

    Add-Line "MATCH_COUNT: $Hits"
}

Add-Line "RIGBY2D V4.3-C CROSS-PROJECT READ-ONLY AUDIT"
Add-Line "TIME: $(Get-Date -Format o)"
Add-Line "MODE: READ ONLY"
Add-Line "MATCH_MODE: LITERAL STRING"
Add-Line "Agent: $Agent"
Add-Line "MCP: $Mcp"
Add-Line "Rigby2D: $Rigby"

$AgentPatterns = @(
    "permission_allowed",
    "READ_ONLY",
    "MUTATING",
    "allow_project_edits",
    "allow_destructive_actions",
    "expected_schema",
    "inputSchema",
    "isError",
    "repeated_failure_blocked",
    "call_tool",
    "Draft202012Validator",
    "additionalProperties",
    "schema"
)

$McpPatterns = @(
    "checkArguments",
    "TYPE_CHECKS",
    "additionalProperties",
    "exclusiveMinimum",
    "minItems",
    "maxItems",
    "anyOf",
    "function createServer",
    "createServer",
    "new Map",
    "protocolVersion",
    "initialize",
    "SUPPORTED",
    "function writable",
    "writable(",
    "realpath",
    "symlink",
    "writeFile",
    "rename",
    "mkdir",
    "tools/list",
    "tools/call"
)

$RigbyPatterns = @(
    "inputSchema",
    "input_schema",
    "additionalProperties",
    "required:",
    "type:",
    "readOnlyHint",
    "destructiveHint",
    "writeFile",
    "writeFileSync",
    "rename",
    "mkdir",
    "delete",
    "remove",
    "overwrite",
    "export"
)

Add-Line ""
Add-Line "######## AGENT SECURITY CONTRACT ########"

$AgentFiles = @(
    "src\rigby2d_agent\tool_permissions.py",
    "src\rigby2d_agent\tool_execution_loop.py",
    "src\rigby2d_agent\task_verifier.py",
    "src\rigby2d_agent\mcp_runtime.py",
    "src\rigby2d_agent\tool_validator.py",
    "tests\test_tool_execution_loop.py",
    "tests\test_task_verifier.py"
)

foreach ($rel in $AgentFiles) {
    Inspect-File "AGENT" $rel (Join-Path $Agent $rel) $AgentPatterns
}

Add-Line ""
Add-Line "######## MCP SERVER SECURITY CONTRACT ########"

$McpFiles = @(
    "src\mcp\protocol.js",
    "src\mcp\tools.js",
    "src\mcp\edits.js",
    "src\mcp\authoring.js"
)

foreach ($rel in $McpFiles) {
    Inspect-File "MCP" $rel (Join-Path $Mcp $rel) $McpPatterns
}

Add-Line ""
Add-Line "######## ORIGINAL RIGBY2D TOOL DEFINITIONS ########"

$Extensions = @(".js", ".mjs", ".cjs", ".ts", ".json")

$Excluded = @(
    "\node_modules\",
    "\.git\",
    "\dist\",
    "\build\",
    "\.venv\",
    "\vendor\"
)

$RigbyFiles = @()
$AllFiles = Get-ChildItem -LiteralPath $Rigby -Recurse -File

foreach ($file in $AllFiles) {
    if ($Extensions -notcontains $file.Extension.ToLowerInvariant()) {
        continue
    }

    $Skip = $false

    foreach ($part in $Excluded) {
        if ($file.FullName.IndexOf($part, $Comparison) -ge 0) {
            $Skip = $true
            break
        }
    }

    if (!$Skip) {
        $RigbyFiles += $file
    }

    if ($RigbyFiles.Count -ge 500) {
        break
    }
}

Add-Line "SCANNED_FILE_LIMIT: 500"
Add-Line "SCANNED_FILE_COUNT: $($RigbyFiles.Count)"

$RigbyTotalHits = 0

foreach ($file in $RigbyFiles) {
    $relative = $file.FullName.Substring($Rigby.Length).TrimStart("\")
    $content = [System.IO.File]::ReadAllLines($file.FullName)
    $fileHits = New-Object System.Collections.Generic.List[string]

    for ($i = 0; $i -lt $content.Length; $i++) {
        if (Test-LiteralPatterns $content[$i] $RigbyPatterns) {
            $fileHits.Add(
                ("{0,5}: {1}" -f ($i + 1), $content[$i].TrimEnd())
            )
        }
    }

    if ($fileHits.Count -gt 0) {
        $RigbyTotalHits += $fileHits.Count

        Add-Line ""
        Add-Line "===== RIGBY2D\$relative ====="
        Add-Line (
            "SHA256: " +
            (Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash
        )

        foreach ($hit in ($fileHits | Select-Object -First 40)) {
            Add-Line $hit
        }

        if ($fileHits.Count -gt 40) {
            Add-Line "[TRUNCATED: $($fileHits.Count - 40) additional matches]"
        }
    }
}

Add-Line ""
Add-Line "RIGBY2D_TOTAL_MATCHES: $RigbyTotalHits"
Add-Line ""
Add-Line "AUDIT_COMPLETE"
Add-Line "No project files were written by this script."

[System.IO.File]::WriteAllLines(
    $ReportPath,
    $Lines,
    (New-Object System.Text.UTF8Encoding($true))
)

Write-Host "REPORT=$ReportPath"
Write-Host "RESULT=SUCCESS"