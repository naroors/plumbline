# Runs Plumbline on clip B (left panel) with AI feedback via OpenRouter.
# Asks for the key with masked input so it never appears on screen.
Set-Location $PSScriptRoot
if (-not $env:OPENROUTER_API_KEY) {
    $secure = Read-Host "Paste your OpenRouter API key (input hidden)" -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    $env:OPENROUTER_API_KEY = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
}
& .\..\.venv\Scripts\python.exe cli.py eval\clips\clip_b.mp4 --crop 0,0,0.5,1 --out out\llm_test
