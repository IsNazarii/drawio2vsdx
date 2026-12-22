<#
Checks .vsdx files in real Microsoft Visio (run inside the logged-on user's session by
tests/visio/remote.py through a scheduled task: Office COM is not supported in an SSH session).

Input : <JobDir>\job.json  {"files": ["a.vsdx", ...], "drag_limit": 40, "save_copy": true}
Output: <JobDir>\out\<name>.json  per file, <JobDir>\out\<name>-p<N>.png  per page,
        <JobDir>\out\<name>.visio.vsdx  the file as Visio saves it (save_copy),
        <JobDir>\out\done.json  when finished (also on failure); progress.log while running.

Paths passed to COM must be plain [string]: Join-Path returns a PSObject-wrapped string
and Documents.OpenEx then hangs forever.

Per file:
  * open      : Documents.OpenEx; exception text; new Visio log files in %TEMP% (repairs)
  * shapes    : every shape (recursing into groups): ID, type, cells, connector geometry
  * connects  : Visio's own glue table
  * text      : TEXTWIDTH/TEXTHEIGHT measured by Visio vs the text block (overflow)
  * drag      : move each glued shape, record connector ends / dependent labels, undo
  * png       : Page.Export
#>
param([Parameter(Mandatory = $true)][string]$JobDir)

$ErrorActionPreference = 'Stop'
$out = Join-Path $JobDir 'out'
New-Item -ItemType Directory -Force $out | Out-Null
$job = Get-Content -Raw -Encoding UTF8 (Join-Path $JobDir 'job.json') | ConvertFrom-Json
$dpi = 304.8  # as drawio_pngs in run.py renders: 101.6 px per inch, 3 times
$dragLimit = if ($job.drag_limit) { [int]$job.drag_limit } else { 40 }

$progress = Join-Path $out 'progress.log'
function Log([string]$msg) { Add-Content -Encoding UTF8 $progress ("{0:HH:mm:ss.fff} {1}" -f (Get-Date), $msg) }

$visSectionFirstComponent = 10
$visSectionUser = 242

function Cell($s, [string]$name) {
    if ($s.CellExistsU($name, 0)) {
        $c = $s.CellsU($name)
        return @{ v = $c.ResultIU; f = $c.FormulaU }
    }
    return $null
}

function Num($s, [string]$name) {
    if ($s.CellExistsU($name, 0)) { return $s.CellsU($name).ResultIU }
    return $null
}

function All-Shapes($shapes) {
    foreach ($s in $shapes) {
        $s
        if ($s.Type -eq 2) { All-Shapes $s.Shapes }  # visTypeGroup
    }
}

function Geometry($s) {
    $rows = @()
    if ($s.SectionExists($visSectionFirstComponent, 0)) {
        $n = $s.RowCount($visSectionFirstComponent)
        for ($r = 1; $r -lt $n; $r++) {
            $rows += , @($s.CellsSRC($visSectionFirstComponent, $r, 0).ResultIU, $s.CellsSRC($visSectionFirstComponent, $r, 1).ResultIU)
        }
    }
    return , $rows
}

function Shape-Info($s) {
    $info = [ordered]@{
        id = $s.ID; name = $s.NameU; type = $s.Type; oned = [bool]$s.OneD
        text = $s.Text
    }
    # text as shown: fields (dates) expanded; Shape.Text has U+FFFC in their place
    if ($s.Text.Contains([string][char]0xFFFC)) { $info.shown = $s.Characters.Text }
    foreach ($n in 'PinX', 'PinY', 'Width', 'Height', 'Angle', 'TxtPinX', 'TxtPinY', 'TxtWidth', 'TxtHeight', 'ConFixedCode', 'ShapeRouteStyle', 'BeginArrow', 'EndArrow', 'BeginArrowSize', 'EndArrowSize', 'LinePattern', 'Rounding') {
        $c = Cell $s $n
        if ($c -ne $null) { $info[$n] = $c }
    }
    if ($s.OneD) {
        foreach ($n in 'BeginX', 'BeginY', 'EndX', 'EndY') { $info[$n] = Cell $s $n }
        $info.geometry = Geometry $s
    }
    $d = Shape-Data $s
    if ($d.Count) { $info.data = $d }
    $links = @(Shape-Links $s)
    if ($links.Count) { $info.links = $links }
    $tip = $s.CellsU('Comment').ResultStr('')
    if ($tip) { $info.comment = $tip }
    return $info
}

# Shape Data as Visio reads it: row name -> label, value (section visSectionProp = 243)
function Shape-Data($sheet) {
    $d = [ordered]@{}
    for ($r = 0; $r -lt $sheet.RowCount(243); $r++) {
        $v = $sheet.CellsSRC(243, $r, 0)
        $d[$v.RowNameU] = [ordered]@{ label = $sheet.CellsSRC(243, $r, 2).ResultStr(''); value = $v.ResultStr('') }
    }
    return $d
}

