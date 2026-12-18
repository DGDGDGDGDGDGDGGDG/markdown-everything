@echo off
title Convert to Markdown
"%~dp0python\python.exe" "%~dp0convert.py" %*
echo.
pause
