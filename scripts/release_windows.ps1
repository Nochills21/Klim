<#
  Build the Klim Windows installer, hash it, and put it on the GitHub release.

  powershell -ExecutionPolicy Bypass -File scripts\release_windows.ps1
      package the app, build the installer, print the SHA-256 and write
      dist\release-notes.md with the checksum in it. Nothing leaves the machine.

  powershell -ExecutionPolicy Bypass -File scripts\release_windows.ps1 -Publish
      also upload the installer to the release and set the notes from
      dist\release-notes.md. Needs the GitHub CLI signed in with a token that can
      write the release repository (GH_TOKEN or `gh auth login`).

  -SkipBuild      reuse dist\Klim instead of running PyInstaller again
  -SkipInstaller  reuse dist\Klim-Setup-<version>.exe instead of running NSIS
  -Version x.y.z  override the version in installer\klim.nsi
  -Repo owner/name  override the release repository
#>
param(
  [string]$Version = "",
  [string]$Repo = "Nochills21/Klim-Releases",
  [switch]$Publish,
  [switch]$SkipBuild,
  [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$nsi = Join-Path $root "installer\klim.nsi"
$template = Join-Path $root "installer\release-notes.md"
$dist = Join-Path $root "dist"
$invariant = [Globalization.CultureInfo]::InvariantCulture

function Step($text) { Write-Host ""; Write-Host "== $text" }

# ------------------------------------------------------------------ version
if (-not $Version) {
  $match = Select-String -Path $nsi -Pattern '^!define VERSION "([^"]+)"' | Select-Object -First 1
  if (-not $match) { throw "No version found in $nsi; pass -Version." }
  $Version = $match.Matches[0].Groups[1].Value
}
$tag = "v$Version"
$installerName = "Klim-Setup-$Version.exe"
$installer = Join-Path $dist $installerName
Write-Host "Klim $Version  (tag $tag, repo $Repo)"

# -------------------------------------------------------------------- build
if (-not $SkipBuild) {
  Step "packaging the app (PyInstaller)"
  $bat = Join-Path $root "scripts\build_windows.bat"
  & cmd.exe /c "`"$bat`""
  if ($LASTEXITCODE -ne 0) { throw "scripts\build_windows.bat failed with $LASTEXITCODE" }
}
if (-not (Test-Path (Join-Path $dist "Klim\Klim.exe"))) {
  throw "No app build at dist\Klim\Klim.exe. Run scripts\build_windows.bat first, or drop -SkipBuild."
}

if (-not $SkipInstaller) {
  Step "building the installer (NSIS)"
  $candidates = @(
    (Get-Command makensis -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Source),
    (Join-Path $root ".verify\nsis\nsis-3.10\makensis.exe"),
    (Join-Path ${env:ProgramFiles(x86)} "NSIS\makensis.exe"),
    (Join-Path $env:ProgramFiles "NSIS\makensis.exe")
  ) | Where-Object { $_ -and (Test-Path $_) }
  if (-not $candidates) {
    throw "makensis not found. Install NSIS (https://nsis.sourceforge.io) or keep it in .verify\nsis\nsis-3.10."
  }
  $makensis = $candidates[0]
  Push-Location $root
  try { & $makensis $nsi } finally { Pop-Location }
  if ($LASTEXITCODE -ne 0) { throw "makensis failed with $LASTEXITCODE" }
}

if (-not (Test-Path $installer)) { throw "No installer at $installer" }

# ----------------------------------------------------------- hash and notes
Step "hashing"
$file = Get-Item $installer
$size = $file.Length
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
Write-Host ("  {0}" -f $notesPath)

# ------------------------------------------------------------------ publish
if ($Publish) {
  Step "publishing to $Repo"
  if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    throw "The GitHub CLI (gh) is not installed. It is what uploads the asset; install it and run `gh auth login`, or set GH_TOKEN."
  }
  & gh release view $tag --repo $Repo --json tagName 2>$null | Out-Null
  if ($LASTEXITCODE -ne 0) {
    Write-Host "  creating release $tag"
    & gh release create $tag --repo $Repo --title "Klim $Version" --notes "Release $Version"
    if ($LASTEXITCODE -ne 0) { throw "gh release create failed with $LASTEXITCODE" }
  }
  Write-Host "  uploading $installerName (this is a ~1 GB upload)"
  & gh release upload $tag $installer --repo $Repo --clobber
  if ($LASTEXITCODE -ne 0) { throw "gh release upload failed with $LASTEXITCODE" }
  Write-Host "  setting the notes"
  & gh release edit $tag --repo $Repo --notes-file $notesPath
  if ($LASTEXITCODE -ne 0) { throw "gh release edit failed with $LASTEXITCODE" }
  Write-Host ""
  Write-Host "Done: https://github.com/$Repo/releases/tag/$tag"
} else {
  Write-Host ""
  Write-Host "Not uploaded. Add -Publish to attach $installerName to $Repo release $tag."
}
