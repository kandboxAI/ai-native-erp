"""ICC 点位校准工具：拉取视频通道 → 生成绑定模板 → 可选自测取流。

现场施工时用它在「巡查点位」和「ICC 视频通道」之间建立对应关系，全程无需改代码。

用法（在 ``backend/`` 目录下执行，需先配好 ``.env`` 里的 ICC_* 变量）::

    # 1) 列出 ICC 上所有视频通道，并写入绑定模板 storage/icc-checkpoints.json
    python -m app.modules.head_teacher_supervision.icc.discover --schema t_default

    # 2) 顺便把通道清单导出为 JSON，便于发给施工方核对
    python -m app.modules.head_teacher_supervision.icc.discover --schema t_default --out icc-channels.json

    # 3) 自测某个通道能否取到实时流（验证鉴权 + 取流是否打通）
    python -m app.modules.head_teacher_supervision.icc.discover --schema t_default --probe "1000014$1$0$0"

    # 4) 只读全链路自检：取流 + 录像查询 + HLS 回放 + 历史抓图（现场校准前先跑）
    python -m app.modules.head_teacher_supervision.icc.discover --schema t_default --verify "1000011$1$0$0"

生成模板后，把每个点位 ``channel_code`` 填成对应通道码，保存即生效（服务端按文件 mtime 热加载）。

本工具**只读**：只调用查询/取流接口，不会改动平台上的设备与配置。
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import sys
from pathlib import Path

import httpx



from .config import get_icc_settings
from app.core.exceptions import AppException
from .. import repository
from . import get_icc_client
from app.framework.db.tenant import use_tenant_schema, validate_tenant_schema

def _configure_stdio() -> None:
    """Windows 控制台默认 GBK，这里强制 UTF-8，避免中文乱码。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def _print_channels(channels: list[dict]) -> None:
    if not channels:
        print("ICC 上没有查到任何视频通道（unitType=1）。")
        print("请确认：① ICC_BASE_URL 是否指向平台地址；② 对接账号是否有设备查看权限。")
        return
    by_device: dict[str, list[dict]] = {}
    for channel in channels:
        by_device.setdefault(channel["device_code"], []).append(channel)
    print(f"共 {len(channels)} 个视频通道，分布在 {len(by_device)} 台设备上：\n")
    for device_code, items in by_device.items():
        device_name = items[0].get("device_name") or "(未命名设备)"
        print(f"■ {device_name}  device_code={device_code}")
        for channel in items:
            online = "在线" if channel.get("is_online") else "离线"
            print(
                f"    [{online}] {channel.get('channel_name') or '(未命名通道)'}"
                f"    channel_code={channel['channel_code']}"
            )
        print()


async def _fetch(url: str) -> tuple[int | None, str]:
    """拉一次媒体地址，返回 (状态码, 内容片段)；网络异常时状态码为 None。"""
    try:
        async with httpx.AsyncClient(
            verify=get_icc_settings().icc_verify_tls, timeout=15, trust_env=False
        ) as http:
            response = await http.get(url)
        return response.status_code, response.text[:80].replace("\n", " ")
    except httpx.HTTPError as exc:
        return None, exc.__class__.__name__


