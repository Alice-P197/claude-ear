# claude-ear setup: vendor runtime + models (run from repo root)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$vendor = Join-Path $root "vendor"
$models = Join-Path $vendor "models"
$nm = Join-Path $vendor "node_modules"
$sv = Join-Path $models "sensevoice\sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17"
$sp = Join-Path $models "speaker\3dspeaker_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"
# Keep this in sync with the claude-ear-vendor-win64.zip asset for each release.
$vendorSha256 = "01cc43042b010d46efa18b1154c45e69b838c44af7af5f49108f80a44bc47d94"
New-Item -ItemType Directory -Force -Path $nm, (Join-Path $models "sensevoice"), (Join-Path $models "speaker") | Out-Null

# 0) Bundled vendor package from GitHub Releases (models + sherpa runtime, Windows x64, already includes everything below)
if (-not ((Test-Path (Join-Path $nm "sherpa-onnx-node")) -and (Test-Path (Join-Path $sv "model.int8.onnx")) -and (Test-Path $sp))) {
  $rel = "https://github.com/Alice-P197/claude-ear/releases/latest/download/claude-ear-vendor-win64.zip"
  $zip = Join-Path $root "claude-ear-vendor-win64.zip"
  try {
    Write-Host "Downloading vendor package (models + runtime) ..."
    Invoke-WebRequest -Uri $rel -OutFile $zip
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $zip).Hash.ToLowerInvariant()
    if ($hash -ne $vendorSha256) {
      Remove-Item -LiteralPath $zip -Force
      throw "SHA-256 mismatch for claude-ear-vendor-win64.zip (expected $vendorSha256, got $hash)"
    }
    Expand-Archive -Path $zip -DestinationPath $root -Force
    Remove-Item -LiteralPath $zip -Force
  } catch {
    Write-Host "Vendor package download failed, falling back to npm + model downloads: $($_.Exception.Message)"
  }
}

# 1) sherpa-onnx-node (Node runtime for SenseVoice + 3D-Speaker)
Push-Location $vendor
if (-not (Test-Path (Join-Path $nm "sherpa-onnx-node"))) {
  npm init -y | Out-Null
  npm install --save-exact sherpa-onnx-node@2.0.4
}
Pop-Location

# 2) SenseVoice int8 model (about 230 MB)
if (-not (Test-Path (Join-Path $sv "model.int8.onnx"))) {
  $url = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17.tar.bz2"
  $tar = Join-Path $models "sensevoice.tar.bz2"
  Write-Host "Downloading SenseVoice model ..."
  Invoke-WebRequest -Uri $url -OutFile $tar
  tar -xjf $tar -C (Join-Path $models "sensevoice")
  Remove-Item $tar
}

# 3) 3D-Speaker speaker embedding model (for the user's voiceprint)
if (-not (Test-Path $sp)) {
  $url2 = "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"
  Write-Host "Downloading 3D-Speaker model ..."
  Invoke-WebRequest -Uri $url2 -OutFile $sp
}

Write-Host "OK. Next: pip install -r requirements.txt ; python ear.py enroll <name> <wav...> ; python ear.py on"
