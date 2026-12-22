# Copia a la carpeta checklists/ del repositorio del catálogo los fragmentos que ya empaqueta la APK,
# comprobando el SHA-256 de cada uno contra www/catalog/public/index.json. NO modifica el contenido,
# NO cambia identificadores ni cartas: es la misma lista que la app ya usa en local.
# Uso (PowerShell 7 o Windows PowerShell 5.1), con ambos repositorios clonados y la rama de la APK activa:
#   .\copiar-fragmentos.ps1 -AppRepo C:\src\mis_cartas_app -CatalogRepo C:\src\mis_cartas_catalogo
# Con -SoloComprobar no escribe nada.
param(
  [Parameter(Mandatory)][string]$AppRepo,
  [Parameter(Mandatory)][string]$CatalogRepo,
  [switch]$SoloComprobar
)
$ErrorActionPreference = 'Stop'
$pub = Join-Path $AppRepo 'www\catalog\public'
$index = Get-Content -Raw -Encoding UTF8 (Join-Path $pub 'index.json') | ConvertFrom-Json
$destino = Join-Path $CatalogRepo 'checklists'
if (-not $SoloComprobar) { New-Item -ItemType Directory -Force $destino | Out-Null }
$ok = 0; $mal = @()
foreach ($c in $index.collections) {
  if (-not $c.public_checklist_file) { continue }
  $origen = Join-Path $pub ($c.public_checklist_file -replace '/', '\')
  if (-not (Test-Path $origen)) { $mal += "$($c.id): falta $($c.public_checklist_file)"; continue }
  $hash = (Get-FileHash -Algorithm SHA256 $origen).Hash.ToLower()
  if ($hash -ne $c.public_checklist_sha256 -or -not $origen.EndsWith($hash.Substring(0,16) + '.json')) { $mal += "$($c.id): SHA-256 distinto"; continue }
  if (-not $SoloComprobar) { Copy-Item $origen (Join-Path $destino (Split-Path $origen -Leaf)) -Force }
  $ok++
}
"Fragmentos verificados: $ok"
if ($mal.Count) { $mal | Select-Object -First 10; throw "$($mal.Count) fragmentos no válidos; no se debe continuar." }
if (-not $SoloComprobar) { "Copiados a $destino. Ahora: cd $CatalogRepo ; python -m unittest discover -s tests" }
