@echo off
title Strata - etymology explorer
cd /d "%~dp0"
echo Starting Strata... your browser will open in a moment.
echo Close this window to stop Strata.
echo.
where py >nul 2>nul && (py -m semantic_search_engine.app) || (python -m semantic_search_engine.app)
if errorlevel 1 pause
