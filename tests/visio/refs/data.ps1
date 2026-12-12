<# Reference written by Visio itself: Shape Data rows, hyperlinks (URL and page), screen tip. #>
param([Parameter(Mandatory = $true)][string]$JobDir)
$ErrorActionPreference = 'Stop'
$out = Join-Path $JobDir 'out'; New-Item -ItemType Directory -Force $out | Out-Null
$app = $null
try {
    $app = New-Object -ComObject Visio.InvisibleApp
    $app.AlertResponse = 1
    $doc = $app.Documents.Add('')
    $page = $doc.Pages.Item(1); $page.Name = 'Main'
    $p2 = $doc.Pages.Add(); $p2.Name = 'Second page'
    $s = $page.DrawRectangle(1, 1, 3, 2); $s.Text = 'Router-1'
    foreach ($kv in @(@('ip', '10.0.0.1'), @('model', 'ISR4331'), @('serial_no', 'Ф-123'))) {
        $r = $s.AddNamedRow(243, $kv[0], 0)   # visSectionProp
        $s.CellsU("Prop.$($kv[0]).Value").FormulaU = '"' + $kv[1] + '"'
        $s.CellsU("Prop.$($kv[0]).Label").FormulaU = '"' + $kv[0] + ' label"'
    }
    $h = $s.AddHyperlink()
    $h.Address = 'https://example.com/device?id=1'
    $h.Description = 'device page'
    $h2 = $s.AddHyperlink()
    $h2.SubAddress = 'Second page'
    $h2.Description = 'to page 2'
    $s.CellsU('Comment').FormulaU = '"tooltip text"'
    $doc.SaveAs([string](Join-Path $out 'data.vsdx')) | Out-Null
    $doc.Saved = $true; $doc.Close()
    '{"ok": true}' | Set-Content (Join-Path $out 'done.json')
} catch {
    @{ ok = $false; error = $_.Exception.Message; at = $_.InvocationInfo.PositionMessage } | ConvertTo-Json | Set-Content (Join-Path $out 'done.json')
} finally { if ($app) { $app.Quit() } }
