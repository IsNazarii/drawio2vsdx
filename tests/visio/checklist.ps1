<#
Facts for the manual checklist (out/manual-check/ПЕРЕВІРКА.md), read from real Visio:
pages and background pages, layers, every shape (type, picture or group, text as shown,
layers, hyperlinks, screen tip, Shape Data, character formats), page data; and what a
person would try by hand: edit a label, recolour a member of a vector icon, export icons
at 300 dpi to look at their sharpness. Run by tests/visio/checklist.py (scheduled task in
the user's session, like check.ps1).

Input : <JobDir>\job.json  {"files": [...], "edit"|"recolour"|"icons": {"file": [[page index, shape ID], ...]}}
Output: <JobDir>\out\<name>.facts.json, <JobDir>\out\<name>-<shape>.png, done.json
#>
param([Parameter(Mandatory = $true)][string]$JobDir)
$ErrorActionPreference = 'Stop'
$out = Join-Path $JobDir 'out'; New-Item -ItemType Directory -Force $out | Out-Null
$job = Get-Content -Raw -Encoding UTF8 (Join-Path $JobDir 'job.json') | ConvertFrom-Json

$visSectionCharacter = 3
$visSectionProp = 243
$visSectionLayer = 241

function All-Shapes($shapes) {
    foreach ($s in $shapes) { $s; if ($s.Type -eq 2) { All-Shapes $s.Shapes } }
}

function Props($sheet) {
    $rows = @()
    if ($sheet.SectionExists($visSectionProp, 0)) {
        for ($r = 0; $r -lt $sheet.RowCount($visSectionProp); $r++) {
            $rows += , @{ name = $sheet.CellsSRC($visSectionProp, $r, 0).RowNameU; label = $sheet.CellsSRC($visSectionProp, $r, 2).ResultStr(''); value = $sheet.CellsSRC($visSectionProp, $r, 0).ResultStr('') }
        }
    }
    return , $rows
}

function Shape-Facts($s) {
    $f = [ordered]@{ id = $s.ID; name = $s.NameU; type = $s.Type; text = $s.Characters.Text }
    try { $f.parent = $s.Parent.ID } catch { }
    if ($s.Type -eq 4) { $f.foreign = $s.ForeignType }
    if ($s.Type -eq 2) { $f.members = $s.Shapes.Count }
    $f.layers = @(for ($i = 1; $i -le $s.LayerCount; $i++) { $s.Layer($i).NameU })
    $f.links = @(foreach ($h in $s.Hyperlinks) { @{ address = $h.Address; sub = $h.SubAddress; description = $h.Description } })
    if ($s.CellExistsU('Comment', 0)) { $f.tip = $s.CellsU('Comment').ResultStr('') }
    $p = Props $s; if ($p.Count) { $f.data = $p }
    if ($s.CellExistsU('ConLineJumpCode', 0)) { $f.jump = $s.CellsU('ConLineJumpCode').ResultIU }
    if ($s.CellExistsU('LockTextEdit', 0)) { $f.lock_text = $s.CellsU('LockTextEdit').ResultIU }
    if ($s.CellExistsU('FillForegnd', 0)) { $f.fill = $s.CellsU('FillForegnd').ResultStr('') }
    $chars = @()
    if ($s.SectionExists($visSectionCharacter, 0)) {
        for ($r = 0; $r -lt $s.RowCount($visSectionCharacter); $r++) {
            $chars += , @{ color = $s.CellsSRC($visSectionCharacter, $r, 1).ResultStr(''); style = $s.CellsSRC($visSectionCharacter, $r, 2).ResultIU }
        }
    }
    $f.chars = $chars
    return $f
}

$app = $null
try {
    Get-Process VISIO -ErrorAction SilentlyContinue | Stop-Process -Force
    $app = New-Object -ComObject Visio.InvisibleApp
    $app.AlertResponse = 1
    try { $app.Settings.SetRasterExportResolution(3, 300, 300, 0) } catch { }   # custom, 300 x 300 per inch
    foreach ($name in $job.files) {
        $stem = [IO.Path]::GetFileNameWithoutExtension($name)
        $doc = $app.Documents.OpenEx([string](Join-Path $JobDir $name), 8)   # visOpenDontList
        $res = [ordered]@{ file = $name; pages = @() }
        foreach ($page in $doc.Pages) {
            $p = [ordered]@{ name = $page.NameU; background = [bool]$page.Background }
            try { if ($page.BackPage) { $p.back_page = $page.BackPage.NameU } } catch { }
            $p.data = Props $page.PageSheet
            $p.layers = @(for ($r = 0; $r -lt $page.PageSheet.RowCount($visSectionLayer); $r++) {
                    $c = { param($i) $page.PageSheet.CellsSRC($visSectionLayer, $r, $i) }
                    @{ name = (& $c 0).ResultStr(''); visible = (& $c 4).ResultIU; lock = (& $c 7).ResultIU }
                })
            if ($page.Background) { $p.fill = @(All-Shapes $page.Shapes | ForEach-Object { $_.CellsU('FillForegnd').ResultStr('') }) }
            $p.shapes = @(All-Shapes $page.Shapes | ForEach-Object { Shape-Facts $_ })
            $res.pages += , $p
        }
        function Find($pi, $id) { $pg = $doc.Pages.Item([int]$pi); foreach ($x in (All-Shapes $pg.Shapes)) { if ($x.ID -eq [int]$id) { return $x } }; return $null }
        # by hand: edit labels (then undo)
        $res.edit = @()
        foreach ($t in @($job.edit.$name)) {
            if (-not $t) { continue }
            $s = Find $t[0] $t[1]
            if ($s -eq $null) { $res.edit += , @{ page = $t[0]; id = $t[1]; error = 'not found' }; continue }
            $before = $s.Characters.Text
            $scope = $app.BeginUndoScope('d2v edit')
            $s.Characters.Text = 'Edited'
            $after = $s.Characters.Text
            $app.EndUndoScope($scope, $true); $app.Undo()
            $res.edit += , @{ page = $t[0]; id = $t[1]; before = $before; after = $after; restored = $s.Characters.Text }
        }
        # by hand: recolour the first filled member of vector icon groups (then undo)
        $res.recolour = @()
        foreach ($t in @($job.recolour.$name)) {
            if (-not $t) { continue }
            $g = Find $t[0] $t[1]
            $m = $null; foreach ($x in $g.Shapes) { if ($m -eq $null -and $x.CellsU('FillPattern').ResultIU -ne 0) { $m = $x } }
            if ($m -eq $null) { $res.recolour += , @{ id = $t[1]; error = 'no filled member' }; continue }
            $before = $m.CellsU('FillForegnd').ResultStr('')
            $scope = $app.BeginUndoScope('d2v recolour')
            $m.CellsU('FillForegnd').FormulaU = 'RGB(255,0,0)'
            $after = $m.CellsU('FillForegnd').ResultStr('')
            $app.EndUndoScope($scope, $true); $app.Undo()
            $res.recolour += , @{ id = $t[1]; member = $m.ID; before = $before; after = $after; restored = $m.CellsU('FillForegnd').ResultStr('') }
        }
        # icons at 300 dpi, to look at their sharpness
        $res.exports = @()
        foreach ($t in @($job.icons.$name)) {
            if (-not $t) { continue }
            $x = Find $t[0] $t[1]
            $png = [string](Join-Path $out ("{0}-p{1}-{2}.png" -f $stem, $t[0], $t[1]))
            try { $x.Export($png); $res.exports += , [IO.Path]::GetFileName($png) } catch { $res.exports += , ('error: ' + $_.Exception.Message) }
        }
        $doc.Saved = $true; $doc.Close()
        $res | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 (Join-Path $out "$stem.facts.json")
    }
    '{"ok": true}' | Set-Content (Join-Path $out 'done.json')
} catch {
    @{ ok = $false; error = $_.Exception.Message; at = $_.InvocationInfo.PositionMessage } | ConvertTo-Json | Set-Content (Join-Path $out 'done.json')
} finally { if ($app) { $app.Quit() } }
