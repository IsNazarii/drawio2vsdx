<# Visio's own arrowheads: one line per BeginArrow/EndArrow index 0..45, exported as PNG. #>
param([Parameter(Mandatory = $true)][string]$JobDir)
$ErrorActionPreference = 'Stop'
$out = Join-Path $JobDir 'out'; New-Item -ItemType Directory -Force $out | Out-Null
$app = $null
try {
    $app = New-Object -ComObject Visio.InvisibleApp
    $app.AlertResponse = 1
    $doc = $app.Documents.Add('')
    $page = $doc.Pages.Item(1)
    $page.PageSheet.CellsU('PageWidth').FormulaU = '12 in'
    $page.PageSheet.CellsU('PageHeight').FormulaU = '12 in'
    for ($i = 0; $i -le 45; $i++) {
        $col = [math]::Floor($i / 16); $row = $i % 16
        $x = 0.5 + $col * 4; $y = 11.5 - $row * 0.7
        $l = $page.DrawLine($x, $y, $x + 2.2, $y)
        $l.CellsU('EndArrow').FormulaU = "$i"
        $l.CellsU('BeginArrow').FormulaU = "$i"
        $l.CellsU('EndArrowSize').FormulaU = '2'
        $l.CellsU('BeginArrowSize').FormulaU = '2'
        $t = $page.DrawRectangle($x + 2.4, $y - 0.15, $x + 3.0, $y + 0.15)
        $t.CellsU('LinePattern').FormulaU = '0'
        $t.CellsU('FillPattern').FormulaU = '0'
        $t.Text = "$i"
    }
    $page.Export([string](Join-Path $out 'arrows.png'))
    $doc.SaveAs([string](Join-Path $out 'arrows.vsdx')) | Out-Null
    $doc.Saved = $true
    $doc.Close()
    '{"ok": true}' | Set-Content (Join-Path $out 'done.json')
} catch {
    @{ ok = $false; error = $_.Exception.Message; at = $_.InvocationInfo.PositionMessage } | ConvertTo-Json | Set-Content (Join-Path $out 'done.json')
} finally { if ($app) { $app.Quit() } }
