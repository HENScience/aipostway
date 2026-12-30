@echo off
chcp 936 >nul 2>nul
setlocal EnableExtensions
cd /d "%~dp0"
set "COMPOSE_PROJECT_NAME=aipostway"

echo ============================================
echo   AIPostway Windows 一键启动 (Docker Compose)
echo ============================================
echo.

call :main

echo.
echo ============================================
echo   执行完毕，窗口保持打开；按任意键关闭。
echo ============================================
pause
exit /b 0

:main
rem 1. 定位 Docker Compose（优先 v2 插件，兼容旧版独立命令）
set "COMPOSE="
docker compose version >nul 2>nul
if not errorlevel 1 set "COMPOSE=docker compose"
if defined COMPOSE goto :compose_found
docker-compose version >nul 2>nul
if not errorlevel 1 set "COMPOSE=docker-compose"
if defined COMPOSE goto :compose_found
echo [错误] 未找到 docker compose，请先安装 Docker Desktop for Windows 并启用 WSL2 后端。
exit /b 1
:compose_found

rem 2. 检查 Docker 引擎是否已启动
docker info >nul 2>nul
if errorlevel 1 goto :docker_not_running
goto :docker_ready
:docker_not_running
echo [错误] Docker 引擎未运行，请启动 Docker Desktop 后重新双击本脚本。
exit /b 1
:docker_ready

rem 3. 确保 Docker Hub 镜像加速已配置（国内网络直连 Docker Hub 常超时）
if not exist "%USERPROFILE%\.docker\daemon.json" goto :set_mirrors
findstr /C:"registry-mirrors" "%USERPROFILE%\.docker\daemon.json" >nul 2>nul
if errorlevel 1 goto :set_mirrors
goto :mirror_ready
:set_mirrors
echo [信息] 未检测到镜像加速配置，正在为 Docker Desktop 配置国内镜像源...
call :configure_mirrors
if errorlevel 1 goto :mirror_warning
echo [信息] 等待 Docker 引擎重载配置...
set /a MIRROR_WAIT=0
:wait_engine
ping -n 4 127.0.0.1 >nul 2>nul
docker info >nul 2>nul
if not errorlevel 1 goto :engine_ready
set /a MIRROR_WAIT+=1
if %MIRROR_WAIT% GEQ 30 goto :engine_timeout
goto :wait_engine
:engine_timeout
echo [警告] Docker 引擎重载超时，请手动重启 Docker Desktop 后重新双击本脚本。
exit /b 1
:engine_ready
:mirror_warning
:mirror_ready

rem 4. 确保根目录存在 .env；缺失时从模板生成并填充随机密钥
if exist ".env" goto :env_ready
if not exist ".env.example" goto :env_template_missing
copy /y ".env.example" ".env" >nul
echo [信息] 已基于 .env.example 创建 .env，正在生成随机安全密钥...
call :generate_env
if errorlevel 1 goto :env_key_warning
goto :env_ready
:env_template_missing
echo [错误] 缺少 .env.example，无法初始化 .env。
exit /b 1
:env_key_warning
echo [警告] 随机密钥生成失败，请手动编辑 .env 中的 JWT_SECRET 与 AIPOSTWAY_SECRET_KEY。
:env_ready

rem 5. 可选：传入 --mysql 参数时同时启动 MySQL 服务（默认仅 PostgreSQL）
set "PROFILE_ARGS="
if /i "%~1"=="--mysql" set "PROFILE_ARGS=--profile mysql"

echo [信息] 正在构建并启动容器，首次运行需要拉取镜像，请耐心等待...
echo.
%COMPOSE% %PROFILE_ARGS% up -d --build
if errorlevel 1 goto :compose_failed

echo.
%COMPOSE% %PROFILE_ARGS% ps
echo.
echo ============================================
echo   AIPostway 已启动 (Compose 项目: %COMPOSE_PROJECT_NAME%)
echo --------------------------------------------
echo   管理台 Web   : http://localhost:8080
echo   API 文档     : http://localhost:8000/docs
echo   ReDoc        : http://localhost:8000/redoc
echo   PostgreSQL   : localhost:5432
echo   Redis        : localhost:6379
echo   默认管理员   : admin@aipostway.com / Admin@123456
echo --------------------------------------------
echo   停止服务     : %COMPOSE% down
echo   使用 MySQL   : start-docker.bat --mysql
echo ============================================
echo.
exit /b 0

:compose_failed
echo.
echo [错误] Docker Compose 启动失败，请查看上方日志。
exit /b 1

:generate_env
powershell -NoProfile -ExecutionPolicy Bypass -Command "$envPath = Join-Path (Get-Location) '.env'; $text = Get-Content -Raw -Encoding UTF8 $envPath; $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create(); $b1 = New-Object byte[] 32; $b2 = New-Object byte[] 32; $rng.GetBytes($b1); $rng.GetBytes($b2); $fernet = [Convert]::ToBase64String($b1).Replace('+','-').Replace('/','_'); $jwt = [BitConverter]::ToString($b2).Replace('-', '').ToLowerInvariant(); $dbpwd = [Convert]::ToBase64String($b2).Replace('+','-').Replace('/','_').Substring(0,20); $text = $text.Replace('replace-with-random-64-char-secret', $jwt).Replace('replace-with-generated-fernet-key', $fernet).Replace('DB_PASSWORD=change-me', ('DB_PASSWORD=' + $dbpwd)); [IO.File]::WriteAllText($envPath, $text, (New-Object System.Text.UTF8Encoding($false)))"
exit /b %errorlevel%

:configure_mirrors
powershell -NoProfile -ExecutionPolicy Bypass -Command "$p = Join-Path $env:USERPROFILE '.docker\daemon.json'; New-Item -ItemType Directory -Force -Path (Split-Path $p) | Out-Null; if (Test-Path $p) { Copy-Item $p ($p + '.bak') -Force; $j = Get-Content -Raw -Encoding UTF8 $p | ConvertFrom-Json } else { $j = [pscustomobject]@{} }; if (-not ($j.PSObject.Properties.Name -contains 'registry-mirrors')) { $j | Add-Member -NotePropertyName 'registry-mirrors' -NotePropertyValue @('https://docker.m.daocloud.io','https://docker.1ms.run') }; [IO.File]::WriteAllText($p, ($j | ConvertTo-Json -Depth 8), (New-Object System.Text.UTF8Encoding($false)))"
exit /b %errorlevel%
