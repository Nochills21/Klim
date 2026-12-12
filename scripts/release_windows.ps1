<#
  Build the Klim Windows installer, hash it, and put it on the GitHub release.

  powershell -ExecutionPolicy Bypass -File scripts\release_windows.ps1
      verify models, package the app, build the installer, print the SHA-256 and
      write dist\release-notes.md with the checksum in it. Nothing leaves the machine.

  powershell -ExecutionPolicy Bypass -File scripts\release_windows.ps1 -Publish
      also upload the installer to the release and set the notes from
      dist\release-notes.md. Needs the GitHub CLI signed in with a token that can
      write the release repository (GH_TOKEN or `gh auth login`).

  -SkipBuild      reuse dist\Klim instead of running PyInstaller again
  -SkipInstaller  reuse dist\Klim-Setup-<version>.exe instead of running NSIS
  -Version x.y.z  override the version in installer\klim.nsi
  -Repo owner/name  override the release repository (default Nochills21/Klim-Releases)
  -AllowExisting  publish over a release tag that already exists (off by default)
#>
param(
  [string]$Version = "",
  [string]$Repo = "Nochills21/Klim-Releases",
  [switch]$Publish,
  [switch]$SkipBuild,
  [switch]$SkipInstaller,
  [switch]$AllowExisting
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$nsi = Join-Path $root "installer\klim.nsi"
$template = Join-Path $root "installer\release-notes.md"
$dist = Join-Path $root "dist"
$invariant = [Globalization.CultureInfo]::InvariantCulture
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

function Step($text) { Write-Host ""; Write-Host "== $text" }
function Stop-With($text) { throw $text }

# -------------------------------------------------------------------- version
if (-not $Version) {
  $match = Select-String -Path $nsi -Pattern '^!define VERSION "([^"]+)"' | Select-Object -First 1
  if (-not $match) { Stop-With "No version found in $nsi; pass -Version." }
  $Version = $match.Matches[0].Groups[1].Value
}
$tag = "v$Version"
$installerName = "Klim-Setup-$Version.exe"
$installer = Join-Path $dist $installerName

# ------------------------------------------------------------------- preflight
if ($Repo -notmatch '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$') {
  Stop-With "Repo '$Repo' is not owner/name. Pass -Repo Nochills21/Klim-Releases."
}
if ($Publish) {
  if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    Stop-With "Publishing needs the GitHub CLI (gh). Install it and run `gh auth login`, or set GH_TOKEN. Nothing was built or uploaded."
  }
  if (-not $env:GH_TOKEN -and -not $env:GITHUB_TOKEN) {
    & gh auth status 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) {
      Stop-With "No release credentials: set GH_TOKEN (a token that can write $Repo) or run `gh auth login`. Nothing was built or uploaded."
    }
  }
  if (-not $AllowExisting) {
    & gh release view $tag --repo $Repo --json tagName 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) {
      Stop-With "Release $tag already exists in $Repo. Bump the version in installer\klim.nsi; this script does not overwrite a release."
    }
  }
}

Write-Host "Klim $Version  (tag $tag, repo $Repo)"

# --------------------------------------------------------------- verify models
Step "verifying models and UI assets"
& $py (Join-Path $root "tools\verify_models.py")
if ($LASTEXITCODE -ne 0) { Stop-With "Model verification failed; nothing was built." }

