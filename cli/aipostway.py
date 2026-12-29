#!/usr/bin/env python3
"""AIPostway CLI：支持登录、模型列表、模型对话、Agent 任务与审计查询。"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import httpx

CONFIG_DIR = Path.home() / ".aipostway"
CONFIG_FILE = CONFIG_DIR / "config.json"


def load_config() -> dict:
    cfg = {"base_url": os.getenv("AIPOSTWAY_BASE_URL", "http://localhost:8080")}
    if CONFIG_FILE.exists():
        cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
    if os.getenv("AIPOSTWAY_API_KEY"):
        cfg["api_key"] = os.environ["AIPOSTWAY_API_KEY"]
    if os.getenv("AIPOSTWAY_TOKEN"):
        cfg["access_token"] = os.environ["AIPOSTWAY_TOKEN"]
    return cfg


def save_config(cfg: dict) -> None:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    CONFIG_FILE.chmod(0o600)


def headers(cfg: dict) -> dict:
    h = {"Content-Type": "application/json"}
    if cfg.get("access_token"):
        h["Authorization"] = "Bearer " + cfg["access_token"]
    elif cfg.get("api_key"):
        h["X-API-Key"] = cfg["api_key"]
    return h


def request(cfg: dict, method: str, path: str, **kwargs):
    with httpx.Client(base_url=cfg["base_url"], timeout=60) as client:
        resp = client.request(method, path, headers=headers(cfg), **kwargs)
    try:
        data = resp.json()
    except Exception:
        data = {"raw": resp.text}
    if resp.status_code >= 400:
        print(json.dumps(data, ensure_ascii=False, indent=2), file=sys.stderr)
        sys.exit(1)
    return data


def main() -> None:
    parser = argparse.ArgumentParser(prog="aipostway", description="AIPostway 企业 AI 网关命令行工具")
    sub = parser.add_subparsers(dest="command", required=True)

    p_login = sub.add_parser("login", help="使用邮箱密码登录并保存访问令牌")
    p_login.add_argument("--email", required=True)
    p_login.add_argument("--password", required=True)

    sub.add_parser("models", help="列出已配置模型").add_argument("--json", action="store_true")

    p_chat = sub.add_parser("chat", help="调用模型对话")
    p_chat.add_argument("-m", "--model", default="mock-chat")
    p_chat.add_argument("-p", "--prompt", required=True)

    p_run = sub.add_parser("agent", help="创建 Agent 任务")
    p_run.add_argument("--id", required=True, dest="agent_id")
    p_run.add_argument("--input", required=True)

    p_status = sub.add_parser("task", help="查询任务状态与步骤")
    p_status.add_argument("--id", required=True, dest="task_id")

    sub.add_parser("audit", help="查看最近调用日志")

    args = parser.parse_args()
    cfg = load_config()

    if args.command == "login":
        data = request(cfg, "POST", "/api/v1/auth/login", json={"email": args.email, "password": args.password})
        cfg["access_token"] = data["access_token"]
        save_config(cfg)
        print("登录成功，令牌已保存")
    elif args.command == "models":
        providers = request(cfg, "GET", "/api/v1/providers")
        models = [m for p in providers for m in p.get("models", []) if m.get("enabled")]
        print(json.dumps(models, ensure_ascii=False, indent=2))
    elif args.command == "chat":
        data = request(
            cfg, "POST", "/api/v1/gateway/chat/completions",
            json={"model": args.model, "messages": [{"role": "user", "content": args.prompt}]},
        )
        print(data.get("choices", [{}])[0].get("message", {}).get("content", ""))
        meta = data.get("aipostway") or {
            k: data.get(k)
            for k in ("request_id", "model", "usage", "cost_cny", "latency_ms")
            if k in data
        }
        print("\n用量:", json.dumps(meta, ensure_ascii=False))
    elif args.command == "agent":
        data = request(
            cfg, "POST", "/api/v1/agents/tasks",
            json={"agent_id": args.agent_id, "input_text": args.input},
        )
        print(json.dumps(data, ensure_ascii=False, indent=2))
    elif args.command == "task":
        data = request(cfg, "GET", f"/api/v1/audit/tasks/{args.task_id}")
        print(json.dumps(data, ensure_ascii=False, indent=2))
    elif args.command == "audit":
        data = request(cfg, "GET", "/api/v1/gateway/logs?limit=20")
        print(json.dumps(data, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
