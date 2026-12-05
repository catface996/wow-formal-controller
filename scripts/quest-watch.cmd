@echo off
cd /d "%~dp0.."
>>scripts\quest-watch.log echo [%date% %time%] check started
call "%USERPROFILE%\.pi\agent\bin\pi.cmd" -p --no-session "Read-only WoW progress check: via codemode read party status and all five quest logs. Compare objective counts and states with scripts/quest-last.json if present. Report advanced, unchanged, baseline, or unknown on MCP failure. Distinguish travel from objective gains. Write the timestamped snapshot to scripts/quest-last.json only on complete reads. Never issue game actions." >>scripts\quest-watch.log 2>&1
exit /b %errorlevel%
