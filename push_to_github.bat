@echo off
cd /d "%~dp0"
title GitHub Push - Kids Activity Finder

echo ========================================================
echo   [Kids Activity Finder] GitHub Sync and Deploy
echo ========================================================
echo.

git branch -M main >nul 2>&1

git remote get-url origin >nul 2>&1
if %errorlevel% neq 0 (
    git remote add origin https://github.com/successjo0528-ux/Kids_Activity_Finder.git
)

echo [*] Pulling latest remote changes (rebase)...
git pull --rebase origin main
if %errorlevel% neq 0 (
    echo [ERROR] Rebase conflict or network failure. Resolve git status and retry.
    pause
    exit /b 1
)

echo [*] Staging updated files...
git add -A

git diff --staged --quiet
if %errorlevel% equ 0 (
    echo [*] No local changes to commit.
) else (
    echo [*] Committing changes...
    git commit -m "chore: update Kids Activity Finder data and app"
)

echo.
echo [*] Pushing to origin/main...
git push -u origin main

if %errorlevel% equ 0 (
    echo.
    echo ========================================================
    echo   [OK] GitHub push completed successfully!
    echo ========================================================
) else (
    echo.
    echo ========================================================
    echo   [ERROR] GitHub push failed. Check network or auth.
    echo ========================================================
)

echo.
pause