function Shape-Links($s) {
    foreach ($h in $s.Hyperlinks) { [ordered]@{ address = $h.Address; sub_address = $h.SubAddress; description = $h.Description; new_window = [bool]$h.NewWindow } }
}

function Measure-Text($app, $s) {
    # Visio's own text metrics, via a scratch User cell (removed by the caller's undo)
    if ($s.CharCount -eq 0) { return $null }
    try {
        $r = $s.AddNamedRow($visSectionUser, 'd2vTW', 0)
        $s.CellsU('User.d2vTW').FormulaU = 'TEXTWIDTH(TheText)'
        $tw = $s.CellsU('User.d2vTW').ResultIU
        $s.CellsU('User.d2vTW').FormulaU = 'TEXTHEIGHT(TheText,TxtWidth)'
        $th = $s.CellsU('User.d2vTW').ResultIU
        return @{ id = $s.ID; text_width = $tw; text_height = $th; block_width = (Num $s 'TxtWidth'); block_height = (Num $s 'TxtHeight') }
    } catch {
        return @{ id = $s.ID; error = $_.Exception.Message }
    }
}

function Ends($c) {
    return @((Num $c 'BeginX'), (Num $c 'BeginY'), (Num $c 'EndX'), (Num $c 'EndY'))
}

function Drag-Test($app, $page, $limit) {
    $results = @()
    $glue = @{}   # shape id -> list of [connector id, which end]
    foreach ($cn in $page.Connects) {
        $to = $cn.ToSheet.ID
        if (-not $glue.ContainsKey($to)) { $glue[$to] = @() }
        $end = if ($cn.FromCell.Name -like 'Begin*') { 'begin' } else { 'end' }
        $glue[$to] += , @($cn.FromSheet.ID, $end)
    }
    $labelsOf = @{}  # connector id -> shapes whose PinX formula references it
    foreach ($s in (All-Shapes $page.Shapes)) {
        if ($s.OneD) { continue }
        $f = $s.CellsU('PinX').FormulaU
        if ($f -match '\.(\d+)!(Begin|End)') {  # FormulaU names the sheet by NameU: 'Dynamic connector.51!BeginX'
            $cid = [int]$Matches[1]
            if (-not $labelsOf.ContainsKey($cid)) { $labelsOf[$cid] = @() }
            $labelsOf[$cid] += $s.ID
        }
    }
    $n = 0
    foreach ($sid in ($glue.Keys | Sort-Object)) {
        if ($n -ge $limit) { break }
        $n++
        $s = $page.Shapes.ItemFromID($sid)
        $conns = $glue[$sid]
        $before = @{}
        foreach ($pair in $conns) { $before[$pair[0]] = Ends ($page.Shapes.ItemFromID($pair[0])) }
        $lab = @{}
        foreach ($pair in $conns) {
            if ($labelsOf.ContainsKey($pair[0])) {
                foreach ($lid in $labelsOf[$pair[0]]) { $ls = $page.Shapes.ItemFromID($lid); $lab[$lid] = @($ls.CellsU('PinX').ResultIU, $ls.CellsU('PinY').ResultIU, $pair[0], $ls.CellsU('PinX').FormulaU) }
            }
        }
        $dx = 0.5; $dy = 0.3
        $scope = $app.BeginUndoScope('d2v drag')
        $x0 = $s.CellsU('PinX').ResultIU; $y0 = $s.CellsU('PinY').ResultIU
        $s.CellsU('PinX').ResultIU = $x0 + $dx
        $s.CellsU('PinY').ResultIU = $y0 + $dy
        $rec = [ordered]@{ shape = $sid; dx = $dx; dy = $dy; connectors = @(); labels = @() }
        foreach ($pair in $conns) {
            $c = $page.Shapes.ItemFromID($pair[0])
            $rec.connectors += , [ordered]@{ id = $pair[0]; end = $pair[1]; before = $before[$pair[0]]; after = (Ends $c); geometry_after = (Geometry $c) }
        }
        foreach ($lid in $lab.Keys) {
            $ls = $page.Shapes.ItemFromID($lid)
            $rec.labels += , [ordered]@{ id = $lid; connector = $lab[$lid][2]; formula = $lab[$lid][3]; before = @($lab[$lid][0], $lab[$lid][1]); after = @($ls.CellsU('PinX').ResultIU, $ls.CellsU('PinY').ResultIU) }
        }
        $app.EndUndoScope($scope, $true)
        $app.Undo()
        $rec.restored = [math]::Abs($s.CellsU('PinX').ResultIU - $x0) -lt 1e-6
        $results += , $rec
    }
    return , $results
}

