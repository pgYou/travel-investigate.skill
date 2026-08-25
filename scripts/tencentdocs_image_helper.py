#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
腾讯文档图片写入辅助脚本（travel-investigate skill 配套工具）

来源：印尼旅游调查实战踩坑总结（2026-08）。
用于将本地图片（常见于从小红书笔记下载、实际多为 WebP 伪装 .jpg 扩展名）
批量写入腾讯文档（Word 类型 doc），规避以下两个已验证的坑：
  1. 腾讯文档不支持 WebP 直插，需先转码为标准 JPEG
  2. doc.insert_image 的 content(base64) 参数受 uint16 长度限制，
     原图超过约 48KB（base64 后约 65535 字符）会报错
     `client codec Encode: head len overflows uint16`，
     必须先用 upload_image 上传拿到 image_id，再用 image_id 插入

使用方式：作为函数库 import，或参考其中的 rpc()/call_tool()/insert_image() 三个核心函数
自行拼装到具体的写入脚本中。不建议直接整体运行，因为不同任务的内容块（B 列表）不同。

依赖：仅用标准库（base64/json/os/urllib），无需 pip install。
图片格式转换依赖系统自带的 sips 命令（macOS），非 mac 环境需替换为 Pillow 等工具。
"""
import base64
import json
import os
import struct
import time
import urllib.request

MCP_URL = "https://docs.qq.com/openapi/mcp"
# Authorization token 从 ~/.bg-agent/config-with-app 配置读取，此处留空需自行填入
AUTH = ""
FILE_URL = ""  # 目标腾讯文档 URL，如 https://docs.qq.com/doc/xxxxx

session_id = None
_req_id = [0]


def rpc(method, params=None, notification=False):
    """JSON-RPC 2.0 over HTTP，处理 SSE(text/event-stream) 响应，维护 mcp-session-id"""
    global session_id
    _req_id[0] += 1
    body = {"jsonrpc": "2.0", "method": method}
    if params is not None:
        body["params"] = params
    if not notification:
        body["id"] = _req_id[0]
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Authorization": AUTH,
    }
    if session_id:
        headers["mcp-session-id"] = session_id
    req = urllib.request.Request(
        MCP_URL, data=json.dumps(body).encode(), headers=headers, method="POST"
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        sid = resp.headers.get("mcp-session-id")
        if sid:
            session_id = sid
        ctype = resp.headers.get("Content-Type", "")
        raw = resp.read().decode()
    if notification:
        return None
    if "text/event-stream" in ctype:
        result = None
        for line in raw.split("\n"):
            if line.startswith("data:"):
                try:
                    obj = json.loads(line[5:].strip())
                    if "result" in obj or "error" in obj:
                        result = obj
                except Exception:
                    pass
        if result is None:
            raise RuntimeError("SSE no result: " + raw[:300])
        obj = result
    else:
        obj = json.loads(raw)
    if "error" in obj and obj["error"]:
        raise RuntimeError(json.dumps(obj["error"], ensure_ascii=False))
    return obj.get("result")


def call_tool(name, arguments, retries=3):
    """带重试的 tools/call，返回拼接后的文本内容（不截断，保证能解析出 image_id 等字段）"""
    last_err = None
    for _ in range(retries):
        try:
            res = rpc("tools/call", {"name": name, "arguments": arguments})
            texts = [c.get("text", "") for c in res.get("content", []) if c.get("type") == "text"]
            return " | ".join(texts)
        except Exception as e:
            last_err = e
            time.sleep(1)
    raise last_err


def init_session(client_name="travel-doc-writer"):
    rpc("initialize", {
        "protocolVersion": "2024-11-05",
        "capabilities": {},
        "clientInfo": {"name": client_name, "version": "1.0"},
    })
    rpc("notifications/initialized", {}, notification=True)


def webp_size(data):
    """解析 WebP 文件的宽高（VP8X / VP8 / VP8L chunk），用于等比缩放。返回 (width, height) 或 None"""
    if data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    chunk_type = data[12:16]
    if chunk_type == b"VP8X":
        w = 1 + (data[24] | (data[25] << 8) | (data[26] << 16))
        h = 1 + (data[27] | (data[28] << 8) | (data[29] << 16))
        return w, h
    if chunk_type == b"VP8 ":
        w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
        h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
        return w, h
    if chunk_type == b"VP8L":
        b0, b1, b2, b3 = data[21], data[22], data[23], data[24]
        w = 1 + (((b1 & 0x3F) << 8) | b0)
        h = 1 + (((b3 & 0xF) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
        return w, h
    return None


def convert_webp_to_jpeg(webp_path, jpeg_path):
    """调用系统 sips 命令转码（仅 macOS）。其他平台请替换为 Pillow: Image.open(p).convert('RGB').save(out, 'JPEG')"""
    os.system(f'sips -s format jpeg "{webp_path}" --out "{jpeg_path}" >/dev/null 2>&1')


def insert_image(jpeg_path, idx, orig_webp_path=None, max_width=560):
    """
    插入图片到腾讯文档指定 idx 位置。
    - 优先走 upload_image 两步法（绕开 uint16 限制），失败则降级为直接 content(base64)
    - 若提供 orig_webp_path，从原图解析尺寸做等比缩放；否则不传 width/height（原图大小插入）
    """
    with open(jpeg_path, "rb") as f:
        data = f.read()
    b64 = base64.b64encode(data).decode()

    image_id = ""
    try:
        fname = os.path.basename(jpeg_path)
        up = call_tool("upload_image", {"image_base64": b64, "file_name": fname})
        obj = json.loads(up.split(" | ")[0])
        image_id = obj.get("image_id", "")
    except Exception as e:
        print(f"  upload_image failed, fallback to inline content: {str(e)[:150]}")

    args = {"file_url": FILE_URL, "idx": idx}
    if image_id:
        args["image_id"] = image_id
    else:
        args["content"] = b64

    if orig_webp_path and os.path.exists(orig_webp_path):
        with open(orig_webp_path, "rb") as f:
            size = webp_size(f.read())
        if size and size[0] > max_width:
            w, h = size
            args["width"] = max_width
            args["height"] = round(max_width * h / w)

    return call_tool("doc.insert_image", args)


def batch_convert_webp_dir(src_dir, dst_dir):
    """批量将 src_dir 下所有图片转码为标准 JPEG 存入 dst_dir（跳过已是标准 JPEG 的文件也无副作用，sips 会原样重编码）"""
    os.makedirs(dst_dir, exist_ok=True)
    converted = []
    for fname in os.listdir(src_dir):
        if not fname.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
            continue
        src = os.path.join(src_dir, fname)
        dst = os.path.join(dst_dir, fname)
        convert_webp_to_jpeg(src, dst)
        converted.append(fname)
    return converted


if __name__ == "__main__":
    print(__doc__)
    print("本文件作为函数库使用，请在具体写入脚本中 import 后调用，或复制核心函数改造。")
