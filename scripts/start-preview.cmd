@echo off
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-preview.ps1" %*
if not defined GARDEN_PREVIEW_NO_PAUSE pause
