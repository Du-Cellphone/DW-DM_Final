param([string]$Results = (Join-Path $PSScriptRoot 'results'))
$ErrorActionPreference = 'Stop'
$source = (Resolve-Path -LiteralPath (Join-Path $Results '在线零售商品搭配与客户分群分析报告.docx')).Path
$target = [IO.Path]::ChangeExtension($source, '.pdf')
$tempPdf = Join-Path (Split-Path $target) ([IO.Path]::GetRandomFileName() + '.pdf')
$app = New-Object -ComObject 'KWPS.Application'
$isolated = $app.Documents.Count -eq 0
$previousAlerts = $app.DisplayAlerts
try {
    if ($isolated) { $app.Visible = $false }
    $app.DisplayAlerts = 0
    $doc = $app.Documents.Open($source, $false, $true)
    try { $doc.ExportAsFixedFormat($tempPdf, 17) }
    finally { $doc.Close(0) }
    Move-Item -Force -LiteralPath $tempPdf -Destination $target
    Get-Item -LiteralPath $target
} finally {
    $app.DisplayAlerts = $previousAlerts
    if ($isolated -and $app.Documents.Count -eq 0) { $app.Quit() }
    if (Test-Path -LiteralPath $tempPdf) { Remove-Item -LiteralPath $tempPdf }
}
