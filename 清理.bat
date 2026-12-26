@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ================================================
echo    SekaLingo - 清空全部数据（恢复全新安装状态）
echo ================================================
echo.

rem 1) 停止正在运行的服务（按用户数据目录里的 server.pid）
set UDD=%APPDATA%\PJSK例句检索
if exist "%UDD%\server.pid" (
  set /p OLD_PID=<"%UDD%\server.pid"
  echo 停止运行中的服务 (PID %OLD_PID%)...
  taskkill /PID %OLD_PID% /F >nul 2>nul
  timeout /t 2 /nobreak >nul
)

rem 2) 删除剧情数据与索引
if exist "data" (
  rmdir /s /q "data"
  echo 已删除剧情数据与索引: %~dp0data
) else (
  echo 剧情数据目录不存在（已为空）
)

rem 3) 删除用户数据（设置/收藏/清单/置顶/译文标记）
if exist "%UDD%" (
  rmdir /s /q "%UDD%"
  echo 已删除用户数据: %UDD%
) else (
  echo 用户数据目录不存在（已为空）
)

echo.
echo 全部数据已清空，下次双击 启动.bat 即为全新安装状态。
pause
