"""Small fixed-destination connection probes; never return credentials or provider bodies."""
import asyncio
import json
import os
import shutil
import httpx
from spatial_harness.blender.blender_runtime import blender_command

async def probe_openrouter(key):
    payload = {
        "model": "openrouter/free", "max_tokens": 256,
        "messages": [{"role": "user", "content": "Connectivity test only. Call connection_check with ok=true."}],
        "tools": [{"type": "function", "function": {
            "name": "connection_check", "description": "Confirm tool calling is available.",
            "parameters": {"type": "object", "properties": {"ok": {"type": "boolean"}},
                           "required": ["ok"], "additionalProperties": False}}}],
        "tool_choice": "required", "provider": {"require_parameters": True}}
    try:
        async with httpx.AsyncClient(timeout=40, follow_redirects=False) as client:
            response = await client.post("https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": "Bearer " + key}, json=payload)
        if response.status_code in (401, 403):
            return {"ok": False, "message": "Key 无效或没有访问权限，请检查后重试。"}
        if response.status_code in (402, 429):
            return {"ok": False, "message": "免费额度不足或请求过于频繁，请稍后重试；没有切换到付费模型。"}
        if response.status_code != 200:
            return {"ok": False, "message": "免费服务暂时不可用，请稍后再试。"}
        data = response.json()
        calls = data["choices"][0]["message"].get("tool_calls", [])
        valid = any(c.get("function", {}).get("name") == "connection_check"
                    and json.loads(c["function"]["arguments"]).get("ok") is True for c in calls)
        if not valid:
            return {"ok": False, "message": "接口已响应，但工具调用检查未通过。请稍后重试。"}
        # Do not echo model-generated content or arbitrary provider metadata.
        return {"ok": True, "message": "模型连接和工具调用检查通过。", "tool_call_verified": True}
    except (httpx.TimeoutException, TimeoutError):
        return {"ok": False, "message": "连接超时，请检查网络或稍后重试。"}
    except Exception:
        return {"ok": False, "message": "连接检查失败，请检查网络和服务状态。"}


async def probe_blender():
    executable = os.getenv("BLENDER_BIN", "blender")
    if not shutil.which(executable):
        return {"ok": False, "message": "未找到 Blender，请先安装或配置本机 Blender。"}
    proc = None
    try:
        proc = await asyncio.create_subprocess_exec(
            *blender_command(executable), "--factory-startup",
            "--python-expr", "print('SPATIAL_BLENDER_READY')",
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        output, _ = await asyncio.wait_for(proc.communicate(), 20)
        ok = proc.returncode == 0 and b"SPATIAL_BLENDER_READY" in output
        return {"ok": ok, "message": "Blender 启动通过；场景生成仍需单独验证。" if ok
                else "Blender 启动失败。模型即使连接成功，目前也不能生成场景。"}
    except TimeoutError:
        return {"ok": False, "message": "Blender 启动超时。"}
    except Exception:
        return {"ok": False, "message": "Blender 无法启动，请检查本机安装。"}
    finally:
        if proc is not None and proc.returncode is None:
            proc.kill()
            await proc.wait()


async def inspect_openrouter_limits(key):
    """Read account counters without generation; return only numeric allowlisted fields."""
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.get("https://openrouter.ai/api/v1/key",
                headers={"Authorization": "Bearer " + key})
        if response.status_code != 200:
            return {"ok": False, "http_status": response.status_code,
                    "message": "额度查询失败；请检查 Key 权限或稍后重试。"}
        data = response.json().get("data", {})
        counters = data.get("free_model_daily_requests") or {}
        safe = {k: v for k, v in counters.items()
                if k in {"used", "limit", "remaining"} and type(v) in (int, float)}
        message = "额度接口已响应，但未提供免费请求计数；不能据此确定限流原因。"
        if "remaining" in safe:
            message = f"今日免费请求剩余 {safe['remaining']} 次。"
            message += " 今日额度已用完。" if safe['remaining'] <= 0 else " 仍可能受到每分钟或上游模型限流。"
        return {"ok": True, "http_status": 200, "free_model_daily_requests": safe,
                "message": message, "generation_requested": False}
    except Exception:
        return {"ok": False, "message": "额度查询网络失败或响应无法解析。"}


async def probe_openai(key, model_id="gpt-4.1", api_mode="chat"):

    """Explicit OpenAI connection test; fixed endpoint and model, never OpenRouter."""
    from langchain_openai import ChatOpenAI
    from spatial_harness.models.providers import public_error
    try:
        model=ChatOpenAI(api_key=key,base_url="https://api.openai.com/v1",model=model_id,
                         use_responses_api=(api_mode == "responses"),max_completion_tokens=2048,timeout=30,max_retries=0)
        response=await model.bind_tools([{"type":"function","function":{
            "name":"connection_check","description":"Confirm tool access",
            "parameters":{"type":"object","properties":{"ok":{"type":"boolean"}},"required":["ok"],"additionalProperties":False}}}],
            tool_choice='required').ainvoke('Call connection_check with ok=true.')
        valid=any(c['name']=='connection_check' and c.get('args',{}).get('ok') is True for c in response.tool_calls)
        return {"ok":valid,"message":"OpenAI 连接与工具检查通过。" if valid else "模型响应未通过工具检查。",
                "probe_usage":response.usage_metadata}
    except Exception as exc:
        error=public_error(exc)
        status=getattr(exc,'status_code',None)
        kind=type(exc).__name__
        safe={401:'OpenAI Key 无效，请确认复制的是 OpenAI API Key。',403:'该 Key 或项目没有模型访问权限。',404:'该项目无法访问配置的模型。',400:'OpenAI 拒绝了请求参数。'}
        message=safe.get(status,error['error'])
        if status == 400:
            # The probe sends only a fixed public sentence. Redact credentials even
            # if an upstream error unexpectedly repeats them; never return headers.
            import re
            detail=getattr(exc, 'body', None)
            if isinstance(detail, dict):
                detail=detail.get('error',detail)
                if isinstance(detail,dict) and isinstance(detail.get('message'),str):
                    safe_detail=detail['message'].replace(key,'[redacted]')
                    safe_detail=re.sub(r'sk-[A-Za-z0-9_-]+','[redacted]',safe_detail)
                    message+=' '+safe_detail[:500]
        if status not in (402,429):
            message += f"（{kind}" + (f" · HTTP {status}" if isinstance(status,int) else "") + "）"
        return {"ok":False,"message":message,"error_code":kind,"http_status":status if isinstance(status,int) else None}


async def list_openai_models(key):
    import re
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response=await client.get("https://api.openai.com/v1/models",headers={"Authorization":"Bearer "+key})
        if response.status_code != 200:
            return {"ok":False,"message":f"无法获取模型列表（HTTP {response.status_code}）。"}
        models=sorted({r['id'] for r in response.json().get('data',[]) if isinstance(r.get('id'),str) and re.fullmatch(r'[A-Za-z0-9_.:/-]{1,160}',r['id'])})
        return {"ok":True,"models":models,"message":"列表仅表示账户可见，不保证支持看图和工具调用。"}
    except Exception:
        return {"ok":False,"message":"模型列表查询失败，请检查网络。"}
