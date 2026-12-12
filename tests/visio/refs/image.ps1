<# Reference written by Visio itself: an imported PNG and an imported SVG with text. #>
param([Parameter(Mandatory = $true)][string]$JobDir)
$ErrorActionPreference = 'Stop'
$out = Join-Path $JobDir 'out'; New-Item -ItemType Directory -Force $out | Out-Null
$app = $null
try {
    $app = New-Object -ComObject Visio.InvisibleApp
    $app.AlertResponse = 1
    $doc = $app.Documents.Add('')
    $page = $doc.Pages.Item(1)
    $png = $page.Import([string](Join-Path $JobDir 'icon.png'))
    $png.Text = 'png label'
    $png.CellsU('PinX').FormulaU = '2 in'; $png.CellsU('PinY').FormulaU = '8 in'
    $svg = $page.Import([string](Join-Path $JobDir 'icon.svg'))
    $svg.Text = 'svg label'
    $svg.CellsU('PinX').FormulaU = '5 in'; $svg.CellsU('PinY').FormulaU = '8 in'
    $doc.SaveAs([string](Join-Path $out 'image.vsdx')) | Out-Null
    $page.Export([string](Join-Path $out 'image.png'))
    $doc.Saved = $true; $doc.Close()
    '{"ok": true}' | Set-Content (Join-Path $out 'done.json')
} catch {
    @{ ok = $false; error = $_.Exception.Message; at = $_.InvocationInfo.PositionMessage } | ConvertTo-Json | Set-Content (Join-Path $out 'done.json')
} finally { if ($app) { $app.Quit() } }
