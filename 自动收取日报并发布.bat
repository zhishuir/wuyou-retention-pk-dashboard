@echo off
chcp 936 >nul
setlocal
title 整理日报并发布
cd /d "%~dp0"

echo ==================================================
echo   整理 Foxmail 附件、汇总并发布
echo ==================================================
echo.

where py >nul 2>nul
if errorlevel 1 (
  echo [失败] 未检测到 Python 启动器 py。
  goto :failed
)

echo [1/2] 正在整理 Foxmail 已下载附件...
py -3 tools\import_foxmail_downloads.py
if errorlevel 1 goto :failed

echo.
echo [2/2] 正在增量更新并自动推送...
py -3 tools\auto_mail_update.py
if errorlevel 1 goto :failed
echo.
echo 全部完成。
pause
goto :end

:failed
echo.
echo 附件整理或发布未完成，请查看上方提示。
pause

:end
endlocal
