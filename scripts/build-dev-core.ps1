<# Build a portable Windows Core for local testing. Requires a prepared Python
   environment, FFmpeg binaries and the two bundled speaker models. #>
[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)][string]$Python,
  [Parameter(Mandatory = $true)][string]$MediaBin,
  [Parameter(Mandatory = $true)][string]$SpeakerModels,
  [Parameter(Mandatory = $true)][string]$OutputRoot
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Python = (Resolve-Path -LiteralPath $Python).Path
$MediaBin = (Resolve-Path -LiteralPath $MediaBin).Path
$SpeakerModels = (Resolve-Path -LiteralPath $SpeakerModels).Path
$OutputRoot = [System.IO.Path]::GetFullPath($OutputRoot)
$CoreDir = Join-Path $OutputRoot 'dist\HaizFlowCore'
$Manifest = Join-Path $Root 'runtime\resource-pack-manifest.json'
$Desktop = Join-Path $Root 'src\haizflow\desktop'
$Assets = Join-Path $Root 'src\haizflow\assets'
if (Test-Path -LiteralPath $CoreDir) {
  throw "Output already exists. Choose a new OutputRoot: $CoreDir"
}
foreach ($File in @((Join-Path $MediaBin 'ffmpeg.exe'), (Join-Path $MediaBin 'ffprobe.exe'),
    (Join-Path $SpeakerModels 'wespeaker_en_voxceleb_resnet34.onnx'),
    (Join-Path $SpeakerModels 'ecapa_voice_profile_q8.onnx'), $Manifest)) {
  if (!(Test-Path -LiteralPath $File -PathType Leaf)) { throw "Required file missing: $File" }
}

$Arguments = @('-m','PyInstaller','--noconfirm','--windowed','--onedir',
  '--name','HaizFlowCore','--distpath',"$OutputRoot\dist",'--workpath',"$OutputRoot\work",
  '--specpath',"$OutputRoot\spec",'--paths',"$Root\src",'--icon',"$Desktop\assets\branding\haizflow.ico")
foreach ($Module in @('torch','torchaudio','torchvision','whisperx','pyannote','torchcodec','transformers',
    'accelerate','llama_cpp','ctranslate2','faster_whisper','demucs','rapidocr','pandas','scipy',
    'sklearn','matplotlib','PySide6.QtWebEngineCore','PySide6.QtWebEngineQuick','PySide6.QtWebEngineWidgets',
    'PySide6.QtPdf','PySide6.QtPdfWidgets','PySide6.QtQuick3D','PySide6.QtCharts','PySide6.QtLocation','pytest')) {
  $Arguments += @('--exclude-module',$Module)
}
foreach ($Pair in @("$Manifest;.", "$MediaBin;bin", "$Desktop\qml;haizflow\desktop\qml",
    "$Desktop\translations;haizflow\desktop\translations", "$Desktop\assets;haizflow\desktop\assets",
    "$Assets\fonts;haizflow\assets\fonts", "$Assets\subtitle-fonts.json;haizflow\assets",
    "$Assets\translation;haizflow\assets\translation",
    "$SpeakerModels\wespeaker_en_voxceleb_resnet34.onnx;models\speaker-identification",
    "$SpeakerModels\ecapa_voice_profile_q8.onnx;models\speaker-identification")) {
  $Arguments += @('--add-data',$Pair)
}
$Arguments += @('--collect-all','yt_dlp','--collect-data','certifi','--collect-all','playwright',
  '--collect-submodules','mcp.server','--collect-submodules','mcp.client',
  '--copy-metadata','mcp','--copy-metadata','mcp-types','--additional-hooks-dir',"$Root\scripts\pyinstaller-hooks",
  '--collect-binaries','onnxruntime','--hidden-import','edge_tts','--hidden-import','haizflow.engine.main',
  '--hidden-import','haizflow.pipeline.speaker_identity','--hidden-import','haizflow.pipeline.speaker_runtime',
  '--hidden-import','haizflow.pipeline.omnivoice_tts','--hidden-import','haizflow.services.douyin_channel_worker',
  "$Root\haizflow_desktop.py")
$PreviousPythonPath = $env:PYTHONPATH
try {
  $env:PYTHONPATH = Join-Path $Root 'src'
  & $Python @Arguments
  if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }
  & $Python (Join-Path $PSScriptRoot 'stage-resource-catalog.py') --manifest $Manifest --core-dir $CoreDir --strict
  if ($LASTEXITCODE -ne 0) { throw "Resource catalog staging failed with exit code $LASTEXITCODE" }
} finally {
  $env:PYTHONPATH = $PreviousPythonPath
}
