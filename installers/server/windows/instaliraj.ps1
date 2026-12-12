# Instalacija ili nadogradnja servera Dnevnika reklamacija na Windows-u x64 (ADR-030).
# Pokreće se iz raspakovanog paketa, u PowerShell-u otvorenom kao administrator:
#   powershell -ExecutionPolicy Bypass -File .\instaliraj.ps1
# Ponovno pokretanje iz novog paketa = nadogradnja (podaci, lozinke, ključ i sertifikat ostaju).
# Bez tipografskih navodnika (donjih i gornjih) u ovom fajlu: PowerShell ih tumači kao znake navoda.
# Pre prve instalacije instalirajte PostgreSQL 17 (zvanični instaler, https://www.postgresql.org/download/windows/).
param(
    [string[]]$Adrese,          # adrese servera za sertifikat (ime računara, domen, IP)
    [string]$PgBin,             # folder bin PostgreSQL-a (podrazumevano: najnoviji u Program Files)
    [int]$Port = 8443,
    [switch]$BezVlasnika        # ne pita za nalog vlasnika platforme (npr. pri proveri)
)
$ErrorActionPreference = 'Stop'
$paket = $PSScriptRoot
$program = Join-Path $env:ProgramFiles 'DnevnikServer'
$podaci = Join-Path $env:ProgramData 'DnevnikServer'
$podesavanja = Join-Path $podaci 'dnevnik-server.env'
$exe = Join-Path $program 'dnevnik-server\dnevnik-server.exe'
$zadatakServer = 'Dnevnik reklamacija - server'
$zadatakKopija = 'Dnevnik reklamacija - kopija'

function Greska([string]$poruka) { Write-Host "GREŠKA: $poruka" -ForegroundColor Red; exit 1 }
function Server([string[]]$argumenti) {
    & $exe @argumenti
    if ($LASTEXITCODE -ne 0) { Greska "dnevnik-server $($argumenti -join ' ') nije uspeo." }
}

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
         ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) { Greska 'Pokrenite PowerShell kao administrator.' }
if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
    Greska 'Server na Windows-u radi samo na x64 računaru (Windows ARM64 nije podržan – ADR-030).'
}

# --- PostgreSQL ---------------------------------------------------------------------------------
if (-not $PgBin) {
    $PgBin = Get-ChildItem (Join-Path $env:ProgramFiles 'PostgreSQL') -Directory -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match '^\d+$' -and [int]$_.Name -ge 17 } | Sort-Object { [int]$_.Name } -Descending |
        ForEach-Object { Join-Path $_.FullName 'bin' } | Select-Object -First 1
}
if (-not $PgBin -or -not (Test-Path (Join-Path $PgBin 'pg_dump.exe'))) {
    Greska 'PostgreSQL 17 nije pronađen. Instalirajte ga zvaničnim instalerom ili navedite -PgBin <folder bin>.'
}
Write-Host "PostgreSQL: $PgBin"

# --- folderi (pristup samo SYSTEM i administratori; SID-ovi rade i na lokalizovanom Windows-u) -----
foreach ($f in @($podaci, "$podaci\kljuc", "$podaci\sertifikati", "$podaci\kopije", "$podaci\logovi")) {
    New-Item -ItemType Directory -Force -Path $f | Out-Null
}
# samo glavni folder (bez /T): Windows sam prenosi prava na sve unutra. Sa /T bi pri nadogradnji
# postojeći fajlovi izgubili nasleđena prava, a oznake (OI)(CI) se na fajl ne primenjuju – niko ne bi
# mogao da ih pročita (CI posao server, run #2).
icacls $podaci /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' /Q | Out-Null
if ($LASTEXITCODE -ne 0) { Greska 'Dozvole za folder podataka nisu postavljene.' }

