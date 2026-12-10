# Pokreće server ili dnevnu kopiju iz Planera zadataka (ADR-030); izlaz ide u log (logovi\*.log).
# Server se posle pada ponovo pokreće posle 10 sekundi.
param([ValidateSet('server', 'kopija')][string]$Vrsta = 'server')
$exe = Join-Path $PSScriptRoot 'dnevnik-server\dnevnik-server.exe'
# podešavanja se navode izričito (Planer zadataka ne vidi uvek nove sistemske promenljive)
$podesavanja = Join-Path $env:ProgramData 'DnevnikServer\dnevnik-server.env'
$logovi = Join-Path $env:ProgramData 'DnevnikServer\logovi'

if ($Vrsta -eq 'kopija') {
    & $exe --podesavanja $podesavanja --log (Join-Path $logovi 'kopije.log') kopija --auto
    exit $LASTEXITCODE
}
while ($true) {
    & $exe --podesavanja $podesavanja --log (Join-Path $logovi 'server.log') pokreni
    Start-Sleep -Seconds 10
}
