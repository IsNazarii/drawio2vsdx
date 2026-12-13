<# Reference written by Visio itself: text fields with the current date/time (NOW()) in
   several formats, inside other text. done.json lists the text Visio shows for each shape. #>
param([Parameter(Mandatory = $true)][string]$JobDir)
$ErrorActionPreference = 'Stop'
$out = Join-Path $JobDir 'out'; New-Item -ItemType Directory -Force $out | Out-Null
$app = $null
try {
    $app = New-Object -ComObject Visio.InvisibleApp
    $app.AlertResponse = 1
    $doc = $app.Documents.Add('')
    $page = $doc.Pages.Item(1)
    $shown = @{}
    # built-in formats (VisFieldFormats codes) and custom format pictures
    $cases = @(
        @('code20', 20, $null), @('code21', 21, $null), @('code30', 30, $null), @('code200', 200, $null),
        @('code201', 201, $null), @('code210', 210, $null), @('code211', 211, $null),
        @('pic_yyyy', 0, '"yyyy"'), @('pic_iso', 0, '"yyyy-MM-dd HH:mm:ss"'),
        @('pic_long', 0, '"dddd, MMMM d, yyyy h:mm tt"'), @('pic_lit', 0, '"yyyy\T\x\"'),
        @('pic_short', 0, '"{{d}}"'), @('pic_c', 0, '"c"'), @('pic_C', 0, '"C"'), @('pic_T', 0, '"T"')
    )
    $y = 10.5
    foreach ($c in $cases) {
        $s = $page.DrawRectangle(1, $y, 5, $y + 0.4); $y -= 0.6
        $s.Text = 'a  b'
        $chars = $s.Characters
        $chars.Begin = 2; $chars.End = 2
        $chars.AddCustomFieldU('NOW()', $c[1])
        if ($c[2]) { $s.CellsU('Fields.Format').FormulaU = $c[2] }
        $s.Name = $c[0]
        $shown[$c[0]] = @{ text = $s.Characters.Text; format = $s.CellsU('Fields.Format').FormulaU }
    }
    $doc.SaveAs([string](Join-Path $out 'fields.vsdx')) | Out-Null
    $doc.Saved = $true; $doc.Close()
    @{ ok = $true; shown = $shown } | ConvertTo-Json -Depth 4 | Set-Content -Encoding UTF8 (Join-Path $out 'done.json')
} catch {
    @{ ok = $false; error = $_.Exception.Message; at = $_.InvocationInfo.PositionMessage } | ConvertTo-Json | Set-Content (Join-Path $out 'done.json')
} finally { if ($app) { $app.Quit() } }
