<# Reference written by Visio itself: a group of two shapes, a connector glued to a shape
   inside the group, a nested group, two layers (one hidden), a background page. #>
param([Parameter(Mandatory = $true)][string]$JobDir)
$ErrorActionPreference = 'Stop'
$out = Join-Path $JobDir 'out'; New-Item -ItemType Directory -Force $out | Out-Null
$app = $null
try {
    $app = New-Object -ComObject Visio.InvisibleApp
    $app.AlertResponse = 1
    $doc = $app.Documents.Add('')
    $page = $doc.Pages.Item(1)
    $page.Name = 'Structure'
    $a = $page.DrawRectangle(1, 5, 2, 5.5); $a.Text = 'A'
    $b = $page.DrawRectangle(1, 4, 2, 4.5); $b.Text = 'B'
    $c = $page.DrawOval(4, 4, 5, 5); $c.Text = 'C'
    $win = $app.ActiveWindow
    $sel = $page.CreateSelection(0)   # visSelTypeEmpty
    $sel.Select($a, 2); $sel.Select($b, 2)
    $g = $sel.Group()
    $g.Text = ''
    $d = $page.DrawRectangle(6, 1, 7, 1.5); $d.Text = 'D'
    $e = $page.DrawRectangle(6, 2, 7, 2.5); $e.Text = 'E'
    $sel2 = $page.CreateSelection(0); $sel2.Select($d, 2); $sel2.Select($e, 2)
    $g2 = $sel2.Group()
    $sel3 = $page.CreateSelection(0); $sel3.Select($g2, 2); $sel3.Select($c, 2)
    $outer = $sel3.Group()
    $conn = $page.Drop($app.ConnectorToolDataObject, 3, 3)
    $conn.CellsU('BeginX').GlueTo($a.CellsU('PinX'))
    $conn.CellsU('EndX').GlueTo($c.CellsU('PinX'))
    $l1 = $page.Layers.Add('Network')
    $l2 = $page.Layers.Add('Hidden notes')
    $l1.Add($a, 0)
    $l2.Add($d, 0)
    $l2.CellsC(4).FormulaU = '0'   # visLayerVisible
    $bg = $doc.Pages.Add(); $bg.Name = 'Bg'; $bg.Background = 1
    $page.BackPage = 'Bg'
    $doc.SaveAs([string](Join-Path $out 'structure.vsdx')) | Out-Null
    $page.Export([string](Join-Path $out 'structure.png'))
    $doc.Saved = $true; $doc.Close()
    '{"ok": true}' | Set-Content (Join-Path $out 'done.json')
} catch {
    @{ ok = $false; error = $_.Exception.Message; at = $_.InvocationInfo.PositionMessage } | ConvertTo-Json | Set-Content (Join-Path $out 'done.json')
} finally { if ($app) { $app.Quit() } }
