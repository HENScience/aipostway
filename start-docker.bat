@echo off
chcp 65001 >nul 2>nul
setlocal EnableExtensions
cd /d "%~dp0"

echo ============================================
echo   AIPostway Windows 一键启动 (Docker Compose)
echo ============================================
echo.

rem 1. 定位 Docker Compose（优先 v2 插件，兼容旧版独立命令）
set "COMPOSE="
docker compose version >nul 2>nul
if not errorlevel 1 (
    set "COMPOSE=docker compose"
) else (
    docker-compose version >nul 2>nul
    if not errorlevel 1 set "COMPOSE=docker-compose"
)
if not defined COMPOSE (
    echo [错误] 未找到 docker compose，请先安装 Docker Desktop for Windows 并启用 WSL2 后端。
    pause
    exit /b 1
)

rem 2. 检查 Docker 引擎是否已启动
docker info >nul 2>nul
if errorlevel 1 (
    echo [错误] Docker 引擎未运行，请启动 Docker Desktop 后重新双击本脚本。
    pause
    exit /b 1
)

rem 3. 确保根目录存在 .env；缺失时从模板生成并填充随机密钥
if not exist ".env" (
    if not exist ".env.example" (
        echo [错误] 缺少 .env.example，无法初始化 .env。
        pause
        exit /b 1
    )
    copy /y ".env.example" ".env" >nul
    echo [信息] 已基于 .env.example 创建 .env，正在生成随机安全密钥...
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$envPath = Join-Path (Get-Location) '.env'; $text = Get-Content -Raw -Encoding UTF8 $envPath; $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create(); $b1 = New-Object byte[] 32; $b2 = New-Object byte[] 32; $rng.GetBytes($b1); $rng.GetBytes($b2); $fernet = [Convert]::ToBase64String($b1).Replace('+','-').Replace('/','_'); $jwt = [BitConverter]::ToString($b2).Replace('-', '').ToLowerInvariant(); $dbpwd = [Convert]::ToBase64String($b2).Replace('+','-').Replace('/','_').Substring(0,20); $text = $text.Replace('replace-with-random-64-char-secret', $jwt).Replace('replace-with-generated-fernet-key', $fernet).Replace('DB_PASSWORD=change-me', ('DB_PASSWORD=' + $dbpwd)); [IO.File]::WriteAllText($envPath, $text, (New-Object System.Text.UTF8Encoding($false)))"
    if errorlevel 1 (
        echo [警告] 随机密钥生成失败，请手动编辑 .env 中的 JWT_SECRET 与 AIPOSTWAY_SECRET_KEY。
    )
)

rem 4. 可选：传入 --mysql 参数时同时启动 MySQL 服务（默认仅 PostgreSQL）
set "PROFILE_ARGS="
if /i "%~1"=="--mysql" set "PROFILE_ARGS=--profile mysql"

echo [信息] 正在构建并启动容器，首次运行需要拉取镜像，请耐心等待...
echo.
%COMPOSE% %PROFILE_ARGS% up -d --build
if errorlevel 1 (
    echo.
    echo [错误] Docker Compose 启动失败，请查看上方日志。
    pause
    exit /b 1
)

echo.
%COMPOSE% %PROFILE_ARGS% ps
echo.
echo ============================================
echo   AIPostway 已启动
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
pause
exit /b 0