# --- zaustavljanje stare verzije (nadogradnja) i kopiranje programa ----------------------------
if (Get-ScheduledTask -TaskName $zadatakServer -ErrorAction SilentlyContinue) {
    Write-Host 'Zaustavljam server radi nadogradnje…'
    Stop-ScheduledTask -TaskName $zadatakServer
}
Get-Process -Name 'dnevnik-server' -ErrorAction SilentlyContinue | Stop-Process -Force
Start-Sleep -Seconds 2
if (Test-Path $program) { Remove-Item -Recurse -Force $program }
New-Item -ItemType Directory -Force -Path $program | Out-Null
Copy-Item -Recurse (Join-Path $paket 'dnevnik-server') $program
Copy-Item (Join-Path $paket 'zadatak.ps1') $program
foreach ($f in @('UPUTSTVO-SERVER.txt', 'THIRD-PARTY-NOTICES.txt', 'PAKET.json')) {
    if (Test-Path (Join-Path $paket $f)) { Copy-Item (Join-Path $paket $f) $program }
}

# --- baza i podešavanja (samo prvi put) ----------------------------------------------------------
if (-not (Test-Path $podesavanja)) {
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    function Lozinka { $b = New-Object byte[] 24; $rng.GetBytes($b); -join ($b | ForEach-Object { '{0:x2}' -f $_ }) }
    $vlasnikLozinka = Lozinka
    $appLozinka = Lozinka
    if ($env:DNEVNIK_PG_LOZINKA) {   # samo za automatsku proveru (CI)
        $pgLozinka = $env:DNEVNIK_PG_LOZINKA
    } else {
        $sec = Read-Host 'Lozinka korisnika postgres (zadata pri instalaciji PostgreSQL-a)' -AsSecureString
        $pgLozinka = [Runtime.InteropServices.Marshal]::PtrToStringBSTR(
            [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
    }
    $env:PGPASSWORD = $pgLozinka
    # lozinka ide kroz ulaz programa psql, ne kroz komandnu liniju (spisak procesa)
    $sql = "CREATE ROLE dnevnik_vlasnik LOGIN CREATEROLE PASSWORD '$vlasnikLozinka';`nCREATE DATABASE dnevnik OWNER dnevnik_vlasnik;`n"
    $sql | & (Join-Path $PgBin 'psql.exe') -h localhost -U postgres -d postgres -v ON_ERROR_STOP=1 -q
    $kod = $LASTEXITCODE
    Remove-Item Env:PGPASSWORD
    if ($kod -ne 0) { Greska 'Baza dnevnik nije napravljena (proverite lozinku korisnika postgres).' }
    @(
        '# Podešavanja servera – napravio instaliraj.ps1. Sadrži lozinke baze: čuvajte kopiju van računara.'
        "DNEVNIK_SERVER_BAZA=postgresql://dnevnik_vlasnik:$vlasnikLozinka@localhost:5432/dnevnik"
        "DNEVNIK_SERVER_APP_LOZINKA=$appLozinka"
        "DNEVNIK_SERVER_KLJUC_PRILOGA=$podaci\kljuc\prilozi.kljuc"
        "DNEVNIK_SERVER_SERTIFIKATI=$podaci\sertifikati"
        "DNEVNIK_SERVER_KOPIJE=$podaci\kopije"
        "DNEVNIK_SERVER_PG_BIN=$PgBin"
        'DNEVNIK_SERVER_ADRESA=0.0.0.0'
        "DNEVNIK_SERVER_PORT=$Port"
    ) | Set-Content -Path $podesavanja -Encoding UTF8
    Write-Host "Napravljena je baza dnevnik i podešavanja: $podesavanja"
}
# komande dnevnik-server u bilo kom (administratorskom) prozoru čitaju ova podešavanja
[Environment]::SetEnvironmentVariable('DNEVNIK_SERVER_PODESAVANJA', $podesavanja, 'Machine')
$env:DNEVNIK_SERVER_PODESAVANJA = $podesavanja
$putanja = [Environment]::GetEnvironmentVariable('Path', 'Machine')
if (($putanja -split ';') -notcontains "$program\dnevnik-server") {
    [Environment]::SetEnvironmentVariable('Path', "$putanja;$program\dnevnik-server", 'Machine')
}

# --- ključ priloga, šema, sertifikat -------------------------------------------------------------
if (-not (Test-Path "$podaci\kljuc\prilozi.kljuc")) { Server @('kljuc-priloga') }
Server @('migriraj')
if (-not (Test-Path "$podaci\sertifikati\server.crt")) {
    if (-not $Adrese) {
        $ip = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } |
            Select-Object -ExpandProperty IPAddress
        $predlog = @($env:COMPUTERNAME.ToLower()) + @($ip)
        Write-Host "`nAdrese pod kojima računari pristupaju serveru (ime računara, domen, IP), razdvojene razmakom."
        $unos = Read-Host "Adrese [$($predlog -join ' ')]"
        $Adrese = if ($unos.Trim()) { $unos.Trim() -split '\s+' } else { $predlog }
    }
    # -Adrese a,b preko powershell -File stiže kao jedan tekst – deli se po zarezu i razmaku
    $Adrese = @($Adrese | ForEach-Object { $_ -split '[,;\s]+' } | Where-Object { $_ })
    $argumenti = @('sertifikat')
    foreach ($a in $Adrese) { $argumenti += @('--ime', $a) }
    Server $argumenti
}

# --- zaštitni zid i Planer zadataka --------------------------------------------------------------
$pravilo = 'Dnevnik reklamacija - server'
Get-NetFirewallRule -DisplayName $pravilo -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $pravilo -Direction Inbound -Protocol TCP -LocalPort $Port -Action Allow `
    -Profile Domain, Private | Out-Null

$sistem = New-ScheduledTaskPrincipal -UserId 'S-1-5-18' -LogonType ServiceAccount -RunLevel Highest
$ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$skripta = Join-Path $program 'zadatak.ps1'
$stalno = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $zadatakServer -Force -Principal $sistem -Settings $stalno `
    -Trigger (New-ScheduledTaskTrigger -AtStartup) `
    -Action (New-ScheduledTaskAction -Execute $ps -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$skripta`" -Vrsta server") `
    -Description 'Server Dnevnika reklamacija (ADR-030)' | Out-Null
$dnevno = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Hours 6) -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $zadatakKopija -Force -Principal $sistem -Settings $dnevno `
    -Trigger (New-ScheduledTaskTrigger -Daily -At '02:00') `
    -Action (New-ScheduledTaskAction -Execute $ps -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$skripta`" -Vrsta kopija") `
    -Description 'Rezervna kopija servera Dnevnika reklamacija po rasporedu (dnevnik-server podesi-kopije)' | Out-Null

Start-ScheduledTask -TaskName $zadatakServer
Write-Host 'Čekam da server proradi…'
$radi = $false
for ($i = 0; $i -lt 60 -and -not $radi; $i++) {
    Start-Sleep -Seconds 2
    try {
        $tcp = New-Object Net.Sockets.TcpClient
        $tcp.Connect('127.0.0.1', $Port)
        $tcp.Close()
        $radi = $true
    } catch { }
}
if (-not $radi) {
    Get-Content "$podaci\logovi\server.log" -Tail 40 -ErrorAction SilentlyContinue
    Greska 'Server se nije pokrenuo (kraj loga je iznad).'
}
Write-Host 'Server radi.'

if (-not $BezVlasnika) {
    Write-Host "`nNalog vlasnika platforme (ako već postoji, komanda to javlja i ništa ne menja):"
    & $exe vlasnik
}
Write-Host ''
& $exe sertifikat --otisak
Write-Host @"

Gotovo. Sledeće (detaljno u $program\UPUTSTVO-SERVER.txt):
  * na računarima u programu: Podešavanja → Server, adresa https://<adresa servera>:$Port,
    pa uporedite otisak sertifikata sa otiskom iznad;
  * ODMAH sačuvajte van ovog računara: $podesavanja,
    $podaci\kljuc\prilozi.kljuc i $podaci\sertifikati\ca.key;
  * rezervne kopije baze su u $podaci\kopije (svaki dan u 02:00) – redovno ih prenosite van računara.
"@
