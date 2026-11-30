param([Parameter(Mandatory=$true)][string]$Jobs)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
$taskMethod=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' } | Select-Object -First 1
function Await-Result($operation,$resultType) {
 $task=$taskMethod.MakeGenericMethod($resultType).Invoke($null,@($operation));$task.Wait();return $task.Result
}
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {throw 'Windows OCR language unavailable'}
$count=0
foreach ($job in (Get-Content -LiteralPath $Jobs -Raw | ConvertFrom-Json)) {
 if (Test-Path -LiteralPath $job.output) {continue}
 $inputStream = [System.IO.File]::OpenRead($job.image)
 try {
   $stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($inputStream)
   try {
     $decoder=Await-Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
     $bitmap=Await-Result ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
     try {
       $result=Await-Result ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
       $lineIndex=0
       $words=@(foreach($line in $result.Lines){
         foreach($word in $line.Words){
           @{text=$word.Text;x=$word.BoundingRect.X;y=$word.BoundingRect.Y;w=$word.BoundingRect.Width;h=$word.BoundingRect.Height;line=$lineIndex}
         }
         $lineIndex++
       })
       @{text=$result.Text;words=$words;source_image=$job.image;engine='Windows.Media.Ocr'} | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $job.output -Encoding UTF8
     } finally {
       $bitmap.Dispose()
     }
   } finally {
     $stream.Dispose()
   }
 } finally {
   $inputStream.Dispose()
 }
 $count++
 if ($count % 20 -eq 0) {Write-Output "OCR panels completed: $count"}
}
Write-Output "Finished $count new panels"