async def _verify_channel(channel_code: str) -> int:
    """只读全链路自检：取流 → 录像查询 → HLS 回放 → 历史抓图。"""
    client = get_icc_client()
    failed = 0

    print(f"\n===== 只读自检 channel_code={channel_code} =====")

    # 1) 实时取流
    try:
        live_url, protocol = await client.get_realtime_stream(channel_code)
        status, head = await _fetch(live_url)
        print(f"[1] 实时取流 协议={protocol} HTTP {status}  {head}")
        if status != 200:
            failed += 1
            print("    ↑ 取址成功但 MES 出不了流：该通道平台侧拉不到（直连 IPC 常见）")
    except AppException as exc:
        failed += 1
        print(f"[1] 实时取流 失败：{exc.message}")

    # 2) 录像查询（最近 24h）
    end = int(dt.datetime.now().timestamp())
    try:
        records = await client.query_records(channel_code, start_time=end - 86400, end_time=end)
    except AppException as exc:
        failed += 1
        print(f"[2] 录像查询 失败：{exc.message}")
        records = []
    else:
        print(f"[2] 录像查询 最近 24h 共 {len(records)} 段")
        if not records:
            print("    0 段 = 该设备没录像、没存储卡，或平台 SDK 查不到（code=20303 已按 0 处理）")

    # 3) HLS 回放
    if records:
        token = await client.get_access_token()
        segment = max(records, key=lambda item: int(str(item.get("endTime") or 0)))
        try:
            playback_url = client.build_playback_hls_url(
                channel_code, segment, token=token
            )
        except AppException as exc:
            failed += 1
            print(f"[3] HLS 回放 地址拼接失败：{exc.message}")
        else:
            status, head = await _fetch(playback_url)
            print(f"[3] HLS 回放 HTTP {status}  {head}")
            if status != 200:
                failed += 1
    else:
        print("[3] HLS 回放 跳过（无录像）")

    # 4) 历史抓图
    try:
        captures = await client.query_history_captures(
            channel_code, start_time=end - 7 * 86400, end_time=end, page_size=1
        )
        print(f"[4] 历史抓图 最近 7 天 {len(captures)} 张")
        if not captures:
            print("    0 张 = 平台没配「图片监控」抓图计划（即时抓图本部署未安装）")
    except AppException as exc:
        failed += 1
        print(f"[4] 历史抓图 失败：{exc.message}")

    print("===== 自检结束：%s =====" % ("全部通过" if failed == 0 else f"{failed} 项异常"))
    return failed


async def run() -> int:
    parser = argparse.ArgumentParser(description="大华 ICC 点位校准工具（只读）")
    parser.add_argument("--schema", required=True, type=validate_tenant_schema)
    parser.add_argument("--out", help="把通道清单另存为 JSON 文件")
    parser.add_argument("--probe", help="测试指定 channel_code 能否取到实时流")
    parser.add_argument(
        "--verify",
        help="对指定 channel_code 做只读全链路自检（取流/录像/HLS 回放/历史抓图）",
    )
    parser.add_argument(
        "--no-template",
        action="store_true",
        help="只列通道，不生成/刷新绑定模板",
    )
    args = parser.parse_args()
    with use_tenant_schema(args.schema):
        return await _run_for_tenant(args)


async def _run_for_tenant(args) -> int:
    settings = get_icc_settings()
    if not settings.icc_configured:
        print("ICC 平台尚未配置，请在 backend/.env 中补齐以下变量后重试：")
        print("  ICC_ENABLED=true")
        print("  ICC_BASE_URL=https://<平台IP>:<端口>")
        print("  ICC_CLIENT_ID=<开放中心应用方 client_id>")
        print("  ICC_CLIENT_SECRET=<client_secret>")
        print("  ICC_USERNAME=<OpenAPI 对接账号>")
        print("  ICC_PASSWORD=<对接账号密码>")
        return 2

    if args.verify:
        # 全链路自检不需要先列通道，直接跑，少一次全量分页。
        return 1 if await _verify_channel(args.verify) else 0

    client = get_icc_client()
    try:
        channels = await client.list_video_channels()
    except AppException as exc:
        print(f"拉取通道失败：{exc.message}")
        return 1

    _print_channels(channels)

    if args.out:
        out_path = Path(args.out)
        out_path.write_text(
            json.dumps(channels, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"通道清单已导出：{out_path.resolve()}")

    if not args.no_template:
        path = repository.binding_file_path()
        existing = repository.load_bindings()
        repository.write_binding_template(path, channels or None)
        print(f"\n绑定模板已写入：{path.resolve()}")
        if existing:
            print(f"（已保留 {len(existing)} 条既有绑定，仅补齐缺失点位）")
        print("下一步：编辑该文件，把每个点位的 channel_code 填成上面的通道码。")

    if args.probe:
        try:
            url, protocol = await client.get_realtime_stream(args.probe)
        except AppException as exc:
            print(f"\n取流自测失败（{args.probe}）：{exc.message}")
            return 1
        print(f"\n取流自测成功（{args.probe}）：协议={protocol}")


    return 0


if __name__ == "__main__":
    _configure_stdio()
    raise SystemExit(asyncio.run(run()))