# -------------------------------------------------------------------- build
if (-not $SkipBuild) {
  Step "packaging the app (PyInstaller)"
  $bat = Join-Path $root "scripts\build_windows.bat"
  & cmd.exe /c "`"$bat`""
  if ($LASTEXITCODE -ne 0) { Stop-With "scripts\build_windows.bat failed with $LASTEXITCODE" }
}
if (-not (Test-Path (Join-Path $dist "Klim\Klim.exe"))) {
  Stop-With "No app build at dist\Klim\Klim.exe. Run scripts\build_windows.bat first, or drop -SkipBuild."
}
Step "verifying the packaged folder"
& $py (Join-Path $root "tools\verify_build.py")
if ($LASTEXITCODE -ne 0) { Stop-With "The packaged folder is incomplete; no installer was made." }

if (-not $SkipInstaller) {
  Step "building the installer (NSIS)"
  $candidates = @(
    (Get-Command makensis -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
    (Join-Path $root ".verify\nsis\nsis-3.10\makensis.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "NSIS\makensis.exe"),
    (Join-Path $env:ProgramFiles "NSIS\makensis.exe")
  ) | Where-Object { $_ -and (Test-Path $_) }
  if (-not $candidates) {
    Stop-With "makensis not found. Install NSIS (https://nsis.sourceforge.io) or keep it in .verify\nsis\nsis-3.10."
  }
  # A one-item pipeline unrolls to a string; indexing that would return its first
  # character, so force an array before taking the path.
  $makensis = @($candidates)[0]
  Push-Location $root
  try { & $makensis $nsi } finally { Pop-Location }
  if ($LASTEXITCODE -ne 0) { Stop-With "makensis failed with $LASTEXITCODE" }
}

if (-not (Test-Path $installer)) { Stop-With "No installer at $installer" }
if ((Get-Item $installer).Name -ne $installerName) { Stop-With "Installer filename does not match version $Version" }

# ----------------------------------------------------------- hash and notes
Step "hashing"
$file = Get-Item $installer
$size = $file.Length
if ($size -lt 1MB) { Stop-With "Installer is only $size bytes; that is not a real build." }
$sha = (Get-FileHash -Algorithm SHA256 -Path $installer).Hash.ToLowerInvariant()
Write-Host ("  {0}" -f $installer)
Write-Host ("  bytes   {0}" -f $size.ToString("N0", $invariant))
Write-Host ("  sha256  {0}" -f $sha)

Step "writing the release notes"
$notes = (Get-Content $template -Raw)
$notes = $notes.Replace("{{VERSION}}", $Version)
$notes = $notes.Replace("{{ASSET}}", $installerName)
$notes = $notes.Replace("{{SIZE}}", $size.ToString("N0", $invariant))
$notes = $notes.Replace("{{GB}}", ($size / 1GB).ToString("0.0", $invariant))
$notes = $notes.Replace("{{SHA256}}", $sha)
$notesPath = Join-Path $dist "release-notes.md"
# UTF-8 with no BOM: a BOM would land at the top of the release body.
[IO.File]::WriteAllText($notesPath, $notes, (New-Object Text.UTF8Encoding $false))

# The notes are the download instructions: they must name the asset that was built
# and carry the hash of those exact bytes.
$written = Get-Content $notesPath -Raw
if (-not $written.Contains($installerName)) { Stop-With "release-notes.md does not name $installerName" }
if (-not $written.Contains($sha)) { Stop-With "release-notes.md does not carry the installer SHA-256" }
if ($written.Contains("{{")) { Stop-With "release-notes.md still has an unfilled placeholder" }
Write-Host ("  {0}" -f $notesPath)

# ------------------------------------------------------------------ publish
if ($Publish) {
  Step "publishing to $Repo"
  & gh release view $tag --repo $Repo --json tagName 2>$null | Out-Null
  $exists = $LASTEXITCODE -eq 0
  if ($exists -and -not $AllowExisting) {
    Stop-With "Release $tag exists in $Repo; refusing to overwrite it."
  }
  if (-not $exists) {
    Write-Host "  creating release $tag"
    & gh release create $tag --repo $Repo --title "Klim $Version" --notes-file $notesPath
    if ($LASTEXITCODE -ne 0) { Stop-With "gh release create failed with $LASTEXITCODE" }
  }
  Write-Host "  uploading $installerName (this is a ~1 GB upload)"
  & gh release upload $tag $installer --repo $Repo --clobber
  if ($LASTEXITCODE -ne 0) { Stop-With "gh release upload failed with $LASTEXITCODE" }

  Write-Host "  checking the uploaded asset"
  $json = & gh release view $tag --repo $Repo --json assets | ConvertFrom-Json
  $asset = $json.assets | Where-Object { $_.name -eq $installerName } | Select-Object -First 1
  if (-not $asset) { Stop-With "$installerName is not attached to $tag" }
  if ([int64]$asset.size -ne $size) {
    Stop-With "Uploaded asset is $($asset.size) bytes; the built installer is $size bytes."
  }
  $digest = ([string]$asset.digest).ToLowerInvariant()
  if ($digest -and $digest -ne "sha256:$sha") {
    Stop-With "Uploaded asset digest $digest does not match $sha."
  }

  Write-Host "  setting the notes"
  & gh release edit $tag --repo $Repo --notes-file $notesPath
  if ($LASTEXITCODE -ne 0) { Stop-With "gh release edit failed with $LASTEXITCODE" }
  Write-Host ""
  Write-Host "Done: https://github.com/$Repo/releases/tag/$tag"
} else {
  Write-Host ""
  Write-Host "Not uploaded. Add -Publish to attach $installerName to $Repo release $tag."
}