function Visio-Logs {
    $dirs = @($env:TEMP, (Join-Path $env:TEMP 'VisioLogFiles'))
    $files = @()
    foreach ($d in $dirs) { if (Test-Path $d) { $files += Get-ChildItem $d -Filter '*.log' -File -ErrorAction SilentlyContinue | Where-Object { $_.Name -match 'visio' -or $_.DirectoryName -match 'Visio' } } }
    return $files
}

$app = $null
try {
    Get-Process VISIO -ErrorAction SilentlyContinue | Stop-Process -Force
    $app = New-Object -ComObject Visio.InvisibleApp
    $app.AlertResponse = 1          # never block on a dialog
    # Page.Export uses the screen resolution by default: it differs between machines (Windows
    # display scaling) and is too low to compare small drawings
    $app.Settings.SetRasterExportResolution(3, $dpi, $dpi, 0)   # visRasterUseCustomResolution, pixels per inch
    Log "app started"
    foreach ($name in $job.files) {
        $path = [string](Join-Path $JobDir $name)
        $stem = [IO.Path]::GetFileNameWithoutExtension($name)
        Log "open $name"
        $res = [ordered]@{ file = $name; visio = $app.Version; build = $app.Build }
        $logsBefore = @(Visio-Logs | ForEach-Object { $_.FullName })
        $doc = $null
        Log "OpenEx"
        try {
            $doc = $app.Documents.OpenEx($path, 2 + 8)   # visOpenRO | visOpenDontList
            $res.opened = $true
            Log "opened"
        } catch {
            $res.opened = $false
            $res.open_error = $_.Exception.Message
        }
        $newLogs = @(Visio-Logs | Where-Object { $logsBefore -notcontains $_.FullName })
        Log "logs checked"
        $res.repair_logs = @($newLogs | ForEach-Object { @{ name = $_.Name; text = (Get-Content -Raw $_.FullName -ErrorAction SilentlyContinue) } })
        if ($doc -ne $null) {
            $res.pages = @()
            $i = 0
            Log ("pages: {0}" -f $doc.Pages.Count)
            foreach ($page in $doc.Pages) {
                if ($page.Background) { continue }
                $i++
                $p = [ordered]@{ index = $i; name = $page.NameU; width = $page.PageSheet.CellsU('PageWidth').ResultIU; height = $page.PageSheet.CellsU('PageHeight').ResultIU }
                $pd = Shape-Data $page.PageSheet
                if ($pd.Count) { $p.data = $pd }
                Log "page $i shapes"
                $p.shapes = @(All-Shapes $page.Shapes | ForEach-Object { Shape-Info $_ })
                Log "page $i connects"
                $p.connects = @($page.Connects | ForEach-Object { [ordered]@{ from = $_.FromSheet.ID; from_cell = $_.FromCell.Name; from_part = $_.FromPart; to = $_.ToSheet.ID; to_cell = $_.ToCell.Name; to_part = $_.ToPart } })
                $png = [string](Join-Path $out ("{0}-p{1}.png" -f $stem, $i))
                Log "page $i export"
                try { $page.Export($png); $p.png = [IO.Path]::GetFileName($png) } catch { $p.png_error = $_.Exception.Message }
                Log "page $i text"
                $scope = $app.BeginUndoScope('d2v measure')
                $p.text = @(All-Shapes $page.Shapes | ForEach-Object { Measure-Text $app $_ } | Where-Object { $_ -ne $null })
                $app.EndUndoScope($scope, $true)
                $app.Undo()
                Log "page $i drag"
                try { $p.drag = Drag-Test $app $page $dragLimit } catch { $p.drag_error = $_.Exception.Message }
                Log "page $i done"
                $res.pages += , $p
            }
            if ($job.save_copy) {
                Log "save copy"
                try { $doc.SaveAs([string](Join-Path $out "$stem.visio.vsdx")) | Out-Null; $res.saved_copy = "$stem.visio.vsdx" } catch { $res.save_error = $_.Exception.Message }
            }
            $doc.Saved = $true
            $doc.Close()
        }
        Log "json $name"
        $res | ConvertTo-Json -Depth 12 | Set-Content -Encoding UTF8 (Join-Path $out "$stem.json")
        Log "written $name"
    }
    @{ ok = $true } | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $out 'done.json')
} catch {
    @{ ok = $false; error = $_.Exception.Message; at = $_.InvocationInfo.PositionMessage } | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $out 'done.json')
} finally {
    if ($app -ne $null) {
        try { $app.Settings.SetRasterExportResolution(0) } catch {}   # visRasterUseScreenResolution, the default
        try { $app.Quit() } catch {}
    }
}
