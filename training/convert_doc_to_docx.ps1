# Convert legacy .doc CRIN reports to .docx with Microsoft Word COM so the
# native docx parser (services/eds/extractor.py) can read the particle-details
# tables (chemistry, probable sources). Existing .docx files are copied as-is.
#
# Usage:  powershell -ExecutionPolicy Bypass -File training\convert_doc_to_docx.ps1 `
#             -Src data\crin_reports_raw -Dst data\crin_reports_docx
param(
    [string]$Src = "data\crin_reports_raw",
    [string]$Dst = "data\crin_reports_docx"
)
$ErrorActionPreference = "Continue"
$srcRoot = (Resolve-Path $Src).Path
New-Item -ItemType Directory -Force -Path $Dst | Out-Null
$dstRoot = (Resolve-Path $Dst).Path
$log = Join-Path $dstRoot "_conversion_log.txt"
"" | Out-File -Encoding utf8 $log

$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
$ok = 0; $fail = 0; $skip = 0
try {
    Get-ChildItem -Recurse -File -LiteralPath $srcRoot | Where-Object { $_.Extension -in @(".doc", ".docx") } | ForEach-Object {
        $rel = $_.FullName.Substring($srcRoot.Length).TrimStart("\")
        $relDir = Split-Path $rel -Parent
        $outDir = Join-Path $dstRoot $relDir
        New-Item -ItemType Directory -Force -Path $outDir | Out-Null
        $base = [System.IO.Path]::GetFileNameWithoutExtension($_.Name).TrimEnd(" ", ".")
        if ($_.Extension -eq ".docx") {
            $out = Join-Path $outDir ($base + ".docx")
            if (-not (Test-Path -LiteralPath $out)) { Copy-Item -LiteralPath $_.FullName -Destination $out }
            $skip++
            return
        }
        $out = Join-Path $outDir ($base + ".fromdoc.docx")
        if (Test-Path -LiteralPath $out) { $skip++; return }
        $doc = $null
        try {
            # Documents.Open(FileName, ConfirmConversions, ReadOnly, AddToRecentFiles)
            $doc = $word.Documents.Open($_.FullName, $false, $true, $false)
            $doc.SaveAs2([string]$out, [int]16)   # 16 = wdFormatDocumentDefault (.docx)
            $ok++
            "OK`t$rel" | Out-File -Append -Encoding utf8 $log
        } catch {
            $fail++
            "FAIL`t$rel`t$($_.Exception.Message)" | Out-File -Append -Encoding utf8 $log
        } finally {
            if ($doc) { $doc.Close([int]0) | Out-Null }
        }
    }
} finally {
    $word.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($word) | Out-Null
}
"DONE converted=$ok failed=$fail skipped=$skip" | Out-File -Append -Encoding utf8 $log
Write-Output "DONE converted=$ok failed=$fail skipped=$skip"
