<#
.SYNOPSIS
Verifies an embedded Windows signature, expected publisher and timestamp, or explicitly requires an unsigned file.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Path,
    [string]$ExpectedSubject,
    [switch]$Unsigned
)
$ErrorActionPreference = 'Stop'
$Signature = Get-AuthenticodeSignature -LiteralPath $Path
if ($Unsigned) {
    if ($Signature.Status -ne 'NotSigned') { throw 'Unsigned mode requires a genuinely unsigned executable.' }
    @{ status = 'NotSigned'; subject = ''; timestamped = $false } | ConvertTo-Json -Compress
    exit 0
}
if ([string]::IsNullOrWhiteSpace($ExpectedSubject)) { throw 'An expected signer subject is required.' }
if ($Signature.Status -ne 'Valid' -or $Signature.SignatureType -ne 'Authenticode') {
    throw 'The executable does not have a valid embedded Authenticode signature.'
}
if ($Signature.SignerCertificate.Subject -cne $ExpectedSubject) { throw 'The signing publisher does not match the configured publisher.' }
if ($null -eq $Signature.TimeStamperCertificate) { throw 'A trusted timestamp is required.' }
@{ status = 'Valid'; subject = $Signature.SignerCertificate.Subject; timestamped = $true } | ConvertTo-Json -Compress
